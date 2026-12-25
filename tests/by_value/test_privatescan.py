"""The pure decisions of the private-text scan, by value. Every rule and word here is made up."""
import unittest
from pathlib import Path

import testenv  # noqa: F401  (the timing child is a process)
import scan_timing

from reed.core import privatescan

ROOT = Path(__file__).resolve().parents[2]
TARGET = str(ROOT / "tests" / "email_timing_target.py")
AT = "@"  # addresses are built at run time, so that no file here holds one the scan would flag

PATTERN = {"name": "codename", "reason": "made up", "pattern": r"\bbluebird\b"}
EMAIL = {"name": "email", "reason": "made up", "kind": "email", "allowed_addresses": ["Bot" + AT + "corp.com"],
         "allowed_domains": ["allowed.org"], "allowed_local_parts": ["git"]}


def built(*rules, skip=None):
    found = privatescan.build(list(rules))
    return found, privatescan.build_skips({} if skip is None else skip, found)


def without(rule, key):
    return {k: v for k, v in rule.items() if k != key}


class Section(unittest.TestCase):
    def test_what_is_read(self):
        cases = [
            ({"private-scan": {"rules_file": "r.toml"}}, ("r.toml", None, {})),
            ({"private-scan": {"rules": [1], "skip": {"a": []}}}, (None, [1], {"a": []})),
            ({"private-scan": {"rules_file": "sub/r.toml"}, "shared": {"x": 1}, "other": {}}, ("sub/r.toml", None, {})),
        ]
        for settings, expected in cases:
            with self.subTest(settings=settings):
                self.assertEqual(privatescan.section(settings), expected)

    def test_refusals(self):
        cases = [
            ({}, "no [private-scan] table"),
            ({"private-scan": 3}, "no [private-scan] table"),
            ({"private-scan": [{"rules": []}]}, "no [private-scan] table"),
            ({"private-scan": {}}, "exactly one of"),
            ({"private-scan": {"rules_file": "r", "rules": []}}, "exactly one of"),
            ({"private-scan": {"rules_file": "r", "extra": 1}}, "unknown key"),
            ({"private-scan": {"rules_file": 3}}, "not a string"),
            ({"private-scan": {"rules_file": "/etc/r.toml"}}, "absolute path"),
        ]
        for settings, words in cases:
            with self.subTest(settings=settings):
                with self.assertRaises(ValueError) as caught:
                    privatescan.section(settings)
                self.assertIn(words, str(caught.exception))

    def test_rules_file(self):
        self.assertEqual(privatescan.file_rules({"rules": [1]}), [1])
        self.assertEqual(privatescan.file_rules({}), [])
        with self.assertRaisesRegex(ValueError, "other than rules"):
            privatescan.file_rules({"rules": [], "skip": {}})


class Build(unittest.TestCase):
    def test_refusals(self):
        cases = [
            ("not a list", "rules", {}, "array of tables"),
            ("a list of strings", ["x"], {}, "array of tables"),
            ("zero rules", [], {}, "no rules"),
            ("no name", [without(PATTERN, "name")], {}, "exactly these keys"),
            ("no reason", [without(PATTERN, "reason")], {}, "exactly these keys"),
            ("no pattern or kind", [without(PATTERN, "pattern")], {}, "exactly these keys"),
            ("unknown key", [{**PATTERN, "x": 1}], {}, "exactly these keys"),
            ("unknown kind", [{**without(PATTERN, "pattern"), "kind": "phone"}], {}, "unknown kind"),
            ("both pattern and kind", [{**EMAIL, "pattern": "x"}], {}, "exactly these keys"),
            ("email without addresses", [without(EMAIL, "allowed_addresses")], {}, "exactly these keys"),
            ("email without domains", [without(EMAIL, "allowed_domains")], {}, "exactly these keys"),
            ("email without local parts", [without(EMAIL, "allowed_local_parts")], {}, "exactly these keys"),
            ("name not a string", [{**PATTERN, "name": 1}], {}, "must be strings"),
            ("reason not a string", [{**PATTERN, "reason": []}], {}, "must be strings"),
            ("pattern not a string", [{**PATTERN, "pattern": 1}], {}, "must be a string"),
            ("addresses not a list", [{**EMAIL, "allowed_addresses": "a"}], {}, "lists of strings"),
            ("domains not strings", [{**EMAIL, "allowed_domains": [1]}], {}, "lists of strings"),
            ("local parts not a list", [{**EMAIL, "allowed_local_parts": {}}], {}, "lists of strings"),
            ("pattern does not compile", [{**PATTERN, "pattern": "("}], {}, "does not compile"),
            ("huge repeat", [{**PATTERN, "pattern": "a{99999999999}"}], {}, "does not compile"),
            ("repeated name", [PATTERN, PATTERN], {}, "rule 2 repeats"),
            ("credential name", [{**PATTERN, "name": "github-token"}], {}, "credential rule's name"),
            ("assignment name", [{**PATTERN, "name": "credential-assignment"}], {}, "credential rule's name"),
            ("skip not a table", [PATTERN], [], "not a table of lists"),
            ("skip value not a list", [PATTERN], {"a": "codename"}, "not a table of lists"),
            ("skip entry not a string", [PATTERN], {"a": [1]}, "not a table of lists"),
            ("skip unknown rule", [PATTERN], {"a": ["nope"]}, "not one of these rules"),
            ("skip credential rule", [PATTERN], {"a": ["github-token"]}, "not one of these rules"),
        ]
        for label, rules, skip, words in cases:
            with self.subTest(label):
                with self.assertRaises(ValueError) as caught:
                    privatescan.build_skips(skip, privatescan.build(rules))
                self.assertIn(words, str(caught.exception))
                self.assertNotIn("\n", str(caught.exception))

    def test_a_refusal_holds_nothing_from_the_settings(self):
        secret = "zzsecretzz"
        for rule in ({**PATTERN, "pattern": secret + "("}, {**PATTERN, "name": 1, "reason": secret}):
            with self.assertRaises(ValueError) as caught:
                built(rule)
            self.assertNotIn(secret, str(caught.exception))

    def test_order_and_skips(self):
        rules, skips = built(EMAIL, PATTERN, skip={"handbook": ["codename"]})
        self.assertEqual([rule[0] for rule in rules], ["email", "codename"])
        self.assertEqual(skips, {"handbook": ("codename",)})


