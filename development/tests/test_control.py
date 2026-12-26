"""Browser commands, catching up after a break and the datagrams sent to WSJT-X."""
import asyncio
import base64
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "server"))
import app        # noqa: E402
import commands   # noqa: E402
import protocol   # noqa: E402


class Transport:
    def __init__(self):
        self.sent = []

    def sendto(self, data, address):
        self.sent.append(protocol.parse(data)["type"])


class ControlTest(unittest.TestCase):
    def setUp(self):
        self.relay = app.Relay()
        self.relay.transport = self.transport = Transport()
        self.relay.address, self.relay.client_id = ("127.0.0.1", 1), "WSJT-X"
        self.relay.online = True
        self.a, self.b = asyncio.Queue(100), asyncio.Queue(100)
        self.relay.clients = {self.a: "main", self.b: "main"}

    def ask(self, queue, cmd, **values):
        self.transport.sent.clear()
        self.relay.request(queue, {"cmd": cmd, **values})
        return self.transport.sent

    def test_every_page_can_control(self):
        self.assertEqual(self.ask(self.a, "erase"), ["Clear"])
        self.assertEqual(self.ask(self.b, "halt"), ["HaltTx"])

    def test_pages_leaving_never_stop_a_qso(self):
        self.transport.sent.clear()
        self.relay.drop(self.a)
        self.relay.drop(self.b)
        self.relay.drop(self.b)                    # dropping twice is harmless
        self.assertEqual(self.transport.sent, [])

    def lines(self, rev, at, remove, texts, reset=False, epoch=7, number=0):
        self.relay.update_list(json.dumps(
            {"list": number, "epoch": epoch, "rev": rev, "reset": reset, "at": at,
             "remove": remove, "lines": [{"t": t} for t in texts]}))

    def band(self):
        return [d["t"] for d in self.relay.lists["band"]["lines"]]

    def test_lists_follow_wsjtx(self):
        self.lines(1, 0, 0, ["a", "b"], reset=True)
        self.lines(2, 2, 0, ["c"])
        self.assertEqual(self.band(), ["a", "b", "c"])
        self.assertFalse(self.relay.lists["band"]["top"])
        self.lines(3, 1, 2, ["B"])
        self.lines(4, 0, 0, ["new"])               # a period put at the top
        self.assertEqual(self.band(), ["new", "a", "B"])
        self.assertTrue(self.relay.lists["band"]["top"])
        self.lines(1, 0, 0, ["x"], reset=True, epoch=8)
        self.assertEqual(self.band(), ["x"])

    def test_a_missed_change_asks_for_everything(self):
        self.lines(1, 0, 0, ["a"], reset=True)
        self.relay.transport.sent.clear()
        self.lines(3, 1, 0, ["c"])                 # revision 2 never came
        self.assertEqual((self.band(), self.relay.transport.sent), (["a"], ["Extension"]))
        self.relay.asked_again = 0
        self.lines(2, 5, 0, ["z"])                 # outside the list
        self.lines(2, 1, 0, ["b"], epoch=9)        # another run
        self.assertEqual(self.band(), ["a"])
        self.relay.update_list("not json")

    def test_returning_page_gets_only_what_it_missed(self):
        self.lines(1, 0, 0, ["a"], reset=True)
        first = self.relay.snapshot("main")
        self.assertEqual((first["resume"], first["lists"]["band"]["lines"]), (False, [{"t": "a"}]))
        self.lines(2, 1, 0, ["b"])
        again = self.relay.snapshot("main", first["epoch"], first["seq"])
        self.assertTrue(again["resume"])
        self.assertEqual([c["lines"] for c in again["changes"]], [[{"t": "b"}]])
        for rev in range(3, app.CHANGES + 10):     # more than is kept
            self.lines(rev, 0, 1, ["c"])
        late = self.relay.snapshot("main", first["epoch"], first["seq"])
        self.assertFalse(late["resume"])
        self.assertIn("lists", late)
        self.assertFalse(self.relay.snapshot("main", "other", late["seq"])["resume"])

    def test_history_rows_are_packed_without_loss(self):
        def row(seq, colours):
            return {"seq": seq, "start": 0.0, "step": 2.9, "spectrum": "", "label": "",
                    "rgb": base64.b64encode(bytes(v for c in colours for v in c)).decode()}

        many = [(i % 256, i // 256, 7) for i in range(300)]
        rows = [row(1, many), row(2, [(1, 2, 3), (4, 5, 6), (1, 2, 3)]), row(3, [(4, 5, 6)])]
        packed, palette = app.pack_rows(rows)
        self.assertEqual([r["seq"] for r in packed], [1, 2, 3])
        self.assertEqual(packed[0], rows[0])           # too many colours: unchanged
        palette = base64.b64decode(palette)
        self.assertEqual(len(palette), 6)
        for original, small in zip(rows[1:], packed[1:]):
            self.assertNotIn("rgb", small)
            rgb = b"".join(palette[3 * i:3 * i + 3] for i in base64.b64decode(small["idx"]))
            self.assertEqual(rgb, base64.b64decode(original["rgb"]))

    def test_values_are_checked(self):
        for request in ({"cmd": "free_text", "text": ""}, {"cmd": "reply"}, {"cmd": "mode", "mode": "FT4"},
                        {"cmd": "rx_df", "rx_df": "1500"}, {"cmd": "rx_df", "rx_df": 99999},
                        {"cmd": "dx", "dx_call": "<script>"}, {"cmd": "dx", "dx_call": 5},
                        {"cmd": "graph", "name": "geometry", "value": 1},
                        {"cmd": "graph", "name": "start", "value": "0"},
                        {"cmd": "graph", "name": "spectrum", "value": 5},
                        {"cmd": "band_button", "id": "stopTxButton"},
                        {"cmd": "band_button", "id": 20},
                        {"cmd": "band_row", "row": -1},
                        {"cmd": "check", "id": "cbMenus", "value": True},
                        {"cmd": "check", "id": "cbAutoSeq", "value": 1},
                        {"cmd": "button", "id": "tuneButton"},
                        {"cmd": "log", "accept": "yes"},
                        {"cmd": "log", "accept": True, "fields": {"band": "20m"}},
                        {"cmd": "log", "accept": True, "fields": {"name": "a\nb"}},
                        {"cmd": "log", "accept": True, "fields": {"call": "<x>"}},
                        {"cmd": "button", "id": "txb7"},
                        {"cmd": "cq_row", "row": -1},
                        {"cmd": "cq_row", "row": "1"},
                        {"cmd": "config", "name": "A", "action": "reset"},
                        {"cmd": "config", "name": "", "action": "clone"},
                        {"cmd": "config", "name": "A", "action": "rename", "new_name": "a/b"},
                        {"cmd": "config", "name": "A", "action": "rename", "new_name": " "},
                        {"cmd": "config", "name": "A", "action": "delete", "new_name": "x"},
                        {"cmd": "file", "action": "actionExit"},
                        {"cmd": "file", "action": "actionSettings"},
                        {"cmd": "file", "action": "actionOpen", "recording": "/etc/a.wav"},
                        {"cmd": "file", "action": "actionOpen", "recording": "../a.wav"},
                        {"cmd": "file", "action": "actionOpen", "recording": "a.txt"},
                        {"cmd": "file", "action": "actionErase_ALL_TXT", "recording": "a.wav"},
                        {"cmd": "settings", "verb": "reset"},
                        {"cmd": "settings", "verb": "tab", "index": -1},
                        {"cmd": "settings", "verb": "set", "name": "a b", "value": 1},
                        {"cmd": "settings", "verb": "set", "name": "ok", "value": None},
                        {"cmd": "settings", "verb": "set", "name": "ok", "value": "a\nb"},
                        {"cmd": "line", "list": "all", "index": 0, "text": "a"},
                        {"cmd": "line", "list": "rx", "index": -1, "text": "a"},
                        {"cmd": "line", "list": "rx", "index": 0, "text": ""},
                        {"cmd": "line", "list": "rx", "index": 0, "text": "a", "ctrl": 1},
                        {"cmd": "settings", "verb": "highlight", "row": 0, "item": "CQ", "action": "fg", "value": "red"},
                        {"cmd": "settings", "verb": "highlight", "row": -1, "item": "CQ", "action": "up"},
                        {"cmd": "settings", "verb": "highlight", "row": 0, "item": "CQ", "action": "drop"},
                        {"cmd": "settings", "verb": "highlight", "row": 0, "item": "CQ", "action": "check", "value": 1},
                        {"cmd": "settings", "verb": "press", "name": "a b"},
                        {"cmd": "quit"}):
            with self.assertRaises(commands.Refused, msg=request):
                commands.build(request, "WSJT-X")

    def test_datagram_layout(self):
        r = protocol.Reader(protocol.configure("W", rx_df=1200))
        [r.u32() for _ in range(3)], r.text()
        self.assertEqual((r.text(), r.u32(), r.text(), r.boolean(), r.u32(), r.u32(),
                          r.text(), r.text(), r.boolean(), r.remaining()),
                         ("", protocol.NOT_APPLICABLE, "", False, protocol.NOT_APPLICABLE,
                          1200, "", "", False, 0))


if __name__ == "__main__":
    unittest.main()
