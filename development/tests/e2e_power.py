"""The power slider (transmit audio level) through the web server.

Needs start.sh with the patched WSJT-X. It puts the slider back.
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

            async def idle(seconds):
                try:
                    await until(lambda: False, "", seconds)
                except TimeoutError:
                    pass

            async def send(cmd, **values):
                await ws.send_json({"cmd": cmd, **values})

            await send("halt")
            await until(lambda: "power" in state and not status["transmitting"], "reported")
            start = state["power"]["value"]
            print("    ", state["power"])
            assert state["power"]["max"] == 450
            for value in (450, 123, 0, start):
                await send("number", id="outAttenuation", value=value)
                await until(lambda: state["power"]["value"] == value, f"slider {value}")
            for value in (451, -1):
                await send("number", id="outAttenuation", value=value)
            await idle(2)
            assert state["power"]["value"] == start
            print("ok   out of range refused")
            print("PASSED")


asyncio.run(main())
