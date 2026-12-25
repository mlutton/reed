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
