"""The private-text scan through its command line. Every rule and word here is made up."""
import contextlib
import io
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import testenv

from reed.shell import private_scan

ROOT = Path(__file__).resolve().parents[1]
AT = "@"  # addresses are built at run time, so that no file here holds one the scan would flag
TOKEN = "gh" + "p_" + "a1B2" * 9
SECRET = "zzsecretzz"

RULE = """[[private-scan.rules]]
name = "codename"
reason = "made up"
pattern = 'bluebird'
"""
RULES_FILE = """[[rules]]
name = "codename"
reason = "made up"
pattern = 'bluebird'
"""
MAIL = """[[rules]]
name = "email"
reason = "made up mail"
kind = "email"
allowed_addresses = []
allowed_domains = ["allowed.org"]
allowed_local_parts = []
"""
INLINE = "[private-scan]\n" + RULE
BY_FILE = '[private-scan]\nrules_file = "rules.toml"\n'


class Case(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)

    def write(self, name, content):
        path = self.dir / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content if isinstance(content, bytes) else content.encode())
        return str(path)

    def run_scan(self, *args, stdin="", root=ROOT):
        return subprocess.run([sys.executable, "-B", "-m", "reed.shell.private_scan", *args], input=stdin,
                              capture_output=True, text=True, cwd=root, env=testenv.env(), timeout=60)

    def scan(self, settings, *args, **kwargs):
        return self.run_scan("--settings", self.write("settings.toml", settings), *args, **kwargs)

    def assert_refused(self, result, *words):
        self.assertEqual((result.returncode, result.stdout), (4, ""), result.stderr)
        self.assertEqual(len(result.stderr.splitlines()), 1, result.stderr)
        for word in ("do not post", *words):
            self.assertIn(word, result.stderr)
        self.assertNotIn(SECRET, result.stderr)


