"""Run working-tree unittest files against a local Git commit.

Usage: python3 -m reed.shell.on_base [-k PATTERN]... <clone> <base> <test files...>

Each test file is a repository-relative .py path. Strip .py and replace /
with . to get its unittest module name. Folder and stem names may not contain
dots. The command exports the base locally and overlays the named files.
Repeat -k to select tests whose full dotted IDs match any pattern. A pattern
without an asterisk matches as a substring.

Search path of the child: the export root comes first. When any selected path
is under the top-level tests/ folder, the export's tests folder is appended
after every other entry, so sibling test packages (`from by_value import
helper`) import from the exported base, as discovery with `-t tests` lets
them. It goes last so a module in tests/ cannot shadow the standard library or
a module the export root already supplies. A selected file loads as
`tests.by_value.test_x`; its own `from by_value import ...` loads a second
module object under the name `by_value.*`, so a helper module is then imported
twice, once under each name. Only the export's tests folder is added: the
caller's PYTHONPATH and the working clone supply no helper locations.
Selections wholly outside tests/ keep the export root alone.

Run trusted local code only. Tests run as the caller and are not confined.
The limits (200000 KiB for one file, 4000000 KiB of address space, as bash `ulimit -f` and
`-v` count) cap memory and the size of one file, nothing else.
TMPDIR may not be inside the clone or ~/.cache (using HOME to resolve ~).
Symlink aliases of those folders are refused as well.

Exit codes (the answer line goes to standard output for 0 and 1, standard error for 2):
  0  At least one assertion failed on the base.
  1  Tests passed on the base.
  2  Inconclusive, including bad input, no runnable tests, a load or run
     error without an assertion failure, or an interpreter, limit or cleanup
     failure. A missing import is exit 2 because this command cannot show a
     regression for a change that only adds modules.

`main(argv, prog=NAME)` returns one of those codes, or 0 for `--help`, and never
raises SystemExit; NAME is what the usage lines call the command.
"""

import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path, PurePath
import resource
import shutil
import stat
import subprocess
import sys
import tempfile

from reed.core import onbase


FILE_LIMIT = 200000 * 1024  # bash `ulimit -f 200000` counts 1024-byte blocks
MEMORY_LIMIT = 4000000 * 1024

DRIVER = """\
import errno
import importlib
import json
import os
import sys
import traceback
import unittest
from contextlib import redirect_stdout


class Results(unittest.TextTestResult):
    import_errors = 0
    skipped_cases = 0

    def startTest(self, test):
        self.skips_before_test = len(self.skipped)
        self.passed_subtest = False
        super().startTest(test)

    def stopTest(self, test):
        # unittest records each skipped subtest separately. Count cases here
        # so several subtest skips cannot hide another case that ran.
        if len(self.skipped) > self.skips_before_test and not self.passed_subtest:
            self.skipped_cases += 1
        super().stopTest(test)

    def record_error(self, err):
        error = err[1]
        if isinstance(error, MemoryError) or (
            isinstance(error, OSError) and error.errno in (errno.EFBIG, errno.ENOMEM)
        ):
            print(f"Resource limit failure: {error!r}", file=sys.stderr)
            raise SystemExit(2)
        self.import_errors += isinstance(error, ImportError)

    def addError(self, test, err):
        self.record_error(err)
        super().addError(test, err)

    def addSubTest(self, test, subtest, err):
        if err is None:
            self.passed_subtest = True
        else:
            self.record_error(err)
        super().addSubTest(test, subtest, err)


tests_root = os.environ["TEST_ON_BASE_TESTS_ROOT"]
if tests_root:
    sys.path.append(tests_root)

with redirect_stdout(sys.stderr):
    loader = unittest.TestLoader()
    patterns = json.loads(sys.argv[1])
    if patterns:
        loader.testNamePatterns = patterns
    suite = unittest.TestSuite()
    load_errors = 0
    for name in sys.argv[2:]:
        try:
            module = importlib.import_module(name)
            expected = os.path.abspath(name.replace(".", "/") + ".py")
            if getattr(module, "__file__", None) != expected:
                raise ImportError(f"{name} did not load from {expected}")
            suite.addTests(loader.loadTestsFromModule(module))
        except Exception:
            load_errors += 1
            traceback.print_exc()
    result = unittest.TextTestRunner(resultclass=Results).run(suite)
print(json.dumps(dict(run=result.testsRun, failures=len(result.failures),
                      errors=len(result.errors), skipped=result.skipped_cases,
                      load_errors=load_errors + len(loader.errors) + result.import_errors)))
"""


def check_path(root, path, *, source):
    parts = Path(path).parts
    paths = [root.joinpath(*parts[:end]) for end in range(1, len(parts) + 1)]
    kinds = []
    for index, entry in enumerate(paths):
        try:
            kind = onbase.kind_of(entry.lstat().st_mode)
        except FileNotFoundError:
            kind = "missing"
        kinds.append(kind)
        if kind != "directory" and index < len(paths) - 1:
            # Do not inspect descendants through a link or non-directory.
            kinds.extend(["missing"] * (len(paths) - len(kinds)))
            break
    fault = onbase.path_fault(paths, kinds, source=source)
    if fault:
        raise ValueError(fault)


@contextmanager
def parent_directory(root, parts, *, create=False):
    """Open each directory component relative to the previous one."""
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    directory = os.open(root, flags)
    try:
        for part in parts:
            if create:
                try:
                    os.mkdir(part, dir_fd=directory)
                except FileExistsError:
                    pass
            child = os.open(part, flags, dir_fd=directory)
            os.close(directory)
            directory = child
        yield directory
    finally:
        os.close(directory)


