"""Bar widths per mode, and picking Rx and Tx as on the waterfall.

Needs start.sh with the patched WSJT-X. Restores mode and frequencies.
"""
import asyncio

import aiohttp


async def main():
    async with aiohttp.ClientSession() as session:
        async with session.ws_connect("http://127.0.0.1:8073/ws", max_msg_size=0) as ws:
            m = await ws.receive_json()
            status, graph = m["status"], m["graph"]

            async def until(done, what, seconds=15):
                nonlocal status, graph
                async with asyncio.timeout(seconds):
                    while not (status and graph and done()):
                        m = await ws.receive_json()
                        if m["event"] == "status":
                            status = m["data"]
                        elif m["event"] == "graph":
                            graph = m["data"]
                print("ok  ", what)

            async def send(cmd, **values):
                await ws.send_json({"cmd": cmd, **values})

            await until(lambda: "bands" in graph, "bands reported")
            before = status["rx_df"], status["tx_df"]
            dial = status["dial_frequency"]
            await until(lambda: graph["bands"] == {"rx": [0, 43.75], "tx": [0, 43.75]},
                        "FT8 bars are 43.75 Hz wide")
            await send("graph", name="rxFreq", value=1111)
            await until(lambda: (status["rx_df"], status["tx_df"]) == (1111, before[1]),
                        "pick Rx only")
            await send("graph", name="txFreq", value=1777)
            await until(lambda: (status["rx_df"], status["tx_df"]) == (1111, 1777),
                        "pick Tx only")
            await send("graph", name="txFreq", value=6000)
            await send("graph", name="rxFreq", value=1222)
            await until(lambda: status["rx_df"] == 1222, "later command arrives")
            assert status["tx_df"] == 1777
            print("ok   Tx out of range refused")
            await send("button", id="ft4Button")
            await until(lambda: status["mode"] == "FT4" and graph["bands"]["rx"] == [0, 62.5],
                        "FT4 bars are 62.5 Hz wide")
            await send("button", id="ft8Button")
            await until(lambda: status["mode"] == "FT8" and graph["bands"]["rx"] == [0, 43.75],
                        "FT8 again")
            await send("graph", name="rxFreq", value=before[0])
            await send("graph", name="txFreq", value=before[1])
            await until(lambda: (status["rx_df"], status["tx_df"]) == before, "restored")
            # The dial follows the mode a moment later, and may stay on FT4's: do not
            # leave it moving for the next test.
            await send("band_button", id="pb20")
            await asyncio.sleep(2)
            await send("erase")          # any message, so that the newest status is read
            await until(lambda: status["dial_frequency"] == dial, "on the first frequency again")
            print("PASSED")


asyncio.run(main())
