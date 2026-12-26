"""Tick every web checkbox, check the effect of "CQ only", then restore.

Needs start.sh with the patched WSJT-X and the virtual bands.
"""
import asyncio

import aiohttp

from lists import Lists

NAMES = ("txFirstCheckBox", "cbHoldTxFreq", "cbAutoSeq", "cbCQonly", "cbBypass")


async def main():
    async with aiohttp.ClientSession() as session:
        async with session.ws_connect("http://127.0.0.1:8073/ws", max_msg_size=0) as ws:
            m = await ws.receive_json()
            status, state = m["status"], m["main"]
            lists = Lists()
            lists.feed(m)

            async def until(done, what, seconds=15):
                nonlocal status, state
                async with asyncio.timeout(seconds):
                    while not (status and state and done()):
                        m = await ws.receive_json()
                        lists.feed(m)
                        if m["event"] == "status":
                            status = m["data"]
                        elif m["event"] == "main":
                            state = m["data"]
                print("ok  ", what)

            def box(name):
                return next(c for c in state["checks"] if c["id"] == name)

            async def tick(name, value):
                await ws.send_json({"cmd": "check", "id": name, "value": value})
                await until(lambda: box(name)["checked"] == value, f"{name} -> {value}")

            await until(lambda: "checks" in state, "checkboxes reported")
            original = {name: box(name)["checked"] for name in NAMES}
            tx_before = status["tx_df"]
            print("     now:", original)
            print("     disabled or hidden:", [n for n in NAMES
                                              if box(n)["hidden"] or not box(n)["enabled"]])
            try:
                for name in NAMES:
                    await tick(name, not original[name])
                    await tick(name, original[name])

                # With "Hold Tx Freq", answering must not move the Tx frequency.
                await tick("cbHoldTxFreq", True)
                await tick("cbCQonly", True)
                await ws.send_json({"cmd": "graph", "name": "txFreq", "value": 2550})
                await until(lambda: status["tx_df"] == 2550, "Tx at 2550")
                lists.decodes.clear()
                lists.new.clear()
                await until(lambda: any(d["message"].startswith("CQ ")
                                        and abs(d["df"] - 2550) > 100 for d in lists.decodes),
                            "a CQ elsewhere", 90)
                target = next(d for d in lists.decodes if d["message"].startswith("CQ ")
                              and abs(d["df"] - 2550) > 100)
                call = target["message"].split()[1]
                await ws.send_json(lists.double_click(target))
                await until(lambda: status["tx_enabled"] and status["rx_df"] == target["df"],
                            f"answering {call}: Rx moved to {target['df']}")
                assert status["tx_df"] == 2550, status["tx_df"]
                print("ok   Tx held at 2550")
                await until(lambda: any(d["message"].startswith(f"N0TST {call} ")
                                        for d in lists.decodes), "the station answers us", 90)
                await asyncio.sleep(2)
                await until(lambda: any(name == "rx" and f"N0TST {call} " in t for name, t in lists.new),
                            "the reply is under Rx Frequency", 30)
                added = [t for name, t in lists.new if name == "band"]
                assert added and not any(f"N0TST {call} " in t and " CQ " not in t for t in added), added
                print("ok   CQ only: CQs listed, the reply only under Rx Frequency")
            finally:
                await ws.send_json({"cmd": "halt"})
                for name in NAMES:
                    await tick(name, original[name])
                await ws.send_json({"cmd": "graph", "name": "txFreq", "value": tx_before})
                await until(lambda: status["tx_df"] == tx_before, f"Tx back to {tx_before}")
            print("PASSED")


asyncio.run(main())