def copy_test(clone, export, path):
    *folders, name = Path(path).parts
    with parent_directory(clone, folders) as source_parent:
        source_fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=source_parent)
        with os.fdopen(source_fd, "rb") as source:
            if not stat.S_ISREG(os.fstat(source.fileno()).st_mode):
                raise ValueError(f"{path!r} must be a regular source file")
            with parent_directory(export, folders, create=True) as destination_parent:
                try:
                    os.unlink(name, dir_fd=destination_parent)
                except FileNotFoundError:
                    pass
                flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
                destination_fd = os.open(name, flags, 0o666, dir_fd=destination_parent)
                with os.fdopen(destination_fd, "wb") as destination:
                    shutil.copyfileobj(source, destination)


def remove_tree(path):
    """Remove the scratch tree entry by entry, including unreadable directories."""
    mode = path.lstat().st_mode
    if not stat.S_ISDIR(mode):
        path.unlink()
        return
    if mode & stat.S_IRWXU != stat.S_IRWXU:
        path.chmod(stat.S_IMODE(mode) | stat.S_IRWXU, follow_symlinks=False)
    for entry in path.iterdir():
        remove_tree(entry)
    path.rmdir()


def git(clone, *args, **output):
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env.update(GIT_NO_LAZY_FETCH="1", GIT_ALLOW_PROTOCOL="", GIT_OPTIONAL_LOCKS="0")
    return subprocess.run(["git", *args], cwd=clone, env=env, check=True, **output)


def set_limits():
    for kind, cap in ((resource.RLIMIT_FSIZE, FILE_LIMIT), (resource.RLIMIT_AS, MEMORY_LIMIT)):
        soft, hard = resource.getrlimit(kind)
        limit = min(value for value in (cap, soft, hard) if value != resource.RLIM_INFINITY)
        resource.setrlimit(kind, (limit, limit))


def run_export(clone, commit, paths, names, patterns, scratch):
    export = scratch / "export"
    export.mkdir()
    archive = scratch / "base.tar"
    with archive.open("wb") as output:
        git(clone, "archive", "--format=tar", commit, stdout=output)
    tar_env = {key: value for key, value in os.environ.items() if key != "TAR_OPTIONS"}
    subprocess.run(["tar", "-xf", str(archive)], cwd=export, env=tar_env, check=True)
    archive.unlink()
    for path in paths:
        check_path(export, path, source=False)
    for path in paths:
        copy_test(clone, export, path)

    child_tmp = tempfile.mkdtemp(prefix=".test-on-base-tmp-", dir=export)
    env = dict(os.environ, PYTHONPATH=str(export), TMPDIR=child_tmp, PYTHONDONTWRITEBYTECODE="1",
               TEST_ON_BASE_TESTS_ROOT=onbase.tests_root(paths, export))
    result = subprocess.run(
        ["python3", "-B", "-c", DRIVER, json.dumps(patterns), *names],
        cwd=export, env=env, stdout=subprocess.PIPE, text=True,
        encoding="utf-8", errors="replace", preexec_fn=set_limits,
    )
    lines = result.stdout.splitlines()
    return onbase.classify(lines[-1] if lines else None, result.returncode)


def run(clone, base, paths, patterns=()):
    """Preflight and run, with scratch cleanup on every ordinary exit."""
    scratch = None
    try:
        fault = onbase.base_fault(base)
        if fault:
            raise ValueError(fault)
        names = [onbase.test_name(path) for path in paths]
        clone = Path(clone).resolve(strict=True)
        parent = Path(os.environ.get("TMPDIR") or "/tmp").resolve(strict=True)
        cache = (Path.home() / ".cache").resolve()
        fault = onbase.temporary_fault(PurePath(parent), PurePath(cache), PurePath(clone))
        if fault:
            raise ValueError(fault)
        root = git(clone, "rev-parse", "--show-toplevel", capture_output=True, text=True).stdout
        if root.rstrip("\n") != str(clone):
            raise ValueError("clone must be the repository root")
        for path in paths:
            check_path(clone, path, source=True)
        resolved = git(clone, "rev-parse", "--verify", "--end-of-options", f"{base}^{{commit}}",
                       capture_output=True, text=True)
        scratch = Path(tempfile.mkdtemp(prefix="test-on-base-", dir=parent))
        answer = run_export(clone, resolved.stdout.strip(), paths, names, onbase.normalize_patterns(patterns), scratch)
    except subprocess.CalledProcessError as error:
        message = error.stderr.strip() if error.stderr else str(error)
        answer = 2, message
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, KeyboardInterrupt) as error:
        answer = 2, str(error) or "interrupted"
    finally:
        if scratch is not None:
            try:
                remove_tree(scratch)
            except (OSError, RecursionError) as error:
                answer = 2, f"cleanup failed for {scratch}: {error}"
    return answer


class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(2, f"Exit 2: argument error: {message}\n")


def main(argv=None, prog="test-on-base"):
    parser = Parser(
        prog=prog, description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter, allow_abbrev=False,
    )
    parser.add_argument("-k", action="append", default=[], metavar="PATTERN",
                        help="select tests by full dotted ID; repeat -k to match any pattern")
    parser.add_argument("clone")
    parser.add_argument("base")
    parser.add_argument("tests", nargs="+", metavar="test-file")
    try:
        args = parser.parse_args(argv)
    except SystemExit as stop:  # argparse: --help and usage errors
        return stop.code
    code, reason = run(args.clone, args.base, args.tests, args.k)
    print(f"Exit {code}: {reason}", file=sys.stderr if code == 2 else sys.stdout)
    return code


if __name__ == "__main__":
    sys.exit(main())
