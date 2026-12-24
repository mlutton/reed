"""A test file that starts processes takes their environment from `testenv`.

A git hook sets `GIT_*` variables, and a process a test starts with them works on the caller's
repository. So every Python file under `tests/` that imports `subprocess` must import `testenv`.
`missing_testenv` decides that from the source text; a file that cannot be read as Python is
reported too, never passed.
"""

import ast
import unittest
from pathlib import Path

TESTS = Path(__file__).resolve().parents[1]


def imported_modules(source):
    """The top-level names of every module the source imports, at any depth."""
    names = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            names.add(node.module.split(".")[0])
    return names


def missing_testenv(sources):
    """The names, sorted, of the files that import `subprocess` without `testenv` or cannot be parsed."""
    found = []
    for name, source in sources.items():
        try:
            names = imported_modules(source)
        except (SyntaxError, ValueError):
            found.append(name)
            continue
        if "subprocess" in names and "testenv" not in names:
            found.append(name)
    return sorted(found)


class TheDecision(unittest.TestCase):
    CASES = (
        ("imports neither", "import os\n", False),
        ("imports both", "import subprocess\nimport testenv\n", False),
        ("imports testenv from", "import subprocess\nfrom testenv import env\n", False),
        ("imports testenv only", "import testenv\n", False),
        ("subprocess alone", "import subprocess\n", True),
        ("from subprocess", "from subprocess import run\n", True),
        ("subprocess inside a function", "def f():\n    import subprocess\n", True),
        ("one name of a list", "import os, subprocess\n", True),
        ("a comment naming testenv", "import subprocess  # testenv\n", True),
        ("not Python", "def (:\n", True),
    )

    def test_each_case(self):
        for label, source, reported in self.CASES:
            with self.subTest(label=label):
                self.assertEqual(missing_testenv({"x.py": source}), ["x.py"] if reported else [])


class TheTestsFolder(unittest.TestCase):
    def test_every_file_that_starts_processes_imports_testenv(self):
        sources = {str(path.relative_to(TESTS)): path.read_text(encoding="utf-8") for path in TESTS.rglob("*.py")}
        self.assertIn("by_value/test_the_hooks.py", sources)
        self.assertEqual(missing_testenv(sources), [])


if __name__ == "__main__":
    unittest.main()
