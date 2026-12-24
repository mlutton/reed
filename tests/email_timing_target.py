"""The email rule on one line, as a one-argument function for `scan_timing.scan_child`."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from reed.core import privatescan  # noqa: E402

ALLOWED = ([], ["allowed.org"], ["git"])
RULE = ("email", "reason", None, ALLOWED)


def email_hit(line):
    return privatescan.line_hits(line, RULE)
