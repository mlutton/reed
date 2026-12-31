# reed

Reed holds coding standards that several repositories share, and small tools that each do one job.

## What belongs here

Reed holds the rules every repository is held to and the checkers that enforce them: the shared coding standards, the shared core check, the shared lint check, the whole-number check, the scan for text bound for somewhere public, and the command that shows a new test fails without its change.

Before adding something, ask: does it check a repository, or its text, against the rules? If it does not, it belongs with whatever owns that job. That more than one repository would use it is not, by itself, a reason to put it here.

## The credential scan

`reed/core/credscan.py` takes text and returns the names of the credential rules it matches. A hit is a rule's name, never the matched text.

What it does today: it is a module of functions, with no command line and no file reading. `scan_line(line)` scans one line, `added_lines(diff)` picks the added lines out of a `-U0` diff, `utf16_text(blob)` decodes a UTF-16 file, `shown(path)` and `safe_text(text)` withhold whatever would be a hit from a message, and `rule_lines()` lists the rules. It needs Python 3.11 or later.

## The private-text scan

`python3 -m reed.shell.private_scan` reads text bound for somewhere public and prints `<file>:<line>: <rule>` for each hit, never the matched text. It runs the rules in a settings file first, then the credential rules above. It needs Python 3.11 or later, and its `--help` gives the options, the exit codes and what it cannot catch. It refuses with exit 4, and scans nothing, when the settings, the rules or the credential rules cannot be loaded.

A repository connects it with two things:

- A settings file (TOML) of its own, holding its rules under `[private-scan]`: either `rules_file`, a path from the settings file's folder to a file of `[[rules]]`, or `[[private-scan.rules]]` in the file itself. A rule has `name`, `reason` and either `pattern` (a regular expression, matched ignoring case) or `kind = "email"` with `allowed_addresses`, `allowed_domains` and `allowed_local_parts`; an email rule also passes addresses at the reserved domains. `[private-scan.skip]` may name, for a `--repo` name, rules not to run. `examples/` holds a settings file and a rules file with made-up rules.
- A pinned commit of Reed, so that the scan it runs changes only when it moves the pin. Run that commit's `reed.shell.private_scan` with `--settings`, or call its `main(argv, settings=FILE)`, which returns the exit code.

## Running tests against a base commit

`python3 -m reed.shell.on_base <clone> <base> <test files>` runs the working tree's `unittest` files against an export of a local commit, to show that a new test fails on the code before a change. It needs Python 3.11 or later, git and tar, and no settings.

What it does today: exit 0 when at least one assertion failed on the base, 1 when the tests passed there, 2 when it cannot tell. A change that only adds modules reads 2. `--help` gives the selection option, the limits and what it does not confine: run trusted code only.

A repository connects it with one thing: a pinned commit of Reed, so that the command it runs changes only when it moves the pin. Run that commit's `reed.shell.on_base`, or call its `main(argv, prog=NAME)`, which returns the exit code.

## The shared files

- `CODING_STANDARDS_SHARED.md`: the shared coding standards.
- `shared/test_the_core_has_no_effects.py`: a check that a repository's core folder is free of effects. Its docstring says what it allows and what data file it needs beside it.
- `ruff-shared.toml` pins the Ruff version and selects the shared lint rules.
- `shared/check_lint.py` runs Ruff and checks the repository's known breaks.
- `shared/check_bool_numbers.py` checks Python whole-number tests.

Make changes to shared files in Reed by pull request. Update a check's tests in the same pull request.

## Interface

Each repository commits its own byte-for-byte copies of the shared files it uses, so it stays at the version it copied. Nothing in Reed copies them out.

## Python lint

Install Ruff as a development tool with `python3 -m pip install -r requirements-dev.txt`. The check uses the program at `RUFF` (a relative path is resolved from the starting directory), or finds `ruff` on `PATH`. Run `python3 shared/check_lint.py` at the Git root. From a subfolder, use the path to the copied script relative to that folder or its absolute path. The check refuses when it cannot establish the result.

