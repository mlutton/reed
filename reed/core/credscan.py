"""The credential scan: text in, rule names out.

It holds the patterns and the code that applies them, nothing else, and its only
import is `re`. It reads no file and prints nothing: the caller hands it text.

The rule: the credential rules only widen. A line that matched before still
matches; a documented placeholder value is the one exception, and it is named in
PLACEHOLDER_VALUES and PLACEHOLDER_PASSWORDS. A hit is a rule's name, never the
matched text.

Interface.

  scan_line(line)       names of the rules that match one line
  shown(path)           a path for a message, withheld when its name is a hit
  safe_text(text)       a tool's text minus any line that is a hit
  added_lines(diff)     (line number, text) of each added line of a -U0 diff in bytes
  utf16_text(blob)      the blob as UTF-16 text when it looks like it, else None
  rule_lines()          one `name: reason` line for each rule
  CRED_RULES, ASSIGN_NAME, ASSIGN_REASON
                        the rule table

It needs Python 3.11 or later (atomic groups and possessive quantifiers): on an
older Python the patterns do not compile and the import raises.
"""

import re

NB = r"(?<![A-Za-z0-9])"   # not preceded by a letter or digit
NA = r"(?![A-Za-z0-9])"    # not followed by a letter or digit

# Every rule must take time linear in the line length, and nothing that
# matched before may stop matching. jwt and url-credentials start only at
# the start of a run of their own class (jwt also commits to the first valid
# `eyJ` in it: a later start has the same tail and fails alike). The two
# keyword-then-name rules (aws-secret-key, credential-assignment) are scanned
# in code, see keyword_hit: the tail is tried once per run of word characters.
# (name, pattern, reason). Chosen to be specific: a fixed prefix or a long
# literal, so prose and notes that merely mention tokens or passwords do not
# match.
CRED_RULES = [
    ("private-key", r"-----BEGIN [A-Z ]*PRIVATE KEY-----", "a private-key header"),
    ("pgp-private-key", r"-----BEGIN PGP " r"PRIVATE KEY BLOCK-----", "a PGP private key block"),
    ("putty-private-key", NB + r"PuTTY-User-Key-File-\d+:", "a PuTTY private key header"),
    ("aws-access-key", NB + r"(?:AKIA|ASIA)[0-9A-Z]{16}" + NA, "an AWS access key id"),
    ("aws-secret-key", None, "an AWS secret access key assignment"),  # AWS_KEYWORD and AWS_TAILS below
    ("github-token", NB + r"gh[pousr]_[A-Za-z0-9]{20,}" + NA + r"|" + NB + r"github_pat_[A-Za-z0-9_]{22,}",
     "a GitHub token"),
    ("gitlab-token", NB + r"glpat-[A-Za-z0-9_-]{20,}", "a GitLab personal access token"),
    ("anthropic-key", NB + r"sk-ant-[A-Za-z0-9_-]{20,}", "an Anthropic API key"),
    ("openai-key",
     NB + r"sk-(?:(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{32,}|(?:proj|svcacct|admin)-[A-Za-z0-9_-]{32,})",
     "an OpenAI-style API key"),
    ("stripe-key", NB + r"[sr]k_live_[A-Za-z0-9]{16,}", "a Stripe live key"),
    ("npm-token", NB + r"npm_[A-Za-z0-9]{36}" + NA, "an npm token"),
    ("huggingface-token", NB + r"hf_[A-Za-z0-9]{30,}", "a Hugging Face token"),
    ("sendgrid-key", NB + r"SG\.[A-Za-z0-9_-]{22}\.[A-Za-z0-9_-]{43}", "a SendGrid API key"),
    ("digitalocean-token", NB + r"dop_v1_[a-f0-9]{64}", "a DigitalOcean token"),
    ("google-client-secret", NB + r"GOCSPX-[A-Za-z0-9_-]{20,}", "a Google OAuth client secret"),
    ("slack-token", NB + r"xox[abeoprs]-[A-Za-z0-9-]{10,}", "a Slack token"),
    ("slack-webhook", r"https://hooks\.slack\.com/services/T[A-Z0-9]+/B[A-Z0-9]+/[A-Za-z0-9]{12,}",
     "a Slack webhook URL"),
    ("google-api-key", NB + r"AIza[0-9A-Za-z_-]{35}", "a Google API key"),
    ("google-oauth-token", NB + r"ya29\.[A-Za-z0-9_-]{20,}", "a Google OAuth access token"),
    ("jwt", r"(?<![A-Za-z0-9_-])(?>[A-Za-z0-9_-]*?(?<![A-Za-z0-9])eyJ)[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10}",
     "a JSON web token"),
    ("bearer-token",
     r"(?i)authorization\s*:\s*bearer\s+(?=[A-Za-z0-9._~+/=-]*\d)(?=[A-Za-z0-9._~+/=-]*[A-Za-z])[A-Za-z0-9._~+/=-]{20,}",
     "an Authorization Bearer header with a literal token"),
    ("url-credentials", r"(?<![A-Za-z0-9+.-])[0-9+.-]*[A-Za-z][A-Za-z0-9+.-]*://[^\s/:@]+:([^\s/@]{3,})@[^\s/]+",
     "credentials inside a URL"),
]
# aws_secret_access_key = <40 characters>: the keyword, a name tail of word characters, then this.
AWS_KEYWORD = re.compile(r"aws_?secret_?(?:access_?)?key", re.I)
AWS_TAILS = (re.compile(r"""["']?\s*[:=]\s*["']?([A-Za-z0-9/+=]{40})(?![A-Za-z0-9/+=])""", re.I),)
# password|secret|token|api_key = <literal of 16+ characters with a letter and
# a digit>. The keyword may sit inside a longer name (DB_PASSWORD, GH_TOKEN).
# The mixed-character test keeps identifiers and words
# (get_token_from_environment) and plain numbers from matching. Quotes around
# the name and the value are optional and may be backslash-escaped (any number of
# backslashes, for JSON-escaped, doubly escaped or shell-escaped text; `\\*+` is possessive,
# so a long run of backslashes is read once). Two tails are tried,
# the plain one and the escaped one, and a line hits if either does, so the
# escaped form only adds matches.
ASSIGN_KEYWORD = re.compile(r"password|passwd|secret|token|api[_-]?key", re.I)
_VALUE = r"([A-Za-z0-9_\-+/=.]{16,})"
ASSIGN_TAILS = (
    re.compile(r"""["']?\s*[:=]\s*["']?""" + _VALUE, re.I),
    re.compile(r"""(?:\\*+["'])?\s*[:=]\s*(?:\\*+["'])?""" + _VALUE, re.I),
)
WORD_RUN = re.compile(r"\w*+")
COMPILED = [(n, re.compile(p) if p else None, r) for n, p, r in CRED_RULES]
ASSIGN_NAME = "credential-assignment"
ASSIGN_REASON = ("password/secret/token/api_key (inside a longer name too) = a 16+ character "
                 "literal with a letter and a digit; quotes may be backslash-escaped (any number of backslashes)")

