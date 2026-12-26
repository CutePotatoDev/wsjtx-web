"""Run with: python3 -m unittest discover -s tests"""
import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "server"))
import protocol  # noqa: E402


def text(s):
    return struct.pack(">I", len(s.encode())) + s.encode()


def header(type_id, client="WSJT-X"):
    return struct.pack(">III", protocol.MAGIC, 2, type_id) + text(client)


DECODE = (header(2) + struct.pack(">?IidI", True, 3723000, -10, 0.1, 1500)
          + text("~") + text("CQ K1ABC FN42") + struct.pack(">??", False, False))


class ProtocolTest(unittest.TestCase):
    def test_decode(self):
        m = protocol.parse(DECODE)
        self.assertEqual(m["type"], "Decode")
        self.assertEqual(m["fields"]["message"], "CQ K1ABC FN42")
        self.assertEqual(m["fields"]["time"], "01:02:03")
        self.assertEqual(m["fields"]["snr"], -10)

    def test_extra_trailing_fields_are_ignored(self):
        self.assertEqual(protocol.parse(DECODE + b"extra")["fields"],
                         protocol.parse(DECODE)["fields"])

    def test_unknown_type_is_not_an_error(self):
        m = protocol.parse(header(200) + b"anything")
        self.assertEqual(m["type"], "Unknown(200)")
        self.assertIsNone(m["fields"])

    def test_waterfall(self):
        data = (header(128) + struct.pack(">BBdd", 1, 2, 0.0, 2.9296875)
                + text("abc") + text("d") + text("10:00:00    20m"))
        m = protocol.parse(data)
        self.assertEqual(m["type"], "Waterfall")
        self.assertEqual((m["fields"]["rgb"], m["fields"]["spectrum"], m["fields"]["label"]),
                         ("YWJj", "ZA==", "10:00:00    20m"))
        # A newer extension version or another subtype is left alone.
        self.assertIsNone(protocol.parse(header(128) + b"\x02\x02rest")["fields"])
        request = protocol.waterfall_request("WSJT-X", 10)
        self.assertEqual(request[-6:], b"\x01\x01\x00\x00\x00\x0a")
        self.assertEqual(protocol.parse(request)["type"], "Extension")

    def test_graph_controls(self):
        m = protocol.parse(header(128) + b"\x01\x04" + text('{"start":{"value":0}}'))
        self.assertEqual((m["type"], m["fields"]["controls"]),
                         ("GraphState", '{"start":{"value":0}}'))
        request = protocol.graph_set("WSJT-X", "waterfallGain", -7)
        self.assertEqual(request[-23:],
                         b"\x01\x03" + text("waterfallGain") + struct.pack(">i", -7))

    def test_truncated_and_foreign_data_are_rejected(self):
        for bad in (DECODE[:-5], b"", b"hello world, not wsjt-x"):
            with self.assertRaises(protocol.ProtocolError):
                protocol.parse(bad)

    def test_datetime(self):
        # Julian day 2461373 is 2026-11-28
        raw = struct.pack(">qIB", 2461373, 3723000, 1)
        self.assertEqual(protocol.Reader(raw).datetime(), "2026-11-28T01:02:03Z")

    def test_band_controls(self):
        m = protocol.parse(header(128) + b"\x01\x06" + text('{"band":"20m"}'))
        self.assertEqual((m["type"], m["fields"]["state"]), ("MainState", '{"band":"20m"}'))
        self.assertEqual(protocol.press("W", "pb40")[-10:], b"\x01\x05" + text("pb40"))
        self.assertEqual(protocol.band_row("W", 3)[-6:], b"\x01\x07\x00\x00\x00\x03")

    def test_checkboxes(self):
        self.assertEqual(protocol.check_set("W", "cbAutoSeq", True)[-16:],
                         b"\x01\x08" + text("cbAutoSeq") + b"\x01")

    def test_lines(self):
        m = protocol.parse(header(128) + b"\x01\x10" + text("{}"))
        self.assertEqual((m["type"], m["fields"]["change"]), ("Lines", "{}"))
        self.assertTrue(protocol.lines_again("W").endswith(b"\x01\x11"))
        self.assertTrue(protocol.line_click("W", "{}").endswith(b"\x01\x12" + text("{}")))

    def test_level(self):
        m = protocol.parse(header(128) + b"\x01\x0a" + struct.pack(">BBBI", 61, 63, 62, 0x55AA55))
        self.assertEqual(m["type"], "Level")
        self.assertEqual(m["fields"], {"bar": 61, "peak": 63, "reading": 62, "rgb": 0x55AA55})

    def test_log_answer(self):
        self.assertEqual(protocol.log_answer("W", True, "{}")[-9:], b"\x01\x0b\x01" + text("{}"))
        self.assertEqual(protocol.log_answer("W", False, "{}")[-9:], b"\x01\x0b\x00" + text("{}"))

    def test_cq_row(self):
        self.assertEqual(protocol.cq_row("W", 2)[-6:], b"\x01\x0c\x00\x00\x00\x02")

    def test_config(self):
        self.assertTrue(protocol.config("W", "A", "clone").endswith(
            b"\x01\x0d" + text("A") + text("clone") + text("")))

    def test_file_menu(self):
        self.assertTrue(protocol.file_menu("W", "actionOpen", "a.wav").endswith(
            b"\x01\x0e" + text("actionOpen") + text("a.wav")))

    def test_settings(self):
        self.assertTrue(protocol.settings("W", "{}").endswith(b"\x01\x0f" + text("{}")))

    def test_close(self):
        m = protocol.parse(protocol.close("WSJT-X"))
        self.assertEqual((m["type"], m["id"]), ("Close", "WSJT-X"))

    def test_replay(self):
        m = protocol.parse(protocol.replay("WSJT-X"))
        self.assertEqual((m["type"], m["id"]), ("Replay", "WSJT-X"))


if __name__ == "__main__":
    unittest.main()
