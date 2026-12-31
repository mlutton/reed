"""Check whole-number tests for accidental acceptance of True and False.

Run with Python 3.11 or later as python3 <path> [--skip FOLDER]...
Copy this file and check_lint.py together from one Reed commit, side by side.
Repeat --skip with literal repository-relative folder prefixes ending in /.
A skipped folder is not checked. If the sibling cannot be loaded, the check refuses.

A bare isinstance call with two positional arguments and no keywords names int
or bool directly, within tuple literals, or in | unions. An int test needs bool
in its type expression or a bool test of the same AST expression in the same
scope, either in the same statement or in an earlier one. A compound statement
counts only its header. Scopes are lexical AST nodes, including function and
class headers, lambdas and comprehensions.

Known gaps: other type expressions (constants, qualified names like builtins.int
and numbers.Integral, Union subscripts, tuple concatenation or unpacking, and
conditional expressions), calls by another name, issubclass, __instancecheck__,
case int() patterns, equality, membership and int conversion. The check does
not track reassignment or whether a bool test actually guards the value, including
a bool test with other types. It reads the sibling's Python file selection.

Exit codes:
    0  The check passed.
    1  The check found a break.
    2  The check could not run.
    3  The invocation used an unsupported argument.
"""

import sys

try:
    import ast
    import io
    import runpy
    import warnings
    from contextlib import redirect_stderr, redirect_stdout
    from pathlib import Path
except BaseException as error:
    print(f"bools: could not run: cannot import a module the check needs ({type(error).__name__})", file=sys.stderr)
    sys.exit(2)

SCOPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef,
          ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)


def names_type(node, name):
    if isinstance(node, ast.Name):
        return node.id == name
    if isinstance(node, ast.Tuple):
        return any(names_type(child, name) for child in node.elts)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        return names_type(node.left, name) or names_type(node.right, name)
    return False


def instance_tests(node, scope, statement):
    if isinstance(node, SCOPES):
        scope = node
    if isinstance(node, ast.stmt):
        statement = node
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "isinstance"
            and len(node.args) == 2 and not node.keywords):
        yield scope, statement, node
    for child in ast.iter_child_nodes(node):
        yield from instance_tests(child, scope, statement)


def source_breaks(source):
    """Return sorted locations or raise if the bytes cannot be read as Python source."""
    source.decode("utf-8")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        tree = ast.parse(source)
    earliest_bools = {}
    candidates = []
    for scope, statement, call in instance_tests(tree, tree, None):
        types = call.args[1]
        has_bool = names_type(types, "bool")
        if not has_bool and not names_type(types, "int"):
            continue
        key = scope, ast.dump(call.args[0])
        start = statement.lineno, statement.col_offset
        if has_bool:
            if key not in earliest_bools or start < earliest_bools[key]:
                earliest_bools[key] = start
        else:
            candidates.append((key, start, (call.lineno, call.col_offset + 1)))
    return sorted(location for key, start, location in candidates
                  if key not in earliest_bools or earliest_bools[key] > start)


def output_lines(files):
    return [f"bools: {path}:{line}:{column}: int test lets True and False through: no bool test of the same value"
            for path, rows in sorted(files.items()) for line, column in sorted(rows)]


def bad_name(names):
    for name in sorted(names):
        if name.splitlines() != [name]:
            return name
        try:
            name.encode("utf-8")
        except UnicodeError:
            return name
    return None


def skipped_folders(parsed, refusal):
    write, folders = parsed
    if write:
        raise refusal("--write is unsupported")
    return folders


def load_lint():
    sibling = Path(__file__).with_name("check_lint.py")
    with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
        lint = runpy.run_path(str(sibling))
    for name in ("read_args", "linted", "python_files", "git", "nul_fields",
                 "git_environment", "work_tree_root", "work_tree_files"):
        if not callable(lint.get(name)):
            raise ValueError(f"cannot establish {name} in check_lint.py")
    refusal = lint.get("Refusal")
    if not isinstance(refusal, type) or not issubclass(refusal, Exception):
        raise ValueError("cannot establish Refusal in check_lint.py")
    return lint


def run(lint, folders):
    env = lint["git_environment"]()
    root = lint["work_tree_root"](Path.cwd(), env)
    files = lint["work_tree_files"](root, env, folders)
    name = bad_name(files)
    if name is not None:
        raise lint["Refusal"](f"cannot represent the selected file name {name!r}")
    findings = {}
    for path in sorted(files):
        try:
            findings[path] = source_breaks((root / path).read_bytes())
        except (SyntaxError, UnicodeError, OSError) as error:
            raise lint["Refusal"](f"cannot read or parse {path} as Python source ({type(error).__name__})") from None
    lines = output_lines(findings)
    if lines:
        print(*lines, sep="\n")
        return 1
    print(f"bools: passed: {len(files)} files")
    return 0


def main(args):
    try:
        lint = load_lint()
    except BaseException as error:
        reason = str(error) or type(error).__name__
        print(f"bools: could not run: cannot load check_lint.py ({' '.join(reason.splitlines())})", file=sys.stderr)
        return 2
    refusal = lint["Refusal"]
    try:
        try:
            folders = skipped_folders(lint["read_args"](args), refusal)
        except refusal as error:
            reason = " ".join(str(error).splitlines())
            print(f"bools: usage: python3 <path> [--skip FOLDER]...; bools was not run because {reason}", file=sys.stderr)
            return 3
        return run(lint, folders)
    except BaseException as error:
        reason = str(error) if isinstance(error, (refusal, OSError, UnicodeError)) else (
            f"cannot establish a result after an internal {type(error).__name__}")
        print(f"bools: could not run: {' '.join(reason.splitlines())}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
