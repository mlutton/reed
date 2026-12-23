# reed

Reed holds coding standards that several repositories share. It is also meant for small tools that each do one job; it has none yet.

## The shared files

- `CODING_STANDARDS_SHARED.md`: the shared coding standards.
- `shared/test_the_core_has_no_effects.py`: a check that a repository's core folder is free of effects. Its docstring says what it allows and what data file it needs beside it.

## Interface

Each repository that uses the two shared files commits its own byte-for-byte copy, so it stays at the version it copied. Nothing in Reed copies them out.

## Tests

`python3 -m unittest discover -s tests` runs the tests of the shared check.
