"""The whole-number check's decisions by value."""

import runpy
import unittest
from pathlib import Path

SHARED = Path(__file__).resolve().parents[2] / "shared"


class BoolNumbers(unittest.TestCase):
    def setUp(self):
        script = SHARED / "check_bool_numbers.py"
        self.assertTrue(script.is_file())
        self.check = runpy.run_path(str(script))

    def test_source_claim(self):
        cases = (
            ("no candidate", "x = 1", []),
            ("bare int", "isinstance(x, int)", [(1, 1)]),
            ("tuple", "isinstance(x, (float, int))", [(1, 1)]),
            ("nested tuple", "isinstance(x, (str, (int, float)))", [(1, 1)]),
            ("union", "isinstance(x, str | int)", [(1, 1)]),
            ("bool in tuple", "isinstance(x, (bool, int))", []),
            ("bool in union", "isinstance(x, str | bool | int)", []),
            ("same statement before", "not isinstance(x, bool) and isinstance(x, int)", []),
            ("same statement after", "isinstance(x, int) or isinstance(x, bool)", []),
            ("same comprehension", "[isinstance(x, int) for x in xs if not isinstance(x, bool)]", []),
            ("earlier statement", "def f(x):\n    if isinstance(x, bool): return\n    isinstance(x, int)", []),
            ("earlier same line", "isinstance(x, bool); isinstance(x, int)", []),
            ("attribute", "isinstance(x.value, bool)\nisinstance(x.value, int)", []),
            ("subscript", "isinstance(x[0], bool)\nisinstance(x[0], int)", []),
            ("other value", "isinstance(y, bool)\nisinstance(x, int)", [(2, 1)]),
            ("other spelling", "isinstance(y := f(), bool)\nisinstance(y, int)", [(2, 1)]),
            ("later same line", "isinstance(x, int); isinstance(x, bool)", [(1, 1)]),
            ("later line", "isinstance(x, int)\nisinstance(x, bool)", [(1, 1)]),
            ("other function", "def f(): isinstance(x, bool)\ndef g(): isinstance(x, int)", [(2, 10)]),
            ("enclosing function", "def f():\n    isinstance(x, bool)\n    def g(): isinstance(x, int)", [(3, 14)]),
            ("async function", "isinstance(x, bool)\nasync def f(): isinstance(x, int)", [(2, 16)]),
            ("lambda", "isinstance(x, bool)\nf = lambda: isinstance(x, int)", [(2, 13)]),
            ("class", "isinstance(x, bool)\nclass C: isinstance(x, int)", [(2, 10)]),
            ("comprehension", "isinstance(x, bool)\n[isinstance(x, int) for x in xs]", [(2, 2)]),
            ("default", "isinstance(x, bool)\ndef f(y=isinstance(x, int)): pass", [(2, 9)]),
            ("decorator", "isinstance(x, bool)\n@f(isinstance(x, int))\ndef g(): pass", [(2, 4)]),
            ("class base", "isinstance(x, bool)\nclass C(f(isinstance(x, int))): pass", [(2, 11)]),
            ("first iterable", "isinstance(x, bool)\n[y for y in f(isinstance(x, int))]", [(2, 15)]),
            ("match guards before", "match x:\n    case _ if isinstance(x, bool): pass\n    case _ if isinstance(x, int): pass", []),
            ("match guards after", "match x:\n    case _ if isinstance(x, int): pass\n    case _ if isinstance(x, bool): pass", []),
            ("case body", "match x:\n    case 0: isinstance(x, bool)\n    case _ if isinstance(x, int): pass", [(3, 15)]),
            ("try body", "try:\n    isinstance(x, bool)\nexcept f(isinstance(x, int)):\n    pass", [(3, 10)]),
            ("exact types", "type(x) is int\ntype(x) is not int\ntype(x) in (int, float)\nisinstance(x, float)", []),
            ("exact bool", "type(x) is bool\nisinstance(x, int)", [(2, 1)]),
            ("string and comment", "'isinstance(x, int)'\n# isinstance(x, int)", []),
            ("keyword", "isinstance(x, int, extra=True)", []),
            ("byte columns", "'é'; isinstance(x, int); isinstance(z, int)", [(1, 7), (1, 27)]),
        )
        for label, source, expected in cases:
            with self.subTest(label=label):
                self.assertEqual(self.check["source_breaks"](source.encode()), expected)

    def test_known_gaps(self):
        for source in (
            "TYPES = (int,); isinstance(x, TYPES)",
            "isinstance(x, builtins.int)",
            "isinstance(x, numbers.Integral)",
            "isinstance(x, Union[int, str])",
            "isinstance(x, (int,) + others)",
            "isinstance(x, (*(int,),))",
            "isinstance(x, int if flag else str)",
            "issubclass(type(x), int)",
            "int.__instancecheck__(x)",
            "match x:\n    case int(): pass",
            "x == 0",
            "x in (0, 1)",
            "int(x)",
            "test = isinstance; test(x, int)",
            "isinstance(x, bool); x = y; isinstance(x, int)",
            "isinstance(x, bool); isinstance(x, int)",
            "isinstance(x, (bool, int)); isinstance(x, int)",
        ):
            with self.subTest(source=source):
                self.assertEqual(self.check["source_breaks"](source.encode()), [])

    def test_unreadable_source_refuses(self):
        for source, error in ((b"def (:\n", SyntaxError), (b"# \xff\n", UnicodeError)):
            with self.subTest(source=source), self.assertRaises(error):
                self.check["source_breaks"](source)

    def test_output_lines(self):
        tail = ": int test lets True and False through: no bool test of the same value"
        for files, locations in (
            ({}, []),
            ({"z.py": [(1, 2)], "a.py": [(2, 1), (1, 4), (1, 2)], "b.py": []},
             ["a.py:1:2", "a.py:1:4", "a.py:2:1", "z.py:1:2"]),
        ):
            with self.subTest(files=files):
                self.assertEqual(self.check["output_lines"](files), ["bools: " + loc + tail for loc in locations])

    def test_file_names(self):
        for names, expected in (
            (["é.py", "a.py"], None),
            (["line\nbreak.py"], "line\nbreak.py"),
            (["line\rbreak.py"], "line\rbreak.py"),
            (["line\fbreak.py"], "line\fbreak.py"),
            (["line\u2028break.py"], "line\u2028break.py"),
            (["bad\udcff.py"], "bad\udcff.py"),
            (["z\n.py", "a\r.py"], "a\r.py"),
        ):
            with self.subTest(names=names):
                self.assertEqual(self.check["bad_name"](names), expected)

    def test_skipped_folders(self):
        lint = self.check["load_lint"]()
        decide = self.check["skipped_folders"]
        for args, expected in (([], ()), (["--skip", "data/", "--skip", "a/b/"], ("data/", "a/b/"))):
            with self.subTest(args=args):
                self.assertEqual(decide(lint["read_args"](args), lint["Refusal"]), expected)
        with self.assertRaisesRegex(lint["Refusal"], "--write"):
            decide(lint["read_args"](["--write"]), lint["Refusal"])
