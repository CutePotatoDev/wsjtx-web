import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "server"))

import logbook  # noqa: E402

HEADER = b"ADIF Export\n<adif_ver:5>3.1.1\n<eoh>\n"
ONE = (b"<call:5>N1SIM <gridsquare:4>FN42 <mode:3>FT8 <rst_sent:3>+12 <rst_rcvd:3>-05 "
       b"<qso_date:8>20261128 <time_on:6>175030 <qso_date_off:8>20261128 <time_off:6>175241 "
       b"<band:3>20m <eor>\n")
TWO = (b"<CALL:6>ES1QYJ <MODE:4>MFSK <SUBMODE:3>FT4 <QSO_DATE:8>20261130 <TIME_ON:4>1801 "
       b"<comment:9>a <eor> b <EOR>\n")


class LogbookTest(unittest.TestCase):
    def test_reads_records_and_follows_the_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "wsjtx_log.adi"
            book = logbook.Logbook(path)
            self.assertTrue(book.refresh())
            self.assertEqual((book.total, book.rows), (0, []))
            self.assertFalse(book.refresh())
            path.write_bytes(HEADER + ONE)
            self.assertTrue(book.refresh())
            self.assertEqual([q[:7] for q in book.rows], [["2026-11-28 17:52", "N1SIM", "FN42",
                                                           "20m", "FT8", "+12", "-05"]])
            first = book.rows[0][7]
            self.assertFalse(book.refresh())
            path.write_bytes(HEADER + ONE + TWO + b"<call:4>HALF <mode:3>FT8")
            self.assertTrue(book.refresh())
            self.assertEqual(book.total, 2)     # the unfinished one waits
            self.assertEqual(book.rows[1][:7],
                             ["2026-11-30 18:01", "ES1QYJ", "", "", "FT4", "", ""])
            self.assertEqual(book.rows[0][7], first)      # the same QSO keeps its id
            path.unlink()
            self.assertTrue(book.refresh())
            self.assertEqual(book.total, 0)

    def test_no_header(self):
        self.assertEqual([q["call"] for q, _ in logbook.records(ONE)], ["N1SIM"])

    def test_export_keeps_the_chosen_records_as_they_are(self):
        data = HEADER + ONE + TWO + b"<call:4>HALF"
        one, two = (logbook.ident(raw) for _, raw in logbook.records(data))
        self.assertEqual(logbook.export(data, {two}), HEADER + TWO)
        self.assertEqual(logbook.export(data, {one, two, "gone"}), HEADER + ONE + TWO)
        self.assertEqual(logbook.export(ONE, {one}), ONE)
        self.assertIsNone(logbook.export(data, {"gone"}))

    def test_only_the_newest_are_sent(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "log.adi"
            path.write_bytes(ONE * (logbook.SHOWN + 3))
            book = logbook.Logbook(path)
            book.refresh()
            self.assertEqual((book.total, len(book.rows)), (logbook.SHOWN + 3, logbook.SHOWN))


if __name__ == "__main__":
    unittest.main()