class SettingsRefusals(Case):
    def test_the_settings_file(self):
        deep = "a = " + "[" * 100_000 + "]" * 100_000
        cases = [
            ("not UTF-8", b"\xff\xfe", "UTF-8"),
            ("not TOML", "[" + SECRET, "not valid TOML"),
            ("deep nesting", deep, "could not be parsed"),
            ("no table", "[shared]\n", "no [private-scan] table"),
            ("not a table", "private-scan = 3\n", "no [private-scan] table"),
            ("array of tables", "[[private-scan]]\n", "no [private-scan] table"),
            ("both", BY_FILE + RULE, "exactly one of"),
            ("neither", "[private-scan]\n", "exactly one of"),
            ("unknown key", f"[private-scan]\n{SECRET} = 1\n", "unknown key"),
            ("absolute rules_file", '[private-scan]\nrules_file = "/r.toml"\n', "absolute path"),
            ("rules_file not a string", "[private-scan]\nrules_file = 1\n", "not a string"),
            ("zero rules", "[private-scan]\nrules = []\n", "no rules"),
            ("rules not tables", "[private-scan]\nrules = 1\n", "array of tables"),
            ("bad rule", "[private-scan]\n" + RULE + f"{SECRET} = 1\n", "exactly these keys"),
            ("missing field", INLINE.replace('reason = "made up"\n', ""), "exactly these keys"),
            ("unknown kind", INLINE.replace("pattern = 'bluebird'", 'kind = "phone"'), "unknown kind"),
            ("pattern and kind", INLINE + 'kind = "email"\n', "exactly these keys"),
            ("repeated name", INLINE + RULE, "repeats"),
            ("credential name", INLINE.replace('"codename"', '"github-token"'), "credential rule's name"),
            ("field of the wrong type", INLINE.replace("'bluebird'", "1"), "must be a string"),
            ("email without a list", INLINE.replace("pattern = 'bluebird'", 'kind = "email"\n'
                                                      "allowed_addresses = []\nallowed_domains = []"),
             "exactly these keys"),
            ("email list of the wrong type",
             INLINE.replace("pattern = 'bluebird'", 'kind = "email"\nallowed_addresses = [1]\n'
                            "allowed_domains = []\nallowed_local_parts = []"), "lists of strings"),
            ("skip not a table", INLINE.replace("[private-scan]\n", "[private-scan]\nskip = 1\n"),
             "not a table of lists"),
            ("skip not string lists", INLINE + '[private-scan.skip]\na = "codename"\n', "not a table of lists"),
            ("skip a credential rule", INLINE + '[private-scan.skip]\na = ["github-token"]\n',
             "not one of these rules"),
            ("bad pattern", INLINE.replace("'bluebird'", f"'{SECRET}('"), "does not compile"),
            ("skip unknown rule", INLINE + f'[private-scan.skip]\na = ["{SECRET}"]\n', "not one of these rules"),
        ]
        for label, settings, words in cases:
            with self.subTest(label):
                path = self.write("settings.toml", settings)
                self.assert_refused(self.run_scan("--settings", path), "settings file", words)

    def test_missing_and_unreadable(self):
        for label, path in (("missing", str(self.dir / "none.toml")), ("a folder", str(self.dir))):
            with self.subTest(label):
                self.assert_refused(self.run_scan("--settings", path), "settings file", "could not be read")

    def test_the_rules_file(self):
        cases = [
            ("missing", None, "could not be read"),
            ("not UTF-8", b"\xff", "UTF-8"),
            ("not TOML", "[" + SECRET, "not valid TOML"),
            ("deep nesting", "a = " + "[" * 100_000, "could not be parsed"),
            ("another key", RULES_FILE + "[other]\n", "other than rules"),
            ("zero rules", "", "no rules"),
            ("bad rule", RULES_FILE + "extra = 1\n", "exactly these keys"),
        ]
        for label, content, words in cases:
            with self.subTest(label):
                if content is not None:
                    self.write("rules.toml", content)
                self.assert_refused(self.scan(BY_FILE), "rules file", words)

    def test_a_rules_file_that_is_a_folder(self):
        (self.dir / "rules.toml").mkdir()
        self.assert_refused(self.scan(BY_FILE), "rules file", "could not be read")

    def test_a_bad_skip_beside_a_rules_file_names_the_settings_file(self):
        self.write("rules.toml", RULES_FILE)
        for label, value, words in (("unknown rule", '["typo"]', "not one of these rules"),
                                    ("not a list", "3", "not a table of lists")):
            with self.subTest(label):
                result = self.scan(BY_FILE + f"[private-scan.skip]\nhandbook = {value}\n")
                self.assert_refused(result, "settings file", "settings.toml", words)
                self.assertNotIn("rules.toml", result.stderr)

    def test_an_unknown_repo_beside_refused_settings_is_refused_as_settings(self):
        self.assert_refused(self.scan("[private-scan]\n", "--repo", "nope"), "exactly one of")

    def test_a_line_break_in_a_path_stays_on_one_line(self):
        self.assert_refused(self.scan('[private-scan]\nrules_file = "a\\nb"\n'), "rules file", "could not be read")
        self.assert_refused(self.run_scan("--settings", str(self.dir / "a\nb")), "settings file")

    def test_an_error_part_way_is_one_line_and_exit_4(self):
        for args, name in (((), "scan_line"), (("--rules",), "rule_lines")):
            with self.subTest(args=args), tempfile.TemporaryDirectory() as copy:
                shutil.copytree(ROOT / "reed", Path(copy, "reed"), ignore=shutil.ignore_patterns("__pycache__"))
                with Path(copy, "reed", "core", "credscan.py").open("a") as handle:
                    handle.write(f"\n\ndef {name}(*args):\n    raise MemoryError('{SECRET}')\n")
                result = self.scan(INLINE, *args, stdin="bluebird\n", root=copy)
                self.assertEqual(result.returncode, 4, result.stderr)
                self.assertEqual(len(result.stderr.splitlines()), 1, result.stderr)
                self.assertIn("do not post", result.stderr)
                self.assertNotIn(SECRET, result.stdout + result.stderr)

    def test_credential_rules_that_cannot_be_loaded(self):
        for label, body in (("missing", None), ("syntax error", "def (:\n"),
                            ("raises", f"raise ValueError('{SECRET}')\n"), ("exits", "raise SystemExit(0)\n")):
            with self.subTest(label), tempfile.TemporaryDirectory() as copy:
                shutil.copytree(ROOT / "reed", Path(copy, "reed"), ignore=shutil.ignore_patterns("__pycache__"))
                credscan = Path(copy, "reed", "core", "credscan.py")
                if body is None:
                    credscan.unlink()
                else:
                    credscan.write_text(body)
                for args in ((), ("--rules",)):
                    self.assert_refused(self.scan(INLINE, *args, root=copy), "could not be loaded")


