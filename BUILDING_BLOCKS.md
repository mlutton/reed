# Reed building blocks

Reed holds the rules every repository is held to and the checkers that enforce them. These are the patterns its code reuses: a change follows them,
or says in its pull request why it departs; a rule changes by its own pull request.
Older code that does not yet follow one is brought in line when it is next touched.
`Code:` is where the pattern lives. `Record:` is the file that states the rule or its reason, or `none`. `Check:` is how the rule is held: a test or
check (`in part` when it holds only part of the rule), `review` when only a reader can judge it, or `none yet` with what could hold it.

## Shared standards

- **B1.** Reed holds the one source of the shared standards and the core check; every other copy is made from it.
  Code: `CODING_STANDARDS_SHARED.md`, `shared/test_the_core_has_no_effects.py`. Record: `AGENTS.md`.
  Check: `tests/by_value/test_the_copy_of_the_shared_check.py`, in part.
- **B2.** A shared file is changed at its source and copied out again, never edited where it was copied to.
  Code: `CODING_STANDARDS_SHARED.md`, `shared/test_the_core_has_no_effects.py`. Record: `AGENTS.md`.
  Check: `tests/by_value/test_the_copy_of_the_shared_check.py`, in part.

## Design of every tool

- **B3.** Every decision is a pure function whose arguments are its only inputs and whose result is its only effect.
  Code: `reed/core`. Record: `CODING_STANDARDS_SHARED.md`.
  Check: `tests/by_value/test_the_core_has_no_effects.py`, in part.
- **B4.** The code that touches the world is a thin shell that gathers facts, asks the core and acts on the answer.
  Code: `reed/shell/private_scan.py`, `reed/shell/on_base.py`. Record: `CODING_STANDARDS_SHARED.md`.
  Check: `review`.
- **B5.** The present time is an argument of the decision; a timer only fires, and no count of firings is kept.
  Code: `reed/core/quota.py`. Record: `CODING_STANDARDS_SHARED.md`.
  Check: `tests/by_value/test_the_core_has_no_effects.py`, in part.
- **B6.** A guard that cannot establish its fact refuses in one line: what was not done, what is unknown, the fix. Over open input it may pass and documents it.
  Code: `.githooks/pre-commit`, `reed/shell/private_scan.py`. Record: `CODING_STANDARDS_SHARED.md`.
  Check: `tests/test_private_scan_cli.py`, in part.
- **B7.** Each exit code a tool gives for its input means one thing, and its header lists them; --help and the scan's --rules also exit 0.
  Code: `reed/shell/private_scan.py`, `reed/shell/on_base.py`, `checks/all.sh`. Record: `CODING_STANDARDS_SHARED.md`.
  Check: `review`.
- **B8.** A decision is tested in one process from a table of cases; the shell is tested by running the real file.
  Code: `tests/by_value`, `tests/test_private_scan_cli.py`, `tests/test_on_base_cli.py`. Record: `CODING_STANDARDS_SHARED.md`.
  Check: `review`.
- **B9.** The check fails a core module that imports from outside the core, or uses a built-in, beyond what the check's data file lists.
  Code: `shared/test_the_core_has_no_effects.py`, `tests/by_value/core_check_data.json`. Record: `shared/test_the_core_has_no_effects.py`.
  Check: `tests/by_value/test_the_core_has_no_effects.py`.
- **B10.** A guard over a known set of entries starts from what is known harmless, not from a list of names to refuse.
  Code: `.githooks/staged_scan.py`, `shared/test_the_core_has_no_effects.py`. Record: `CODING_STANDARDS_SHARED.md`.
  Check: `tests/by_value/test_staged_scan_decision.py`, in part.
- **B11.** A fault in a guard's own code takes the failure path the guard's documentation states.
  Code: `reed/shell/private_scan.py`. Record: `none`.
  Check: `tests/test_private_scan_cli.py`, in part.

## Settings

- **B12.** A tool's private rules come from the caller's settings file, in a section for that tool; there is no shared section.
  Code: `reed/core/privatescan.py`, `reed/shell/private_scan.py`. Record: `README.md`.
  Check: `tests/by_value/test_privatescan.py`, `tests/test_private_scan_cli.py`.
- **B13.** A missing or unreadable settings file is a refusal, never an empty set of rules.
  Code: `reed/shell/private_scan.py`. Record: `README.md`.
  Check: `tests/test_private_scan_cli.py`.
- **B14.** No commit holds a private rule table or word list; an example with made-up values ships instead.
  Code: `examples/settings.toml`, `examples/rules.toml`. Record: `AGENTS.md`.
  Check: `review`.

## The scan

- **B15.** Hooks refuse a commit lacking the clone's no-reply address or a passing scan of content and message; --no-verify, rebase, cherry-pick, am skip them.
  Code: `.githooks/pre-commit`, `.githooks/commit-msg`, `.githooks/staged_scan.py`, `.githooks/pre-merge-commit`. Record: `README.md`.
  Check: `tests/by_value/test_the_hooks.py`.
- **B16.** A hit is reported by the rule's name, never by the text that matched.
  Code: `reed/core/credscan.py`, `reed/core/privatescan.py`, `reed/shell/private_scan.py`. Record: `README.md`.
  Check: `tests/test_private_scan_cli.py`.
- **B17.** Every rule the scan itself ships takes time linear in the length of a line.
  Code: `reed/core/credscan.py`, `reed/core/privatescan.py`. Record: `reed/core/credscan.py`.
  Check: `tests/by_value/test_credscan.py`, `tests/by_value/test_privatescan.py`, in part.
- **B18.** A change to the credential rules only widens what they catch, apart from placeholders named in the code.
  Code: `reed/core/credscan.py`. Record: `reed/core/credscan.py`.
  Check: `tests/by_value/test_credscan.py`, in part.

## Callers

- **B19.** A repository that uses a Reed tool runs it from a pinned commit of Reed; the two shared files are copied, byte for byte.
  Code: `reed/shell/private_scan.py`, `reed/shell/on_base.py`, `shared/test_the_core_has_no_effects.py`, `CODING_STANDARDS_SHARED.md`. Record: `README.md`.
  Check: `review`.
- **B20.** A test run against a base commit counts as red only when an assertion failed; other errors are inconclusive.
  Code: `reed/core/onbase.py`. Record: `README.md`.
  Check: `tests/by_value/test_onbase.py`.
