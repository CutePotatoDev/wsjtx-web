"""Tx 1-6 "Now" and "Next", free text and the "CQ:" list; then calls CQ.

Needs start.sh with the patched WSJT-X, the dummy rig and the virtual bands.
"""
import asyncio

import aiohttp


async def main():
    async with aiohttp.ClientSession() as session:
        async with session.ws_connect("http://127.0.0.1:8073/ws", max_msg_size=0) as ws:
            m = await ws.receive_json()
            status, state = m["status"], m["main"]

            async def until(done, what, seconds=15):
                nonlocal status, state
                async with asyncio.timeout(seconds):
                    while not (status and state and done()):
                        m = await ws.receive_json()
                        if m["event"] == "status":
                            status = m["data"]
                        elif m["event"] == "main":
                            state = m["data"]
                print("ok  ", what)

            def action(name):
                return next(a for a in state["actions"] if a["id"] == name)

            async def send(cmd, **values):
                await ws.send_json({"cmd": cmd, **values})

            await send("halt")
            await until(lambda: "messages" in state and not status["tx_enabled"]
                        and not status["transmitting"], "idle")
            before = {"call": status["dx_call"], "grid": status["dx_grid"],
                      "text": state["messages"][4], "cq": state["cq"]["row"]}
            print("    ", before, state["cq"]["rows"])
            try:
                await send("dx", dx_call="LY2QAA", dx_grid="KO24")
                await until(lambda: state["messages"][0].startswith("LY2QAA N0TST")
                            and "RR73" in state["messages"][3], "messages generated")
                print("    ", state["messages"])
                for n in (1, 2, 3, 4, 6):
                    await send("button", id=f"txb{n}")
                    await until(lambda: action(f"txrb{n}")["on"], f"Tx {n} Now selects it")
                for n in (2, 4, 1, 6):
                    if action(f"txrb{n}")["enabled"]:
                        await send("button", id=f"txrb{n}")
                        await until(lambda: action(f"txrb{n}")["on"], f"Next {n}")
                assert not status["tx_enabled"] and not status["transmitting"]
                print("ok   choosing a message alone does not transmit")
                await send("free_text", text="TNX 73 GL")
                await until(lambda: state["messages"][4] == "TNX 73 GL" and action("txrb5")["on"],
                            "free text set and selected")
                await send("button", id="txb6")
                await until(lambda: action("txrb6")["on"], "back to Tx 6")
                await send("button", id="txb5")
                await until(lambda: action("txrb5")["on"], "Tx 5 Now")
                for row in (1, 0):
                    await send("cq_row", row=row)
                    await until(lambda: state["cq"]["row"] == row, f"list: {state['cq']['rows'][row]}")

                # Call CQ: Tx 6 and Enable Tx; a station answers and Auto Seq goes on.
                await send("cq_row", row=1)
                await send("button", id="txb6")
                await until(lambda: action("txrb6")["on"] and state["cq"]["row"] == 1, "CQ: First")
                await send("check", id="autoButton", value=True)
                await until(lambda: status["transmitting"]
                            and status["tx_message"].strip() == "CQ N0TST AA00", "calling CQ", 40)
                await until(lambda: status["transmitting"] and "N0TST" in status["tx_message"]
                            and not status["tx_message"].startswith("CQ "),
                            "answering a caller", 150)
                print("     sending:", status["tx_message"].strip())
                await until(lambda: action("txrb2")["on"] or action("txrb3")["on"]
                            or action("txrb4")["on"] or action("txrb5")["on"],
                            "Next follows the sequence")
            finally:
                await send("halt")
                await asyncio.sleep(1)
                await send("cq_row", row=before["cq"])
                if before["call"]:
                    await send("dx", dx_call=before["call"], dx_grid=before["grid"])
                await asyncio.sleep(1)
                await send("free_text", text=before["text"] or "TNX 73 GL")
                await asyncio.sleep(1)
                await send("button", id="txb6")
                await asyncio.sleep(1)
            print("PASSED")


asyncio.run(main())
