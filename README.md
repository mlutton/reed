# reed

Reed holds coding standards that several repositories share, and small tools that each do one job.

## The credential scan

`reed/core/credscan.py` takes text and returns the names of the credential rules it matches. A hit is a rule's name, never the matched text.

What it does today: it is a module of functions, with no command line and no file reading. `scan_line(line)` scans one line, `added_lines(diff)` picks the added lines out of a `-U0` diff, `utf16_text(blob)` decodes a UTF-16 file, `shown(path)` and `safe_text(text)` withhold whatever would be a hit from a message, and `rule_lines()` lists the rules. It needs Python 3.11 or later.

What connecting it would need: a program that reads the text to be checked, calls these functions and acts on the answer. Nothing here provides that program. A repository that uses the scan takes the file at a commit it chooses and imports it.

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