class Skipped(unittest.TestCase):
    def test_table(self):
        skips = {"handbook": ("codename",), "none": ()}
        cases = [(None, ()), ("handbook", ("codename",)), ("none", ()), ("Handbook", None), ("", None), ("x", None)]
        for repo, expected in cases:
            with self.subTest(repo=repo):
                self.assertEqual(privatescan.skipped(skips, repo), expected)


class Email(unittest.TestCase):
    rule = built(EMAIL)[0][0]

    def test_table(self):
        clean = [
            "bot" + AT + "corp.com", "BOT" + AT + "CORP.COM", "anyone" + AT + "allowed.org", "git" + AT + "host.net",
            "a" + AT + "example.com", "a" + AT + "mail.example.org", "a" + AT + "corp.test", "a" + AT + "b.example",
            "a" + AT + "corp.invalid.", "a bare name", "a" + AT + "localhost",
            "bot" + AT + "corp.com and git" + AT + "host.net",
        ]
        hits = [
            "me" + AT + "corp.com", "me" + AT + "allowed.org.net", "me" + AT + "x.allowed.org",
            "me" + AT + "example.com.au", "a" + AT + "x.allowed.org.example.net", "me" + AT + "corp.com.invalid", "me" + AT + "notexample.com",
            "bot" + AT + "corp.com+me" + AT + "corp.net", "git" + AT + "host.net.+x" + AT + "corp.net",
            "anyone" + AT + "allowed.org me" + AT + "corp.net", "x" * 100_000 + AT + "corp.net",
        ]
        for line in clean:
            with self.subTest(line=line[:60]):
                self.assertFalse(privatescan.line_hits(line, self.rule))
        for line in hits:
            with self.subTest(line=line[:60]):
                self.assertTrue(privatescan.line_hits(line, self.rule))

    def test_empty_allow_lists_allow_only_reserved_domains(self):
        rule = built({**EMAIL, "allowed_addresses": [], "allowed_domains": [], "allowed_local_parts": []})[0][0]
        self.assertTrue(privatescan.line_hits("git" + AT + "host.net", rule))
        self.assertFalse(privatescan.line_hits("git" + AT + "example.net", rule))


class Scan(unittest.TestCase):
    def test_lines_rules_and_file_order(self):
        rules, _ = built(EMAIL, PATTERN)
        token = "gh" + "p_" + "a1B2" * 9
        text = f"clean\nBLUEBIRD mail me{AT}corp.net {token}\n\nbluebird"
        self.assertEqual(privatescan.scan(text, rules),
                         [(2, "email"), (2, "codename"), (2, "github-token"), (4, "codename")])

    def test_skip_drops_only_the_named_rules(self):
        rules, _ = built(PATTERN, EMAIL)
        text = f"bluebird me{AT}corp.net"
        self.assertEqual(privatescan.scan(text, rules, ("codename",)), [(1, "email")])

    def test_a_pattern_rule_matches_anywhere_ignoring_case(self):
        rule = built(PATTERN)[0][0]
        for line, expected in (("see BlueBird now", True), ("bluebirds", False), ("", False)):
            with self.subTest(line=line):
                self.assertEqual(privatescan.line_hits(line, rule), expected)


class ExitCode(unittest.TestCase):
    def test_table(self):
        for hits, unread, expected in ((0, 0, 0), (1, 0, 1), (3, 2, 1), (0, 1, 3)):
            self.assertEqual(privatescan.exit_code(hits, unread), expected)


class LongLines(unittest.TestCase):
    """The address regex and the loop over addresses glued to allowed ones take linear time.

    Each scan runs in a child process, so a quadratic slip fails the test instead of hanging it.
    No subTest: the first slip stops the test.
    """
    UNITS = ("a" + AT, "a.", "a.a" + AT, "a" + AT + "a.", "a+", "x" * 1000 + AT, "b" + AT + "allowed.org+")

    def measure(self, unit, size, repeats=1):
        line = (unit * (size // len(unit) + 1))[:size]
        return scan_timing.scan_child(self, TARGET, "email_hit", line, repeats)

    def test_adversarial_lines(self):
        for unit in self.UNITS:
            self.assertLess(self.measure(unit, 400_000)[1], 15, unit[:20])

    def test_time_grows_linearly(self):
        for unit in ("a" + AT + "a.", "b" + AT + "allowed.org+"):
            small = self.measure(unit, 100_000, 3)[1]
            big = self.measure(unit, 800_000, 3)[1]
            self.assertLess(big, 15, unit)
            self.assertLess(big, 24 * max(small, 0.01), (unit, small, big))


class PackageFiles(unittest.TestCase):
    def test_the_package_files_are_empty(self):
        for folder in ("reed", "reed/core", "reed/shell"):
            with self.subTest(folder):
                self.assertEqual((ROOT / folder / "__init__.py").read_bytes(), b"")


if __name__ == "__main__":
    unittest.main()
