# reed

Reed holds coding standards that several repositories share, and small tools that each do one job.

## What belongs here

Reed holds the rules every repository is held to and the checkers that enforce them: the shared coding standards, the shared core check, the scan for text bound for somewhere public, and the command that shows a new test fails without its change.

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

## The quota arithmetic

`reed/core/quota.py` takes a reading of a usage quota (used percent, window length, reset time) and the present time, and says how fast the window is being used up.

What it does today: it is a module of functions, with no command line and no file reading. `burn(used_percent, window_minutes, resets_at, now)` gives the share of the window gone, the pace, the projection at the reset, the run-out time and a verdict, or the reason it cannot tell. `recent(readings, resets_at, now, reset_seconds=...)` gives the rate over recent readings of the same window. It needs Python 3.11 or later.

A repository connects it with two things:

- Its own reader of the figures, which passes them in as numbers, with times as epoch seconds, and says how far apart two reset times of one window may be (`reset_seconds`).
- A pinned commit of Reed, whose `burn` and `recent` it calls.

## The shared files

- `CODING_STANDARDS_SHARED.md`: the shared coding standards.
- `shared/test_the_core_has_no_effects.py`: a check that a repository's core folder is free of effects. Its docstring says what it allows and what data file it needs beside it.

Reed is the source of the two shared files. A change to either is made in Reed by pull request. A change to the check changes its tests in the same pull request.

## Interface

Each repository that uses the two shared files commits its own byte-for-byte copy, so it stays at the version it copied. Nothing in Reed copies them out.

## Tests

`./checks/all.sh` runs every check: first the shared core check on `reed/core`, then all the tests. The hosted job runs the same file. The Python versions are listed in `checks/python-versions`.

## Commit hooks

`.githooks/` refuses a commit with an author or committer address that is not the clone's no-reply address, or whose new content or message fails a private-text scan. Switch it on once per clone. The scan is a program you supply: it is called with `-`, reads the text on standard input and exits non-zero to refuse. `git commit --no-verify`, rebase, cherry-pick and `am` skip the checks.

```
git config core.hooksPath .githooks
git config reed.privateScan <path to the scan program>
```
