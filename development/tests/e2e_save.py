"""A waterfall setting changed from the web survives WSJT-X being killed.

Needs start.sh with the patched WSJT-X. Kills and restarts it, then restores
the setting.
"""
import asyncio
import re
import subprocess
from pathlib import Path

import aiohttp

ROOT = Path(__file__).resolve().parent.parent
INI = Path.home() / ".config/WSJT-X.ini"


def saved(key):
    section = INI.read_text(errors="replace").split("[WideGraph]", 1)[1]
    return int(re.search(rf"^{key}=(-?\d+)$", section, re.M).group(1))


async def graph(change=None):
    """Optionally set waterfallZero; return the live value once it is current."""
    async with aiohttp.ClientSession() as session:
        async with asyncio.timeout(60):
            while True:
                async with session.ws_connect("http://127.0.0.1:8073/ws",
                                              max_msg_size=0) as ws:
                    m = await ws.receive_json()
                    if not (m["online"] and m["graph"]):
                        await asyncio.sleep(2)
                        continue
                    if change is None:
                        return m["graph"]["waterfallZero"]["value"]
                    await ws.send_json({"cmd": "graph", "name": "waterfallZero",
                                        "value": change})
                    while True:
                        m = await ws.receive_json()
                        if m["event"] == "graph" and m["data"]["waterfallZero"]["value"] == change:
                            return change


async def main():
    original = await graph()
    wanted = original - 7 if original > -40 else original + 7
    await graph(wanted)
    print("changed", original, "->", wanted, "| on disk at once:", saved("PlotZero"))
    await asyncio.sleep(5)
    assert saved("PlotZero") == wanted, saved("PlotZero")
    print("ok   written to disk within 5 s")
    subprocess.run(["pkill", "-KILL", "-x", r"wsjtx(\..*)?"], check=True)
    await asyncio.sleep(3)
    subprocess.run([ROOT / "start.sh"], check=True, timeout=150,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    await asyncio.sleep(45)          # the server notices the new WSJT-X
    live = await graph()
    assert live == wanted, (live, wanted)
    print("ok   still", live, "after a forced kill and restart")
    await graph(original)
    await asyncio.sleep(5)
    assert saved("PlotZero") == original
    print("ok   restored", original, "\nPASSED")


asyncio.run(main())
