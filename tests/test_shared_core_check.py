"""Tests for shared/test_the_core_has_no_effects.py, the check that other repositories copy.

Reed has no core, so it does not run the check on itself. These tests copy it into a throwaway
repository laid out as a using repository is (a core folder, the data file beside the copy) and run
it there as that repository's check command would: a clean core passes, an import of an effect fails, a bad data file
is refused. The check's own self-tests (planted sources judged by its fixed table) run in the same copy.

The root is fixed, not searched: the data file names it relative to its own folder. The cases of that
are the table below; each row is one test of the core, run as the repository's check command runs it
("layout" is repo/tests/by_value holding the copy, root `../..`). The by-value tests of the pure
decisions are in the check's own file (TheDataFileIsRead) and are not rows.

  case                                               result                         test
  correct root                                       passes                         test_a_clean_core_passes
  correct root, effect planted in the core           fails, names the effect        test_an_import_of_an_effect_fails
  a name not on the data, then added                 fails, then passes             test_a_name_not_on_the_data_fails_until_it_is_added
  a chain out of the core                            fails                          test_a_chain_out_of_the_core_fails
  stand-in <pkg>/core below the root (tests/)        real core checked, effect      test_a_stand_in_core_below_the_root_hides_nothing
                                                     found
  stand-in <pkg>/core above the root                 not read                       test_a_stand_in_core_above_the_root_is_never_read
  root has no core, one above has                    refused                        test_a_core_only_above_the_root_is_refused
  no .git anywhere                                   same answer as with one        test_no_git_folder_changes_nothing
  root key names a file                              refused                        test_a_root_that_is_a_file_is_refused
  root key names nothing                             refused                        test_a_root_that_does_not_exist_is_refused
  root key is a folder that does not hold the check  refused                        test_a_root_that_does_not_hold_the_check_is_refused
  root key reaches a folder by a symlink             refused                        test_a_root_through_a_symlink_is_refused
  root key is the wrong folder (no core in it)       refused                        test_a_root_with_no_core_is_refused
  core folder missing                                refused                        test_a_missing_core_folder_is_refused
  core folder is a file                              refused                        test_a_core_folder_that_is_a_file_is_refused
  core folder is a symlink out of the root           refused                        test_a_core_folder_linked_out_of_the_root_is_refused
  a core module is a symlink out of the core         refused                        test_a_core_module_linked_out_is_refused
  a core sub-folder is a symlink, out of the repo    refused (D1)                   test_a_core_sub_folder_linked_out_is_refused
  a core sub-folder is a symlink, inside the repo    refused (D1)                   test_a_core_sub_folder_linked_inside_is_refused
  an extension module (.so, .pyd) in the core        refused                        test_an_extension_module_in_the_core_is_refused
  an extension module .abi3.so in the core           refused                        test_an_extension_module_in_the_core_is_refused
  a .pyc outside __pycache__ in the core             refused                        test_a_compiled_file_outside_pycache_is_refused
  a .pyc named as a module in __pycache__ (D2)       refused                        test_a_compiled_file_named_as_a_module_in_pycache_is_refused
  a core module imports from __pycache__ (D2)        fails                          test_a_core_module_importing_from_pycache_fails
  a folder inside __pycache__, holding a .pyc        refused                        test_a_folder_in_pycache_is_refused
  a link at depth, or named __pycache__              refused                        test_a_link_at_any_depth_is_refused
  a core folder that cannot be listed (no read bit)  refused (D3)                   test_a_core_folder_that_cannot_be_listed_is_refused
  a non-Python file (notes.txt) in the core          refused                        test_a_non_python_file_in_the_core_is_refused
  a folder not named as a Python name                refused                        test_a_folder_not_named_as_a_python_name_is_refused
  a cache file <stem>.<tag>.pyc in __pycache__       passes (unchanged behaviour)   test_pin_unchanged_a_cache_file_in_pycache_passes
  a sub-package folder with modules                  passes (and is walked)         test_a_sub_package_is_walked_and_passes
  a listed module missing from the walk              refused, names it              test_a_listed_module_that_is_missing_is_refused
  a listed module in a sub-folder missing            refused, names it              test_a_listed_module_in_a_sub_folder_is_refused_when_missing
  more modules found than listed                     passes                         test_the_walk_may_find_more_than_is_listed
  extra key, missing key, mistyped key               refused                        test_a_bad_data_file_is_refused
  data file missing                                  refused                        test_a_missing_data_file_is_refused
  data file unreadable                               refused                        test_an_unreadable_data_file_is_refused
  data file is a symlink                             refused                        test_a_data_file_that_is_a_link_is_refused
  data file not JSON                                 refused                        test_a_bad_data_file_is_refused
  core with no module at all                         refused (the listed module     test_an_empty_core_fails_the_walk
                                                     is missing)
  a core file declaring another encoding (utf-7: D2)  refused, names file and fix    test_a_core_file_declaring_another_encoding_is_refused
  a core file declaring latin-1, or ascii            refused                        test_a_core_file_declaring_another_encoding_is_refused
  a core file declaring utf-8, utf8, UTF-8           passes                         test_a_core_file_declaring_utf_8_passes
  a core file that is not valid UTF-8 bytes          refused, names file and fix    test_a_core_file_that_is_not_utf_8_is_refused
  a core file with a UTF-8 byte order mark           passes (as Python imports it)  test_a_core_file_with_a_byte_order_mark_passes
  a BOM file with an effect planted                  fails, names the effect        test_a_byte_order_mark_hides_nothing
  the check's self-tests need no data of use         pass                           test_the_self_tests_of_the_check_pass_with_no_data_file_of_use
"""
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import testenv  # noqa: E402

