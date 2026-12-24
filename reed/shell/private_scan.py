"""Scan text for what must not go into a public repository.

Usage: python3 -m reed.shell.private_scan --settings FILE [--rules] [--repo NAME] [FILE ...]

Run it on any text bound for a public repository: a pull-request title or body, a comment, a
commit message. With no FILE, or with `-`, it reads standard input. Each hit prints one line,
`<file>:<line>: <rule>`; the matched text is never printed, so the output is safe to paste. Hits
are always printed, for every file that could be read. `--rules` lists the rules and their
reasons: the settings' own first, then the credential rules of `reed/core/credscan.py`, which
always run. `--repo NAME` does not run the rules listed for NAME under `[private-scan.skip]` in
the settings, and nothing else.

Cannot catch: anything no rule describes, words split across lines (the scan reads line by
line), and text in a file name. A clean scan is not a full check; read the text too.

Exit codes: 0 every file was scanned and is clean; 1 at least one hit (even when another file
was unreadable); 2 usage error (a bad flag, no `--settings`, or a `--repo` name the settings do
not list); 3 no hit, but a file could not be read, so it was not scanned; 4 the scan could not
be set up: the settings, the rules or the credential rules could not be loaded (nothing was
scanned), or, run as a command, an error stopped the scan part way (hits may already be
printed). Post only on 0.

`main(argv, settings=FILE)` is for a program that fixes the settings file: `--settings` in
`argv` is then a usage error. `main` returns its exit code and never raises SystemExit; an error
part way through the scan is left to the caller, which must not read it as clean.
"""

import argparse
import os
import sys
import tomllib


class Refused(Exception):
    """The scan could not be set up; the text is the one line to print."""


def _toml(path, what, shown):
    """The parsed TOML of `path`. A refusal names the file, never what is in it."""
    try:
        with open(path, "rb") as handle:
            return tomllib.loads(handle.read().decode("utf-8"))
    except OSError as error:
        problem = f"could not be read ({type(error).__name__}); give a readable file"
    except UnicodeDecodeError:
        problem = "is not UTF-8; save it as UTF-8"
    except tomllib.TOMLDecodeError:
        problem = "is not valid TOML; fix its syntax"
    except Exception as error:
        problem = f"could not be parsed ({type(error).__name__}); simplify it"
    raise Refused(f"the {what} {shown(path)} {problem}")


def _load(path, privatescan, shown):
    """`(rules, skips)` from the settings file at `path`."""
    what, current = "settings file", path
    try:
        rules_file, rules, skip = privatescan.section(_toml(path, what, shown))
        if rules_file is not None:
            what, current = "rules file", os.path.join(os.path.dirname(path), rules_file)
            rules = privatescan.file_rules(_toml(current, what, shown))
        built = privatescan.build(rules)
        what, current = "settings file", path  # the skip table is in the settings file
        return built, privatescan.build_skips(skip, built)
    except Refused:
        raise
    except ValueError as error:
        raise Refused(f"the {what} {shown(current)}: {error}") from None
    except Exception as error:
        raise Refused(f"the {what} {shown(current)} could not be used "
                      f"({type(error).__name__}); simplify it") from None


def _read(path):
    if path == "-":
        return sys.stdin.buffer.read().decode("utf-8")
    with open(path, "rb") as handle:
        return handle.read().decode("utf-8")


def _parser(takes_settings):
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("files", nargs="*", metavar="FILE",
                        help="files to scan; none or - reads standard input")
    parser.add_argument("--rules", action="store_true",
                        help="list the rules and their reasons, then exit")
    parser.add_argument("--repo", metavar="NAME",
                        help="do not run the rules the settings list for NAME under [private-scan.skip]")
    if takes_settings:
        parser.add_argument("--settings", metavar="FILE", required=True,
                            help="the settings file (TOML)")
    return parser


def main(argv=None, settings=None):
    try:
        args = _parser(settings is None).parse_args(argv)
    except SystemExit as stop:  # argparse: --help and usage errors
        return stop.code
    try:
        # Imported here so that a scan that cannot load is one line and exit 4.
        from reed.core import credscan, privatescan
    except (Exception, SystemExit) as error:
        print(f"private-scan: not scanned: the credential rules or the scan could not be loaded "
              f"({type(error).__name__}); use a complete copy of reed/core; do not post",
              file=sys.stderr)
        return 4
    path = os.fspath(args.settings if settings is None else settings)
    try:
        rules, skips = _load(path, privatescan, credscan.shown)
    except Refused as refusal:
        line = " ".join(str(refusal).splitlines())  # a path may hold a line break
        print(f"private-scan: not scanned: {line}; do not post", file=sys.stderr)
        return 4
    skip = privatescan.skipped(skips, args.repo)
    if skip is None:
        print("private-scan: not scanned: the settings list no rules to skip for this --repo name; "
              "add it under [private-scan.skip] or leave --repo out", file=sys.stderr)
        return 2
    if args.rules:
        for name, reason, _, _ in rules:
            print(f"{name}: {reason}")
        for line in credscan.rule_lines():
            print(line)
        return 0
    hit_count = unreadable = 0
    for file in args.files or ["-"]:
        try:
            text = _read(file)
        except (OSError, UnicodeDecodeError) as error:
            print(f"private-scan: {credscan.shown(file)} was not scanned ({type(error).__name__}); "
                  "give a readable UTF-8 text file, or pipe the text on "
                  "standard input. Do not post until it is scanned.",
                  file=sys.stderr)
            unreadable += 1
            continue
        label = "<stdin>" if file == "-" else credscan.shown(file)
        for number, name in privatescan.scan(text, rules, skip):
            print(f"{label}:{number}: {name}")
            hit_count += 1
    return privatescan.exit_code(hit_count, unreadable)


def command():
    """`main`, with anything it raises turned into one line and exit 4."""
    try:
        return main()
    except BaseException as error:  # never a traceback, whose exit code 1 means a hit
        print(f"private-scan: not fully scanned: an error stopped the scan ({type(error).__name__}); "
              "fix its cause or give a smaller input; do not post", file=sys.stderr)
        return 4


if __name__ == "__main__":
    sys.exit(command())