# Documented examples that are not secrets: a matched value that is exactly one
# never hits; a longer value that merely contains one still does.
PLACEHOLDER_VALUES = ("AKIAIOSFODNN7EXAMPLE", "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY")
PLACEHOLDER_PASSWORDS = {"password", "pass", "passwd", "secret", "example", "changeme"}


def _placeholder_password(pw):
    p = pw.lower()
    return (p in PLACEHOLDER_PASSWORDS or re.fullmatch(r"x{3,}", p) is not None
            or re.fullmatch(r"<[A-Za-z _-]*>", p) is not None)


def keyword_hit(line, keyword, tails, accept):
    """True when `keyword`, the rest of its word run, then one of `tails` matches and `accept`
    takes the captured value. The patterns are all case-insensitive, as the single patterns were.

    For one tail the result is the same as `keyword \\w* tail` searched from every start with
    finditer (the tail is `AWS_TAILS` or the first of `ASSIGN_TAILS`), in time linear in
    the line: after a keyword the tail is tried at the end of its word run, so every keyword in
    one run has the same tail result and a failed run is not tried again. After a match that
    `accept` refuses the search resumes at the match end, as finditer does.
    With several tails each is run as a full pass and the result is "any pass hits", so the
    second pass can only add hits to the first.
    """
    for tail in tails:
        pos = fail_end = 0
        while True:
            m = keyword.search(line, pos)
            if not m:
                break
            pos = m.start() + 1
            if m.end() <= fail_end:
                continue
            end = WORD_RUN.match(line, m.end()).end()
            t = tail.match(line, end)
            if not t:
                fail_end = end
                continue
            if accept(t.group(1)):
                return True
            pos = max(pos, t.end())
    return False


