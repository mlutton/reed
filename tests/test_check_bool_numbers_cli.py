"""Run the copied whole-number check in stand-in Git work trees."""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import testenv

SHARED = Path(__file__).resolve().parents[1] / "shared"
BREAK = b"isinstance(x, int)\n"
ENDING = ": int test lets True and False through: no bool test of the same value"
REFUSAL = "bools: could not run: "
USAGE = "bools: usage: python3 <path> [--skip FOLDER]...; bools was not run because "


def snapshot(folder):
    """Capture readable file contents and entry types without following links."""
    entries = {}
    for path in folder.rglob("*"):
        if path.is_symlink():
            entries[path] = path.readlink()
        elif path.is_dir():
            entries[path] = None
        else:
            try:
                entries[path] = path.read_bytes()
            except PermissionError:
                entries[path] = None
    return entries


class BoolNumbersCLI(unittest.TestCase):
    def setUp(self):
        self.assertTrue((SHARED / "check_bool_numbers.py").is_file())
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.top = Path(tmp.name)
        self.root = self.top / "tree"
        self.scripts = self.top / "scripts"
        self.bin = self.top / "bin"
        for folder in (self.root, self.scripts, self.bin):
            folder.mkdir()
        self.script = self.scripts / "check_bool_numbers.py"
        self.sibling = self.scripts / "check_lint.py"
        for script in (self.script, self.sibling):
            shutil.copyfile(SHARED / script.name, script)
        self.env = testenv.env()
        self.env.pop("RUFF", None)
        git = shutil.which("git", path=self.env["PATH"])
        self.assertIsNotNone(git)
        (self.bin / "git").symlink_to(git)
        self.env["PATH"] = str(self.bin)
        self.git("init", "-q", "--template=")

    def git(self, *args, folder=None):
        done = subprocess.run(["git", *args], cwd=folder or self.root, env=self.env,
                              capture_output=True, text=True, timeout=20)
        self.assertEqual(done.returncode, 0, done.stderr)

    def put(self, name, raw=BREAK):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        return path

    def run_check(self, *args, folder=None, env=None):
        before = snapshot(self.top)
        done = subprocess.run([sys.executable, "-B", str(self.script), *args], cwd=folder or self.root,
                              env=self.env | (env or {}), capture_output=True, text=True, timeout=20)
        after = snapshot(self.top)
        self.assertTrue(before == after, "the check changed a stand-in entry")
        self.assertFalse(any(path.name == "__pycache__" for path in after))
        return done

    def assert_result(self, done, code, *lines):
        self.assertEqual(done.returncode, code, (done.stdout, done.stderr))
        self.assertEqual(done.stdout.splitlines(), list(lines))
        self.assertEqual(done.stderr, "")

    def assert_refusal(self, done, reason, code=2):
        self.assertEqual(done.returncode, code, (done.stdout, done.stderr))
        self.assertEqual(done.stdout, "")
        self.assertEqual(len(done.stderr.splitlines()), 1, done.stderr)
        self.assertTrue(done.stderr.startswith(REFUSAL if code == 2 else USAGE), done.stderr)
        self.assertIn(reason, done.stderr)
        self.assertNotIn("Traceback", done.stderr)

    def test_file_selection_without_ruff_or_settings(self):
        self.put("tracked.py")
        self.put("deleted.py")
        self.git("add", "tracked.py", "deleted.py")
        (self.root / "deleted.py").unlink()
        self.put(".gitignore", b"ignored.py\ntracked.py\n")
        for name in ("ignored.py", "untracked.py", "tests/test_sample.py", "stub.pyi", "other.pyw", "other.PY"):
            self.put(name)
        self.put("command", b"#!/usr/bin/env python3\n" + BREAK)
        self.put("runner", b"#!/usr/bin/env -S uv run\n" + BREAK)
        (self.root / "link.py").symlink_to("tracked.py")
        nested = self.put("nested/nested.py").parent
        self.git("init", "-q", "--template=", folder=nested)
        self.assert_result(self.run_check(), 1, "bools: command:2:1" + ENDING,
                           *("bools: " + name + ":1:1" + ENDING for name in
                             ("stub.pyi", "tests/test_sample.py", "tracked.py", "untracked.py")))

    @unittest.skipUnless(os.geteuid() != 0, "root can read mode-zero entries")
    def test_git_does_not_list_an_unreadable_untracked_folder(self):
        hidden = self.put("hidden/fail.py").parent
        self.addCleanup(hidden.chmod, 0o700)
        hidden.chmod(0)
        self.put("ok.py", b"pass\n")
        self.assert_result(self.run_check(), 0, "bools: passed: 1 files")

    def test_skip_filters_before_opening_and_uses_root_relative_literal_prefixes(self):
        self.put("data/fail.py")
        self.put("data/not\none.py")
        unreadable = self.put("data/unreadable.py")
        unreadable.chmod(0)
        self.addCleanup(unreadable.chmod, 0o600)
        sub = self.put("a/b/bad.py", b"def (:\n").parent
        outside = self.put("database.py")
        args = ("--skip", "data/", "--skip", "a/b/")
        self.assert_result(self.run_check(*args), 1, "bools: database.py:1:1" + ENDING)
        self.assert_result(self.run_check(*args, folder=sub), 1, "bools: database.py:1:1" + ENDING)
        unreadable.chmod(0o600)
        self.assert_refusal(self.run_check(), "selected file name")
        self.assert_refusal(self.run_check(folder=sub), "selected file name")
        outside.write_bytes(b"pass\n")
        self.assert_result(self.run_check(*args), 0, "bools: passed: 1 files")
        outside.unlink()
        self.assert_refusal(self.run_check(*args), "outside the skipped folders")

    def test_skip_accepts_no_match_and_treats_star_literally(self):
        self.put("data/a.py")
        self.put("d*/a.py")
        self.assert_result(self.run_check("--skip", "missing/", "--skip", "d*/"), 1, "bools: data/a.py:1:1" + ENDING)

    def test_usage_refuses_before_judging_files(self):
        self.put("bad.py", b"def (:\n")
        for args in (("--skip",), ("--write",), ("--other",), *(("--skip", folder) for folder in
                     ("data", "/data/", "", "a//b/", "./a/", "a/../b/", " data/", "data/ "))):
            with self.subTest(args=args):
                self.assert_refusal(self.run_check(*args), "unsupported" if args[0] != "--skip" else "folder", code=3)

    def test_git_environment_does_not_redirect_the_check(self):
        elsewhere = self.top / "elsewhere"
        elsewhere.mkdir()
        self.git("init", "-q", "--template=", folder=elsewhere)
        self.put("break.py")
        self.assert_result(self.run_check(env={"GIT_DIR": str(elsewhere / ".git"),
                                              "GIT_WORK_TREE": str(elsewhere)}),
                           1, "bools: break.py:1:1" + ENDING)

    def test_selected_names_must_fit_one_utf8_line(self):
        for name in ("line\nbreak.py", "line\rbreak.py", "line\fbreak.py", "line\u2028break.py",
                     os.fsdecode(b"bad\xff.py")):
            with self.subTest(name=name):
                path = self.put(name)
                self.assert_refusal(self.run_check(), "selected file name")
                path.unlink()

    def test_warnings_are_silent_and_the_file_is_judged(self):
        self.put("warning.py", b"'\\q'\n" + BREAK)
        self.assert_result(self.run_check(), 1, "bools: warning.py:2:1" + ENDING)

    def test_unparseable_or_non_utf8_source_refuses_even_with_a_break(self):
        self.put("a_break.py")
        for raw in (b"def (:\n", b"# \xff\n"):
            with self.subTest(raw=raw):
                self.put("z_bad.py", raw)
                self.assert_refusal(self.run_check(), "z_bad.py")

    @unittest.skipUnless(os.geteuid() != 0, "root can read mode-zero entries")
    def test_unreadable_source_refuses_even_with_a_break(self):
        self.put("a_break.py")
        blocked = self.put("z_unreadable.py")
        self.addCleanup(blocked.chmod, 0o600)
        blocked.chmod(0)
        self.assert_refusal(self.run_check(), "z_unreadable.py")

    def test_missing_python_and_missing_work_tree(self):
        self.assert_refusal(self.run_check(), "cannot find any Python files")
        self.assert_refusal(self.run_check(folder=self.scripts), "cannot establish a work tree root with Git")

    def test_broken_sibling_refuses_before_usage(self):
        original = self.sibling.read_bytes()
        for raw, reason in (
            (None, "check_lint.py"),
            (b"raise ValueError('first\\nsecond')\n", "first second"),
            (b"raise SystemExit(3)\n", "check_lint.py"),
            (original + b"\ndel python_files\n", "python_files"),
        ):
            with self.subTest(reason=reason):
                if raw is None:
                    self.sibling.unlink()
                else:
                    self.sibling.write_bytes(raw)
                self.assert_refusal(self.run_check("--bad"), reason)

    def test_sibling_output_is_suppressed_and_no_cache_is_written(self):
        self.put("ok.py", b"pass\n")
        original = self.sibling.read_bytes()
        self.sibling.write_bytes(original + b"\nprint('load out')\nprint('load err', file=sys.stderr)\n")
        self.assert_result(self.run_check(), 0, "bools: passed: 1 files")

    def test_internal_errors_refuse_in_one_line(self):
        self.put("ok.py", b"pass\n")
        original = self.script.read_bytes()
        entry = b'\nif __name__ == "__main__":'
        for error in ("RecursionError", "MemoryError"):
            with self.subTest(error=error):
                planted = f"\ndef source_breaks(source): raise {error}\n".encode()
                self.script.write_bytes(original.replace(entry, planted + entry))
                self.assert_refusal(self.run_check(), f"internal {error}")
