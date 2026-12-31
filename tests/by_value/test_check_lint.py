"""The published pin, and the lint check's decisions by value."""

import json
import runpy
import time
import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class PublishedSettings(unittest.TestCase):
    def test_only_the_shared_rules_are_selected_and_the_version_is_pinned(self):
        settings = ROOT / "ruff-shared.toml"
        requirements = ROOT / "requirements-dev.txt"
        self.assertTrue(settings.is_file())
        self.assertTrue(requirements.is_file())
        self.assertEqual(tomllib.loads(settings.read_text()), {
            "required-version": "==0.14.10",
            "lint": {"select": ["D100", "S602", "S604", "S605", "TID251"]},
        })
        self.assertEqual(requirements.read_text().strip(), "ruff==0.14.10")


class Decisions(unittest.TestCase):
    def setUp(self):
        script = ROOT / "shared/check_lint.py"
        self.assertTrue(script.is_file())
        self.lint = runpy.run_path(str(script))

    def check_table(self, name, cases):
        function = self.lint[name]
        for args, expected in cases:
            with self.subTest(function=name, args=args):
                if expected is self.lint["Refusal"]:
                    with self.assertRaises(expected):
                        function(*args)
                else:
                    self.assertEqual(function(*args), expected)

    def test_python_files(self):
        self.check_table("is_python", [
            (("file.py", b""), True), (("stub.pyi", b""), True),
            (("script", b"#!/usr/bin/env python3\n"), True),
            (("script", b"#!python\n"), True), (("script", b" #!python\n"), False),
            (("script", b"python\n"), False), (("script", b"#!/bin/sh\n"), False),
        ])

    def test_read_args(self):
        self.assertTrue(callable(self.lint.get("read_args")))
        refuse = self.lint["Refusal"]
        self.check_table("read_args", [
            (([],), (False, ())),
            ((["--write"],), (True, ())),
            ((["--skip", "data/", "--skip", "a/b/"],), (False, ("data/", "a/b/"))),
            ((["--skip", "missing/", "--write", "--skip", "*/"],), (True, ("missing/", "*/"))),
            ((["--skip", "data"],), refuse),
            ((["--skip", "/data/"],), refuse),
            ((["--skip", "/"],), refuse),
            ((["--skip", "a//b/"],), refuse),
            ((["--skip", "a//"],), refuse),
            ((["--skip", "a/./b/"],), refuse),
            ((["--skip", "a/../b/"],), refuse),
            ((["--skip", " data/"],), refuse),
            ((["--skip", "data/ "],), refuse),
            ((["--skip"],), refuse),
            ((["--skip", "--write"],), refuse),
            ((["--write", "--write"],), refuse),
            ((["--unknown"],), refuse),
        ])

    def test_linted(self):
        self.assertTrue(callable(self.lint.get("linted")))
        paths = ["data/script", "database.py", "a/b/x.pyi", "a/bc/y.py", "*/z.py"]
        self.check_table("linted", [
            ((paths, ()), paths),
            ((paths, ("data/", "a/b/")), ["database.py", "a/bc/y.py", "*/z.py"]),
            ((paths, ("missing/",)), paths),
            ((paths, ("*/",)), paths[:-1]),
            ((["data"], ("data/",)), ["data"]),
            ((["data/x.py", "data/y.py"], ("data/",)), []),
        ])

    def test_list_records(self):
        refuse = self.lint["Refusal"]
        entries = {("dir/file name.py", "D100"): 2, ("z.py", "S602"): 1}
        self.check_table("read_list", [
            (("",), {}), (("# notes\n\n  # more\n",), {}),
            (("2 D100 dir/file name.py\n1 S602 z.py\n",), entries),
            (("1 D100  file.py\n",), {(" file.py", "D100"): 1}),
            (("1 invalid-syntax file.py\n",), refuse), (("D100 file.py",), refuse),
            (("1 D100",), refuse), (("0 D100 file.py",), refuse),
            (("-1 D100 file.py",), refuse), (("1 D100 file.py\n2 D100 file.py",), refuse),
            (("1 D100 ../file.py",), refuse), (("1 D100 /file.py",), refuse),
        ])
        header = "# Known lint breaks by count, rule and repository-relative path.\n"
        self.check_table("write_list", [
            (({},), header), ((dict(reversed(list(entries.items()))),),
                              header + "2 D100 dir/file name.py\n1 S602 z.py\n"),
            (({("broken\nname.py", "D100"): 1},), refuse),
        ])

    def test_long_list_lines_are_read_in_linear_time(self):
        read = self.lint["read_list"]
        # Each repeated part of the line pattern gets one long run that does not match.
        for line in ("1" * 200000, "1" + " " * 200000, "1 " + "A" * 200000, "1 A" + "1" * 200000):
            with self.subTest(start=line[:4]):
                before = time.monotonic()
                with self.assertRaises(self.lint["Refusal"]):
                    read(line)
                self.assertLess(time.monotonic() - before, 5)

    def test_ruff_json_and_merging(self):
        refuse = self.lint["Refusal"]
        finding = self.lint["Finding"]
        row = {"filename": "/tree/a.py", "code": "D100", "message": "Missing",
               "location": {"row": 1, "column": 2}}
        first = finding("a.py", 1, 2, "D100", "Missing")
        repeat = finding("a.py", 1, 2, "D100", "Other message")
        second = finding("a.py", 1, 3, "D100", "Missing")
        syntax = finding("a.py", 1, 2, "invalid-syntax", "Missing")
        self.check_table("read_findings", [
            (("[]", "/tree", {"a.py"}, 0), []),
            (("[]", "/tree", {"a.py"}, 1), refuse),
            ((json.dumps([row]), "/tree", {"a.py"}, 0), refuse),
            ((json.dumps([row]), "/tree", {"a.py"}, 1), [first]),
            ((json.dumps([row | {"code": "invalid-syntax"}]), "/tree", {"a.py"}, 1), [syntax]),
            ((json.dumps([row | {"filename": "/else/a.py"}]), "/tree", {"a.py"}, 1), refuse),
            ((json.dumps([row | {"location": {"row": False, "column": 2}}]), "/tree", {"a.py"}, 1), refuse),
            (("[", "/tree", {"a.py"}, 1), refuse), (("{}", "/tree", {"a.py"}, 1), refuse),
        ])
        self.check_table("merge_findings", [
            (([], []), []), (([first], [repeat]), [first]),
            (([second], [syntax, first]), [first, syntax, second]),
        ])

    def test_judgement(self):
        finding = self.lint["Finding"]
        missing = finding("a.py", 1, 1, "D100", "Missing")
        syntax = finding("a.py", 2, 1, "invalid-syntax", "Invalid")
        known = {("a.py", "D100"): 1}
        local = finding("a.py", 2, 1, "TID251", "Banned")
        newly_enabled = {("a.py", "TID251"): 1}
        self.check_table("problems", [
            (([], {}, {}, {}), []),
            (([missing], {}, {}, {}), ["ruff: a.py:1:1: D100 Missing"]),
            (([missing], known, known, {}), []),
            (([], known, known, {}), ["ruff: a.py D100: the list says 1, the file has 0"]),
            (([missing], known, {}, {}), ["ruff: a.py D100: listed 1, the base has 0"]),
            (([local], newly_enabled, newly_enabled, {}), []),
            (([missing], known, {("old.py", "D100"): 1}, {"a.py": "old.py"}), []),
            (([missing, finding("old.py", 1, 1, "D100", "Missing")],
              {("a.py", "D100"): 1, ("old.py", "D100"): 1},
              {("old.py", "D100"): 1}, {"a.py": "old.py"}),
             ["ruff: old.py D100: listed 1, the base has 0"]),
            (([syntax], {}, {}, {}), ["ruff: a.py:2:1: invalid-syntax Invalid"]),
        ])

    def test_write_plan(self):
        finding = self.lint["Finding"]
        header = "# Known lint breaks by count, rule and repository-relative path.\n"
        self.check_table("plan_write", [
            (([], False), (0, "ruff: nothing to list", None)),
            (([], True), (0, "ruff: wrote 0 listed breaks to ruff-known-breaks.txt", header)),
            (([finding("x.py", 1, 1, "D100", "Missing")], False),
             (0, "ruff: wrote 1 listed breaks to ruff-known-breaks.txt", header + "1 D100 x.py\n")),
            (([finding("x.py", 1, 1, "invalid-syntax", "Invalid")], True),
             (1, "ruff: x.py:1:1: invalid-syntax Invalid", None)),
        ])

    def test_base_tree_entries(self):
        refuse = self.lint["Refusal"]
        self.check_table("base_blobs", [
            (([],), []),
            ((["100644 blob a1\ta.py", "100755 blob b2\tdir/run me"],), [("a.py", "a1"), ("dir/run me", "b2")]),
            ((["120000 blob c3\tlink.py", "160000 commit d4\tnested"],), []),
            ((["100644 blob e5\truff.toml", "100644 blob f6\truff-shared.toml"],), []),
            ((["100644 blob a1\t../out.py"],), refuse),
            ((["040000 tree a1\tdir"],), refuse),
            ((["100644 blob a1"],), refuse),
        ])

    def test_local_settings_git_renames_and_ruff_status(self):
        refuse = self.lint["Refusal"]
        self.check_table("check_local", [
            (('extend = "ruff-shared.toml"\n[lint]\nignore = ["D100"]',), None),
            (("[lint]",), refuse), (('extend = "other.toml"',), refuse), (("[lint",), refuse),
        ])
        self.check_table("read_renames", [
            ((b"",), {}), ((b"M\0x\0R100\0old\0new name\0A\0y\0",), {"new name": "old"}),
            ((b"C100\0old\0new\0",), {}),
            ((b"R100\0old\0",), refuse), ((b"M\0cut off",), refuse), ((b"Q\0x\0",), refuse),
        ])
        self.check_table("check_ruff_run", [
            ((0, ""), None), ((1, ""), None), ((2, "bad settings"), refuse),
            ((-9, ""), refuse), ((0, "warning: Failed to lint x.py"), refuse),
        ])
