"""The environment a test passes to a process it starts.

A git hook sets `GIT_DIR` and other `GIT_*` variables, and a process that inherits them works on the
caller's repository instead of the test's throwaway one.
"""
import os


def env():
    """The caller's environment without any `GIT_*` variable."""
    return {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
