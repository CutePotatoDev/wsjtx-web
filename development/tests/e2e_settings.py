"""The Settings window through the web server: every tab, locked and secret
fields, Cancel and OK.

Needs start.sh with the patched WSJT-X. It changes settings and changes them back.
"""
import asyncio
import json

import aiohttp

SECRETS = ("eqslpasswd_edit", "leCloudlogApiKey", "OTPSeed")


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

            async def quiet(seconds=3):
                try:
                    await until(lambda: False, "", seconds)
                except TimeoutError:
                    pass

            async def use(verb, **extra):
                await ws.send_json({"cmd": "settings", "verb": verb, **extra})

            def items():
                return {i["id"]: i for i in walk(state["settings"]["rows"]) if i["id"]}

            async def open_tab(name):
                if "settings" not in state:
                    await use("open")
                    await until(lambda: "settings" in state, "Settings open")
                index = state["settings"]["tabs"].index(name)
                await use("tab", index=index)
                await until(lambda: state.get("settings", {}).get("tab") == index, f"tab {name}")
                await quiet(1)

            async def change(name, value, expect=None):
                await use("set", name=name, value=value)
                want = value if expect is None else expect
                await until(lambda: items()[name]["value"] == want, f"{name} = {want!r}")

            await ws.send_json({"cmd": "halt"})
            await until(lambda: "actions" in state and not status["transmitting"], "idle")
            assert "settings" not in state

            await ws.send_json({"cmd": "check", "id": "autoButton", "value": True})
            await until(lambda: state["transmitControl"], "Enable Tx on")
            await use("open")
            await quiet()
            assert "settings" not in state
            print("ok   no Settings while Enable Tx is on")
            await ws.send_json({"cmd": "halt"})
            await until(lambda: not state["transmitControl"] and not status["transmitting"]
                        and any(e.get("id") == "actionSettings" and e["enabled"]
                                for e in state["file"]["entries"]), "halted, Settings available")
            await quiet(1)

            await open_tab("General")
            tabs = state["settings"]["tabs"]
            secrets_seen, where = [], {}
            for name in tabs:
                await open_tab(name)
                found = items()
                size = len(json.dumps(state))
                assert size < 60000 and found, (name, size)
                print(f"     {name}: {len(found)} named controls, {size} bytes")
                for key in SECRETS:
                    if key in found:
                        assert found[key]["locked"] == "Secret" and found[key]["value"] == "", found[key]
                        secrets_seen.append(key)
                        where[key] = name
            assert sorted(secrets_seen) == sorted(SECRETS), secrets_seen
            print("ok   passwords and keys are not sent")

            await open_tab("Reporting")
            for name, value in (("udp_server_port_spin_box", 9999),
                                ("udp_server_line_edit", "10.0.0.1"),
                                ("accept_udp_requests_check_box", False)):
                before = items()[name]
                assert before["locked"], before
                await use("set", name=name, value=value)
                await quiet(1.5)
                assert items()[name]["value"] == before["value"]
            for key in SECRETS:
                await open_tab(where[key])
                assert items()[key]["locked"] == "Secret"
                await use("set", name=key, value="web")
                await quiet(1)
                assert items()[key]["value"] == ""
            print("ok   the web connection settings and secrets cannot be changed:", where)

            await open_tab("General")
            call, grid = items()["callsign_line_edit"]["value"], items()["grid_line_edit"]["value"]
            miles = items()["miles_check_box"]["value"]
            watchdog = items()["tx_watchdog_spin_box"]["value"]
            await use("set", name="callsign_line_edit", value="")
            await quiet(1.5)
            assert items()["callsign_line_edit"]["value"] == call
            print("ok   the call sign cannot be emptied")
            await change("miles_check_box", not miles)
            await change("tx_watchdog_spin_box", watchdog + 1)
            await use("cancel")
            await until(lambda: "settings" not in state, "Cancel closes")
            await open_tab("General")
            assert (items()["miles_check_box"]["value"],
                    items()["tx_watchdog_spin_box"]["value"]) == (miles, watchdog)
            print("ok   Cancel kept nothing")

            await change("miles_check_box", not miles)
            await change("tx_watchdog_spin_box", watchdog + 1)
            await change("grid_line_edit", "KO24AA")
            await use("ok")
            await until(lambda: "settings" not in state, "OK closes")
            await asyncio.sleep(2)
            await open_tab("General")
            got = (items()["miles_check_box"]["value"], items()["tx_watchdog_spin_box"]["value"],
                   items()["grid_line_edit"]["value"])
            assert got == (not miles, watchdog + 1, "KO24AA"), got
            print("ok   OK kept the changes")
            await change("miles_check_box", miles)
            await change("tx_watchdog_spin_box", watchdog)
            await change("grid_line_edit", grid)
            await use("ok")
            await until(lambda: "settings" not in state, "and changed back")

            # A WSJT-X warning over the window: an exchange the contest rejects
            await open_tab("Advanced")
            group = next(i for i in walk(state["settings"]["rows"]) if i["k"] == "group"
                         and any(c["id"] == "rbField_Day" for c in walk(i["rows"])))
            await change(group["id"], True)
            await change("rbField_Day", True)
            await use("ok")
            await until(lambda: state.get("settings", {}).get("message"), "warning box reported")
            message = state["settings"]["message"]
            print("    ", message)
            assert "Exchange" in message["title"] + message["text"]
            await use("cancel")
            await quiet(1.5)
            assert state["settings"]["message"]
            print("ok   nothing else until it is answered")
            await use("answer", index=0)
            await until(lambda: "settings" in state and "message" not in state["settings"],
                        "answered: Settings still open")
            await use("cancel")
            await until(lambda: "settings" not in state, "Cancel")

            # Radio: choices follow the dialog's own rules
            await open_tab("Radio")
            found = items()
            rig = found["rig_combo_box"]
            print("     rigs listed:", len(rig["options"]))
            none = rig["options"].index("None")
            await use("set", name="rig_combo_box", value=none)
            await until(lambda: items()["rig_combo_box"]["value"] == none
                        and not items()["CAT_port_combo_box"]["on"],
                        "choosing no rig greys the CAT port out")
            await use("cancel")
            await until(lambda: "settings" not in state, "Cancel")
            await ws.send_json({"cmd": "band_button", "id": "pb40"})
            await until(lambda: status["dial_frequency"] == 7074000, "the radio still obeys")
            await ws.send_json({"cmd": "band_button", "id": "pb20"})
            await until(lambda: status["dial_frequency"] == 14074000, "back on 20 m")
            print("PASSED")


asyncio.run(main())
