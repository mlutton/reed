"""`checks/all.sh`, run on a copy in a temporary folder that holds the script and two small test files.

Each path through the script once: a pass, a stage that fails, a stage that ran no tests, an
argument, and each way it can refuse to run.
"""

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import testenv

ROOT = Path(__file__).resolve().parents[2]
MINE = "%d.%d" % sys.version_info[:2]
CORE = "test_the_core_has_no_effects.py"
PASSING = '"""A test module."""\n' + "import unittest\n\n\nclass T(unittest.TestCase):\n    def test_it(self):\n        pass\n"
FAILING = PASSING.replace("pass\n", "self.fail('planted')\n")


class CheckCommand(unittest.TestCase):
    def setUp(self):
        self.shared = ("ruff-shared.toml", "shared/check_lint.py", "shared/check_bool_numbers.py")
        for name in self.shared:
            self.assertTrue((ROOT / name).is_file())
        caller = testenv.env()
        ruff = caller.get("RUFF", shutil.which("ruff"))
        self.assertTrue(ruff and Path(ruff).is_file(), "install the pinned Ruff or set RUFF")
        self.env = {"PATH": caller["PATH"], "RUFF": str(Path(ruff).absolute())}
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.copy = Path(tmp.name) / "copy"
        self.tests = self.copy / "tests" / "by_value"
        self.tests.mkdir(parents=True)
        shutil.copytree(ROOT / "checks", self.copy / "checks")
        for name in self.shared:
            target = self.copy / name
            target.parent.mkdir(exist_ok=True)
            shutil.copyfile(ROOT / name, target)
        done = subprocess.run(["git", "init", "-q", "--template="], cwd=self.copy, env=self.env,
                              capture_output=True, text=True, timeout=20)
        self.assertEqual(done.returncode, 0, done.stderr)
        (self.tests / "__init__.py").write_text("")
        (self.tests / CORE).write_text(PASSING)
        # The running Python need not be one the repository lists.
        self.list_versions(MINE)

    def list_versions(self, *versions):
        (self.copy / "checks" / "python-versions").write_text("".join(v + "\n" for v in versions))

    def run_check(self, *args, one_python=False, ruff=None):
        env = self.env | {"PYTHON": sys.executable}
        if ruff is not None:
            env["RUFF"] = ruff
        if one_python:
            env["REED_CHECK_ONE_PYTHON"] = "1"
        return subprocess.run(
            [str(self.copy / "checks" / "all.sh"), *args], cwd=self.copy, env=env, text=True,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=120,
        )

    def assert_ends(self, done, code, text):
        self.assertEqual(done.returncode, code, done.stdout)
        self.assertIn(text, done.stdout)

    def test_all_stages_pass(self):
        self.assert_ends(self.run_check(), 0, "lint: passed\nbools: passed\ncore: passed\ntests: passed\ncheck: passed\n")

    def test_a_whole_number_break_fails_the_bools_stage(self):
        (self.tests / "test_other.py").write_text('"""A planted whole-number break."""\nisinstance(1, int)\n')
        done = self.run_check()
        self.assert_ends(done, 1, "check: failed: bools")
        self.assertTrue(done.stdout.endswith("check: failed: bools\n"), done.stdout)
        self.assertNotIn("core: passed", done.stdout)

    def test_missing_bools_is_a_could_not_run(self):
        (self.copy / "shared" / "check_bool_numbers.py").unlink()
        done = self.run_check()
        self.assert_ends(done, 2, "check: could not run: bools:")
        self.assertTrue(done.stdout.splitlines()[-1].startswith("check: could not run: bools:"), done.stdout)
        self.assertNotIn("core: passed", done.stdout)

    def test_a_lint_break_fails_the_lint_stage(self):
        (self.tests / "test_other.py").write_text(
            '"""A planted lint break."""\nimport subprocess\nsubprocess.run("echo", shell=True)\n'
        )
        done = self.run_check()
        self.assert_ends(done, 1, "check: failed: lint")
        self.assertIn("lint: failed", done.stdout)
        self.assertNotIn("core: passed", done.stdout)

    def test_missing_ruff_is_a_could_not_run(self):
        done = self.run_check(ruff="./missing-ruff")
        self.assert_ends(done, 2, "check: could not run: lint:")
        self.assertEqual(len(done.stdout.splitlines()), 1)
        self.assertIn("missing-ruff", done.stdout)
        self.assertNotIn("core: passed", done.stdout)

    def test_a_failing_core_check_fails_the_core_stage(self):
        (self.tests / CORE).write_text(FAILING)
        self.assert_ends(self.run_check(), 1, "check: failed: core")

    def test_a_missing_core_check_runs_no_tests_and_fails(self):
        (self.tests / CORE).unlink()
        self.assert_ends(self.run_check(), 1, "check: failed: core")

    def test_a_failing_test_fails_the_tests_stage(self):
        (self.tests / "test_other.py").write_text(FAILING)
        self.assert_ends(self.run_check(), 1, "check: failed: tests")

    def test_a_tests_stage_that_finds_nothing_fails(self):
        # Without the package marker the suite is not found from tests/; the core stage still runs.
        (self.tests / "__init__.py").unlink()
        done = self.run_check()
        self.assert_ends(done, 1, "check: failed: tests")
        self.assertIn("core: passed", done.stdout)

    def test_an_argument_is_refused(self):
        self.assert_ends(self.run_check("--fix"), 3, "usage")

    def test_a_listed_version_that_is_not_installed_stops_the_check_before_any_stage(self):
        self.list_versions(MINE, "3.99")
        done = self.run_check()
        self.assert_ends(done, 2, "uv python install 3.99")
        self.assertNotIn("passed", done.stdout)

    def test_a_blank_version_list_stops_the_check(self):
        self.list_versions("   ")
        self.assert_ends(self.run_check(), 2, "missing or empty")

    def test_a_job_for_one_version_refuses_a_version_that_is_not_listed(self):
        self.list_versions("3.99")
        self.assert_ends(self.run_check(one_python=True), 2, "does not list")

    def test_a_job_for_one_version_says_the_others_were_not_run(self):
        self.list_versions(MINE, "3.99")
        self.assert_ends(self.run_check(one_python=True), 0, "other listed versions: not run")


if __name__ == "__main__":
    unittest.main()
