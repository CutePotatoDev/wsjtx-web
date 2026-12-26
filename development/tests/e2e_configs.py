"""The Configurations menu through the web server: clone, rename, switch there and
back, delete. WSJT-X restarts its window on each switch.

Needs start.sh with the patched WSJT-X and the virtual bands. It ends with the
configurations it started with.
"""
import asyncio

import aiohttp

NAME = "Web test"


async def main():
    async with aiohttp.ClientSession() as session:
        async with session.ws_connect("http://127.0.0.1:8073/ws", max_msg_size=0) as ws:
            m = await ws.receive_json()
            status, state, online = m["status"], m["main"], m["online"]
            offline = 0

            async def until(done, what, seconds=40):
                nonlocal status, state, online, offline
                async with asyncio.timeout(seconds):
                    while not (online and status and state and done()):
                        m = await ws.receive_json()
                        if m["event"] == "status":
                            status = m["data"]
                        elif m["event"] == "main":
                            state = m["data"]
                        elif m["event"] == "online":
                            online = m["data"]
                            offline += not online
                            if not online:
                                status = state = None
                print("ok  ", what)

            async def quiet(seconds):
                nonlocal state, status
                try:
                    async with asyncio.timeout(seconds):
                        while True:
                            m = await ws.receive_json()
                            if m["event"] == "main":
                                state = m["data"]
                            elif m["event"] == "status":
                                status = m["data"]
                except TimeoutError:
                    pass

            def names():
                return [c["name"] for c in state["configs"]]

            def current():
                return next(c["name"] for c in state["configs"] if c["current"])

            async def do(name, action, **extra):
                await ws.send_json({"cmd": "config", "name": name, "action": action, **extra})

            await ws.send_json({"cmd": "halt"})
            await until(lambda: "configs" in state and not status["transmitting"], "menu reported")
            first, before = current(), names()
            print("    ", state["configs"])
            assert NAME not in before
            copy = f"{first} - Copy"
            await do(first, "clone")
            await until(lambda: copy in names(), f"Clone made '{copy}'")
            await do(copy, "rename", new_name=first)
            await quiet(5)
            assert sorted(names()) == sorted(before + [copy]), names()
            print("ok   renaming to a name in use is refused")
            await do(copy, "rename", new_name=NAME)
            await until(lambda: NAME in names() and copy not in names(), f"Rename to '{NAME}'")
            assert next(c for c in state["configs"] if c["name"] == NAME)["usable"]

            await ws.send_json({"cmd": "check", "id": "autoButton", "value": True})
            await until(lambda: state["transmitControl"], "Enable Tx on")
            await do(NAME, "switch")
            await quiet(6)
            assert current() == first and offline == 0
            print("ok   no switching while Enable Tx is on")
            await ws.send_json({"cmd": "halt"})
            await until(lambda: not state["transmitControl"] and not status["transmitting"], "halted")

            for target in (NAME, first):
                count = offline
                await do(target, "switch")
                await until(lambda: offline > count and "configs" in state and current() == target,
                            f"switched to '{target}', WSJT-X back online", 90)
                await until(lambda: any(a["id"] == "monitorButton" for a in state["actions"])
                            and len(state["messages"]) == 6, "controls reported again")
                dial = status["dial_frequency"]
                button = "pb40" if dial != 7074000 else "pb20"
                await ws.send_json({"cmd": "band_button", "id": button})
                await until(lambda: status["dial_frequency"] != dial, "and obeys the web")
                await asyncio.sleep(2)

            await do(first, "delete")
            await quiet(5)
            assert first in names()
            print("ok   the current configuration cannot be deleted")
            await do(NAME, "delete")
            await until(lambda: names() == before and current() == first, "Delete: as at the start")
            print("PASSED")


asyncio.run(main())
