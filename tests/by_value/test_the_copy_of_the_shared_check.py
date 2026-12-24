"""The copy of the shared core check that this repository runs is byte for byte the source.

The source is `shared/test_the_core_has_no_effects.py`; a change goes there and is copied here.
"""

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class TheCopy(unittest.TestCase):
    def test_it_is_identical_to_the_source(self):
        source = (ROOT / "shared" / "test_the_core_has_no_effects.py").read_bytes()
        copy = (ROOT / "tests" / "by_value" / "test_the_core_has_no_effects.py").read_bytes()
        self.assertEqual(copy, source)


if __name__ == "__main__":
    unittest.main()