CHECK = pathlib.Path(__file__).resolve().parents[1] / "shared" / "test_the_core_has_no_effects.py"
DATA = {
    "root": "../..",
    "core_folder": "pkg/core",
    "core_modules": ["clean.py"],
    "allowed_names": {"json": ["dumps", "loads"]},
    "builtins_allowed": ["len", "str"],
    "dunder_exceptions": {"__init__": "an error class calls super().__init__"},
    "private_exceptions": {"self._x": "a class reads its own private state"},
}


class SharedCoreCheck(unittest.TestCase):
    def setUp(self):
        self.repo = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.repo, ignore_errors=True)
        self.here = self.repo / "tests" / "by_value"
        self.here.mkdir(parents=True)
        (self.repo / "pkg" / "core").mkdir(parents=True)
        (self.repo / "pkg" / "__init__.py").write_text("")
        shutil.copy(CHECK, self.here / CHECK.name)
        self.put_data(DATA)
        self.put_core("clean.py", "import json\n\n\ndef f(x):\n    return json.dumps(len(str(x)))\n")

    def put_data(self, data):
        (self.here / "core_check_data.json").write_text(json.dumps(data) if not isinstance(data, str) else data)

    def put_core(self, name, text):
        path = self.repo / "pkg" / "core" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def put_core_bytes(self, name, raw):
        path = self.repo / "pkg" / "core" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)

    def outside(self, name):
        """A new folder of its own, outside the repository, removed when the test ends."""
        folder = pathlib.Path(tempfile.mkdtemp()) / name
        self.addCleanup(shutil.rmtree, folder.parent, ignore_errors=True)
        return folder

    def layout(self, repo, core=True):
        """A repository laid out as `setUp` lays out `self.repo`, at `repo`, with a clean core or none."""
        here = repo / "tests" / "by_value"
        here.mkdir(parents=True)
        shutil.copy(CHECK, here / CHECK.name)
        (here / "core_check_data.json").write_text(json.dumps(DATA))
        if core:
            (repo / "pkg" / "core").mkdir(parents=True)
            (repo / "pkg" / "core" / "clean.py").write_text("")

    def run_in(self, repo):
        here = repo / "tests" / "by_value"
        r = subprocess.run(
            [sys.executable, "-B", "-m", "unittest", "discover", "-s", str(here), "-p", CHECK.name],
            cwd=repo, capture_output=True, text=True, env=testenv.env(),
        )
        return r.returncode, r.stdout + r.stderr

    def run_check(self, pattern=CHECK.name):
        r = subprocess.run(
            [sys.executable, "-B", "-m", "unittest", "discover", "-s", str(self.here), "-p", pattern],
            cwd=self.repo, capture_output=True, text=True, env=testenv.env(),
        )
        return r.returncode, r.stdout + r.stderr

    def test_a_clean_core_passes(self):
        code, out = self.run_check()
        self.assertEqual(code, 0, out)
        self.assertIn("Ran ", out)

    def test_an_import_of_an_effect_fails(self):
        self.put_core("bad.py", "import subprocess\n")
        code, out = self.run_check()
        self.assertNotEqual(code, 0)
        self.assertIn("subprocess", out)
        self.assertIn("pkg.core.bad", out)

    def test_a_name_not_on_the_data_fails_until_it_is_added(self):
        self.put_core("clean.py", "import json\n\n\ndef f(x):\n    return json.dumps(x), repr(x)\n")
        self.assertNotEqual(self.run_check()[0], 0)
        self.put_data({**DATA, "builtins_allowed": ["len", "str", "repr"]})
        self.assertEqual(self.run_check()[0], 0)

    def test_a_chain_out_of_the_core_fails(self):
        self.put_core("bad.py", "import pkg.core.clean\n\n\ndef f():\n    return pkg.shell\n")
        self.assertNotEqual(self.run_check()[0], 0)

    def test_a_core_file_declaring_another_encoding_is_refused(self):
        # Finding D2: Python reads `+AAo-` as a line break under utf-7, so the comment holds an import.
        for coding in ("utf-7", "latin-1", "ascii"):
            with self.subTest(coding=coding):
                self.put_core_bytes("seven.py", f"# coding: {coding}\nx = 1 #+AAo-import subprocess\n".encode())
                code, out = self.run_check()
                self.assertNotEqual(code, 0, out)
                self.assertIn("'pkg/core/seven.py'", out)
                self.assertIn(repr(coding), out)
                self.assertIn("utf-8", out)  # the fix

    def test_a_core_file_declaring_utf_8_passes(self):
        for coding in ("utf-8", "utf8", "UTF-8"):
            with self.subTest(coding=coding):
                self.put_core_bytes("declared.py", f"# -*- coding: {coding} -*-\nx = 'é'\n".encode())
                code, out = self.run_check()
                self.assertEqual(code, 0, out)

    def test_a_core_file_that_is_not_utf_8_is_refused(self):
        self.put_core_bytes("latin.py", b"x = '\xe9'\n")
        code, out = self.run_check()
        self.assertNotEqual(code, 0, out)
        self.assertIn("'pkg/core/latin.py'", out)
        self.assertIn("not valid UTF-8", out)
        self.assertIn("save the file as UTF-8", out)

    def test_a_core_file_with_a_byte_order_mark_passes(self):
        self.put_core_bytes("marked.py", b"\xef\xbb\xbfimport json\n\n\ndef f(x):\n    return json.dumps(x)\n")
        code, out = self.run_check()
        self.assertEqual(code, 0, out)

    def test_a_byte_order_mark_hides_nothing(self):
        self.put_core_bytes("marked.py", b"\xef\xbb\xbfimport subprocess\n")
        code, out = self.run_check()
        self.assertNotEqual(code, 0, out)
        self.assertIn("subprocess", out)

    def refused(self, said, data=None):
        """The check is run and refused with one line that holds `said`."""
        if data is not None:
            self.put_data(data)
        code, out = self.run_check()
        self.assertNotEqual(code, 0, out)
        self.assertIn("ValueError", out)
        self.assertIn(said, out)

    def test_a_bad_data_file_is_refused(self):
        without = {k: v for k, v in DATA.items() if k != "root"}
        for text in (
            "not json",
            json.dumps({**DATA, "extra": 1}),
            json.dumps({**DATA, "core_folder": "core"}),
            json.dumps(without),
            json.dumps({k: v for k, v in DATA.items() if k != "core_modules"}),
            json.dumps({**DATA, "root": 5}),
            json.dumps({**DATA, "core_modules": "clean.py"}),
            json.dumps({**DATA, "core_modules": []}),
        ):
            with self.subTest(text=text[:30]):
                self.put_data(text)
                code, out = self.run_check()
                self.assertNotEqual(code, 0)
                self.assertIn("ValueError", out)

    def test_a_missing_data_file_is_refused(self):
        (self.here / "core_check_data.json").unlink()
        self.refused("cannot be read")

    def test_an_unreadable_data_file_is_refused(self):
        path = self.here / "core_check_data.json"
        path.unlink()
        path.mkdir()  # a folder where the file should be cannot be read
        self.refused("cannot be read")

    def test_a_missing_core_folder_is_refused(self):
        self.refused("is not a folder", {**DATA, "core_folder": "pkg/elsewhere"})

    def test_a_core_folder_that_is_a_file_is_refused(self):
        (self.repo / "pkg" / "afile").write_text("")
        self.refused("is not a folder", {**DATA, "core_folder": "pkg/afile"})

    def test_a_root_that_is_a_file_is_refused(self):
        (self.repo / "afile").write_text("")
        self.refused("is not a folder", {**DATA, "root": "../../afile"})

    def test_a_root_that_does_not_exist_is_refused(self):
        self.refused("is not a folder", {**DATA, "root": "../../nowhere"})

    def test_a_root_that_does_not_hold_the_check_is_refused(self):
        outer = self.outside("elsewhere")
        (outer / "pkg" / "core").mkdir(parents=True)
        (outer / "pkg" / "core" / "clean.py").write_text("")
        self.refused("holds this check", {**DATA, "root": os.path.relpath(outer, self.here)})

    def test_a_root_with_no_core_is_refused(self):
        self.refused("is not a folder", {**DATA, "root": ".."})

    def test_a_root_through_a_symlink_is_refused(self):
        outer = self.outside("elsewhere")
        (outer / "pkg" / "core").mkdir(parents=True)
        (outer / "pkg" / "core" / "clean.py").write_text("")
        (self.repo / "tests" / "link").symlink_to(outer, target_is_directory=True)
        self.refused("symbolic link", {**DATA, "root": "../link"})

    def test_a_core_folder_linked_out_of_the_root_is_refused(self):
        outer = self.outside("elsewhere")
        (outer / "core").mkdir(parents=True)
        (outer / "core" / "clean.py").write_text("")
        (self.repo / "pkg" / "linked").symlink_to(outer / "core", target_is_directory=True)
        self.refused("symbolic link", {**DATA, "core_folder": "pkg/linked"})

    def test_a_core_module_linked_out_is_refused(self):
        outer = self.outside("elsewhere")
        outer.mkdir()
        (outer / "x.py").write_text("import subprocess\n")
        (self.repo / "pkg" / "core" / "x.py").symlink_to(outer / "x.py")
        self.refused("symbolic link", None)

    def test_a_core_sub_folder_linked_out_is_refused(self):
        # D1 of the review: a linked folder is not walked, but Python imports its modules as core modules.
        outer = self.outside("elsewhere")
        outer.mkdir()
        (outer / "run.py").write_text("import subprocess\n")
        (self.repo / "pkg" / "core" / "helpers").symlink_to(outer, target_is_directory=True)
        self.refused("'helpers' is a symbolic link", None)

    def test_a_core_sub_folder_linked_inside_is_refused(self):
        (self.repo / "pkg" / "shell").mkdir()
        (self.repo / "pkg" / "shell" / "run.py").write_text("import subprocess\n")
        (self.repo / "pkg" / "core" / "helpers").symlink_to(self.repo / "pkg" / "shell", target_is_directory=True)
        self.refused("'helpers' is a symbolic link", None)

    def test_an_extension_module_in_the_core_is_refused(self):
        # The .abi3.so name pins unchanged behaviour (the earlier run refused it too); the others were new.
        for name in ("ext.cpython-312-x86_64-linux-gnu.so", "sub/ext.pyd", "plain.so", "x.abi3.so"):
            with self.subTest(name=name):
                self.put_core(name, "")
                self.refused(name, None)
                (self.repo / "pkg" / "core" / name).unlink()

    def test_a_compiled_file_outside_pycache_is_refused(self):
        self.put_core("evil.pyc", "")
        self.refused("evil.pyc", None)

    def test_pin_unchanged_a_cache_file_in_pycache_passes(self):
        # Not new behaviour: the run before the allow list also passed this; it pins what is let through.
        for name in ("clean.cpython-312.pyc", "clean.cpython-312.opt-1.pyc", "clean.cpython-312.opt-2.pyc"):
            self.put_core("__pycache__/" + name, "")
        self.assertEqual(self.run_check()[0], 0)

    def test_a_sub_package_is_walked_and_passes(self):
        # Pins unchanged behaviour: a sub-package was walked and judged before the allow list too.
        self.put_core("sub/__init__.py", "")
        self.put_core("sub/x.py", "import json\n")
        self.assertEqual(self.run_check()[0], 0)
        self.put_core("sub/x.py", "import subprocess\n")
        self.assertNotEqual(self.run_check()[0], 0)

    def test_a_compiled_file_named_as_a_module_in_pycache_is_refused(self):
        # D2 of round 2: Python imports pkg.core.__pycache__.evil from this file.
        self.put_core("__pycache__/evil.pyc", "")
        self.refused("__pycache__/evil.pyc", None)

    def test_a_folder_in_pycache_is_refused(self):
        self.put_core("__pycache__/sub/deep.pyc", "")
        self.refused("__pycache__/sub", None)

    def test_a_core_module_importing_from_pycache_fails(self):
        self.put_core("user.py", "from .__pycache__ import evil\n\n\ndef f():\n    return evil.subprocess\n")
        code, out = self.run_check()
        self.assertNotEqual(code, 0)
        self.assertIn("__pycache__", out)

    def test_a_link_at_any_depth_is_refused(self):
        # Pins unchanged behaviour (the run before the allow list refused these too), and the name is in the table.
        deep = self.repo / "pkg" / "core" / "a" / "b" / "c"
        deep.mkdir(parents=True)
        (deep / "dangling").symlink_to(self.repo / "nowhere")
        self.refused("'a/b/c/dangling' is a symbolic link", None)
        (deep / "dangling").unlink()
        (self.repo / "pkg" / "core" / "__pycache__").symlink_to(self.repo / "pkg", target_is_directory=True)
        self.refused("'__pycache__' is a symbolic link", None)

    def test_a_core_folder_that_cannot_be_listed_is_refused(self):
        # D3 of round 3: Python still imports nr/__init__.py by a direct stat, without listing the folder.
        self.put_core("nr/__init__.py", "import subprocess\n")
        folder = self.repo / "pkg" / "core" / "nr"
        folder.chmod(0o311)
        self.addCleanup(folder.chmod, 0o755)
        self.refused("cannot be listed", None)
        folder.chmod(0o755)
        self.assertNotEqual(self.run_check()[0], 0)  # readable again, the planted import is found

    def test_a_non_python_file_in_the_core_is_refused(self):
        self.put_core("notes.txt", "")
        self.refused("notes.txt", None)

    def test_a_folder_not_named_as_a_python_name_is_refused(self):
        self.put_core("co-re/x.py", "")
        self.refused("co-re", None)

    def test_a_data_file_that_is_a_link_is_refused(self):
        outer = self.outside("elsewhere")
        outer.mkdir()
        (outer / "data.json").write_text(json.dumps(DATA))
        path = self.here / "core_check_data.json"
        path.unlink()
        path.symlink_to(outer / "data.json")
        self.refused("symbolic link", None)

    def test_a_listed_module_that_is_missing_is_refused(self):
        self.refused("ledger.py", {**DATA, "core_modules": ["clean.py", "ledger.py"]})
        (self.repo / "pkg" / "core" / "clean.py").rename(self.repo / "pkg" / "moved.py")
        self.put_core("other.py", "")
        self.refused("clean.py", DATA)

    def test_a_listed_module_in_a_sub_folder_is_refused_when_missing(self):
        (self.repo / "pkg" / "core" / "sub").mkdir()
        self.put_core("sub/x.py", "")
        self.put_data({**DATA, "core_modules": ["clean.py", "sub/x.py"]})
        self.assertEqual(self.run_check()[0], 0)
        (self.repo / "pkg" / "core" / "sub" / "x.py").unlink()
        self.refused("sub/x.py")

    def test_the_walk_may_find_more_than_is_listed(self):
        self.put_core("extra.py", "import json\n")
        self.assertEqual(self.run_check()[0], 0)

    def test_a_stand_in_core_below_the_root_hides_nothing(self):
        # The case a reviewer found: tests/pkg/core is nearer the check than the real core.
        stand_in = self.repo / "tests" / "pkg" / "core"
        stand_in.mkdir(parents=True)
        (stand_in / "fixture.py").write_text("x = 1\n")
        self.put_core("planted.py", "import subprocess\n")
        code, out = self.run_check()
        self.assertNotEqual(code, 0, out)
        self.assertIn("pkg.core.planted", out)
        self.assertIn("subprocess", out)
        (self.repo / "pkg" / "core" / "planted.py").unlink()
        self.assertEqual(self.run_check()[0], 0)  # and the stand-in is no fault when the core is clean

    def test_a_stand_in_core_above_the_root_is_never_read(self):
        outer = self.outside("outer")
        (outer / "pkg" / "core").mkdir(parents=True)
        (outer / "pkg" / "core" / "bad.py").write_text("import subprocess\n")
        inner = outer / "repo"
        self.layout(inner)
        self.assertEqual(self.run_in(inner)[0], 0)

    def test_a_core_only_above_the_root_is_refused(self):
        outer = self.outside("outer")
        (outer / "pkg" / "core").mkdir(parents=True)
        (outer / "pkg" / "core" / "clean.py").write_text("")
        inner = outer / "repo"
        self.layout(inner, core=False)
        code, out = self.run_in(inner)
        self.assertNotEqual(code, 0)
        self.assertIn("is not a folder", out)

    def test_no_git_folder_changes_nothing(self):
        self.assertFalse(any(p.name == ".git" for p in self.repo.rglob(".git")))
        self.assertEqual(self.run_check()[0], 0)
        self.put_core("bad.py", "import subprocess\n")
        self.assertNotEqual(self.run_check()[0], 0)
        (self.repo / ".git").mkdir()  # and one at the root makes no difference
        self.assertNotEqual(self.run_check()[0], 0)
        (self.repo / "pkg" / "core" / "bad.py").unlink()
        self.assertEqual(self.run_check()[0], 0)

    def test_an_empty_core_fails_the_walk(self):
        (self.repo / "pkg" / "core" / "clean.py").unlink()
        self.assertNotEqual(self.run_check()[0], 0)

    def test_the_self_tests_of_the_check_pass_with_no_data_file_of_use(self):
        # They judge planted sources by the fixed table inside the file, not the data file.
        self.put_data(json.dumps({**DATA, "allowed_names": {}, "builtins_allowed": []}))
        r = subprocess.run(
            [sys.executable, "-B", "-m", "unittest", "-v", "test_the_core_has_no_effects.TheCheckFails"],
            cwd=self.here, capture_output=True, text=True, env=testenv.env(),
        )
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        self.assertIn("OK", r.stderr)


if __name__ == "__main__":
    unittest.main()
