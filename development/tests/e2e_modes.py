"""The mode buttons through the web server: every mode, its settings, and back.

Needs start.sh with the patched WSJT-X and the virtual bands, on 20 m. It ends in
FT8 on the dial frequency it started on.
"""
import asyncio

import aiohttp

# button, mode in the status, settings WSJT-X must show
MODES = (("msk144Button", "MSK144", {"sbTR", "sbFtol", "cbShMsgs"}),
         ("q65Button", "Q65", {"sbTR", "sbSubmode", "sbFtol"}),
         ("jt65Button", "JT65", set()),
         ("ft4Button", "FT4", set()),
         ("q65Button", "Q65", {"sbTR", "sbSubmode", "sbFtol"}),
         ("msk144Button", "MSK144", {"sbTR"}),
         ("jt65Button", "JT65", set()),
         ("msk144Button", "MSK144", {"sbTR"}),
         ("ft8Button", "FT8", set()))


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

            def controls():
                return {c["id"]: c for c in state["modeControls"]}

            async def show():
                await idle(2)
                print("    ", status["mode"] + status["sub_mode"], status["dial_frequency"],
                      "rx", status["rx_df"], [c["text"] + ("" if "checked" not in c else
                      f" [{'x' if c['checked'] else ' '}]") for c in state["modeControls"]])
                print("     titles", [t[0] for t in state["titles"]], "checks shown",
                      [c["id"] for c in state["checks"] if not c["hidden"]])
                print("     messages", state["messages"])

            await send("halt")
            await until(lambda: "modeControls" in state and not status["transmitting"], "reported")
            assert status["mode"] == "FT8"
            await send("band_button", id="pb20")       # the frequency it ends on
            await until(lambda: status["dial_frequency"] == 14074000, "FT8 on 20 m")
            await idle(2)
            dial = status["dial_frequency"]
            await show()
            for button, mode, wanted in MODES:
                a = next(a for a in state["actions"] if a["id"] == button)
                assert a["enabled"] and not a["hidden"], a
                await send("button", id=button)
                await until(lambda: status["mode"] == mode and wanted <= set(controls()),
                            f"{button}: {mode} with {sorted(wanted)}")
                await show()
                assert status["mode"] == mode and wanted <= set(controls()), controls()
                for name, control in list(controls().items()):
                    if not control["enabled"]:
                        continue
                    if "checked" in control:
                        was = control["checked"]
                        for value in (not was, was):
                            await send("check", id=name, value=value)
                            await until(lambda: controls()[name]["checked"] == value,
                                        f"  {name} = {value}")
                            await idle(0.5)
                        continue
                    first = control["text"]
                    for steps in (1, -1):    # at the top of its range: the other way
                        await send("step", id=name, steps=steps)
                        try:
                            await until(lambda: controls()[name]["text"] != first,
                                        f"  {name} stepped {steps}", 3)
                            break
                        except TimeoutError:
                            pass
                    changed = controls()[name]["text"]
                    assert changed != first, (name, first)
                    await idle(0.5)
                    await send("step", id=name, steps=-steps)
                    await until(lambda: controls()[name]["text"] == first,
                                f"  {name}: '{first}' -> '{changed}' and back")
                    await idle(0.5)
            if status["dial_frequency"] != dial:
                await send("band_button", id="pb20")
                await until(lambda: status["dial_frequency"] == dial, "back on the dial frequency")
            await until(lambda: not state["modeControls"], "FT8: no mode settings")
            print("PASSED")


asyncio.run(main())
