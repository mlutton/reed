"""Tests for reed/core/credscan.py, the credential scan on its own, by value.

The rule table, escaped quotes, placeholders, case folding, the differential run against the
older patterns, the shared cases and long lines. They pin the behaviour of the scan as it was
brought into this repository; each is shown to fail by removing the rule it covers.
Every token-shaped line is built at run time.
"""

import itertools
import os
import pathlib
import random
import re
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import testenv  # noqa: E402,F401
import credential_cases  # noqa: E402
import scan_timing  # noqa: E402

from reed.core import credscan as MOD  # noqa: E402

SCRIPT = str(pathlib.Path(__file__).resolve().parents[2] / "reed" / "core" / "credscan.py")
# Built at run time so this file holds no token-shaped literal.
FAKE_GH = "ghp_" + "a1B2c3D4" * 5
FAKE_ASSIGN = "api_key = " + "Zx9" * 8
MIXED = "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8s9T0"  # 40 chars, letters and digits
PGP = "-----BEGIN PGP " + "PRIVATE KEY BLOCK-----"
PUTTY = "PuTTY-User-Key-" + "File-3: ssh-rsa"
BEARER = "Authorization: Bearer " + "abc123DEF456ghi789JKL"
URL = "https://user:" + "hunter22" + "@example.com/x"
JWT = "eyJhbGciOiJIUzI1NiJ9" + ".eyJzdWIiOiIxMjM0NTY3ODkwIn0" + ".abcdefghijk"
SHORT_JWT = "eyJabcdefghijk" + ".eyJabcdefghijk" + ".abcdefghij"


# Lines this long took tens of seconds before the patterns were bounded; now each takes
# a fraction of a second. The limits are generous so a loaded machine does not flake.
LIMIT = 15


def timed(fn, *args):
    t = time.monotonic()
    out = fn(*args)
    return out, time.monotonic() - t


GROWTH_UNITS = ("key", "password", "aws_secret_key", "eyJ_", "a1", "a://b:", "token" + chr(92),
                "password=" + chr(92) + '"', "password" + chr(92) * 50, "ghp_", "authorization: bearer ")


def best_of_n(fn, line, repeats):
    return min(timed(fn, line)[1] for _ in range(repeats))


def child_measure(test, repeats=3):
    """A `measure(line)` that scans in a child process (see scan_timing) and returns the best time."""
    return lambda line: scan_timing.scan_child(test, SCRIPT, "scan_line", line, repeats)[1]


