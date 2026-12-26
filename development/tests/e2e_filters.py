"""The Filters menu through the web server: every entry on and off, and what the
Hide entries really take out of Band Activity.

Needs start.sh with the patched WSJT-X and the virtual bands, on 20 m. It leaves
the ticks and Territory 1 as they were.
"""
import asyncio
import re
import time

import aiohttp

URL = "http://127.0.0.1:8073/ws"
CONTINENTS = [f"actionHide{c}" for c in ("EU", "NA", "SA", "AS", "AF", "OC", "AN")]
DECODE = re.compile(r"^(\d{6}) .*?~\s+(\S+)\s+(\S+)")


async def main():
    async with aiohttp.ClientSession() as session:
        async with session.ws_connect(URL, max_msg_size=0) as ws:
            m = await ws.receive_json()
            state = m["main"]

            async def until(done, what, seconds=20):
                nonlocal state
                async with asyncio.timeout(seconds):
                    while not (state and done()):
                        m = await ws.receive_json()
                        if m["event"] == "main":
                            state = m["data"]
                print("ok  ", what)

            async def idle(seconds):
                try:
                    await until(lambda: False, "", seconds)
                except TimeoutError:
                    pass

            def entries():
                return {e["id"]: e for e in state["filters"] if "id" in e}

            async def tick(name, value):
                await ws.send_json({"cmd": "filter", "id": name, "value": value})

            async def senders(seconds):
                """The calling stations of the decodes that arrive from now on."""
                await idle(16)      # a period already being decoded
                start = time.strftime("%H%M%S", time.gmtime())
                await idle(seconds)
                async with session.ws_connect(URL, max_msg_size=0) as other:
                    lines = (await other.receive_json())["lists"]["band"]["lines"]
                found = [DECODE.match(line["t"]) for line in lines]
                return [f.group(3) for f in found if f and f.group(1) >= start]

            await ws.send_json({"cmd": "halt"})
            await until(lambda: "filters" in state, "menu reported")
            before = {name: e["checked"] for name, e in entries().items()}
            for e in state["filters"]:
                print("    ", "---" if "separator" in e else f"[{'x' if e['checked'] else ' '}] {e['text']}")
            assert len(before) >= 25, len(before)

            for name in before:
                for value in (not before[name], before[name]):
                    await tick(name, value)
                    await until(lambda: entries()[name]["checked"] == value, f"{name} = {value}")
            await tick("actionHideEU", before["actionHideEU"])
            await idle(2)
            assert entries()["actionHideEU"]["checked"] == before["actionHideEU"]
            print("ok   asking for the present state changes nothing")
            for name in ("actionErase_ALL_TXT", "actionHideNothing", "cbBypass"):
                await tick(name, True)
            await idle(2)
            assert {n: e["checked"] for n, e in entries().items()} == before
            print("ok   names outside the menu are ignored")

            assert await senders(31), "no decodes to filter: are the virtual bands on?"
            for name in CONTINENTS:
                await tick(name, True)
            await until(lambda: all(entries()[n]["checked"] for n in CONTINENTS), "all continents hidden")
            hidden = await senders(46)
            assert not hidden, hidden
            print("ok   nothing new in Band Activity")
            for name in CONTINENTS:
                await tick(name, before[name])
            await until(lambda: all(entries()[n]["checked"] == before[n] for n in CONTINENTS), "shown again")
            assert await senders(31)
            print("ok   decodes are back")

            async def settings(verb, **extra):
                await ws.send_json({"cmd": "settings", "verb": verb, **extra})

            async def territory(value):
                await until(lambda: any(e.get("id") == "actionSettings" and e["enabled"]
                                        for e in state["file"]["entries"]), "Settings available")
                await settings("open")
                await until(lambda: "settings" in state, "Settings open")
                index = state["settings"]["tabs"].index("Filters")
                await settings("tab", index=index)
                await until(lambda: state.get("settings", {}).get("tab") == index, "tab Filters")
                await idle(1)
                await settings("set", name="Territory1", value=value)
                await idle(1)
                await settings("ok")
                await until(lambda: "settings" not in state, f"Territory 1 = '{value}'")

            # a country of the virtual stations (their calls start with LY)
            await territory("Lithuania")
            await until(lambda: entries()["actionHideTerritory1"]["text"]
                        == "Hide stations from Lithuania", "the entry names the territory")
            try:
                await tick("actionHideTerritory1", True)
                await until(lambda: entries()["actionHideTerritory1"]["checked"], "hidden")
                shown = await senders(91)
                assert shown and not [c for c in shown if c.startswith("LY")], shown
                print(f"ok   {len(shown)} new decodes, none sent by a Lithuanian station")
            finally:
                await tick("actionHideTerritory1", before["actionHideTerritory1"])
                await territory("")
            await until(lambda: {n: e["checked"] for n, e in entries().items()} == before,
                        "ticks as at the start")
            print("PASSED")


asyncio.run(main())
