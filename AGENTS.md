# Working on Reed

This is a public repository: nothing in any file, commit message or pull request may hold contact details, credentials, personal data, home-folder or other private paths, host names, network addresses, a person's name, a link to a session, or a private ticket number.

## Everyone

- Work in your own git worktree beside the clone, made from `origin/main`. Leave the main clone and other worktrees as they are.
- The rules are in `CODING_STANDARDS_SHARED.md`, then `CODING_STANDARDS.md`.
- The check command is `./checks/all.sh`. A test run by hand starts under `ulimit -f 200000; ulimit -v 4000000`.
- A test file under `tests/` that starts a process takes its environment from `tests/testenv.py`.
- `reed/core/credscan.py` is a module of scanning functions with no command line. `reed/core/privatescan.py` builds rules from parsed settings and applies them; `reed/shell/private_scan.py` is the command that runs both (`README.md`, The private-text scan). Rules belong to the repository that uses the scan: the rules here, in `examples/`, are made up.
- Reed is the source of `CODING_STANDARDS_SHARED.md`, `shared/test_the_core_has_no_effects.py`, `ruff-shared.toml`, `shared/check_lint.py` and `shared/check_bool_numbers.py`. Other repositories copy these files byte for byte. Change them in Reed by pull request only when the ticket says so. Keep repository-specific settings out of them and update a check's tests in the same pull request.
- See the README for Ruff setup, repository rules, the known-breaks list and what lint does not catch.
- Merging and repository settings are the owner's.

## When you build

- Run `code-review` before handoff, with the merge base as the fixed point and the ticket as the spec.
- Pull request text says that an AI agent opened it and that the owner merges.