class Usage(Case):
    def test_usage_errors(self):
        settings = self.write("settings.toml", INLINE)
        for args in ((), ("--rules",), ("--settings", settings, "--bogus"), ("--settings",)):
            with self.subTest(args=args[-1:]):
                result = self.run_scan(*args)
                self.assertEqual((result.returncode, result.stdout), (2, ""))
                self.assertIn("usage", result.stderr)

    def test_an_unlisted_repo_name(self):
        for args in (("--repo", "nope"), ("--repo", ""), ("--repo", "nope", "--rules")):
            with self.subTest(args=args):
                result = self.scan(INLINE, *args, stdin="bluebird\n")
                self.assertEqual((result.returncode, result.stdout), (2, ""))
                self.assertEqual(len(result.stderr.splitlines()), 1)
                self.assertIn("[private-scan.skip]", result.stderr)

    def test_help_lists_the_exit_codes_and_limits(self):
        result = self.run_scan("--help")
        self.assertEqual(result.returncode, 0)
        self.assertIn("Exit codes", result.stdout)
        self.assertIn("Cannot catch", result.stdout)

    def test_main_returns_its_code_and_takes_settings_from_the_caller_alone(self):
        settings = self.write("settings.toml", INLINE)
        program = ("import sys\nfrom reed.shell import private_scan\n"
                   "code = private_scan.main(sys.argv[2:], settings=sys.argv[1])\n"
                   "print('returned', repr(code))\n")
        cases = [((), "bluebird\n", 1), (("--help",), "", 0), (("--bogus",), "", 2),
                 (("--settings", settings), "", 2), ((f"--settings={settings}",), "", 2)]
        for args, stdin, code in cases:
            with self.subTest(args=args[:1]):
                result = subprocess.run([sys.executable, "-B", "-c", program, settings, *args], input=stdin,
                                        capture_output=True, text=True, cwd=ROOT, env=testenv.env(), timeout=60)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout.splitlines()[-1], f"returned {code}")

    def test_main_never_raises_system_exit(self):
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(private_scan.main(["--settings", str(self.dir / "none.toml")]), 4)


class Scanning(Case):
    SETTINGS = BY_FILE + '[private-scan.skip]\nhandbook = ["codename"]\n[shared]\nx = 1\n[other.tool]\ny = 2\n'

    def setUp(self):
        super().setUp()
        self.write("rules.toml", RULES_FILE + MAIL)

    def test_hit_lines_in_file_and_rule_order_without_matched_text(self):
        first = self.write("a.md", f"clean\nBluebird me{AT}corp.net {TOKEN}\n")
        second = self.write("b.md", "bluebird")
        result = self.scan(self.SETTINGS, first, second)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(result.stdout.splitlines(), [
            f"{first}:2: codename", f"{first}:2: email", f"{first}:2: github-token", f"{second}:1: codename"])
        for text in ("Bluebird", "corp.net", TOKEN):
            self.assertNotIn(text, result.stdout + result.stderr)

    def test_standard_input(self):
        for args in ((), ("-",)):
            result = self.scan(self.SETTINGS, *args, stdin="x\nbluebird\n")
            self.assertEqual((result.returncode, result.stdout), (1, "<stdin>:2: codename\n"))

    def test_clean(self):
        result = self.scan(self.SETTINGS, stdin=f"nothing here, a{AT}allowed.org\n")
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))

    def test_repo_skips_only_its_rules(self):
        result = self.scan(self.SETTINGS, "--repo", "handbook", stdin=f"bluebird me{AT}corp.net {TOKEN}\n")
        self.assertEqual(result.stdout.splitlines(), ["<stdin>:1: email", "<stdin>:1: github-token"])

    def test_rules_in_file_order_then_the_credential_rules(self):
        result = self.scan(self.SETTINGS, "--rules")
        lines = result.stdout.splitlines()
        self.assertEqual(result.returncode, 0)
        self.assertEqual(lines[:2], ["codename: made up", "email: made up mail"])
        self.assertTrue(lines[2].startswith("private-key: "), lines[2])
        self.assertEqual(self.scan(self.SETTINGS, "--rules", "--repo", "handbook").stdout, result.stdout)

    def test_a_file_that_cannot_be_read(self):
        clean = self.write("a.md", "fine\n")
        binary = self.write("bin.md", b"\xff\xfe\x00")
        hit = self.write("h.md", "bluebird\n")
        for target in (str(self.dir / "missing.md"), str(self.dir), binary):
            with self.subTest(target=target):
                result = self.scan(self.SETTINGS, clean, target)
                self.assertEqual((result.returncode, result.stdout), (3, ""))
                self.assertIn("was not scanned", result.stderr)
        result = self.scan(self.SETTINGS, str(self.dir / "missing.md"), hit)
        self.assertEqual((result.returncode, result.stdout), (1, f"{hit}:1: codename\n"))

    def test_a_token_in_a_file_name_is_not_printed(self):
        result = self.scan(self.SETTINGS, self.write(TOKEN + ".md", "bluebird\n"))
        self.assertEqual(result.returncode, 1)
        self.assertNotIn(TOKEN, result.stdout + result.stderr)


class Examples(Case):
    def test_the_example_settings_list_their_rules_before_the_credential_rules(self):
        result = self.run_scan("--settings", "examples/settings.toml", "--rules")
        self.assertEqual(result.returncode, 0, result.stderr)
        names = [line.split(":")[0] for line in result.stdout.splitlines()]
        self.assertEqual(names[:3], ["codename", "email", "private-key"])

    def test_the_example_skip(self):
        for args, code in (((), 1), (("--repo", "handbook"), 0)):
            result = self.run_scan("--settings", "examples/settings.toml", *args, stdin="bluebird\n")
            self.assertEqual(result.returncode, code, result.stderr)


if __name__ == "__main__":
    unittest.main()