def check_growth(test, measure, unit, sizes=(100_000, 800_000), ratio=24, floor=0.01):
    """Fail when `measure` of `sizes[1]` characters of `unit` is more than `ratio` times as long as
    of `sizes[0]` (the small time is raised to `floor` seconds first), or more than LIMIT seconds."""
    small, big = ((unit * (n // len(unit) + 1))[:n] for n in sizes)
    t_small, t_big = measure(small), measure(big)
    test.assertLess(t_big, LIMIT, unit)
    test.assertLess(t_big, ratio * max(t_small, floor), (unit, t_small, t_big))


class RuleTable(unittest.TestCase):
    CASES = {
        "pgp-private-key": (PGP, "-----BEGIN PGP PUBLIC KEY BLOCK-----"),
        "putty-private-key": (PUTTY, "PuTTY is an SSH client"),
        "slack-webhook": ("https://hooks.slack.com/services/T0123ABCD/B0123ABCD/" + "a1B2c3D4e5F6g7H8i9J0",
                          "https://hooks.slack.com/services/ is the path"),
        "google-oauth-token": ("tok ya29." + MIXED[:30], "ya29.short"),
        "aws-secret-key": ("aws_secret_access_key = " + MIXED, "aws_secret_access_key = <your key>"),
        "bearer-token": (BEARER, "Authorization: Bearer token"),
        "url-credentials": (URL, "https://example.com:8080/path"),
        "github-token": ("ghp_" + MIXED[:20], "ghp_short"),
        "openai-key": ("sk-" + MIXED, "sk-learn-pipeline-transformer-feature-extraction-module-name"),
    }

    def test_hits_and_near_misses(self):
        for rule, (hit, miss) in self.CASES.items():
            with self.subTest(rule=rule):
                self.assertIn(rule, MOD.scan_line(hit))
                self.assertNotIn(rule, MOD.scan_line(miss))

    def test_openai_proj_form_hits(self):
        self.assertIn("openai-key", MOD.scan_line("sk-proj-" + MIXED + "_-" + MIXED[:8]))

    def test_added_lines_counts_from_headers(self):
        diff = (b"diff --git a/f b/f\n--- /dev/null\n+++ b/f\n@@ -0,0 +1,3 @@\n"
                b"+one\n+++ two\n++ three\n@@ -9 +20 @@\n-gone\n+new\n")
        self.assertEqual(list(MOD.added_lines(diff)),
                         [(1, "one"), (2, "++ two"), (3, "+ three"), (20, "new")])


class RuleTable2(unittest.TestCase):
    HITS = {
        "assign-db": "DB_PASSWORD=" + MIXED[:24],
        "assign-openai": "OPENAI_API_KEY=" + MIXED[:24],
        "assign-gh": "GH_TOKEN=" + MIXED[:24],
        "assign-slack": "SLACK_TOKEN=" + MIXED[:24],
        "assign-client": "client_secret=" + MIXED[:24],
        "github-token": "x ghp_" + MIXED[:30] + "_trailer",
        "aws-access-key": "id AKIA" + "ABCDEFGHIJKLMNOP" + "_x",
        "gitlab-token": "glpat-" + MIXED[:24],
        "stripe-key": "sk_live_" + MIXED[:24],
        "stripe-key2": "rk_live_" + MIXED[:24],
        "npm-token": "npm_" + MIXED[:36],
        "huggingface-token": "hf_" + MIXED[:34],
        "sendgrid-key": "SG." + MIXED[:22] + "." + (MIXED + "abc")[:43],
        "digitalocean-token": "dop_v1_" + "ab12" * 16,
        "google-client-secret": "GOCSPX-" + MIXED[:28],
        "openai-key": "sk-svcacct-" + MIXED,
        "openai-key2": "sk-admin-" + MIXED,
        "url-credentials": "postgres://admin:" + "s3cr3tvalue" + "@db.internal/app",
        "placeholder-prefix-assignment": "secret = " + "AKIAIOSFODNN7EXAMPLEmyRealSecret999",
        "aws-secret-longer": "aws_secret_access_key = " + "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEYx",
        "angle-bracket-real-password": "https://user:" + "<Hunt3r2RealPw>" + "@example.com/x",
    }
    MISSES = [
        "sk-and-other-words", "sk-learn-pipeline-transformer-feature-extraction-module-name",
        "AKIAIOSFODNN7EXAMPLE", "aws_secret_access_key = wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY",
        "https://user:password@example.com/x", "https://user:PASS@example.com/x",
        "https://user:Passwd@example.com/x", "https://user:secret@example.com/x",
        "https://user:Example@example.com/x", "https://user:changeme@example.com/x",
        "https://user:xxxxxxxx@example.com/x", "https://user:<your-password>@example.com/x",
        "glpat-short", "sk_live_short", "npm_short", "hf_short", "SG.short", "dop_v1_short",
        "GOCSPX-short", "DB_PASSWORD=short1", "GH_TOKEN=get_token_from_environment",
        "xghp_" + MIXED[:30],
        "https://user:<your-token>@example.com/x", "https://user:<password>@example.com/x",
    ]

    def test_hits(self):
        for label, line in self.HITS.items():
            with self.subTest(label=label):
                self.assertTrue(MOD.scan_line(line), line)

    def test_misses(self):
        for line in self.MISSES:
            with self.subTest(line=line):
                self.assertEqual(MOD.scan_line(line), [], line)

    def test_other_placeholder_passwords_still_hit(self):
        self.assertIn("url-credentials", MOD.scan_line(URL))


class EveryRulePinned(unittest.TestCase):
    """One positive and one near-miss line for every rule, so no pattern change goes unnoticed."""

    CASES = {
        "private-key": ("-----BEGIN OPENSSH " + "PRIVATE KEY-----", "-----BEGIN CERTIFICATE-----"),
        "pgp-private-key": (PGP, "-----BEGIN PGP PUBLIC KEY BLOCK-----"),
        "putty-private-key": (PUTTY, "PuTTY is an SSH client"),
        "aws-access-key": ("id AKIA" + "ABCDEFGHIJKLMNOP", "id AKIA" + "ABCDEFGHIJKLMNOPQ"),
        "aws-secret-key": ("aws_secret_access_key = " + MIXED, "aws_secret_access_key = " + MIXED[:39]),
        "github-token": ("ghp_" + MIXED[:20], "ghp_" + MIXED[:19]),
        "gitlab-token": ("glpat-" + MIXED[:24], "glpat-" + MIXED[:19]),
        "anthropic-key": ("sk-ant-" + MIXED[:24], "sk-ant-" + MIXED[:19]),
        "openai-key": ("sk-" + MIXED, "sk-" + MIXED[:31]),
        "stripe-key": ("sk_live_" + MIXED[:24], "sk_live_" + MIXED[:15]),
        "npm-token": ("npm_" + MIXED[:36], "npm_" + MIXED[:35]),
        "huggingface-token": ("hf_" + MIXED[:34], "hf_" + MIXED[:29]),
        "sendgrid-key": ("SG." + MIXED[:22] + "." + (MIXED + "abc")[:43], "SG." + MIXED[:22] + "." + MIXED[:42]),
        "digitalocean-token": ("dop_v1_" + "ab12" * 16, "dop_v1_" + "ab12" * 15),
        "google-client-secret": ("GOCSPX-" + MIXED[:28], "GOCSPX-" + MIXED[:19]),
        "slack-token": ("xoxb-" + "1234567890", "xoxb-" + "123456789"),
        "slack-webhook": ("https://hooks.slack.com/services/T0123ABCD/B0123ABCD/" + MIXED[:12],
                          "https://hooks.slack.com/services/T0123ABCD/B0123ABCD/" + MIXED[:11]),
        "google-api-key": ("AIza" + MIXED[:35], "AIza" + MIXED[:34]),
        "google-oauth-token": ("ya29." + MIXED[:30], "ya29." + MIXED[:19]),
        "jwt": ("jwt " + JWT, "jwt " + JWT[:-2]),
        "bearer-token": (BEARER, "Authorization: Bearer abcdefghijklmnopqrstuvwx"),
        "url-credentials": (URL, "https://user@example.com/x"),
        "credential-assignment": ("api_key = " + "Zx9" * 8, "api_key = " + "Zx9" * 5),
    }

    def test_every_rule_is_in_the_table(self):
        self.assertEqual(set(self.CASES), {n for n, _, _ in MOD.CRED_RULES} | {MOD.ASSIGN_NAME})

    def test_hit_and_near_miss(self):
        for rule, (hit, miss) in self.CASES.items():
            with self.subTest(rule=rule):
                self.assertIn(rule, MOD.scan_line(hit))
                self.assertNotIn(rule, MOD.scan_line(miss))

    def test_keyword_followed_by_a_long_name_still_hits(self):
        for n in (40, 128, 129, 500, 5000):
            with self.subTest(tail=n):
                self.assertIn("credential-assignment", MOD.scan_line("DB_PASSWORD" + "x" * n + " = " + MIXED[:24]))
                self.assertIn("credential-assignment", MOD.scan_line("password" + "x" * n + " = " + MIXED[:24]))
                self.assertIn("aws-secret-key", MOD.scan_line("aws_secret_access_key" + "x" * n + " = " + MIXED))
                self.assertEqual(MOD.scan_line("password" + "x" * n + " = short1"), [])
        self.assertIn("url-credentials", MOD.scan_line("1+x-y.z://u:" + "hunter22" + "@example.com/p"))
        self.assertIn("jwt", MOD.scan_line("a-" + SHORT_JWT))
        self.assertNotIn("jwt", MOD.scan_line("a" + SHORT_JWT))


class EscapedQuoteAssignment(unittest.TestCase):
    BS = chr(92)
    VALUE = "Zx9" * 8

    def lines(self):
        q = self.BS + '"'
        return [
            f"password = {q}{self.VALUE}{q}",
            f"{q}password{q}: {q}{self.VALUE}{q}",
            f"{{{q}api_key{q}:{q}{self.VALUE}{q}}}",
            f"export GH_TOKEN={self.BS}'{self.VALUE}{self.BS}'",
            f"secret={self.BS}{self.BS}\"{self.VALUE}\"",
        ]

    def test_escaped_quotes_are_refused(self):
        for line in self.lines():
            with self.subTest(line=line):
                self.assertEqual(MOD.scan_line(line), ["credential-assignment"])

    def test_escaped_form_keeps_the_exemptions_and_near_misses(self):
        q = self.BS + '"'
        for value in ("AKIAIOSFODNN7EXAMPLE", "short1", "get_token_from_environment", "1234567890123456789"):
            with self.subTest(value=value):
                self.assertEqual(MOD.scan_line(f"password = {q}{value}{q}"), [])

    def test_unescaped_forms_unchanged(self):
        self.assertEqual(MOD.scan_line('password = "' + self.VALUE + '"'), ["credential-assignment"])
        self.assertEqual(MOD.scan_line("password = " + self.VALUE), ["credential-assignment"])
        self.assertEqual(MOD.scan_line("password = " + self.BS + "x" + self.VALUE), [])


class PlaceholderNextToKeyword(unittest.TestCase):
    PH = "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY"

    def test_real_key_name_after_a_placeholder_in_the_same_word_run(self):
        line = f"aws_secret_access_key = {self.PH}_aws_secret_key={MIXED}"
        self.assertIn("aws-secret-key", MOD.scan_line(line))
        self.assertIn("aws-secret-key", MOD.scan_line(f"aws_secret_key={self.PH}\u00e9aws_secret_key={MIXED}"))

    def test_placeholder_after_a_real_name(self):
        self.assertEqual(MOD.scan_line(f"aws_secret_access_key = {self.PH}"), [])
        self.assertEqual(MOD.scan_line(f"my_aws_secret_key_name{'x' * 300} = {self.PH}"), [])
        self.assertNotIn("aws-secret-key", MOD.scan_line(f"aws_secret_key={self.PH}x"))  # a 41st character

    def test_two_backslashes_on_the_name_side(self):
        bs = chr(92)
        for n in (1, 2):
            with self.subTest(backslashes=n):
                line = f"password{bs * n}\" = \"{'Zx9' * 8}\""
                self.assertEqual(MOD.scan_line(line), ["credential-assignment"])
        # Three or more backslashes are matched too.
        for n in (3, 4, 9, 200):
            with self.subTest(backslashes=n):
                self.assertEqual(MOD.scan_line(f"password{bs * n}\" = \"{'Zx9' * 8}\""), ["credential-assignment"])

    def test_any_number_of_backslashes_on_the_value_side(self):
        bs = chr(92)
        for n in (0, 1, 2, 3, 4, 5, 8, 50, 1000):
            with self.subTest(backslashes=n):
                for q in ('"', "'"):
                    line = f"password = {bs * n}{q}{'Zx9' * 8}{bs * n}{q}"
                    self.assertEqual(MOD.scan_line(line), ["credential-assignment"])

    def test_json_in_json(self):
        bs = chr(92)
        for n in (1, 3, 7):
            with self.subTest(layers=n):
                q = bs * n + '"'
                line = f"{{{q}token{q}: {q}{'Zx9' * 8}{q}}}"
                self.assertEqual(MOD.scan_line(line), ["credential-assignment"])

    def test_deeper_escaping_keeps_the_exemptions_and_near_misses(self):
        bs = chr(92)
        for n in (3, 6):
            for value in ("AKIAIOSFODNN7EXAMPLE", "short1", "get_token_from_environment", "1234567890123456789"):
                with self.subTest(n=n, value=value):
                    self.assertEqual(MOD.scan_line(f"password = {bs * n}\"{value}{bs * n}\""), [])
        # A backslash run with no quote after it is still not a quote form.
        self.assertEqual(MOD.scan_line(f"password = {bs * 5}x{'Zx9' * 8}"), [])
        self.assertEqual(MOD.scan_line(f"password{bs * 5}x = {'Zx9' * 8}"), [])

    def test_quote_forms_left_alone(self):
        # Not matched, on purpose: backticks, Unicode quotes, &quot; and %22.
        v = "Zx9" * 8
        for line in (f"password = `{v}`", f"password = \u201c{v}\u201d".encode().decode("unicode_escape"),
                     f"password = &quot;{v}&quot;", f"password = %22{v}%22"):
            with self.subTest(line=line):
                self.assertEqual(MOD.scan_line(line), [])

    def test_escaped_match_does_not_hide_a_later_assignment(self):
        # Only the plain pass catches this: the escaped pass takes `api-key=\'` + the value
        # `aws_secret_access_keyu` ... and skips the later `secret`; the old pattern hit at
        # `secret` (`_access_keyu:0api-keyAb1...`), and the plain pass still does.
        bs = chr(92)
        line = f"api-key={bs}'aws_secret_access_keyu:0" + "api-keyAb1Ab1Ab1Ab1"
        self.assertEqual(reference_hits(line), {"credential-assignment"})
        self.assertIn("credential-assignment", MOD.scan_line(line))

    def test_second_pass_can_report_a_later_plain_assignment_the_old_pattern_skipped(self):
        # Accepted: after a refused escaped-quote match the second pass resumes elsewhere. It
        # only adds a hit, and the line has a backslash.
        bs = chr(92)
        line = f'token={bs}"aaaaaaaaaaaaaaaasecret="bbbbbbbbbbbbbbbbtoken="{"Zx9" * 8}"'
        self.assertEqual(reference_hits(line), set())
        self.assertIn("credential-assignment", MOD.scan_line(line))


class CaseFolding(unittest.TestCase):
    """The old patterns ran under (?i), where [A-Za-z] also matches these four characters."""
    KELVIN, LONG_S, DOTTED_I, DOTLESS_I = "\u212a", "\u017f", "\u0130", "\u0131"

    def test_value_classes_keep_matching_case_folded_letters(self):
        self.assertEqual(MOD.scan_line("password = " + self.KELVIN + "x9Qw8Er7Ty6Ui5Op4"), ["credential-assignment"])
        self.assertEqual(MOD.scan_line('token: "ab1' + self.LONG_S + 'cdefghijklmnop"'), ["credential-assignment"])
        for c in (self.DOTTED_I, self.DOTLESS_I):
            self.assertEqual(MOD.scan_line("password = x9" + c + "Qw8Er7Ty6Ui5Op4"), reference_hits_list("password = x9" + c + "Qw8Er7Ty6Ui5Op4"))

    def test_each_tail_alone_is_case_insensitive(self):
        # The two assignment tails cover each other on a line without a backslash, so a
        # missing flag on one is invisible through scan_line; test each tail by itself.
        lines = ["password = " + self.KELVIN + "x9Qw8Er7Ty6Ui5Op4", 'token: "ab1' + self.LONG_S + 'cdefghijklmnop"']
        for i, tail in enumerate(MOD.ASSIGN_TAILS):
            for line in lines:
                with self.subTest(tail=i, line=line):
                    self.assertTrue(MOD.keyword_hit(line, MOD.ASSIGN_KEYWORD, (tail,), MOD._assign_value))
        for tail in MOD.AWS_TAILS:
            self.assertTrue(MOD.keyword_hit("aws_secret_key=" + MIXED[:39] + self.KELVIN, MOD.AWS_KEYWORD, (tail,),
                                            lambda v: v not in MOD.PLACEHOLDER_VALUES))

    def test_aws_value_and_lookahead_keep_the_old_result(self):
        self.assertIn("aws-secret-key", MOD.scan_line("aws_secret_access_key = " + MIXED[:39] + self.KELVIN))
        self.assertNotIn("aws-secret-key", MOD.scan_line("aws_secret_key=" + MIXED + self.LONG_S))
        self.assertIn("aws-secret-key", MOD.scan_line("aws_secret_key=" + MIXED))


# REFERENCE: the patterns and loop this scan replaced, frozen. The four rules that were
# reshaped are compared against them below. Do not edit.
_REF_PLACEHOLDERS = ("AKIAIOSFODNN7EXAMPLE", "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY")
_NB = r"(?<![A-Za-z0-9])"
_REF_RULES = {
    "aws-secret-key": re.compile(
        r"""(?i)aws_?secret_?(?:access_?)?key\w*["']?\s*[:=]\s*["']?([A-Za-z0-9/+=]{40})(?![A-Za-z0-9/+=])"""),
    "jwt": re.compile(_NB + r"eyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"),
    "url-credentials": re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://[^\s/:@]+:([^\s/@]{3,})@[^\s/]+"),
}
_REF_ASSIGN = re.compile(
    r"""(?ix)(?:password|passwd|secret|token|api[_-]?key)\w*["']?\s*[:=]\s*["']?
        ([A-Za-z0-9_\-+/=.]{16,})""")
_REF_PW = {"password", "pass", "passwd", "secret", "example", "changeme"}


def reference_hits_list(line):
    return ["credential-assignment"] if "credential-assignment" in reference_hits(line) else []


def reference_hits(line):
    hits = set()
    for name, rx in _REF_RULES.items():
        for m in rx.finditer(line):
            if (m.group(1) if m.groups() and name != "url-credentials" else m.group(0)) in _REF_PLACEHOLDERS:
                continue
            if name == "url-credentials":
                pw = m.group(1).lower()
                if pw in _REF_PW or re.fullmatch(r"x{3,}", pw) or re.fullmatch(r"<[A-Za-z _-]*>", pw):
                    continue
            hits.add(name)
            break
    for m in _REF_ASSIGN.finditer(line):
        v = m.group(1)
        if v not in _REF_PLACEHOLDERS and re.search(r"[A-Za-z]", v) and re.search(r"\d", v):
            hits.add("credential-assignment")
            break
    return hits


class DifferentialAgainstOlderPatterns(unittest.TestCase):
    """Nothing the old patterns hit may stop being hit; new hits all have a backslash in the line.

    The one known class of new hit without escaped quotes around the value: after a refused
    escaped-quote match the second pass resumes at a different place and can report a later
    plain assignment the old pattern skipped, e.g. a line `token=\\"aaaaaaaaaaaaaaaasecret=...`
    (see test_second_pass_can_report_a_later_plain_assignment_the_old_pattern_skipped). It only
    adds a hit and the line still has a backslash.
    """

    FRAGMENTS = [
        "password", "token", "secret", "passwd", "api_key", "api-key", "DB_", "aws_secret_key",
        "aws_secret_access_key", "AWS_SECRETKEY", "x" * 129, "Ab1" * 170, "w" * 5000,
        "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY", "AKIAIOSFODNN7EXAMPLE", MIXED, "Zx9" * 8, "Zx9",
        "_", "-", ".", " ", "  ", "=", ":", "/", "@", '"', "'", "\\", "\\\\", '\\"', "\\'", "\u00e9",
        "eyJabcdefghijk", "eyJ", SHORT_JWT, "a://", "http://", "u:", "hunter22",
        "xxxxxxxx", "<pw>", "1", "key", "ghp_",
        "\u017f", "\u212a", "\u0130", "\u0131", MIXED[:39] + "\u212a", MIXED + "\u212a", MIXED + "\u017f",
        MIXED[:39] + "\u0131", MIXED[:39] + "\u0130", "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY\u212a",
        "Zx9\u212a" * 8,
    ]

    def lines(self, seed, count):
        rnd = random.Random(seed)
        out = []
        for _ in range(count):
            out.append("".join(rnd.choice(self.FRAGMENTS) for _ in range(rnd.randint(1, 9))))
        return out

    def check(self, lines):
        for line in lines:
            old = reference_hits(line)
            new = {h for h in MOD.scan_line(line)}
            relevant = new & set(_REF_RULES) | new & {"credential-assignment"}
            self.assertTrue(old <= new, (line[:200], old, new))
            extra = relevant - old
            if extra:
                self.assertEqual(extra, {"credential-assignment"}, line[:200])
                self.assertIn(chr(92), line, line[:200])

    def test_random_lines(self):
        for seed in (20261129, 7):
            self.check(self.lines(seed, 1000))

    def test_every_pair_of_fragments(self):
        pairs = ["".join(p) for p in itertools.product(self.FRAGMENTS[:30] + ["a://u:" + "hunter22" + "@h"], repeat=2)]
        self.check(pairs)
        self.check([a + "=" + b for a in ("password", "aws_secret_key", "api-key") for b in self.FRAGMENTS])


class SharedCredentialCases(unittest.TestCase):
    """The table both scripts are tested on (credential_cases.py)."""

    def test_every_hit_is_flagged_with_its_rule(self):
        for rule, line, _ in credential_cases.HITS:
            with self.subTest(rule=rule, line=line[:40]):
                self.assertIn(rule, MOD.scan_line(line))

    def test_every_rule_has_a_row(self):
        names = {n for n, _, _ in MOD.CRED_RULES} | {MOD.ASSIGN_NAME}
        self.assertEqual({r for r, _, _ in credential_cases.HITS}, names)

    def test_clean_lines_are_clean(self):
        for line in credential_cases.CLEAN:
            with self.subTest(line=line):
                self.assertEqual(MOD.scan_line(line), [])


class LongLines(unittest.TestCase):
    ADVERSARIAL = {
        "url-credentials": ["key", "a1", "a://b:", "a://b:c:", "1.2+", "a.b-"],
        "credential-assignment": ["password", "token", "api-key", "secret ", "passwd=", "password=\\\"", "secret\\",
                                  "password" + chr(92) * 50, "password=" + chr(92) * 50 + '"', "token:" + chr(92) * 3 + '"'],
        "aws-secret-key": ["aws_secret_key", "aws_secretkey", "AWS_SECRET_ACCESS_KEY_", "aws_secret_key_x1 ",
                           "secretpassword", "token_", "api-key", "api-keyapi-key="],
        "jwt": ["eyJ_", "eyJ-", "eyJabcdefghijk.eyJ", "eyJabcdefghijk_"],
        "bearer-token": ["authorization: bearer ", "authorization:", "authorization: bearer a"],
        "openai-key": ["sk-", "sk-proj-", "sk-a"],
        "github-token": ["ghp_", "github_pat_", "ghp_a-"],
        "private-key": ["-----BEGIN A", "-----BEGIN "],
        "npm-token": ["npm_", "npm_a-"],
        "slack-webhook": ["https://hooks.slack.com/services/T", "https://hooks.slack.com/services/TA/BA/"],
    }

    # Every scan below runs in a child process (scan_timing), so a quadratic slip fails the test
    # after scan_timing.TIMEOUT seconds instead of hanging the suite. The loops have no subTest
    # on purpose: the first slip stops the test.

    def scan(self, line, repeats=1):
        return scan_timing.scan_child(self, SCRIPT, "scan_line", line, repeats)

    def test_adversarial_lines_scan_in_linear_time(self):
        for rule, units in self.ADVERSARIAL.items():
            for unit in units:
                line = (unit * (400_000 // len(unit) + 1))[:400_000]
                _, took = self.scan(line)
                self.assertLess(took, LIMIT, (rule, unit))

    def test_every_adversarial_unit_is_fast(self):
        for units in self.ADVERSARIAL.values():
            for unit in units:
                line = (unit * (200_000 // len(unit) + 1))[:200_000]
                _, took = self.scan(line)
                self.assertLess(took, LIMIT, unit)

    def test_time_grows_linearly_not_quadratically(self):
        # Compare two sizes, 8x apart: linear is about 8x, quadratic about 64x. Each time is the
        # best of three runs, and the small time is floored, so noise on a fast run cannot
        # trip it; the ratio limit is three times linear. The absolute limit still applies.
        for unit in GROWTH_UNITS:
            check_growth(self, child_measure(self), unit)

    def test_a_small_quadratic_would_be_caught(self):
        # The growth check itself, on the real scan plus a quadratic term whose constant is
        # small (it cannot reach the old one-second floor) but which costs about eight times
        # the scan's own time at 800,000 characters. Sized from this machine's speed, so the
        # ratio is about 36 against the limit of 24 on a fast or a slow machine alike.
        unit, n = "ab", 800_000
        big = (unit * (n // len(unit) + 1))[:n]
        scan_time = best_of_n(MOD.scan_line, big, 2)
        count_time = best_of_n(lambda l: [l.count("a") for _ in range(20)], big, 2) / 20
        step = max(1, int(n * n * (count_time / n) / (2 * 8 * scan_time)))

        def with_quadratic_term(line):
            MOD.scan_line(line)
            return sum(line.count("a", 0, i) for i in range(0, len(line), step))

        def measure(line):
            return best_of_n(with_quadratic_term, line, 2)

        with self.assertRaises(AssertionError):
            check_growth(self, measure, unit, sizes=(100_000, n))

    def test_backslash_runs_scan_in_linear_time(self):
        bs = chr(92)
        for head in ("password", "password=", "password" + bs, "token: ", "x=", ""):
            for tail in ('"', "", "x", bs):
                _, took = self.scan(head + bs * 400_000 + tail)
                self.assertLess(took, LIMIT, (head, tail))
        # A run of keywords each followed by a long run of backslashes.
        _, took = self.scan(("password" + bs * 5_000) * 80)
        self.assertLess(took, LIMIT)
        # A credential after a very long run of backslashes is still found.
        hits, took = self.scan(f"password = {bs * 400_000}\"{'Zx9' * 8}\"")
        self.assertEqual(hits, ["credential-assignment"])
        self.assertLess(took, LIMIT)

    def test_two_megabyte_line_finds_a_credential_anywhere(self):
        filler = "lorem ipsum dolor sit amet. " * 80_000  # about 2.2 MB, no keyword
        cred = FAKE_GH
        for position in (0, len(filler) // 2, len(filler)):
            line = filler[:position] + " " + cred + " " + filler[position:]
            hits, took = self.scan(line)
            self.assertEqual(hits, ["github-token"], position)
            self.assertLess(took, LIMIT)

    def test_two_megabyte_line_with_each_pattern_family_at_the_end(self):
        filler = "lorem ipsum dolor sit amet. " * 80_000
        tails = {
            "credential-assignment": " " + FAKE_ASSIGN,
            "url-credentials": " " + URL,
            "jwt": " " + JWT,
            "aws-secret-key": " aws_secret_access_key = " + MIXED,
        }
        for rule, tail in tails.items():
            hits, took = self.scan(filler + tail)
            self.assertIn(rule, hits)
            self.assertLess(took, LIMIT)


class RulesText(unittest.TestCase):
    def test_rules_text_describes_the_escaped_form(self):
        self.assertIn("backslash-escaped", MOD.ASSIGN_REASON)
        self.assertNotIn("128", MOD.ASSIGN_REASON)


class ModuleShape(unittest.TestCase):
    def test_its_only_import_is_re(self):
        import ast
        tree = ast.parse(pathlib.Path(SCRIPT).read_text())
        imported = [a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names]
        imported += [n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)]
        self.assertEqual(imported, ["re"])

    def test_rule_lines_are_the_rules_in_order_then_the_assignment_rule(self):
        lines = MOD.rule_lines()
        self.assertEqual(len(lines), len(MOD.CRED_RULES) + 1)
        self.assertEqual(lines[:-1], [f"{n}: {r}" for n, _, r in MOD.CRED_RULES])
        self.assertEqual(lines[-1], f"{MOD.ASSIGN_NAME}: {MOD.ASSIGN_REASON}")


if __name__ == "__main__":
    unittest.main()
