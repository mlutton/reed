# Working on Reed

This is a public repository: nothing in any file, commit message or pull request may hold contact details, credentials, personal data, home-folder or other private paths, host names, network addresses, a person's name, a link to a session, or a private ticket number.

## Everyone

- Work in your own git worktree beside the clone, made from `origin/main`. Leave the main clone and other worktrees as they are.
- The rules are in `CODING_STANDARDS_SHARED.md`, then `CODING_STANDARDS.md`.
- The check command is `python3 -m unittest discover -s tests`. A test run starts under `ulimit -f 200000; ulimit -v 4000000`.
- `CODING_STANDARDS_SHARED.md` and `shared/test_the_core_has_no_effects.py` are copied byte for byte into other repositories: change them only when the ticket says so, and keep them free of anything that holds for one repository only.
- Merging and repository settings are the owner's.

## When you build

- Run `code-review` before handoff, with the merge base as the fixed point and the ticket as the spec.
- Pull request text says that an AI agent opened it and that the owner merges.
