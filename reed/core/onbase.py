"""The decisions of `test-on-base`: which names, paths, folders and test results are accepted.

Every function is pure; `reed/shell/on_base.py` is the shell that gathers the facts.
"""
import json
import stat
from pathlib import PurePath


def test_name(path):
    """Map a supported path to its unittest name, or raise with the reason."""
    parts = path.split("/")
    if path.startswith("/") or ".." in parts:
        raise ValueError(f"{path!r} must be repository-relative without traversal")
    stem, dot, suffix = parts[-1].rpartition(".")
    names = [*parts[:-1], stem]
    if not dot or suffix != "py" or any(not name or "." in name for name in names):
        raise ValueError(f"{path!r} needs a .py suffix and undotted folder and stem names")
    return ".".join(names)


def tests_root(paths, export):
    """The export's tests folder when a selected path is under tests/, else ''."""
    under = any(len(parts) > 1 and parts[0] == "tests" for parts in (PurePath(path).parts for path in paths))
    return str(export / "tests") if under else ""


def path_fault(paths, kinds, *, source):
    """Report the first unsuitable component of a source or destination."""
    for index, (path, kind) in enumerate(zip(paths, kinds)):
        expected = "file" if index == len(paths) - 1 else "directory"
        if kind != expected and (source or kind != "missing"):
            return f"{str(path)!r} is {kind}; expected a regular {expected}"
    return None


def base_fault(base):
    """Why the base is refused, or None. Git would read a leading `-` as an option."""
    return "base must not start with '-'" if base.startswith("-") else None


def in_cache(folder, cache):
    """Whether the resolved temporary folder lies in the resolved home cache."""
    return folder.is_relative_to(cache)


def temporary_fault(folder, cache, clone):
    """Why the resolved temporary folder is refused, or None."""
    if in_cache(folder, cache):
        return "TMPDIR is in the home cache; choose another folder"
    if folder.is_relative_to(clone):
        return "TMPDIR is inside the clone; choose another folder"
    return None


def normalize_patterns(patterns):
    """Match each substring anywhere in the full test ID, or keep its wildcard pattern."""
    return [pattern if "*" in pattern else f"*{pattern}*" for pattern in patterns]


def classify(json_line, child_status):
    """Interpret the driver's final line and process status."""
    if child_status:
        return 2, f"interpreter or resource limit failure (child status {child_status})"
    try:
        summary = json.loads(json_line)
        counts = [summary[key] for key in ("run", "failures", "errors", "skipped", "load_errors")]
    except (TypeError, ValueError, KeyError):
        return 2, "missing or invalid unittest summary"
    if any(type(count) is not int or count < 0 for count in counts):
        return 2, "invalid unittest counts"
    run, failures, errors, skipped, load_errors = counts
    if load_errors:
        return 2, "unittest load or import error"
    if failures and not run:
        return 2, "invalid unittest counts"
    if failures:
        return 0, "assertion failure on base" + (" (an error was also seen)" if errors else "")
    if errors:
        return 2, "unittest error without an assertion failure"
    if run <= skipped:
        return 2, "no runnable tests"
    return 1, "tests passed on base"


def kind_of(mode):
    """The name of the kind of file a `st_mode` value describes."""
    if stat.S_ISLNK(mode):
        return "a link"
    if stat.S_ISDIR(mode):
        return "directory"
    return "file" if stat.S_ISREG(mode) else "non-regular"
