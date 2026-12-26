"""Decode highlighting through the web server: tick, colours, priority, defaults,
and the colours showing up on new decodes.

Needs start.sh with the patched WSJT-X and the virtual bands. It changes the
highlighting and puts it back with Cancel or by hand; run it through a runner
that restores WSJT-X.ini.
"""
import asyncio

import aiohttp

BUTTON = "reset_highlighting_to_defaults_push_button"


def walk(rows):
    for row in rows:
        for item in row:
            yield item
            if item["k"] == "group":
                yield from walk(item["rows"])


async def main():
    async with aiohttp.ClientSession() as session:
        async with session.ws_connect("http://127.0.0.1:8073/ws", max_msg_size=0) as ws:
            m = await ws.receive_json()
            status, state, new = m["status"], m["main"], []

            async def until(done, what, seconds=40):
                nonlocal status, state
                async with asyncio.timeout(seconds):
                    while not (status and state and done()):
                        m = await ws.receive_json()
                        if m["event"] == "status":
                            status = m["data"]
                        elif m["event"] == "main":
                            state = m["data"]
                        elif m["event"] == "lines" and m["data"]["list"] == "band":
                            new.extend(m["data"]["lines"])
                print("ok  ", what)

            async def use(verb, **extra):
                await ws.send_json({"cmd": "settings", "verb": verb, **extra})

            def entries():
                found = next((i for i in walk(state["settings"]["rows"]) if i["k"] == "highlight"), None)
                return found["entries"] if found else []

            def names():
                # without the "[f/g unset]" note, which follows the colours
                return [e["text"].split(" [")[0] for e in entries()]

            async def open_colours():
                await until(lambda: any(e.get("id") == "actionSettings" and e["enabled"]
                                        for e in state["file"]["entries"]), "Settings available")
                await use("open")
                await until(lambda: "settings" in state, "Settings open")
                index = state["settings"]["tabs"].index("Colors")
                await use("tab", index=index)
                await until(lambda: state.get("settings", {}).get("tab") == index and entries(),
                            "Colors tab with the highlight list")

            async def change(name, action, value="", row=None):
                row = names().index(name) if row is None else row
                item = entry(name)["text"]           # as a page shows it
                await use("highlight", row=row, item=item, action=action, value=value)

            def entry(name):
                return entries()[names().index(name)]

            await ws.send_json({"cmd": "halt"})
            await until(lambda: "file" in state and not status["transmitting"], "idle")
            await open_colours()
            for e in entries():
                print(f"     {'x' if e['checked'] else ' '} {e['text']:40} {e['fg'] or '-':8} {e['bg'] or '-'}")
            original = entries()
            cq = "CQ in message"
            first = names()[0]

            await change(cq, "check", False)
            await until(lambda: not entry(cq)["checked"], "tick off")
            await change(cq, "check", True)
            await until(lambda: entry(cq)["checked"], "tick on")
            await change(cq, "bg", "#123456")
            await until(lambda: entry(cq)["bg"] == "#123456", "background colour")
            await change(cq, "fg", "#fedcba")
            await until(lambda: entry(cq)["fg"] == "#fedcba", "text colour")
            await change(cq, "fg")
            await until(lambda: not entry(cq)["fg"] and "unset" in entry(cq)["text"],
                        "text colour removed (WSJT-X notes it as unset)")
            await change(cq, "fg", "#ffffff")
            await until(lambda: entry(cq)["fg"] == "#ffffff", "text colour again")
            order = names()                                  # a wrong row for that name
            await change(first, "down", row=names().index(cq))
            await asyncio.sleep(1)
            assert names() == order
            print("ok   a change naming another row is ignored")
            while names().index(cq) > 0:
                at = names().index(cq)
                await change(cq, "up")
                await until(lambda: names().index(cq) == at - 1, f"priority up to {at}")
            assert sorted(names()) == sorted(e["text"].split(" [")[0] for e in original)
            await change(cq, "down")
            await until(lambda: names().index(cq) == 1, "priority down")
            await change(cq, "up")
            await until(lambda: names().index(cq) == 0, "highest priority")
            assert entry(cq)["bg"] == "#123456" and entry(cq)["checked"]

            await use("ok")
            await until(lambda: "settings" not in state, "OK")
            new.clear()
            await until(lambda: any(" CQ " in d["t"] and d.get("b") == "#123456" for d in new),
                        "new CQ lines carry the chosen colour", 60)

            await open_colours()
            assert names()[0] == cq and entry(cq)["bg"] == "#123456"
            print("ok   kept after OK")
            await change(cq, "default")
            await until(lambda: entry(cq)["bg"] != "#123456", "this item back to its default")
            print("    ", entry(cq))
            await use("press", name=BUTTON)
            await until(lambda: state.get("settings", {}).get("message"), "Reset asks first")
            message = state["settings"]["message"]
            print("    ", message["text"], message["buttons"])
            no = next(i for i, b in enumerate(message["buttons"]) if "No" in b)
            await use("answer", index=no)
            await until(lambda: "message" not in state["settings"], "No: nothing reset")
            assert names()[0] == cq
            await use("press", name=BUTTON)
            await until(lambda: state.get("settings", {}).get("message"), "asked again")
            yes = next(i for i, b in enumerate(state["settings"]["message"]["buttons"]) if "Yes" in b)
            await use("answer", index=yes)
            await until(lambda: "message" not in state["settings"] and names()[0] != cq,
                        "Yes: default priorities")
            await use("cancel")
            await until(lambda: "settings" not in state, "Cancel")
            await open_colours()
            assert names()[0] == cq
            print("ok   Cancel dropped the reset")
            await use("cancel")
            await until(lambda: "settings" not in state, "closed")
            print("PASSED")


asyncio.run(main())
