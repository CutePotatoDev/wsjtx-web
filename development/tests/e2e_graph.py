"""Change every waterfall setting through the web server, then restore it.

Needs start.sh with the patched WSJT-X.
"""
import asyncio
import base64

import aiohttp

CHANGES = {"start": 200, "nAvg": 2, "binsPerPixel": 3, "timestamp": 2, "palette": 1,
           "flatten": 0, "spectrum": 0, "bars": 0, "freq": 0, "waterfallGain": 12,
           "waterfallZero": -9, "spectrumGain": 8, "spectrumZero": -6, "specPercent": 55}


async def main():
    async with aiohttp.ClientSession() as session:
        async with session.ws_connect("http://127.0.0.1:8073/ws", max_msg_size=0) as ws:
            snapshot = await ws.receive_json()
            state, rows, notices = snapshot["graph"], [], []

            async def pump(done, seconds=12):
                nonlocal state
                async with asyncio.timeout(seconds):
                    while not done():
                        m = await ws.receive_json()
                        if m["event"] == "graph":
                            state = m["data"]
                        elif m["event"] == "waterfall":
                            rows.append(m["data"])
                        elif m["event"] == "notice":
                            notices.append(m["data"])

            async def change(name, value):
                await ws.send_json({"cmd": "graph", "name": name, "value": value})
                await pump(lambda: state[name]["value"] == value)

            await pump(lambda: state)
            controls = {n: i for n, i in state.items() if n != "bands"}
            original = {name: item["value"] for name, item in controls.items()}
            print("controls reported:", len(controls), "| bar offsets:", state["bands"])
            print("disabled or hidden:", [n for n, i in controls.items()
                                         if i["hidden"] or not i["enabled"]])
            print("palettes:", len(state["palette"]["options"]),
                  "| spectrum:", state["spectrum"]["options"])
            try:
                for name, value in CHANGES.items():
                    if original[name] == value:
                        value = 1 - value if state[name]["max"] == 1 else value + 1
                    await change(name, value)
                    print("ok  ", name, original[name], "->", value)
                await change("spectrum", 2)                      # enables Smooth
                await pump(lambda: state["smooth"]["enabled"])
                await change("smooth", 4)
                print("ok   smooth (enabled by Linear Avg)")
                rows.clear()
                await pump(lambda: len(rows) >= 4, 30)
                row = rows[-1]
                width = len(base64.b64decode(row["rgb"])) // 3
                bins = state["binsPerPixel"]["value"]
                assert row["start"] == state["start"]["value"]
                assert abs(row["step"] - bins * 12000 / 16384) < 0.001
                print("ok   rows follow: start", row["start"], "Hz/pixel",
                      round(row["step"], 3), "pixels", width)
                for name, value in (("start", 99999), ("nAvg", 0), ("waterfallGain", 51),
                                    ("palette", 9999), ("refSpec", 1)):
                    before = state[name]["value"]
                    await ws.send_json({"cmd": "graph", "name": name, "value": value})
                    await asyncio.sleep(0.5)
                    waited = len(rows)
                    await pump(lambda: len(rows) > waited + 1, 30)
                    assert state[name]["value"] == before, (name, state[name])
                    print("ok   refused", name, value)
            finally:
                if original["spectrum"] != 2:
                    await change("spectrum", 2)
                    await pump(lambda: state["smooth"]["enabled"])
                await change("smooth", original["smooth"])
                for name in (*CHANGES, ):
                    await change(name, original[name])
            wrong = {n: (state[n]["value"], v) for n, v in original.items()
                     if state[n]["value"] != v}
            assert not wrong, wrong
            print("ok   all restored\nPASSED")


asyncio.run(main())
