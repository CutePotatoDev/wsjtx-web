"""Change bands through the web server, by button and by list, then restore.

Needs start.sh with the patched WSJT-X (the virtual bands give the decodes).
"""
import asyncio

import aiohttp

from lists import Lists

WANT = {"pb40": 7074000, "pb80": 3573000, "pb160": 1840000, "pb15": 21074000,
        "pb10": 28074000, "pb6": 50313000, "pb2": 144174000, "pb20": 14074000}


async def main():
    async with aiohttp.ClientSession() as session:
        async with session.ws_connect("http://127.0.0.1:8073/ws", max_msg_size=0) as ws:
            m = await ws.receive_json()
            status, main_state, lists = m["status"], m["main"], Lists()

            async def until(done, what, seconds=20):
                nonlocal status, main_state
                async with asyncio.timeout(seconds):
                    while not (status and main_state and done()):
                        m = await ws.receive_json()
                        lists.feed(m)
                        if m["event"] == "status":
                            status = m["data"]
                        elif m["event"] == "main":
                            main_state = m["data"]
                print("ok  ", what)

            def lit():
                return [b["id"] for b in main_state["buttons"] if b["on"]]

            await until(lambda: True, "band state received")
            start = status["dial_frequency"]
            print("     buttons:", [b["text"] for b in main_state["buttons"]],
                  "| lit:", lit(), "| list entries:", len(main_state["rows"]))
            try:
                for button, frequency in WANT.items():
                    await ws.send_json({"cmd": "band_button", "id": button})
                    name = button[2:] + "m"
                    await until(lambda: status["dial_frequency"] == frequency
                                and lit() == [button] and main_state["band"] == name,
                                f"{button}: {frequency} Hz, lit, band {name}", 8)
                await ws.send_json({"cmd": "band_button", "id": "pb40"})
                await until(lambda: status["dial_frequency"] == 7074000, "40 m again")
                lists.decodes.clear()
                await until(lambda: any(d["message"].startswith("CQ ") for d in lists.decodes),
                            "stations heard on 40 m", 70)
                row = next(i for i, t in enumerate(main_state["rows"]) if "10.136" in t)
                await ws.send_json({"cmd": "band_row", "row": row})
                await until(lambda: status["dial_frequency"] == 10136000
                            and main_state["row"] == row and lit() == ["pb30"],
                            "list entry 30 m: " + main_state["rows"][row].strip())
                await ws.send_json({"cmd": "band_row", "row": 999})
                await ws.send_json({"cmd": "band_button", "id": "pb99"})
                await asyncio.sleep(3)
                await until(lambda: status["dial_frequency"] == 10136000,
                            "unknown entry and button ignored")
            finally:
                back = next((b for b, f in WANT.items() if f == start), "pb20")
                await ws.send_json({"cmd": "band_button", "id": back})
            await until(lambda: status["dial_frequency"] == WANT[back], f"restored {WANT[back]}")
            print("PASSED")


asyncio.run(main())
