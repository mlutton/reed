"""`test-on-base` through its command line and its `main`, against a throwaway stand-in clone.

Most of these pin behaviour carried over unchanged from an earlier copy of the code; on the commit before
this module they fail only because it does not exist.
"""
import contextlib
import io
import os
import resource
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest import mock

import testenv

from reed.shell import on_base

ROOT = Path(__file__).resolve().parents[1]
AUTHOR = "t" + "@" + "example.invalid"
COMMAND = [sys.executable, "-B", "-m", "reed.shell.on_base"]


def environment(**extra):
    """The test's own environment for a process it starts."""
    return dict(testenv.env(), **extra)


def inherited(kind, cap):
    """The limit a run sets: the lower of the tool's cap and the limits this process already has."""
    return min(value for value in (cap, *resource.getrlimit(kind)) if value != resource.RLIM_INFINITY)


class Main(unittest.TestCase):
    def call(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = on_base.main(argv, prog="a-caller")
        return code, out.getvalue(), err.getvalue()

    def test_help_returns_0_without_raising(self):
        code, out, err = self.call(["--help"])
        self.assertEqual((code, err), (0, ""))
        self.assertIn("usage: a-caller", out)
        self.assertIn("repeat -k", out)

    def test_a_usage_error_returns_2_without_raising(self):
        code, out, err = self.call([])
        self.assertEqual((code, out), (2, ""))
        self.assertIn("usage: a-caller", err)
        self.assertIn("Exit 2: argument error:", err)

    def test_help_says_what_the_command_cannot_show(self):
        """AC6, AC17 and AC21."""
        _, out, _ = self.call(["--help"])
        text = " ".join(out.split())
        for phrase in (
            "first on PATH", "export-ignore", "export-subst", "ident", "eol", "core.autocrlf", "filters",
            "one folder below tests/", "held anywhere else", "same in the base and the working clone",
            "very file that is not selected is the base's", "child process",
            "a child process that needs a sibling can make exit 0 or 1 wrong",
            "where the folder serves no sibling, a test that catches the failed import can make exit 0 or 1 wrong",
        ):
            with self.subTest(phrase=phrase):
                self.assertTrue(phrase in text or phrase[0].upper() + phrase[1:] in text, text)
        self.assertNotIn("Only the export's tests folder is added", text)


class Command(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.clone = self.root / "clone"
        self.clone.mkdir()
        self.tmp = self.root / "scratch"
        self.tmp.mkdir()
        self.home = self.root / "home"
        self.home.mkdir()
        self.git("init", "-q")
        self.write("value.py", "VALUE = 'base'")
        self.write("checks/case.py", "raise RuntimeError('base test should have been overlaid')")
        (self.clone / "linked.py").symlink_to("value.py")
        (self.clone / "linked_folder").symlink_to("checks")
        self.git("add", ".")
        self.git("-c", "commit.gpgsign=false", "commit", "-qm", "Fixture base")
        self.write("value.py", "VALUE = 'working tree'")

    def git(self, *args):
        return subprocess.run(
            ["git", *args], cwd=self.clone, check=True, capture_output=True,
            env=environment(HOME=str(self.home), GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="t",
                            GIT_AUTHOR_EMAIL=AUTHOR, GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL=AUTHOR), timeout=10,
        )

    def write(self, path, content):
        file = self.clone / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(textwrap.dedent(content) + "\n")

    def invoke(self, paths, code, reason, *, base="HEAD", tmp=None, options=(), **env):
        result = subprocess.run(
            [*COMMAND, *options, str(self.clone), base, *map(str, paths)],
            capture_output=True, text=True, timeout=15, cwd=ROOT,
            env=environment(HOME=str(self.home), TMPDIR=str(tmp or self.tmp), LC_ALL="C", **env),
        )
        output = result.stdout + result.stderr
        self.assertEqual(result.returncode, code, output)
        self.assertIn(reason, output)
        self.assertEqual(list(self.tmp.iterdir()), [])
        self.assertEqual((self.clone / "value.py").read_text(), "VALUE = 'working tree'\n")
        return result

    def test_selects_named_methods_across_exports(self):
        self.write("checks/case.py", """
            import unittest

            class Case(unittest.TestCase):
                def test_passing_unique(self):
                    print("first selected")

                def test_failure(self):
                    self.fail("expected failure")

                @unittest.skip("fixture")
                def test_first_skip(self):
                    self.fail("skip did not work")
        """)
        self.write("other.py", """
            import unittest

            class Other(unittest.TestCase):
                def test_second_pass(self):
                    print("second selected")

                def test_other_failure(self):
                    self.fail("other failure")

                @unittest.skip("fixture")
                def test_second_skip(self):
                    self.fail("skip did not work")
        """)
        paths = ["checks/case.py", "other.py"]
        for options, code, message, count in (
            (["-k", "passing_unique"], 1, "tests passed on base", 1),
            (["-k", "Case.test_failure"], 0, "assertion failure on base", 1),
            (["-k", "other.*.test_second_pass"], 1, "tests passed on base", 1),
            (["-k", "passing_unique", "-k", "second_pass"], 1, "tests passed on base", 2),
            (["-k", "absent"], 2, "no runnable tests", 0),
            (["-k", "second_skip"], 2, "no runnable tests", 1),
            (["-k", "checks.case"], 0, "assertion failure on base", 3),
            (["-k", ""], 0, "assertion failure on base", 6),
            ([], 0, "assertion failure on base", 6),
            (["-k", "a/b"], 2, "no runnable tests", 0),
            (["-k", "passing\nunique"], 2, "no runnable tests", 0),
            (["-k=-x"], 2, "no runnable tests", 0),
        ):
            with self.subTest(options=options):
                result = self.invoke(paths, code, message, options=options)
                self.assertRegex(result.stderr, rf"Ran {count} tests? in ")
                if count == 2:
                    self.assertIn("first selected", result.stderr)
                    self.assertIn("second selected", result.stderr)

    def test_help_and_missing_pattern(self):
        result = subprocess.run([*COMMAND, "--help"], capture_output=True, text=True, timeout=5, cwd=ROOT,
                                env=environment())
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("repeat -k", result.stdout)
        for options in (["-k"], ["-k", "-x"]):
            with self.subTest(options=options):
                result = subprocess.run(
                    [*COMMAND, "absent-clone", "HEAD", "absent.py", *options],
                    capture_output=True, text=True, timeout=5, cwd=ROOT, env=environment(),
                )
                self.assertEqual(result.returncode, 2)
                self.assertIn("argument -k: expected one argument", result.stderr)

    def test_assertion_fails_on_base(self):
        self.write("checks/case.py", """
            import unittest
            from value import VALUE

            class Case(unittest.TestCase):
                def test_new(self):
                    self.assertEqual(VALUE, "working tree")
        """)
        self.invoke(["checks/case.py"], 0, "assertion failure on base")

    def test_passes_using_the_export_and_all_selected_files(self):
        self.write("checks/case.py", """
            import os
            from pathlib import Path
            import sys
            import tempfile
            import unittest
            from value import VALUE

            class Case(unittest.TestCase):
                def test_environment(self):
                    self.assertEqual(VALUE, "base")
                    self.assertEqual(os.environ["PYTHONPATH"], os.getcwd())
                    self.assertEqual(Path(tempfile.gettempdir()).parent, Path.cwd())
                    self.assertTrue(sys.dont_write_bytecode)
                    print("test output")
        """)
        self.write("other.py", """
            import unittest
            class Other(unittest.TestCase):
                def test_other(self):
                    print("second module ran")
        """)
        result = self.invoke(["checks/case.py", "other.py"], 1, "tests passed on base")
        self.assertIn("second module ran", result.stderr)
        self.assertIn("Ran 2 tests", result.stderr)
        self.assertEqual(result.stdout, "Exit 1: tests passed on base\n")

    def test_load_failure_takes_precedence_over_an_assertion(self):
        self.write("broken.py", "import module_added_after_base")
        self.write("assertion.py", """
            import unittest
            class Case(unittest.TestCase):
                def test_first(self):
                    self.fail("base failure")
        """)
        self.invoke(["assertion.py", "broken.py"], 2, "unittest load or import error")

    def test_failure_and_error(self):
        self.write("both.py", """
            import unittest
            class Case(unittest.TestCase):
                def test_assertion(self):
                    self.fail("base failure")

                def test_error(self):
                    raise RuntimeError("other error")
        """)
        self.invoke(["both.py"], 0, "an error was also seen")

    def test_error_only(self):
        self.write("error.py", """
            import unittest
            class Case(unittest.TestCase):
                def test_error(self):
                    raise RuntimeError("other error")
        """)
        self.invoke(["error.py"], 2, "error without an assertion failure")

    def test_skip_only_and_empty(self):
        self.write("skips.py", """
            import unittest
            class Case(unittest.TestCase):
                @unittest.skip("fixture skip")
                def test_skip(self):
                    pass
        """)
        self.write("empty.py", "")
        for path in ("skips.py", "empty.py"):
            with self.subTest(path=path):
                self.invoke([path], 2, "no runnable tests")

    def test_skipped_subtests_do_not_hide_a_passing_case(self):
        self.write("subtests.py", """
            import unittest
            class Case(unittest.TestCase):
                def test_skips(self):
                    for index in range(3):
                        with self.subTest(index=index):
                            self.skipTest("fixture skip")
        """)
        self.write("pass_case.py", """
            import unittest
            class Case(unittest.TestCase):
                def test_pass(self):
                    pass
        """)
        self.invoke(["subtests.py"], 2, "no runnable tests")
        self.invoke(["subtests.py", "pass_case.py"], 1, "tests passed on base")

    def test_base_refusals_and_bad_option(self):
        self.invoke(["checks/case.py"], 2, "Needed a single revision", base="missing-base")
        self.invoke(["checks/case.py"], 2, "error:", base="--bad-option")
        result = subprocess.run(
            [*COMMAND, "--", str(self.clone), "-HEAD", "checks/case.py"],
            capture_output=True, text=True, env=environment(TMPDIR=str(self.tmp)), timeout=10, cwd=ROOT,
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("base must not start", result.stderr)
        self.assertEqual(list(self.tmp.iterdir()), [])

    def test_source_path_refusals(self):
        (self.clone / "directory.py").mkdir()
        os.mkfifo(self.clone / "fifo.py")
        for path, reason in (
            (self.clone / "checks/case.py", "repository-relative"),
            ("checks/../value.py", "traversal"),
            ("linked.py", "link"),
            ("linked_folder/case.py", "link"),
            ("directory.py", "expected a regular file"),
            ("fifo.py", "non-regular"),
            ("absent.py", "missing"),
            ("check.bad.py", "undotted"),
            ("check.bad/case.py", "undotted"),
        ):
            with self.subTest(path=path):
                self.invoke([path], 2, reason)

    def test_destination_link_refusals(self):
        (self.clone / "linked.py").unlink()
        (self.clone / "linked_folder").unlink()
        self.write("linked.py", "")
        self.write("linked_folder/case.py", "")
        for path in ("linked.py", "linked_folder/case.py"):
            with self.subTest(path=path):
                self.invoke([path], 2, "link")

    def test_cache_alias_and_clone_tmp_are_refused(self):
        cache = self.home / ".cache" / "nested"
        cache.mkdir(parents=True)
        alias = self.root / "alias"
        alias.symlink_to(cache)
        self.invoke(["checks/case.py"], 2, "home cache", tmp=alias)
        self.assertEqual(list(cache.iterdir()), [])
        self.invoke(["checks/case.py"], 2, "inside the clone", tmp=self.clone)

    def test_cleanup_repairs_directory_mode_and_leaves_link_target_alone(self):
        outside = self.root / "outside"
        outside.mkdir()
        sentinel = outside / "keep"
        sentinel.write_text("keep")
        self.write("cleanup.py", f"""
            from pathlib import Path
            import unittest
            class Case(unittest.TestCase):
                def test_cleanup(self):
                    folder = Path("locked")
                    folder.mkdir()
                    (folder / "file").touch()
                    (folder / "link").symlink_to({str(outside)!r})
                    folder.chmod(0)
                    self.fail("test failure before cleanup")
        """)
        self.invoke(["cleanup.py"], 0, "assertion failure on base")
        self.assertEqual(sentinel.read_text(), "keep")

    def test_limits_are_enforced_without_using_large_disk_or_ram(self):
        size = inherited(resource.RLIMIT_FSIZE, 204800000)
        memory = inherited(resource.RLIMIT_AS, 4096000000)
        self.write("limits.py", f"""
            import errno
            import mmap
            import resource
            import unittest

            class Case(unittest.TestCase):
                def test_file_limit(self):
                    self.assertEqual(resource.getrlimit(resource.RLIMIT_FSIZE), ({size}, {size}))
                    with open("sparse", "wb", buffering=0) as stream:
                        stream.seek({size})
                        with self.assertRaises(OSError) as caught:
                            stream.write(b"x")
                    self.assertEqual(caught.exception.errno, errno.EFBIG)

                def test_address_limit(self):
                    self.assertEqual(resource.getrlimit(resource.RLIMIT_AS), ({memory}, {memory}))
                    with self.assertRaises(OSError) as caught:
                        with mmap.mmap(-1, {memory} + mmap.PAGESIZE):
                            pass  # reserve virtual address space without touching its pages
                    self.assertEqual(caught.exception.errno, errno.ENOMEM)
        """)
        self.invoke(["limits.py"], 1, "tests passed on base")

    def test_limit_failure_overrides_an_earlier_assertion(self):
        self.write("limit_failure.py", """
            import unittest
            class Case(unittest.TestCase):
                def test_assertion(self):
                    self.fail("base failure")

                def test_file_limit(self):
                    with open("sparse", "wb", buffering=0) as stream:
                        stream.seek(204800000)
                        stream.write(b"x")
        """)
        self.invoke(["limit_failure.py"], 2, "resource limit failure")

    def test_interpreter_exit_without_summary(self):
        self.write("exit_early.py", "import os; os._exit(0)")
        self.invoke(["exit_early.py"], 2, "missing or invalid unittest summary")

    def commit_helper(self, extra=()):
        """Commit tests/by_value/helper.py, then change it in the working clone."""
        self.write("tests/by_value/__init__.py", "")
        self.write("tests/by_value/helper.py", "VALUE = 'base helper'")
        for path, content in dict(extra).items():
            self.write(path, content)
        self.git("add", "tests")
        self.git("-c", "commit.gpgsign=false", "commit", "-qm", "Fixture tests")
        self.write("tests/by_value/helper.py", "VALUE = 'working helper'")

    def probe(self, path, body):
        """Write a one-test file whose method runs body (dedented, one statement per line)."""
        lines = "".join("        " + line + "\n" for line in textwrap.dedent(body).strip().splitlines())
        self.write(path, "import os, sys, unittest, importlib.util\n"
                         "class Probe(unittest.TestCase):\n    def test_probe(self):\n" + lines)

    def test_selected_tests_file_imports_a_sibling_package_from_the_export(self):
        self.commit_helper()
        for want, code, reason in (
            ("base helper", 1, "tests passed on base"),
            ("working helper", 0, "assertion failure on base"),
        ):
            with self.subTest(want=want):
                self.probe("tests/by_value/test_sample.py", f"""
                    from by_value import helper
                    self.assertEqual(helper.VALUE, {want!r})
                """)
                result = self.invoke(["tests/by_value/test_sample.py"], code, reason)
                if code == 0:
                    # The failure is the comparison of the two helper values.
                    self.assertIn("'base helper' != 'working helper'", result.stderr)
                    self.assertNotIn("ModuleNotFoundError", result.stderr)

    def test_caller_pythonpath_is_excluded(self):
        self.commit_helper()
        caller = self.root / "caller"
        caller.mkdir()
        (caller / "caller_only.py").write_text("VALUE = True\n")
        self.probe("tests/by_value/test_sample.py", """
            self.assertIsNone(importlib.util.find_spec("caller_only"))
            from by_value import helper
            self.assertEqual(helper.VALUE, "base helper")
        """)
        self.invoke(["tests/by_value/test_sample.py"], 1, "tests passed on base", PYTHONPATH=str(caller))

    def test_mixed_selection_sees_exported_tests(self):
        self.commit_helper()
        body = """
            from by_value import helper
            self.assertEqual(helper.VALUE, "base helper")
        """
        self.probe("tests/by_value/test_sample.py", body)
        self.probe("checks/case.py", body)
        result = self.invoke(["tests/by_value/test_sample.py", "checks/case.py"], 1, "tests passed on base")
        self.assertIn("Ran 2 tests", result.stderr)

    def test_outside_selection_has_no_tests_root(self):
        self.commit_helper()
        self.probe("checks/case.py", """
            tests = os.path.join(os.getcwd(), "tests")
            self.assertNotIn(tests, [os.path.abspath(entry) for entry in sys.path])
        """)
        self.invoke(["checks/case.py"], 1, "tests passed on base")

    def test_exported_tests_root_is_last(self):
        self.commit_helper({"tests/colorsys.py": "FROM_TESTS = True"})
        self.probe("tests/by_value/test_sample.py", """
            tests = os.path.join(os.getcwd(), "tests")
            self.assertEqual(sys.path[-1], tests)
            self.assertEqual(sys.path.count(tests), 1)
            self.assertNotEqual(sys.path[0], tests)
            import colorsys  # not loaded before this test body, so lookup order decides
            self.assertFalse(hasattr(colorsys, "FROM_TESTS"))
        """)
        self.invoke(["tests/by_value/test_sample.py"], 1, "tests passed on base")

    def commit(self, files):
        for path, content in files.items():
            self.write(path, content)
        self.commit_paths(*files)

    def commit_paths(self, *paths):
        self.git("add", "--", *paths)
        self.git("-c", "commit.gpgsign=false", "commit", "-qm", "Fixture siblings")

    def assert_passes(self, *paths):
        return self.invoke(paths or ["tests/x/test_a.py"], 1, "tests passed on base")

    def assert_no_sibling(self, *paths):
        return self.invoke(paths or ["tests/x/test_a.py"], 2, "unittest load or import error")

    def use_helper(self, want="base", *, more=""):
        """A selected test that imports `helper` by bare name and asserts its value."""
        self.probe("tests/x/test_a.py", f"{more}\nfrom helper import VALUE\nself.assertEqual(VALUE, {want!r})")

    def test_selected_files_import_a_sibling_module_and_package(self):
        """AC1."""
        self.commit({"tests/by_value/helper.py": "VALUE = 'module'",
                     "tests/by_value/pack/__init__.py": "VALUE = 'package'"})
        self.probe("tests/by_value/test_a.py", "from helper import VALUE\nself.assertEqual(VALUE, 'module')")
        self.probe("tests/by_value/test_b.py", "from pack import VALUE\nself.assertEqual(VALUE, 'package')")
        self.assert_passes("tests/by_value/test_a.py", "tests/by_value/test_b.py")

    def test_a_selected_helper_is_served_as_the_working_copy(self):
        """AC18."""
        self.commit({"tests/x/helper.py": "VALUE = 'base'"})
        self.write("tests/x/helper.py", "VALUE = 'working'")
        self.use_helper("working")
        self.assert_passes("tests/x/test_a.py", "tests/x/helper.py")

    def test_a_new_selected_helper_is_served(self):
        """AC18."""
        self.write("tests/x/helper.py", "VALUE = 'new'")
        self.use_helper("new")
        self.assert_passes("tests/x/test_a.py", "tests/x/helper.py")

    def test_another_changed_sibling_does_not_stop_an_unchanged_one(self):
        """AC18."""
        self.commit({"tests/x/helper.py": "VALUE = 'base'", "tests/x/util.py": "X = 1"})
        self.write("tests/x/util.py", "X = 2")
        self.use_helper()
        self.assert_passes()

    def test_a_caught_import_of_a_changed_sibling_is_inconclusive(self):
        """AC18."""
        self.commit({"tests/x/util.py": "X = 1"})
        self.write("tests/x/util.py", "X = 2")
        self.probe("tests/x/test_a.py", """
            try:
                import util
            except ImportError:
                util = None
            self.assertIsNone(util)
        """)
        result = self.assert_no_sibling()
        self.assertIn("sibling not served: util", result.stderr)

    def test_pins_two_selected_folders_serve_no_sibling(self):
        """AC15 (a)."""
        self.commit({"tests/x/helper.py": "VALUE = 'base'"})
        self.use_helper()
        self.probe("tests/y/test_b.py", "pass")
        self.assert_no_sibling("tests/x/test_a.py", "tests/y/test_b.py")

    def test_pins_a_name_the_change_adds_elsewhere(self):
        """AC15 (b)."""
        self.commit({"tests/x/helper.py": "VALUE = 'base'"})
        self.write("src/helper.py", "")
        self.use_helper()
        self.assert_no_sibling()

    def test_pins_a_name_committed_elsewhere(self):
        """AC15 (c)."""
        self.commit({"tests/x/helper.py": "VALUE = 'base'", "other/helper.py": ""})
        self.use_helper()
        self.assert_no_sibling()

    def test_pins_the_tests_root_answers_as_before(self):
        """AC15 (d)."""
        self.commit({"tests/x/helper.py": "VALUE = 'base'", "tests/helper.py": "VALUE = 'root'"})
        self.use_helper("root")
        self.assert_passes()

    def test_pins_a_finder_added_by_a_test_answers_first(self):
        """AC15 (e)."""
        self.commit({"tests/x/helper.py": "VALUE = 'base'"})
        self.use_helper("added", more=textwrap.dedent("""
            import importlib.machinery
            class Loader:
                def create_module(self, spec):
                    return None
                def exec_module(self, module):
                    module.VALUE = "added"
            class Finder:
                def find_spec(self, name, path=None, target=None):
                    if name == "helper":
                        return importlib.machinery.ModuleSpec(name, Loader())
            sys.meta_path.append(Finder())
        """))
        self.assert_passes()

    def test_pins_a_forked_child_is_served_nothing(self):
        """AC15 (f)."""
        self.commit({"tests/x/helper.py": "VALUE = 'base'"})
        self.probe("tests/x/test_a.py", """
            child = os.fork()
            if not child:
                try:
                    import helper
                except ImportError:
                    os._exit(0)
                os._exit(1)
            self.assertEqual(os.waitpid(child, 0)[1], 0)
        """)
        self.assert_passes()

    def test_pins_one_shared_name_switches_off_the_whole_folder(self):
        """AC15 (g)."""
        self.commit({"tests/x/helper.py": "VALUE = 'base'", "tests/x/util.py": "", "tests/util.py": ""})
        self.use_helper(more="import util")
        self.assert_no_sibling()

    def test_pins_a_changed_helper_that_is_not_selected(self):
        """AC15 (h)."""
        self.commit({"tests/x/helper.py": "VALUE = 'base'"})
        self.write("tests/x/helper.py", "VALUE = 'working'")
        self.use_helper()
        self.assert_no_sibling()

    def test_pins_a_package_with_a_changed_data_file(self):
        """AC15 (i)."""
        self.commit({"tests/x/helper/__init__.py": "VALUE = 'base'", "tests/x/helper/data.txt": "base"})
        self.write("tests/x/helper/data.txt", "working")
        self.use_helper()
        self.assert_no_sibling()

    def test_pins_a_folder_without_init_is_not_served(self):
        """AC15 (j)."""
        self.commit({"tests/x/helper/inner.py": "VALUE = 'base'"})
        self.probe("tests/x/test_a.py", "from helper.inner import VALUE")
        self.assert_no_sibling()

    def test_pins_a_link_of_the_name_elsewhere(self):
        """AC15 (k)."""
        self.commit({"tests/x/helper.py": "VALUE = 'base'"})
        (self.clone / "src").mkdir()
        (self.clone / "src/helper").symlink_to("../value.py")
        self.commit_paths("src/helper")
        self.use_helper()
        self.assert_no_sibling()

    def test_pins_a_nested_repository_of_the_name(self):
        """AC15 (l)."""
        self.commit({"tests/x/helper.py": "VALUE = 'base'"})
        self.write("src/helper/file.txt", "")
        self.git("init", "-q", "src/helper")
        self.use_helper()
        self.assert_no_sibling()

    def test_pins_a_name_the_interpreter_has_switches_the_folder_off(self):
        """AC15 (m)."""
        self.commit({"tests/x/helper.py": "VALUE = 'base'", "tests/x/secrets.py": ""})
        self.use_helper(more="import secrets")
        self.assert_no_sibling()

    def test_pins_an_optional_import_of_a_refused_sibling(self):
        """AC15 (n)."""
        self.commit({"tests/x/helper.py": "try:\n    import util\nexcept ImportError:\n    util = None\nVALUE = 'base'",
                     "tests/x/util.py": "X = 1"})
        self.write("tests/x/util.py", "X = 1  # a comment")
        self.use_helper()
        self.assert_no_sibling()

    def test_pins_a_changed_package_is_not_served(self):
        """AC15 (o)."""
        self.commit({"tests/x/helper/__init__.py": "VALUE = 'base'"})
        self.write("tests/x/helper/__init__.py", "VALUE = 'working'")
        self.use_helper()
        self.assert_no_sibling()

    def test_pins_a_package_replaced_by_a_link_is_not_served(self):
        """AC15 (p)."""
        self.commit({"tests/x/helper/__init__.py": "VALUE = 'base'"})
        (self.clone / "tests/x/helper").rename(self.root / "moved")
        (self.clone / "tests/x/helper").symlink_to(self.root / "moved")
        self.use_helper()
        self.assert_no_sibling()

    def test_a_listing_that_warns_is_inconclusive(self):
        """AC19 (a)."""
        self.probe("tests/x/test_a.py", "pass")
        locked = self.clone / "locked"
        locked.mkdir()
        locked.chmod(0)
        self.addCleanup(locked.chmod, 0o700)
        self.invoke(["tests/x/test_a.py"], 2, "could not open directory")

    def test_a_file_name_that_is_not_utf_8_changes_nothing(self):
        """AC19 (b)."""
        self.commit({"tests/x/helper.py": "VALUE = 'base'"})
        with open(os.fsencode(self.clone) + b"/\xff", "wb"):
            pass
        self.use_helper()
        self.assert_passes()

    def test_an_unexpected_error_is_exit_2(self):
        """AC3."""
        class Unforeseen(Exception):
            pass

        def raising(*args):
            raise Unforeseen("stand-in")

        out, err = io.StringIO(), io.StringIO()
        settings = {"TMPDIR": str(self.tmp), "HOME": str(self.home)}
        with mock.patch.object(on_base, "run_export", raising), mock.patch.dict(os.environ, settings), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = on_base.main([str(self.clone), "HEAD", "checks/case.py"])
            except Unforeseen:
                self.fail("the error escaped")
        self.assertEqual(code, 2)
        self.assertIn("Unforeseen", err.getvalue())
        self.assertEqual(list(self.tmp.iterdir()), [])

    def test_pins_a_module_shadowed_by_a_package_did_not_load(self):
        """AC4."""
        self.commit({"pkg/__init__.py": ""})
        self.write("pkg.py", "")
        self.probe("passing.py", "pass")
        self.invoke(["pkg.py", "passing.py"], 2, "did not load from")

    def test_pins_copying_a_link_writes_nothing(self):
        """AC5."""
        export = self.root / "export"
        export.mkdir()
        with self.assertRaises(OSError):
            on_base.copy_test(self.clone, export, "linked.py")
        self.assertEqual(list(export.iterdir()), [])
