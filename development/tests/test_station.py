"""Run with: python3 -m unittest discover -s tests"""
import array
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import station  # noqa: E402


def fake_audio(message, frequency, level):
    return array.array("h", [1] * 180000)


class StationTest(unittest.TestCase):
    def setUp(self):
        self.sent = []
        self.band = station.Band(10, seed=1, calling=0, make=fake_audio, say=self.sent.append)
        self.first = self.band.stations[0]

    def slot(self, number):
        self.sent.clear()
        self.band.chunk(number * 15, 0, 1200)
        return [line.split(": ", 1)[1] for line in self.sent]

    def test_random_stations(self):
        stations = station.random_stations(10, random.Random(7))
        self.assertEqual(len({s.call for s in stations}), 10)
        for s in stations:
            self.assertRegex(s.call, r"^[A-Z0-9]{1,2}\dQ[A-Z]{2}$")
            self.assertRegex(s.grid, station.GRID)
            self.assertTrue(300 <= s.frequency < 2750)
        spread = sorted(s.frequency for s in stations)
        self.assertGreaterEqual(min(b - a for a, b in zip(spread, spread[1:])), 80)
        again = station.random_stations(10, random.Random(7))
        self.assertEqual([s.call for s in stations], [s.call for s in again])

    def test_we_answer_their_cq(self):
        call = self.first.call
        report = f"{self.first.report:+03d}"
        exchange = ((f"{call} N0TST AA00", f"N0TST {call} {report}"),
                    (f"{call} N0TST R-12", f"N0TST {call} RR73"),
                    (f"{call} N0TST 73", None))
        for number, (ours, theirs) in zip((1, 3, 5), exchange):
            self.band.heard(number * 15, ours)
            self.assertEqual(self.slot(number + 1), [theirs] if theirs else [])
        self.assertEqual(self.slot(8), [])

    def test_calls_cq_again_right_after_a_contact(self):
        for ours in ("N0TST R-12", "N0TST RR73", "N0TST 73"):
            band = station.Band(1, seed=4, calling=1.0, make=fake_audio, say=self.sent.append)
            call = band.stations[0].call                      # calls in even slots
            band.heard(15, f"{call} {ours}")
            heard = []
            for number in range(2, 14):      # six of its own slots
                self.sent.clear()
                band.chunk(number * 15, 0, 1200)
                heard += [line.split(": ", 1)[1] for line in self.sent]
            self.assertEqual(heard[-3:], [f"CQ {call} {band.stations[0].grid}"] * 3, (ours, heard))
            if ours == "N0TST 73":                            # done: no pause at all
                self.assertEqual(len([m for m in heard if m.startswith("CQ ")]), 6, heard)

    def test_some_answer_our_cq(self):
        self.band.heard(0, "CQ N0TST AA00")
        replies = self.slot(1)
        self.assertTrue(1 <= len(replies) <= 3)
        self.assertTrue(all(r.startswith("N0TST ") for r in replies))
        chosen = replies[0].split()[1]
        self.band.heard(30, f"{chosen} N0TST -07")       # pick one, the others stop
        self.assertEqual(len(self.slot(3)), 1)
        self.assertIn(f"N0TST {chosen} R", self.sent[0])
        self.band.heard(60, f"{chosen} N0TST RR73")
        self.assertEqual(self.slot(5), [f"N0TST {chosen} 73"])
        self.assertEqual(self.slot(7), [])

    def test_unanswered_message_repeats_three_times(self):
        self.band.heard(0, f"{self.first.call} N0TST AA00")
        self.assertEqual([len(self.slot(n)) for n in range(1, 9)], [1, 0, 1, 0, 1, 0, 0, 0])

    def test_new_reply_replaces_a_repeat_that_just_started(self):
        call = self.first.call
        self.band.heard(0, f"{call} N0TST AA00")
        self.slot(1)
        self.assertEqual(len(self.slot(3)), 1)                # repeat begins
        self.band.heard(30, f"{call} N0TST R-12")             # decoded just after
        self.sent.clear()
        self.band.chunk(45, 12000, 1200)
        self.assertEqual(len(self.sent), 1)
        self.assertIn("RR73", self.sent[0])

    def test_late_reply_waits_for_its_next_turn(self):
        self.band.heard(0, f"{self.first.call} N0TST AA00")
        self.assertIsNone(self.band.chunk(15, 5 * 12000, 1200))
        self.assertEqual(len(self.slot(3)), 1)

    def test_stations_call_in_their_own_slots(self):
        band = station.Band(10, seed=2, calling=1.0, make=fake_audio, say=self.sent.append)
        for n in range(4):
            self.sent.clear()
            for part in range(3):                      # asked for every 0.1 s
                band.chunk(n * 15, part * 1200, 1200)
            calls = [line.split()[1] for line in self.sent]
            self.assertEqual(sorted(calls),
                             sorted(s.call for s in band.stations if s.parity == n % 2))

    def test_chunk_mixes_everyone_on_air(self):
        band = station.Band(10, seed=3, calling=1.0, make=fake_audio, say=self.sent.append)
        self.assertEqual(band.chunk(0, 0, 4), [5, 5, 5, 5])

    def test_unrelated_messages_are_ignored(self):
        for text in ("K1ABC N0TST AA00", "TNX 73", ""):
            self.band.heard(0, text)
        self.assertEqual(self.slot(1), [])


if __name__ == "__main__":
    unittest.main()
