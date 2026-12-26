"""Enable Tx and Tune through the web server. Transmits into the virtual radio.

Needs start.sh with the patched WSJT-X, the dummy rig and the virtual bands.
"""
import asyncio

import aiohttp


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

            def on(name):
                return next(a for a in state["actions"] if a["id"] == name)["on"]

            async def want(name, value):
                await ws.send_json({"cmd": "check", "id": name, "value": value})

            async def quiet(what, seconds=4):
                nonlocal status, state
                await asyncio.sleep(0.1)
                try:
                    async with asyncio.timeout(seconds):
                        while True:
                            m = await ws.receive_json()
                            if m["event"] == "status":
                                status = m["data"]
                            elif m["event"] == "main":
                                state = m["data"]
                except TimeoutError:
                    pass
                print("ok  ", what)

            await ws.send_json({"cmd": "halt"})
            await until(lambda: "actions" in state and not status["tx_enabled"]
                        and not status["transmitting"], "idle")
            try:
                await want("autoButton", True)
                await until(lambda: status["tx_enabled"] and on("autoButton"), "Enable Tx on")
                await want("autoButton", True)
                await quiet("asking for on again", 3)
                assert status["tx_enabled"] and on("autoButton")
                await until(lambda: status["transmitting"], "transmitting in its period", 35)
                await want("autoButton", False)
                await until(lambda: not status["tx_enabled"] and not on("autoButton"),
                            "Enable Tx off")
                await until(lambda: not status["transmitting"], "transmission over", 20)

                await want("tuneButton", False)
                await quiet("asking Tune off while off does nothing")
                assert not status["transmitting"] and not on("tuneButton")
                await want("tuneButton", True)
                await until(lambda: status["transmitting"] and on("tuneButton"), "Tune: transmitting")
                await want("tuneButton", True)
                await quiet("asking for on again", 3)
                assert status["transmitting"] and on("tuneButton")
                await want("tuneButton", False)
                await until(lambda: not status["transmitting"] and not on("tuneButton"),
                            "Tune off: transmission stopped")
                await want("tuneButton", True)
                await until(lambda: status["transmitting"] and on("tuneButton"), "Tune on again")
                await ws.send_json({"cmd": "halt"})
                await until(lambda: not status["transmitting"] and not on("tuneButton"),
                            "Halt Tx stops Tune")
                await want("tuneButton", True)
                await until(lambda: status["transmitting"], "Tune left on")
                await until(lambda: not status["transmitting"] and not on("tuneButton"),
                            "the WSJT-X tune watchdog switches it off", 110)
                await ws.send_json({"cmd": "button", "id": "tuneButton"})
                await quiet("a plain press is refused")
                assert not status["transmitting"]
            finally:
                await ws.send_json({"cmd": "halt"})
                await asyncio.sleep(1)
            print("PASSED")


asyncio.run(main())
