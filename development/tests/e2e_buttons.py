"""Monitor, Stop, Decode and Log QSO through the web server.

Needs start.sh with the patched WSJT-X and the virtual bands. It adds a QSO with a
made-up station to the WSJT-X log (remove it afterwards) and cancels a dialog.
"""
import asyncio
from pathlib import Path

import aiohttp

from lists import Lists

LOG = Path.home() / ".local/share/WSJT-X/wsjtx.log"


async def main():
    async with aiohttp.ClientSession() as session:
        async with session.ws_connect("http://127.0.0.1:8073/ws", max_msg_size=0) as ws:
            m = await ws.receive_json()
            status, state, lists, levels = m["status"], m["main"], Lists(), []
            book = m["logbook"]

            async def until(done, what, seconds=20):
                nonlocal status, state, book
                async with asyncio.timeout(seconds):
                    while not (status and state and done()):
                        m = await ws.receive_json()
                        lists.feed(m)
                        if m["event"] == "status":
                            status = m["data"]
                        elif m["event"] == "main":
                            state = m["data"]
                        elif m["event"] == "logbook":
                            book = m["data"]
                        elif m["event"] == "level":
                            levels.append(m["data"]["bar"])
                print("ok  ", what)

            def action(name):
                return next(a for a in state["actions"] if a["id"] == name)

            async def send(cmd, **values):
                await ws.send_json({"cmd": cmd, **values})

            await send("halt")
            await until(lambda: "actions" in state and not status["tx_enabled"], "buttons reported")
            print("    ", state["actions"])
            if not action("monitorButton")["on"]:
                await send("button", id="monitorButton")
            await until(lambda: action("monitorButton")["on"], "monitoring")

            await send("button", id="stopButton")
            await until(lambda: not action("monitorButton")["on"], "Stop: monitoring off")
            await asyncio.sleep(1)
            levels.clear()
            await until(lambda: len(levels) >= 1 or True, "(meter settling)")
            await send("button", id="monitorButton")
            await until(lambda: action("monitorButton")["on"] and levels and levels[-1] > 0,
                        "Monitor: receiving again")
            await send("button", id="monitorButton")
            await until(lambda: not action("monitorButton")["on"], "Monitor again: off")
            await send("button", id="monitorButton")
            await until(lambda: action("monitorButton")["on"], "Monitor: on")

            lists.decodes.clear()
            await until(lambda: lists.decodes and not status["decoding"], "a decoded period", 60)
            await until(lambda: not status["decoding"], "decoder idle")
            await send("button", id="DecodeButton")
            await until(lambda: status["decoding"] or action("DecodeButton")["on"],
                        "Decode: decoder runs again", 8)
            await until(lambda: not status["decoding"], "and finishes")

            # Log QSO: refused without a DX call, then a dialog to fill and accept.
            await until(lambda: True, "waiting for a station")
            await until(lambda: any(d["message"].startswith("CQ ") for d in lists.decodes), "a CQ", 60)
            call = next(d for d in reversed(lists.decodes) if d["message"].startswith("CQ "))["message"].split()[1]
            await send("dx", dx_call=call, dx_grid="KO24")
            await until(lambda: status["dx_call"] == call and action("logQSOButton")["enabled"],
                        f"DX call {call}: Log QSO usable")
            before = len(LOG.read_text().splitlines())
            await send("button", id="logQSOButton")
            await until(lambda: state["log"]["open"], "dialog open")
            print("    ", state["log"])
            await send("log", accept=False, fields={})
            await until(lambda: not state["log"]["open"], "Cancel closes it")
            await asyncio.sleep(1)
            assert len(LOG.read_text().splitlines()) == before
            print("ok   nothing logged after Cancel")
            await send("button", id="logQSOButton")
            await until(lambda: state["log"]["open"], "dialog open again")
            await send("log", accept=True, fields={"call": call, "grid": "KO24", "sent": "-07",
                                                   "rcvd": "+03", "name": "Web test",
                                                   "comments": "from web", "txPower": "5"})
            await until(lambda: not state["log"]["open"], "OK: dialog closed")
            await asyncio.sleep(1)
            lines = LOG.read_text().splitlines()
            assert len(lines) == before + 1 and call in lines[-1] and "from web" in lines[-1]
            print("ok   written to wsjtx.log:", lines[-1])
            await until(lambda: book["qsos"] and book["qsos"][-1][1] == call
                        and book["qsos"][-1][5:] == ["-07", "+03"], "and shown in the logged QSOs")
            print("    ", book["total"], book["qsos"][-1])
            print("PASSED")


asyncio.run(main())