def _assign_value(v):
    return v not in PLACEHOLDER_VALUES and re.search(r"[A-Za-z]", v) and re.search(r"\d", v)


def scan_line(line):
    """Names of the credential rules that match one line of text."""
    hits = []
    for name, rx, _ in COMPILED:
        if rx is None:
            if keyword_hit(line, AWS_KEYWORD, AWS_TAILS, lambda v: v not in PLACEHOLDER_VALUES):
                hits.append(name)
            continue
        for m in rx.finditer(line):
            if (m.group(1) if m.groups() and name != "url-credentials" else m.group(0)) in PLACEHOLDER_VALUES:
                continue
            if name == "url-credentials" and _placeholder_password(m.group(1)):
                continue
            hits.append(name)
            break
    if keyword_hit(line, ASSIGN_KEYWORD, ASSIGN_TAILS, _assign_value):
        hits.append(ASSIGN_NAME)
    return hits


def shown(path):
    """A path for a message; withheld when its name looks like a credential."""
    return path if not scan_line(path) else "<file name withheld: it matches a credential rule>"


def safe_text(text):
    """Git's own message, minus any line that matches a credential rule."""
    return "\n".join(l if not scan_line(l) else "<line withheld: it matches a credential rule>"
                     for l in text.splitlines())


def added_lines(diff):
    """Yield (line_number, text) for each added line of a -U0 diff in bytes.

    Lines are taken by counting from the @@ headers, so a content line that
    itself starts with `++ ` or `@@` is never mistaken for a header.
    """
    lines = diff.split(b"\n")
    i = 0
    while i < len(lines):
        m = re.match(rb"@@ -\d+(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", lines[i])
        i += 1
        if not m:
            continue
        old = int(m.group(1)) if m.group(1) is not None else 1
        new = int(m.group(3)) if m.group(3) is not None else 1
        number = int(m.group(2))
        while (old > 0 or new > 0) and i < len(lines):
            line = lines[i]
            i += 1
            c = line[:1]
            if c == b"+":
                yield number, line[1:].decode("utf-8", errors="replace")
                number += 1
                new -= 1
            elif c == b"-":
                old -= 1
            elif c == b" ":
                old -= 1
                new -= 1


def utf16_text(blob):
    """The blob decoded as UTF-16 when it has a BOM or looks like UTF-16 text, else None."""
    if blob[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return blob.decode("utf-16", errors="replace")
    n = len(blob)
    if n >= 8:
        odd = blob[1::2].count(0)
        even = blob[0::2].count(0)
        half = n // 2
        if odd > 0.4 * half and even == 0:
            return blob.decode("utf-16-le", errors="replace")
        if even > 0.4 * half and odd == 0:
            return blob.decode("utf-16-be", errors="replace")
    return None


def rule_lines():
    """The `name: reason` lines of the credential rules, as `--rules` prints them."""
    return [f"{n}: {r}" for n, _, r in CRED_RULES] + [f"{ASSIGN_NAME}: {ASSIGN_REASON}"]
