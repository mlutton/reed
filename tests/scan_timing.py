"""Time a scan of one long line in a child process, so a slow scan fails the test.

A scan that slips into quadratic time on a 400,000-character line takes minutes. Run in the
test's own process it would hang the whole suite; run here it is killed after TIMEOUT
seconds and the test fails.
"""

import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import testenv  # noqa: E402

TIMEOUT = 20  # a little over the 15 s limit of the tests, which covers the child's start-up

CHILD = r"""
import importlib.machinery, importlib.util, json, sys, time
sys.dont_write_bytecode = True
script, name, fn, repeats = sys.argv[1:5]
loader = importlib.machinery.SourceFileLoader(name, script)
mod = importlib.util.module_from_spec(importlib.util.spec_from_loader(name, loader))
_dwb, sys.dont_write_bytecode = sys.dont_write_bytecode, True
try:
    loader.exec_module(mod)
finally:
    sys.dont_write_bytecode = _dwb
line = sys.stdin.read()
best, out = None, None
for _ in range(int(repeats)):
    t = time.monotonic()
    out = getattr(mod, fn)(line)
    took = time.monotonic() - t
    best = took if best is None else min(best, took)
print(json.dumps({"took": best, "out": out}))
"""


def scan_child(test, script, fn, line, repeats=1, timeout=TIMEOUT):
    """Return (result, best time) of `fn` from `script` on `line`; fail `test` on a timeout."""
    try:
        r = subprocess.run([sys.executable, "-c", CHILD, script, "scan_timing_target", fn, str(repeats)],
                           input=line, capture_output=True, text=True, timeout=timeout, env=testenv.env())
    except subprocess.TimeoutExpired:
        test.fail(f"{fn} took more than {timeout} s on a line of {len(line)} characters "
                  f"({line[:24]!r}...): it is not linear")
    if r.returncode != 0:
        test.fail(f"the timing child failed: {r.stderr[-300:]}")
    data = json.loads(r.stdout)
    return data["out"], data["took"]
