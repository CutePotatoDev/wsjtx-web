"""The "Rig Control Error" box's OK opens Settings. Stops the dummy rigctld and
starts it again."""
import asyncio
import subprocess

import aiohttp


async def main():
    async with aiohttp.ClientSession() as session:
        async with session.ws_connect("http://127.0.0.1:8073/ws", max_msg_size=0) as ws:
            state = (await ws.receive_json())["main"]

            async def until(done, what, seconds=90):
                nonlocal state
                async with asyncio.timeout(seconds):
                    while not (state and done()):
                        m = await ws.receive_json()
                        if m["event"] == "main":
                            state = m["data"]
                print("ok  ", what)

            async def use(verb, **extra):
                await ws.send_json({"cmd": "settings", "verb": verb, **extra})

            def ok_lamp():
                return state["rig"]["state"] == "ok" and "rigError" not in state

            await until(ok_lamp, "radio ok")
            subprocess.run(["pkill", "-f", "^rigctld -m 1"], check=True)
            try:
                await until(lambda: "rigError" in state, "radio stopped: error box")
                await use("rig")
                await until(lambda: "settings" in state and "rigError" not in state,
                            "OK opens Settings")
                tabs = state["settings"]["tabs"]
                print("     on tab:", tabs[state["settings"]["tab"]])
            finally:
                subprocess.Popen("rigctld -m 1 -P RIG -T 127.0.0.1 -t 4532".split(),
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL, start_new_session=True)
            await asyncio.sleep(3)
            await use("ok")
            await until(lambda: "settings" not in state, "Settings OK with the radio back")
            await asyncio.sleep(8)
            if "rigError" in state:
                await ws.send_json({"cmd": "button", "id": "readFreq"})
            await until(ok_lamp, "radio ok again", 60)
            print("PASSED")


asyncio.run(main())
