"""Run with: python3 -m unittest discover -s tests (needs the installed WSJT-X tools)."""
import array
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import radio    # noqa: E402
import station  # noqa: E402


@unittest.skipUnless((station.PREFIX / "ft8sim").exists(), "ft8sim not installed")
class RadioTest(unittest.TestCase):
    def test_base_frequency(self):
        for wanted in (600, 1500, 2437):
            audio = station.synthesize("N1SIM N0TST -12", wanted, 1.0)
            self.assertAlmostEqual(radio.base_frequency(audio), wanted, delta=3)

    def test_silence(self):
        self.assertIsNone(radio.base_frequency(array.array("h", bytes(24000))))


if __name__ == "__main__":
    unittest.main()
