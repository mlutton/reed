"""Run the copied lint command with Git and the pinned Ruff."""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import testenv

ROOT = Path(__file__).resolve().parents[1]
SHARED = "ruff-shared.toml"
LOCAL = "ruff.toml"
LIST = "ruff-known-breaks.txt"
CLEAN = '"""A module."""\n'
BREAK = "value = 1\n"
EXTEND = 'extend = "ruff-shared.toml"\n'
BAN = EXTEND + '[lint.flake8-tidy-imports.banned-api]\n"math" = {msg = "Example ban"}\n'
SHELL = CLEAN + "import subprocess\nsubprocess.run('echo', shell=True)\n"


class LintCommand(unittest.TestCase):
    def setUp(self):
        script = ROOT / "shared/check_lint.py"
        self.assertTrue(script.is_file())
        self.assertTrue((ROOT / SHARED).is_file())
        self.env = testenv.env()
        ruff = self.env.get("RUFF", shutil.which("ruff"))
        self.assertTrue(ruff and Path(ruff).is_file(), "install the pinned Ruff or set RUFF")
        self.env["RUFF"] = str(Path(ruff).absolute())
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.outside = Path(tmp.name).resolve()
        self.repo = self.outside / "repo"
        self.repo.mkdir()
        self.script = self.outside / script.name
        shutil.copyfile(script, self.script)
        shutil.copyfile(ROOT / SHARED, self.repo / SHARED)
        self.git("init", "-q", "--template=")
        self.put("clean.py", CLEAN)

    def git(self, *args):
        done = subprocess.run(["git", *args], cwd=self.repo, env=self.env, capture_output=True,
                              text=True, timeout=20)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.strip()

    def put(self, name, source):
        path = self.repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")
        return path

    def base(self):
        # The stand-in needs history, but a caller's Git identity must not enter it.
        self.git("add", ".")
        self.git("-c", "user.name=Fixture", "-c", "user.email=fixture",
                 "-c", "commit.gpgsign=false", "commit", "-qm", "Base")
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")

    def snapshot(self):
        state = {}
        for folder, dirs, files in os.walk(self.repo):
            if folder == str(self.repo) and ".git" in dirs:
                dirs.remove(".git")
            for name in files:
                path = Path(folder) / name
                if path.is_symlink():
                    state[path] = os.readlink(path)
                elif path.stat().st_mode & 0o400:
                    state[path] = path.read_bytes()
                else:
                    state[path] = path.stat().st_mode
        return state

    def run_lint(self, *args, cwd=None, env=None):
        return subprocess.run([sys.executable, "-B", str(self.script), *args],
                              env=self.env | (env or {}), cwd=cwd or self.repo,
                              capture_output=True, text=True, timeout=30)

    def answer(self, code, *args, cwd=None, env=None, writes=False):
        before = self.snapshot()
        done = self.run_lint(*args, cwd=cwd, env=env)
        if not writes:
            self.assertEqual(self.snapshot(), before)
        self.assertEqual(done.returncode, code, done.stdout + done.stderr)
        if code in (2, 3):
            self.assertEqual(len(done.stderr.splitlines()), 1, done.stderr)
            self.assertIn("could not run" if code == 2 else "lint was not run because", done.stderr)
            self.assertNotIn("Traceback", done.stderr)
            self.assertEqual(done.stdout, "")
        else:
            self.assertEqual(done.stderr, "")
        return done

    def test_clean_tree_and_write_with_nothing_to_list(self):
        self.assertEqual(self.answer(0).stdout, "ruff: passed: 1 files, 0 listed breaks\n")
        self.assertEqual(self.answer(0, "--write").stdout, "ruff: nothing to list\n")
        prior = self.put("prior.txt", "# previous list\n")
        (self.repo / LIST).symlink_to(prior.name)
        self.assertEqual(self.answer(0, "--write", writes=True).stdout,
                         "ruff: wrote 0 listed breaks to ruff-known-breaks.txt\n")
        self.assertFalse((self.repo / LIST).is_symlink())
        self.assertEqual(prior.read_text(), "# previous list\n")

    def test_file_selection_and_shared_findings(self):
        self.put("deleted.py", BREAK)
        self.base()
        (self.repo / "deleted.py").unlink()
        self.put(".gitignore", "ignored.py\n")
        self.put("ignored.py", BREAK)
        (self.repo / "link.py").symlink_to("ignored.py")
        # Git lists an untracked repository inside the tree as a folder.
        self.put("nested/inner.py", BREAK)
        self.git("init", "-q", "--template=", "nested")
        self.put("sub/file.py", BREAK)
        self.put("@x.py", BREAK)
        self.put("-x.py", BREAK)
        self.put("stub.pyi", SHELL)
        self.put("script", "#!/usr/bin/env python3\n" + BREAK)
        root = self.answer(1)
        self.assertEqual(len(root.stdout.splitlines()), 5, root.stdout)
        for name in ("sub/file.py", "@x.py", "-x.py", "script"):
            self.assertRegex(root.stdout, rf"(?m)^ruff: {name}:1:1: D100 .+$")
        self.assertRegex(root.stdout, r"(?m)^ruff: stub\.pyi:3:\d+: S602 .+$")
        self.assertEqual(self.answer(1, cwd=self.repo / "sub").stdout, root.stdout)

    def test_local_settings_cannot_turn_off_shared_rules(self):
        self.put("missing.py", BREAK)
        self.put("calls.py", SHELL + "helper('echo', shell=True)\nimport os\nos.system('echo')\n")
        for settings in (
            '[lint]\nselect = ["TID251"]\n',
            '[lint]\nignore = ["D100", "S602", "S604", "S605"]\n',
            '[lint.per-file-ignores]\n"*.py" = ["D100", "S602", "S604", "S605"]\n',
            'exclude = ["*.py"]\nforce-exclude = true\n',
        ):
            with self.subTest(settings=settings):
                self.put(LOCAL, EXTEND + settings)
                output = self.answer(1).stdout
                self.assertEqual(len(output.splitlines()), 4, output)
                for code in ("D100", "S602", "S604", "S605"):
                    self.assertIn(f": {code} ", output)

    def test_modules_of_a_private_package_get_no_missing_docstring_finding(self):
        """Pins the gap the README states; Ruff decides it."""
        self.put("_pkg/__init__.py", CLEAN)
        self.put("_pkg/mod.py", BREAK)
        self.assertEqual(self.answer(0).stdout, "ruff: passed: 3 files, 0 listed breaks\n")

    def test_local_ban_and_fix_options(self):
        self.put("clean.py", CLEAN + "import math\n")
        for option in ("", "fix = true\n", "fix-only = true\n"):
            with self.subTest(option=option):
                self.put(LOCAL, option + BAN.replace("[lint.flake8", '[lint]\nextend-select = ["F401"]\n[lint.flake8'))
                output = self.answer(1).stdout
                self.assertIn("TID251", output)
                self.assertIn("F401", output)
        self.put(LOCAL, BAN.replace("[lint.flake8", '[lint]\nignore = ["TID251"]\n[lint.flake8'))
        self.answer(0)

    def test_environment_overrides_do_not_change_the_run(self):
        output = self.repo / "redirected.json"
        (self.repo / "sub").mkdir()
        ruff = os.path.relpath(self.env["RUFF"], self.repo / "sub")
        done = self.answer(0, cwd=self.repo / "sub", env={
            "GIT_DIR": str(self.outside / "wrong.git"), "GIT_WORK_TREE": str(self.outside),
            "RUFF": ruff, "RUFF_OUTPUT_FILE": str(output), "RUFF_OUTPUT_FORMAT": "text",
        })
        self.assertEqual(done.stdout, "ruff: passed: 1 files, 0 listed breaks\n")
        self.assertFalse(output.exists())

    def test_newly_switched_on_rule_and_detected_rename(self):
        self.put("old.py", CLEAN + "import math\n")
        self.base()
        self.git("mv", "old.py", "new name.py")
        self.assertTrue(self.git("diff", "--name-status", "-M", "HEAD").startswith("R100"))
        self.put(LOCAL, BAN)
        self.assertEqual(self.answer(0, "--write", writes=True).stdout,
                         "ruff: wrote 1 listed breaks to ruff-known-breaks.txt\n")
        self.assertIn("1 TID251 new name.py\n", (self.repo / LIST).read_text())
        self.assertEqual(self.answer(0).stdout, "ruff: passed: 2 files, 1 listed breaks\n")
        self.put("new name.py", CLEAN)
        self.assertEqual(self.answer(1).stdout, "ruff: new name.py TID251: the list says 1, the file has 0\n")

    def test_listed_count_above_base_including_new_files(self):
        self.put("old.py", CLEAN)
        self.base()
        self.put("old.py", BREAK)
        self.put("new.py", BREAK)
        self.put(LIST, "1 D100 old.py\n1 D100 new.py\n")
        self.assertEqual(self.answer(1).stdout,
                         "ruff: new.py D100: listed 1, the base has 0\n"
                         "ruff: old.py D100: listed 1, the base has 0\n")

    def test_unreadable_base_source_has_no_breaks(self):
        (self.repo / "bad.py").write_bytes(b"\xff\n")
        self.base()
        self.put("bad.py", BREAK)
        self.put(LIST, "1 D100 bad.py\n")
        self.assertEqual(self.answer(1).stdout, "ruff: bad.py D100: listed 1, the base has 0\n")

    def test_syntax_errors_are_reported_and_never_written(self):
        self.put("broken.py", "def (:\n")
        self.put(LIST, "# keep this\n")
        plain = self.answer(1).stdout
        self.assertGreater(len(plain.splitlines()), 1)
        for line in plain.splitlines():
            self.assertRegex(line, r"^ruff: broken\.py:\d+:\d+: invalid-syntax .+$")
        self.assertEqual(self.answer(1, "--write").stdout, plain)

    def test_list_refusals(self):
        for line, reason in (
            ("1 invalid-syntax clean.py\n", "line 1"),
            ("0 D100 clean.py\n", "line 1"),
            ("bad\n", "line 1"),
            ("9" * 5000 + " D100 clean.py\n", "line 1"),
            ("1 D100 clean.py\n1 D100 clean.py\n", "line 2"),
            ("1 D100 clean.py\n", "merge base"),
        ):
            with self.subTest(line=line):
                self.put(LIST, line)
                self.assertIn(reason, self.answer(2).stderr)

    def test_a_file_that_is_not_utf8_is_named_in_the_refusal(self):
        for name in (LIST, LOCAL):
            with self.subTest(name=name):
                (self.repo / name).write_bytes(b"\xff\n")
                self.assertIn(name, self.answer(2).stderr)
                (self.repo / name).unlink()

    def test_ruff_is_found_on_path(self):
        folder = self.outside / "bin"
        folder.mkdir()
        (folder / "ruff").symlink_to(self.env.pop("RUFF"))
        self.env["PATH"] = str(folder) + os.pathsep + self.env["PATH"]
        self.assertEqual(self.answer(0).stdout, "ruff: passed: 1 files, 0 listed breaks\n")

    def test_a_module_that_fails_to_import_refuses(self):
        (self.outside / "tomllib.py").write_text("raise ImportError('planted')\n")
        self.assertIn("ImportError", self.answer(2, env={"PYTHONPATH": str(self.outside)}).stderr)

    def test_settings_and_tool_refusals(self):
        shared = self.repo / SHARED
        source = shared.read_text()
        shared.unlink()
        self.assertIn(SHARED, self.answer(2).stderr)
        self.put(SHARED, source.replace("==0.14.10", "==0.0.0"))
        self.assertIn("0.0.0", self.answer(2).stderr)
        self.put(SHARED, source)
        (self.repo / LOCAL).symlink_to("gone.toml")
        self.assertIn(LOCAL, self.answer(2).stderr)
        (self.repo / LOCAL).unlink()
        self.put(LOCAL, "[lint]\n")
        self.assertIn("extend", self.answer(2).stderr)
        self.put(LOCAL, EXTEND + "unknown-setting = true\n")
        self.assertIn("Ruff", self.answer(2).stderr)
        (self.repo / LOCAL).unlink()
        self.assertIn("missing-ruff", self.answer(2, env={"RUFF": "./missing-ruff"}).stderr)

    def test_file_and_root_refusals(self):
        self.assertIn("work tree root", self.answer(2, cwd=self.outside).stderr)
        path = self.repo / "clean.py"
        path.unlink()
        self.assertIn("Python files", self.answer(2).stderr)
        path.write_bytes(b"\xff\n")
        self.assertIn("clean.py", self.answer(2).stderr)
        self.put("clean.py", CLEAN)
        for name in ("unreadable.py", "unreadable"):
            with self.subTest(name=name):
                path = self.put(name, BREAK)
                path.chmod(0)
                try:
                    self.assertIn(name, self.answer(2).stderr)
                finally:
                    path.unlink()

    def test_ruff_failed_or_unreadable(self):
        stub = self.outside / "ruff-stub"
        for command, reason in (
            ("exit 7", "exit 7"),
            ("printf 'warning: Failed to lint clean.py\\n' >&2; printf '[]'", "Failed to lint"),
            ("printf 'bad json'", "JSON findings"),
            ("printf '[]'; exit 1", "JSON findings"),
        ):
            with self.subTest(command=command):
                stub.write_text("#!/bin/sh\n" + command + "\n")
                stub.chmod(0o700)
                self.assertIn(reason, self.answer(2, env={"RUFF": str(stub)}).stderr)

    def test_the_guard_own_error_refuses(self):
        startup = self.outside / "sitecustomize.py"
        startup.write_text(
            "import json\n"
            "def broken(*args, **kwargs):\n"
            "    raise RecursionError\n"
            "json.loads = broken\n"
        )
        self.assertIn("RecursionError", self.answer(2, env={"PYTHONPATH": str(self.outside)}).stderr)

    def test_unknown_argument(self):
        self.assertIn("usage:", self.answer(3, "--unknown").stderr)

    def test_skip_folders_for_shared_rules(self):
        self.put("data/missing.py", BREAK)
        self.put("a/b/calls.py", SHELL)
        args = ("--skip", "data/", "--skip", "a/b/")
        self.assertEqual(self.answer(0, *args, cwd=self.repo / "data").stdout,
                         "ruff: passed: 1 files, 0 listed breaks\n")
        self.put("database.py", BREAK)
        self.put("a/bc/calls.py", SHELL)
        output = self.answer(1, *args).stdout.splitlines()
        self.assertEqual(len(output), 2, output)
        self.assertRegex(output[0], r"^ruff: a/bc/calls\.py:3:\d+: S602 ")
        self.assertRegex(output[1], r"^ruff: database\.py:1:1: D100 ")

    def test_skip_is_literal(self):
        self.put("*/missing.py", BREAK)
        self.put("data/missing.py", BREAK)
        output = self.answer(1, "--skip", "*/", "--skip", "missing/").stdout.splitlines()
        self.assertEqual(len(output), 1, output)
        self.assertRegex(output[0], r"^ruff: data/missing\.py:1:1: D100 ")

    def test_skip_is_case_sensitive_when_git_ignores_case(self):
        self.git("config", "core.ignorecase", "true")
        self.put("DATA/missing.py", BREAK)
        output = self.answer(1, "--skip", "data/").stdout.splitlines()
        self.assertEqual(len(output), 1, output)
        self.assertRegex(output[0], r"^ruff: DATA/missing\.py:1:1: D100 ")

    def test_skip_leaves_a_stale_known_break(self):
        self.put("data/old.py", BREAK)
        self.base()
        self.put(LIST, "1 D100 data/old.py\n")
        self.assertIn("ruff: data/old.py D100: the list says 1, the file has 0\n",
                      self.answer(1, "--skip", "data/").stdout)

    def test_skipped_base_file_contributes_no_breaks_after_a_rename(self):
        self.put("data/old.py", BREAK)
        self.put("data/base_only.py", "value = 2\n")
        self.base()
        self.git("mv", "data/old.py", "old.py")
        (self.repo / "data/base_only.py").unlink()
        # A skipped blob need not be available to export.
        blob = self.git("rev-parse", "HEAD:data/base_only.py")
        (self.repo / ".git" / "objects" / blob[:2] / blob[2:]).unlink()
        self.put(LIST, "1 D100 old.py\n")
        self.assertEqual(self.answer(1, "--skip", "data/").stdout,
                         "ruff: old.py D100: listed 1, the base has 0\n")

    def test_write_with_skip_records_only_linted_files(self):
        self.put("data/missing.py", BREAK)
        self.put("outside.py", BREAK)
        self.put(LIST, "1 D100 data/missing.py\n")
        self.assertEqual(self.answer(0, "--skip", "data/", "--write", writes=True).stdout,
                         "ruff: wrote 1 listed breaks to ruff-known-breaks.txt\n")
        self.assertEqual((self.repo / LIST).read_text(),
                         "# Known lint breaks by count, rule and repository-relative path.\n"
                         "1 D100 outside.py\n")

    def test_refused_skip_leaves_the_list_unchanged(self):
        self.put("outside.py", BREAK)
        self.put(LIST, "# keep this\n")
        self.assertIn("--skip FOLDER", self.answer(3, "--write", "--skip", "../data/").stderr)

    def test_skipped_unreadable_and_undecodable_files(self):
        self.put("outside.py", BREAK)
        self.put(LIST, "1 D100 outside.py\n")
        self.base()
        self.put("data/unreadable.py", BREAK).chmod(0)
        self.put("data/bad.py", "").write_bytes(b"\xff\n")
        self.assertEqual(self.answer(0, "--skip", "data/").stdout,
                         "ruff: passed: 2 files, 1 listed breaks\n")

    def test_every_python_file_skipped(self):
        (self.repo / "clean.py").unlink()
        self.put("data/clean.py", CLEAN)
        self.assertIn("Python files in the Git work tree outside the skipped folders",
                      self.answer(2, "--skip", "data/").stderr)

    def test_noqa_exceptions(self):
        self.put("line.py", SHELL.replace("shell=True)", "shell=True)  # noqa: S602"))
        self.put("ruff.py", "# ruff: noqa\n" + SHELL)
        self.put("flake8.py", "# flake8: noqa\n" + SHELL)
        self.assertEqual(self.answer(0).stdout, "ruff: passed: 4 files, 0 listed breaks\n")
