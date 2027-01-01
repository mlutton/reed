# Reed building blocks

Reed holds the shared coding standards and checkers that repositories copy or run. These are the patterns its code reuses: a change follows them,
and departs only on the owner's ruling, named in its pull request. A rule whose `Record:` is `CODING_STANDARDS_SHARED.md` allows no departure,
because that file does not let a repository loosen it. A rule changes by its own pull request.
`Code:` is where the pattern lives. `Record:` is the file that states the rule or its reason, or `none`. `Check:` is how the rule is held: a test or
check (`in part` when it holds only part of the rule), `review` when only a reader can judge it.

## Shared standards

- **B1.** Reed holds the source of the shared standards, core check, lint settings, lint check and whole-number check; a copy elsewhere is made from it.
  Code: `CODING_STANDARDS_SHARED.md`, `shared/test_the_core_has_no_effects.py`, `ruff-shared.toml`, `shared/check_lint.py`,
  `shared/check_bool_numbers.py`. Record: `AGENTS.md`.
  Check: `tests/by_value/test_the_copy_of_the_shared_check.py`, in part.
- **B2.** A shared file is changed at its source and copied out again, never edited where it was copied to.
  Code: `CODING_STANDARDS_SHARED.md`, `shared/test_the_core_has_no_effects.py`, `ruff-shared.toml`, `shared/check_lint.py`,
  `shared/check_bool_numbers.py`. Record: `AGENTS.md`.
  Check: `tests/by_value/test_the_copy_of_the_shared_check.py`, in part.

## Design of every tool

- **B3.** In new and changed code, a decision is a pure function whose arguments are its only inputs and whose result is its only effect.
  Code: `reed/core`. Record: `CODING_STANDARDS_SHARED.md`.
  Check: `tests/by_value/test_the_core_has_no_effects.py`, in part.
- **B4.** In new and changed code, what touches the world is a thin shell that gathers facts, asks the core and acts on the answer.
  Code: `reed/shell/private_scan.py`, `reed/shell/on_base.py`. Record: `CODING_STANDARDS_SHARED.md`.
  Check: `review`.
- **B5.** The present time is an argument of the decision; a timer only fires, and no count of firings is kept.
  Code: none. Record: `CODING_STANDARDS_SHARED.md`.
  Check: `tests/by_value/test_the_core_has_no_effects.py`, in part.
- **B6.** A new guard that cannot tell refuses in one line, a fix only as **Fail closed** allows. Over open input it may let the input through, documented.
  Code: `.githooks/pre-commit`, `reed/shell/private_scan.py`. Record: `CODING_STANDARDS_SHARED.md`.
  Check: `tests/test_private_scan_cli.py`, in part.
- **B7.** A new or changed exit code of a tool means one thing, and the tool's header lists it.
  Code: `reed/shell/private_scan.py`, `reed/shell/on_base.py`, `checks/all.sh`. Record: `CODING_STANDARDS_SHARED.md`.
  Check: `review`.
- **B8.** A new decision is tested in one process from a table of cases; the shell is tested by running the real file.
  Code: `tests/by_value`, `tests/test_private_scan_cli.py`, `tests/test_on_base_cli.py`. Record: `CODING_STANDARDS_SHARED.md`.
  Check: `review`.
- **B9.** The check fails a core module that imports from outside the core, or uses a built-in, beyond what the check's data file lists.
  Code: `shared/test_the_core_has_no_effects.py`, `tests/by_value/core_check_data.json`. Record: `shared/test_the_core_has_no_effects.py`.
  Check: `tests/by_value/test_the_core_has_no_effects.py`.
- **B10.** A new guard over a known set of entries names what it lets through and refuses the rest.
  Code: `.githooks/staged_scan.py`, `shared/test_the_core_has_no_effects.py`. Record: `CODING_STANDARDS_SHARED.md`.
  Check: `tests/by_value/test_staged_scan_decision.py`, in part.
- **B11.** A fault in a new guard's own code refuses; only a guard over open input may let the input through, as **Fail closed** allows, and documents it.
  Code: `reed/shell/private_scan.py`. Record: `CODING_STANDARDS_SHARED.md`.
  Check: `tests/test_private_scan_cli.py`, in part.
- **B21.** A check that a value is a whole number refuses True and False.
  Code: `shared/check_bool_numbers.py`. Record: `shared/check_bool_numbers.py`.
  Check: `shared/check_bool_numbers.py`, run by `checks/all.sh`, in part.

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

- **B15.** Without --no-verify, hooks stop a git commit or git merge commit lacking the clone's no-reply address or a clean scan of message and staged changes.
  Code: `.githooks/pre-commit`, `.githooks/commit-msg`, `.githooks/staged_scan.py`, `.githooks/pre-merge-commit`. Record: `README.md`.
  Check: `tests/by_value/test_the_hooks.py`, in part.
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

- **B19.** A repository connects a Reed tool by a pinned commit of Reed, and takes the shared files it uses as byte-for-byte copies.
  Code: `reed/shell/private_scan.py`, `reed/shell/on_base.py`, `shared/test_the_core_has_no_effects.py`, `CODING_STANDARDS_SHARED.md`,
  `ruff-shared.toml`, `shared/check_lint.py`, `shared/check_bool_numbers.py`. Record: `README.md`.
  Check: `review`.
- **B20.** A test run against a base commit counts as red only when an assertion failed; a load or run error alone is inconclusive.
  Code: `reed/core/onbase.py`. Record: `README.md`.
  Check: `tests/by_value/test_onbase.py`.
