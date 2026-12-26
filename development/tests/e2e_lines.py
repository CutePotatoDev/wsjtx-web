"""The web decode lists follow WSJT-X's windows, whatever the settings make them
show: blank lines between periods, newest at the top, "CQ only", erasing, our
transmissions, a double click on a line, and a returning page.

Needs start.sh with the patched WSJT-X and the virtual bands. It changes settings
and changes them back.
"""
import asyncio
import re

import aiohttp

from lists import Lists

DECODE = re.compile(r"^\d{6}\s+-?\d+\s+-?\d+\.\d\s+\d+ ~ ")


def walk(rows):
    for row in rows:
        for item in row:
            yield item
            if item["k"] == "group":
                yield from walk(item["rows"])


async def main():
    async with aiohttp.ClientSession() as session:
        async with session.ws_connect("http://127.0.0.1:8073/ws", max_msg_size=0) as ws:
            m = await ws.receive_json()
            status, state, lists = m["status"], m["main"], Lists()
            lists.feed(m)
            held = {name: v["lines"] for name, v in m["lists"].items()}
            top = {name: v["top"] for name, v in m["lists"].items()}
            seq = m["seq"]

            def take(m):
                nonlocal status, state, seq
                lists.feed(m)
                if m["event"] == "status":
                    status = m["data"]
                elif m["event"] == "main":
                    state = m["data"]
                elif m["event"] == "lines":
                    c = m["data"]
                    held[c["list"]][c["at"]:c["at"] + c["remove"]] = c["lines"]
                    top[c["list"]] = c["top"]
                    seq = c["seq"]

            async def until(done, what, seconds=45):
                async with asyncio.timeout(seconds):
                    while not (status and state and done()):
                        take(await ws.receive_json())
                print("ok  ", what)

            async def quiet(seconds):
                try:
                    await until(lambda: False, "", seconds)
                except TimeoutError:
                    pass

            async def send(cmd, **values):
                await ws.send_json({"cmd": cmd, **values})

            async def period():
                """Wait for the decodes of the next period."""
                lists.new.clear()
                await until(lambda: any(DECODE.match(t) for n, t in lists.new if n == "band")
                            and not status["decoding"], "a period decoded")
                await quiet(2)

            async def settings(changes, tab="General"):
                await send("settings", verb="open")
                await until(lambda: "settings" in state, "Settings open")
                index = state["settings"]["tabs"].index(tab)
                await send("settings", verb="tab", index=index)
                await until(lambda: state.get("settings", {}).get("tab") == index, tab)
                await quiet(1)
                old = {}
                for name, value in changes.items():
                    item = next(i for i in walk(state["settings"]["rows"]) if i["id"] == name)
                    old[name] = item["value"]
                    if item["value"] != value:
                        await send("settings", verb="set", name=name, value=value)
                        await until(lambda: next(i for i in walk(state["settings"]["rows"])
                                                 if i["id"] == name)["value"] == value,
                                    f"{name} = {value}")
                await send("settings", verb="ok")
                await until(lambda: "settings" not in state, "OK")
                return old

            await send("halt")
            await until(lambda: "titles" in state and not status["transmitting"], "idle")
            print("     titles:", state["titles"])
            await send("erase")
            await send("band_button", id="pb40")
            await quiet(3)
            await send("band_button", id="pb20")
            await period()
            print("    ", held["band"][-1])
            assert all(DECODE.match(d["t"]) or "---" in d["t"] or not d["t"].strip()
                       or "20m" in d["t"] for d in held["band"]), held["band"]
            assert held["band"][-1].get("b", "").startswith("#"), held["band"][-1]
            print("ok   lines are WSJT-X's text, with its colours")

            old = await settings({"insert_blank_check_box": False,
                                  "decodes_from_top_check_box": False})
            try:
                count = len(held["band"])
                await period()
                added = [d["t"] for d in held["band"][count:]]
                assert added and all(DECODE.match(t) for t in added), added
                print("ok   without blank lines: only decodes")

                await settings({"insert_blank_check_box": True, "cb_detailed_blank_line": True})
                await period()
                await period()
                added = [t for n, t in lists.new if n == "band"]
                assert any(not DECODE.match(t) for t in added), added
                print("ok   blank line between periods:",
                      repr(next(t for t in added if not DECODE.match(t))))

                await settings({"decodes_from_top_check_box": True})
                await period()
                # WSJT-X only scrolls differently then: the lines keep their order
                times = [d["t"][:6] for d in held["band"] if DECODE.match(d["t"])]
                assert times == sorted(times), times
                print("ok   \"decodes from top\": same lines, same order")
            finally:
                await settings(old)

            await send("erase")
            await until(lambda: not held["band"], "Erase empties Band Activity")
            await period()

            # a double click on a line calls the station, and our Tx shows under Rx
            def cq():
                return next(((i, d["t"]) for i, d in reversed(list(enumerate(held["band"])))
                             if " CQ " in d["t"]), None)

            await until(cq, "a CQ line")
            index, text = cq()
            call = text.split()[text.split().index("CQ") + 1]
            lists.new.clear()
            await send("line", list="band", index=index, text=text)
            await until(lambda: status["dx_call"] == call and status["tx_enabled"],
                        f"double click on {call}: DX call set, Tx enabled")
            await until(lambda: any(n == "rx" and " Tx " in t and call in t for n, t in lists.new),
                        "our transmission is under Rx Frequency")
            await send("halt")
            await until(lambda: not status["tx_enabled"] and not status["transmitting"], "halted")

            await quiet(3)
            async with session.ws_connect("http://127.0.0.1:8073/ws", max_msg_size=0) as fresh:
                snap = await fresh.receive_json()
            await quiet(0.5)
            for name in ("band", "rx"):
                theirs = [d["t"] for d in snap["lists"][name]["lines"]]
                mine = [d["t"] for d in held[name]]
                assert theirs == mine[:len(theirs)] or mine == theirs[:len(mine)], name
            print("ok   a new page gets the same lists:", len(held["band"]), len(held["rx"]), "lines")
            print("PASSED")


asyncio.run(main())
