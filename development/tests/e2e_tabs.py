"""Message tabs 1 and 3 through the web server: writing the Tx messages, the
double clicks, the band hopping ticks and frequencies, and a real band hop.

Needs start.sh with the patched WSJT-X and the virtual bands, on 20 m.
"""
import asyncio

import aiohttp

HOPS = ("cb40m", "cb20m")


async def main():
    async with aiohttp.ClientSession() as session:
        async with session.ws_connect("http://127.0.0.1:8073/ws", max_msg_size=0) as ws:
            m = await ws.receive_json()
            status, state = m["status"], m["main"]

            async def until(done, what, seconds=20):
                nonlocal status, state
                async with asyncio.timeout(seconds):
                    while not (status and state and done()):
                        m = await ws.receive_json()
                        if m["event"] == "status":
                            status = m["data"]
                        elif m["event"] == "main":
                            state = m["data"]
                print("ok  ", what)

            async def idle(seconds):
                try:
                    await until(lambda: False, "", seconds)
                except TimeoutError:
                    pass

            async def send(cmd, **values):
                await ws.send_json({"cmd": cmd, **values})

            def check(name):
                return next(c for c in state["checks"] if c["id"] == name)["checked"]

            await send("halt")
            await until(lambda: "hopping" in state and not status["transmitting"], "reported")
            await send("dx", dx_call="LY2QAA", dx_grid="KO24")
            await until(lambda: state["messages"][0].startswith("LY2QAA"), "standard messages")
            await idle(2)
            print("    ", state["messages"], state["writable"], state["macros"])
            dial = status["dial_frequency"]

            for n in range(1, 7):
                text = "CQ TEST N0TST" if n == 6 else f"LY2QAA N0TST TEST{n}"
                await send("write", id=f"tx{n}", text=text.lower())
                if state["writable"][n - 1]:
                    await until(lambda: state["messages"][n - 1] == text, f"Tx {n} = '{text}'")
            await send("dx", dx_call="LY2QAA", dx_grid="KO24")
            await until(lambda: "TEST1" not in state["messages"][0], "generated again")
            await idle(1)

            fourth = state["messages"][3]
            for button in ("txb4", "txrb4"):
                was = state["messages"][3]
                await send("double", id=button)
                await until(lambda: state["messages"][3] != was,
                            f"double {button}: '{was}' -> '{state['messages'][3]}'")
            await until(lambda: state["messages"][3] == fourth, "back")
            for button, value in (("txrb1", False), ("txb1", True)):
                await send("double", id=button)
                await until(lambda: state["writable"][0] == value,
                            f"double {button}: Tx 1 {'in use' if value else 'skipped'}")
                await idle(1)
            await send("write", id="tx5", text="LY2QAA TU 73")
            await until(lambda: state["messages"][4] == "LY2QAA TU 73", "Tx 5 written")
            await send("double", id="txb5")
            await until(lambda: state["messages"][4] != "LY2QAA TU 73",
                        f"double txb5: Tx 5 = '{state['messages'][4]}'")
            assert not status["tx_enabled"] and not status["transmitting"]

            # tab 3
            numbers = list(state["hopping"])
            await send("number", id="sbQRG1", value=7077)
            await until(lambda: state["hopping"][0] == 7077, "own frequency 1 = 7077")
            await send("number", id="sbQRG1", value=numbers[0])
            await until(lambda: state["hopping"] == numbers, f"back: {numbers}")
            ticks = {c["id"]: c["checked"] for c in state["checks"]}
            hop_ids = [i for i in ticks if i.startswith(("cb1", "cb2", "cb3", "cb4", "cb6", "cb7", "cb8",
                                                         "cbQRG"))]
            assert len(hop_ids) == 31, hop_ids
            for name in hop_ids:
                for value in (not ticks[name], ticks[name]):
                    await send("check", id=name, value=value)
                    await until(lambda: check(name) == value, f"  {name} = {value}")
            for name in hop_ids:
                await send("check", id=name, value=name in HOPS)
            await until(lambda: [n for n in hop_ids if check(n)] == list(HOPS), "ticked 40 m and 20 m")
            await send("check", id="pbBandHopping", value=True)
            await until(lambda: check("pbBandHopping"), "Band Hopping on")
            await until(lambda: status["dial_frequency"] != dial,
                        "WSJT-X hopped to another band", 200)
            first = status["dial_frequency"]
            print("    ", first)
            await until(lambda: status["dial_frequency"] != first, "and hopped again", 200)
            print("    ", status["dial_frequency"])
            assert check("pbBandHopping")
            await send("check", id="autoButton", value=True)
            await until(lambda: not check("pbBandHopping"), "Enable Tx ends band hopping")
            await send("halt")
            await until(lambda: not status["tx_enabled"] and not status["transmitting"], "halted")
            for name in hop_ids:
                await send("check", id=name, value=ticks[name])
            await send("band_button", id="pb20")
            await until(lambda: status["dial_frequency"] == dial and status["mode"] == "FT8",
                        "FT8 on the first frequency again")
            print("PASSED")


asyncio.run(main())
