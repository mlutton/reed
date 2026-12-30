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


def sibling_folder(paths):
    """The one folder below tests/ that directly holds every selected file, else None."""
    folders = {PurePath(path).parts[:-1] for path in paths}
    if len(folders) != 1:
        return None
    parts = folders.pop()
    return "/".join(parts) if len(parts) > 1 and parts[0] == "tests" else None


def sibling_names(folder, base_paths, working_paths, export_files, working_files):
    """The names directly in `folder` that may be imported by bare name, and its other module names.

    A module name is an entry's name less `.py`, when that is an identifier not starting `__`. Both lists
    are empty when any name in the folder is also a component of some other path. `export_files` and
    `working_files` map each path under the folder to its bytes, or None for what is not a regular file or
    lies behind a link. Nothing under a `__pycache__` folder is compared.
    """
    depth = len(PurePath(folder).parts)
    inside, elsewhere = {}, set()
    for path in (*base_paths, *working_paths):
        parts = PurePath(path).parts
        own = len(parts) > depth and "/".join(parts[:depth]) == folder
        for index, part in enumerate(parts):
            name = part.removesuffix(".py")
            if not name.isidentifier() or name.startswith("__"):
                continue
            if own and index == depth:
                inside[name] = None
            else:
                elsewhere.add(name)
    if any(name in elsewhere for name in inside):
        return [], []
    served, others = [], []
    for name in inside:
        module, package = f"{folder}/{name}.py", f"{folder}/{name}"
        same = False
        if module in export_files or f"{package}/__init__.py" in export_files:
            exported, working = (
                {path: data for path, data in files.items()
                 if (path in (module, package) or path.startswith(f"{package}/"))
                 and "__pycache__" not in path.split("/")}
                for files in (export_files, working_files)
            )
            same = exported == working and None not in exported.values()
        (served if same else others).append(name)
    return served, others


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
