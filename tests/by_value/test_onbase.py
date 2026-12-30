"""The decisions of `test-on-base`, by value.

Most of these pin behaviour carried over unchanged from an earlier copy of the code; on the commit before
this module they fail only because it does not exist.
"""
import json
import unittest
from pathlib import Path

from reed.core import onbase


class Core(unittest.TestCase):
    def test_normalizes_full_id_patterns(self):
        self.assertEqual(
            onbase.normalize_patterns(["test_one", "Case.test_two", "pkg.*.test_three", "", "a/b\nc", "-x"]),
            ["*test_one*", "*Case.test_two*", "pkg.*.test_three", "**", "*a/b\nc*", "*-x*"],
        )

    def test_classification(self):
        for counts, status, code, reason in (
            ((1, 1, 0, 0, 0), 0, 0, "assertion"),
            ((1, 2, 0, 0, 0), 0, 0, "assertion"),  # two failing subtests
            ((2, 1, 1, 0, 0), 0, 0, "error was also seen"),
            ((2, 1, 1, 0, 1), 0, 2, "load or import"),
            ((2, 0, 0, 1, 0), 0, 1, "passed"),
            ((1, 0, 1, 0, 0), 0, 2, "without an assertion"),
            ((1, 0, 0, 1, 0), 0, 2, "no runnable"),
            ((0, 0, 0, 0, 0), 0, 2, "no runnable"),
            ((1, 1, 0, 0, 0), -9, 2, "interpreter or resource limit"),
            ((1, True, 0, 0, 0), 0, 2, "invalid"),
        ):
            with self.subTest(counts=counts, status=status):
                line = json.dumps(dict(zip(("run", "failures", "errors", "skipped", "load_errors"), counts)))
                actual, message = onbase.classify(line, status)
                self.assertEqual(actual, code)
                self.assertIn(reason, message)
        for malformed in (None, "no summary", "{}", "[]"):
            self.assertEqual(onbase.classify(malformed, 0)[0], 2)

    def test_path_to_module(self):
        self.assertEqual(onbase.test_name("scripts/tests/check.py"), "scripts.tests.check")
        for path in ("/test.py", "a/../b.py", "a.b/test.py", "a.b.py", "test.txt", ".py"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                onbase.test_name(path)

    def test_source_and_destination_kinds(self):
        paths = ["pkg", "pkg/check.py"]
        self.assertIsNone(onbase.path_fault(paths, ["directory", "file"], source=True))
        self.assertIsNone(onbase.path_fault(paths, ["missing", "missing"], source=False))
        self.assertIn("missing", onbase.path_fault(paths, ["directory", "missing"], source=True))
        self.assertIn("link", onbase.path_fault(paths, ["a link", "missing"], source=False))

    def test_cache_check(self):
        cache = Path("/", "home", "test", ".cache")
        self.assertTrue(onbase.in_cache(cache, cache))
        self.assertTrue(onbase.in_cache(cache / "scratch", cache))
        self.assertFalse(onbase.in_cache(cache.with_name(".cache-other"), cache))

    def test_a_base_that_starts_with_a_dash_is_refused(self):
        for base in ("-x", "--upload-pack=x", "-"):
            with self.subTest(base=base):
                self.assertEqual(onbase.base_fault(base), "base must not start with '-'")
        for base in ("HEAD", "main", "a-b"):
            with self.subTest(base=base):
                self.assertIsNone(onbase.base_fault(base))

    def test_a_temporary_folder_in_the_cache_or_the_clone_is_refused(self):
        cache, clone = Path("/", "u", ".cache"), Path("/", "u", "clone")
        for folder, reason in (
            (cache, "TMPDIR is in the home cache; choose another folder"),
            (cache / "x", "TMPDIR is in the home cache; choose another folder"),
            (clone, "TMPDIR is inside the clone; choose another folder"),
            (clone / "x", "TMPDIR is inside the clone; choose another folder"),
            (Path("/", "tmp"), None),
            (Path("/", "u", "clone-other"), None),
        ):
            with self.subTest(folder=folder):
                self.assertEqual(onbase.temporary_fault(folder, cache, clone), reason)

    def test_the_sibling_folder(self):
        for paths, folder in (
            (["tests/x/test_a.py"], "tests/x"),
            (["tests/x/test_a.py", "tests/x/test_b.py"], "tests/x"),
            (["tests/x/y/test_a.py"], "tests/x/y"),
            (["tests/x/test_a.py", "tests/y/test_b.py"], None),
            (["tests/x/test_a.py", "tests/test_b.py"], None),
            (["tests/test_a.py"], None),
            (["checks/test_a.py"], None),
            (["test_a.py"], None),
            (["tests/x/test_a.py", "tests/x/y/test_b.py"], None),
        ):
            with self.subTest(paths=paths):
                self.assertEqual(onbase.sibling_folder(paths), folder)

    def test_the_sibling_names(self):
        module = {"tests/x/helper.py": b"A"}
        package = {"tests/x/pack/__init__.py": b"", "tests/x/pack/data.txt": b"d"}
        both = {**module, **package}

        def names(*, base=(), working=(), export=both, there=both):
            listed = [*both, *base], [*both, *working]
            served, others = onbase.sibling_names("tests/x", *listed, export, there)
            return sorted(served), sorted(others)

        self.assertEqual(names(), (["helper", "pack"], []))
        # Only in the selected files laid over the export.
        self.assertEqual(
            onbase.sibling_names("tests/x", [], ["tests/x/helper.py"], module, module), (["helper"], []))
        flat = {"tests/x/pack/inner.py": b""}
        self.assertEqual(onbase.sibling_names("tests/x", list(flat), list(flat), flat, flat), ([], ["pack"]))
        for label, export, there, served, others in (
            ("bytes differ", both, {**both, "tests/x/helper.py": b"B"}, ["pack"], ["helper"]),
            ("package data differs", both, {**both, "tests/x/pack/data.txt": b"e"}, ["helper"], ["pack"]),
            ("extra working file", both, {**both, "tests/x/pack/new.py": b""}, ["helper"], ["pack"]),
            ("content is None", {**both, "tests/x/helper.py": None}, {**both, "tests/x/helper.py": None},
             ["pack"], ["helper"]),
            ("a cache file differs", {**both, "tests/x/pack/__pycache__/a.pyc": b"1"},
             {**both, "tests/x/pack/__pycache__/a.pyc": b"2"}, ["helper", "pack"], []),
            ("link at the package", both, {**both, "tests/x/pack": None}, ["helper"], ["pack"]),
        ):
            with self.subTest(label):
                self.assertEqual(names(export=export, there=there), (served, others))
        for label, held in (
            ("a module elsewhere", {"base": ["src/helper.py"], "working": ["src/helper.py"]}),
            ("only in the working list", {"working": ["src/helper.py"]}),
            ("only as a folder", {"base": ["helper/thing.txt"]}),
            ("a bare component", {"base": ["src/helper"]}),
            ("a trailing slash", {"working": ["src/helper/"]}),
            ("a subfolder", {"base": ["tests/x/sub/helper.py"]}),
        ):
            with self.subTest(label):
                self.assertEqual(names(**held), ([], []))
        for label, held in (
            ("not an identifier", {"base": ["tests/x/a-b", "src/a-b"]}),
            ("init files", {"base": ["tests/x/__init__.py", "src/__init__.py", "src/sub/__init__.py"]}),
        ):
            with self.subTest(label):
                self.assertEqual(names(**held), (["helper", "pack"], []))


if __name__ == "__main__":
    unittest.main()
