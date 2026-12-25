# reed

Reed holds coding standards that several repositories share, and small tools that each do one job.

## The credential scan

`reed/core/credscan.py` takes text and returns the names of the credential rules it matches. A hit is a rule's name, never the matched text.

What it does today: it is a module of functions, with no command line and no file reading. `scan_line(line)` scans one line, `added_lines(diff)` picks the added lines out of a `-U0` diff, `utf16_text(blob)` decodes a UTF-16 file, `shown(path)` and `safe_text(text)` withhold whatever would be a hit from a message, and `rule_lines()` lists the rules. It needs Python 3.11 or later.

## The private-text scan

`python3 -m reed.shell.private_scan` reads text bound for somewhere public and prints `<file>:<line>: <rule>` for each hit, never the matched text. It runs the rules in a settings file first, then the credential rules above. It needs Python 3.11 or later, and its `--help` gives the options, the exit codes and what it cannot catch. It refuses with exit 4, and scans nothing, when the settings, the rules or the credential rules cannot be loaded.

A repository connects it with two things:

- A settings file (TOML) of its own, holding its rules under `[private-scan]`: either `rules_file`, a path from the settings file's folder to a file of `[[rules]]`, or `[[private-scan.rules]]` in the file itself. A rule has `name`, `reason` and either `pattern` (a regular expression, matched ignoring case) or `kind = "email"` with `allowed_addresses`, `allowed_domains` and `allowed_local_parts`; an email rule also passes addresses at the reserved domains. `[private-scan.skip]` may name, for a `--repo` name, rules not to run. `examples/` holds a settings file and a rules file with made-up rules.
- A pinned commit of Reed, so that the scan it runs changes only when it moves the pin. Run that commit's `reed.shell.private_scan` with `--settings`, or call its `main(argv, settings=FILE)`, which returns the exit code.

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
