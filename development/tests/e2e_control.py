"""End to end: drive WSJT-X through the web server only.

Needs start.sh (which starts the virtual bands). Takes some minutes.
"""
import asyncio
import json
import time

import aiohttp

from lists import Lists

URL = "http://127.0.0.1:8073/ws"


class Browser:
    def __init__(self, session):
        self.session = session
        self.status = None
        self.seq, self.epoch, self.resume, self.missed = 0, "", False, []
        self.lists = Lists()
        self.notices = []

    async def open(self, query=""):
        self.ws = await self.session.ws_connect(URL + query, max_msg_size=0)
        self.task = asyncio.create_task(self.read())
        await self.until(lambda: self.status, 20, "first status")
        return self

    async def read(self):
        async for message in self.ws:
            m = json.loads(message.data)
            if isinstance(m.get("data"), dict) and "seq" in m["data"]:
                self.seq = max(self.seq, m["data"]["seq"])
            self.lists.feed(m)
            if m["event"] == "snapshot":
                self.epoch, self.resume = m["epoch"], m["resume"]
                self.missed = m.get("changes", [])
                self.seq = max(self.seq, m["seq"])
                self.status = m["status"]
            elif m["event"] == "status":
                self.status = m["data"]
            elif m["event"] == "notice":
                self.notices.append(m["data"])

    async def send(self, cmd, **values):
        await self.ws.send_json({"cmd": cmd, **values})

    async def until(self, test, seconds, what):
        end = time.time() + seconds
        while not test():
            if time.time() > end:
                raise AssertionError("timed out waiting for " + what)
            await asyncio.sleep(0.2)

    async def expect(self, seconds, what, **wanted):
        await self.until(lambda: all(self.status[k] == v for k, v in wanted.items()),
                         seconds, what)
        print("ok  ", what, flush=True)


def ok(text):
    print("ok  ", text, flush=True)


async def main():
    async with aiohttp.ClientSession() as session:
        me = await Browser(session).open()
        other = await Browser(session).open()

        await me.send("rx_df", rx_df=1234)
        await me.expect(10, "Rx frequency set", rx_df=1234)
        await me.send("dx", dx_call="k1abc", dx_grid="fn42")
        await me.expect(10, "DX call and grid set", dx_call="K1ABC", dx_grid="FN42")
        await me.send("button", id="ft4Button")
        await me.expect(15, "mode FT4", mode="FT4")
        print("     FT4 frequency:", me.status["dial_frequency"])
        await me.send("button", id="ft8Button")
        await me.expect(15, "mode FT8", mode="FT8", dial_frequency=14074000)
        await me.send("erase")
        await me.until(lambda: not me.lists.band, 10, "erase")
        me.lists.decodes.clear()
        ok("erase")

        def cq():
            return next((d for d in reversed(me.lists.decodes)
                         if d["message"].startswith("CQ ")), None)

        await me.until(cq, 200, "a simulated CQ")
        target = cq()
        call = target["message"].split()[1]
        await me.ws.send_json(me.lists.double_click(target))
        await me.expect(10, f"answering {call} enables Tx", dx_call=call, tx_enabled=True)
        await me.until(lambda: any(d["message"].startswith(f"N0TST {call} ")
                                   and d["message"].endswith("73") for d in me.lists.decodes),
                       240, "RR73 from the station")
        ok("station sent RR73")
        await me.until(lambda: me.status["transmitting"] and me.status["tx_message"].strip()
                       .endswith("73"), 60, "our 73")
        await me.expect(60, "QSO finished, Tx off", transmitting=False, tx_enabled=False)

        # All pages disappear in the middle of a QSO; it must still complete.
        await other.ws.close()
        me.lists.decodes.clear()
        await me.until(cq, 200, "another CQ")
        target = cq()
        call = target["message"].split()[1]
        await me.ws.send_json(me.lists.double_click(target))
        await me.expect(60, "transmitting again", transmitting=True)
        await asyncio.sleep(1)
        epoch, seen = me.epoch, me.seq
        await me.ws.close()
        print("     all pages closed, waiting 150 s", flush=True)
        await asyncio.sleep(150)
        back = await Browser(session).open(f"?epoch={epoch}&since={seen}")
        assert back.resume and all(c["seq"] > seen for c in back.missed)
        missed = [d["t"] for c in back.missed if c["list"] == "rx" for d in c["lines"]]
        assert any(f"N0TST {call} " in t and "73" in t for t in missed), missed
        assert any(f"{call} N0TST 73" in t for t in missed), missed
        ok(f"QSO with {call} completed with no page open")
        ok(f"returning page received the {len(missed)} lines it missed")
        await back.expect(30, "Tx off after the QSO", tx_enabled=False)
        other = back

        def cq_line():
            return next(((i, t) for i, t in reversed(list(enumerate(other.lists.band)))
                         if " CQ " in t and time.strftime("%H%M", time.gmtime()) <= t[:4]), None)

        await other.until(cq_line, 200, "a CQ line")
        index, text = cq_line()
        await other.send("line", list="band", index=index, text=text)      # double click
        await other.expect(60, "transmitting", transmitting=True)
        await other.send("halt")
        await other.expect(10, "Halt Tx", transmitting=False, tx_enabled=False)
        await other.send("free_text", text="tnx 73")
        await asyncio.sleep(2)
        print("     free text sent; refusals:", other.notices)
        sent = [t for t in other.lists.rx if " Tx " in t]
        assert sent, "no transmit line received"
        ok(f"transmit lines: {sent[-3:]}")
        print("ALL PASSED")


asyncio.run(main())
