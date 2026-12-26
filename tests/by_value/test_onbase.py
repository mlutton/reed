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


if __name__ == "__main__":
    unittest.main()