A repository can add rules and banned APIs in a root `ruff.toml` beginning with `extend = "ruff-shared.toml"`. The check runs the shared settings separately, so local settings cannot suppress D100, S602, S604 or S605 findings from that run. A repository can ignore its own TID251 bans because only the local run sees those bans. Ruff honors line-level `# noqa` and file-level `# ruff: noqa` and `# flake8: noqa`. Review those exceptions in the diff. Ruff omits D100 for `.pyi`, `__init__.py` and single-underscore names such as `_name.py`, and for modules inside a package whose folder name starts with an underscore. It still reports D100 for `__main__.py`.

Use `--skip FOLDER` to omit files under a literal repository-relative folder prefix ending in `/`, such as `--skip data/`. Repeat the option for each folder. A skipped folder is checked by no rule in the working tree or at the merge base. The option also applies to `--write`. An existing known-breaks entry for a skipped file fails the check because the file has zero counted findings.

The repository owns `ruff-known-breaks.txt`. Each line is `<count> <CODE> <path>`, with the repository-relative path taking the rest of the line. Blank lines and lines beginning with `#` are ignored. A missing list is empty. Run the script with `--write` to record current counts, then run it without `--write` to check them. Use the same skip folders for both runs. A listed count must match the current count and cannot exceed the count at the merge base with `origin/main`, measured with the current settings. For a rename Git detects between paths outside the skipped folders, the base count comes from the old path. Syntax errors in linted files always fail. A hosted job for a repository with a nonempty list needs full history and `origin/main` available locally. With actions/checkout, set `fetch-depth: 0`.

## Whole-number tests

Python's `isinstance(x, int)` accepts `True` and `False`. Use `type(x) is int` for an exact integer, or explicitly reject booleans with `isinstance(x, int) and not isinstance(x, bool)` when accepting integer subclasses. Include `bool` in the type expression when booleans are wanted.

The files `shared/check_bool_numbers.py` and `shared/check_lint.py` are copied together, side by side, from one Reed commit.
Run `python3 shared/check_bool_numbers.py` with Python 3.11 or later from the Git work tree. No Ruff or Ruff settings are needed. Repeat `--skip FOLDER` to omit literal repository-relative folder prefixes ending in `/`. Paths and skips are relative to the Git root.

The check finds bare `isinstance` calls with two positional arguments and no keywords. It looks for `int` and `bool` by name, in tuple literals or in `|` unions. A `bool` test of the same expression counts when it is in the same lexical scope and statement (including a compound statement's header) or an earlier statement in that scope. The check does not track reassignment or whether the `bool` test actually guards the value. A test whose type expression names `bool` among other types, such as `(bool, int)`, counts too.

Known gaps include type constants, `builtins.int`, `numbers.Integral`, `Union[...]`, tuple concatenation and unpacking, conditional type expressions, calls to `isinstance` by another name, `issubclass(type(x), int)`, `int.__instancecheck__(x)`, `case int()`, equality, membership tests and `int(x)` conversion.

File selection is the lint check's. It checks regular Python files tracked by Git or untracked and unignored, including tests. It omits links, deleted files and nested repositories. A file whose name does not end in `.py` or `.pyi` is selected only when its `#!` line names `python`. This leaves out files such as `.pyw` and `.PY` without such a line and scripts starting with `#!/usr/bin/env -S uv run`. Git does not list files in untracked folders it cannot open.

## Tests

`./checks/all.sh` runs lint, the whole-number check, the shared core check on `reed/core`, then all the tests. The hosted job runs the same file. The Python versions are listed in `checks/python-versions`.

## Commit hooks

`.githooks/` refuses a commit with an author or committer address that is not the clone's no-reply address, or whose new content or message fails a private-text scan. Switch it on once per clone. The scan is a program you supply: it is called with `-`, reads the text on standard input and exits non-zero to refuse. `git commit --no-verify`, rebase, cherry-pick and `am` skip the checks.

```
git config core.hooksPath .githooks
git config reed.privateScan <path to the scan program>
```
