"""The level meter follows WSJT-X: live while receiving, zero when not monitoring.

Needs start.sh with the patched WSJT-X and the virtual bands.
"""
import asyncio
import time

import aiohttp


async def main():
    async with aiohttp.ClientSession() as session:
        async with session.ws_connect("http://127.0.0.1:8073/ws", max_msg_size=0) as ws:
            first = await ws.receive_json()
            levels, end = [], time.time() + 20
            while time.time() < end:
                m = await ws.receive_json()
                if m["event"] == "level":
                    levels.append(m["data"])
            bars = [l["bar"] for l in levels]
            print(f"{len(levels)} readings in 20 s ({len(levels) / 20:.1f} per second), "
                  f"bar {min(bars)}-{max(bars)} dB, colours {sorted({hex(l['rgb']) for l in levels})}")
            print("last:", levels[-1], "| in snapshot:", first["level"] is not None)
            assert len(levels) > 30 and all(l["peak"] >= 0 and l["bar"] <= 90 for l in levels)
            print("PASSED")


asyncio.run(main())
