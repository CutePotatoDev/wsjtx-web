"""The File menu through the web server: open recordings, delete them, erase files.

Needs start.sh with the patched WSJT-X and the virtual bands. It stops if the
save directory already holds recordings (Delete would remove them), and puts back
every file it erases.
"""
import asyncio
import sys
from pathlib import Path

import aiohttp

from lists import Lists

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import station  # noqa: E402

DATA = Path.home() / ".local/share/WSJT-X"
SAVE = DATA / "save"
ERASE = {"actionErase_ALL_TXT": "ALL.TXT", "actionErase_wsjtx_log_adi": "wsjtx_log.adi",
         "actionErase_Tx_Log": "wsjtx.log", "actionErase_Ignore_List": "ignore.list",
         "actionErase_WSPR_hashtable": "hashtable.txt", "actionErase_list_of_Q65_callers": "tsil.3q"}
RECORDINGS = {"261130_101500.wav": ("CQ K1ABC FN42", 1200),
              "261130_101515.wav": ("CQ W9XYZ EN37", 1500),
              "261130_101530.wav": ("CQ G4WEB IO91", 1800)}


def make(path, message, frequency):
    import wave
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(12000)
        w.writeframes(station.synthesize(message, frequency, 0.3).tobytes())


async def main():
    assert not list(SAVE.rglob("*.wav")) + list(SAVE.rglob("*.c2")), "recordings present"
    kept = {name: (DATA / name).read_bytes() if (DATA / name).exists() else None
            for name in ERASE.values()}
    for name, what in RECORDINGS.items():
        make(SAVE / name, *what)
    try:
        async with aiohttp.ClientSession() as session:
            async with session.ws_connect("http://127.0.0.1:8073/ws", max_msg_size=0) as ws:
                m = await ws.receive_json()
                status, state, lists = m["status"], m["main"], Lists()

                async def until(done, what, seconds=30):
                    nonlocal status, state
                    async def wait():
                        nonlocal status, state
                        while not (status and state and done()):
                            m = await ws.receive_json()
                            lists.feed(m)
                            if m["event"] == "status":
                                status = m["data"]
                            elif m["event"] == "main":
                                state = m["data"]
                    try:
                        await asyncio.wait_for(wait(), seconds)
                    except TimeoutError:
                        print("FAILED:", what, "| decodes", [d["message"] for d in lists.decodes[-5:]], "| monitoring", monitoring(),
                              "| transmit control", state["transmitControl"], status["transmitting"])
                        raise
                    print("ok  ", what)

                async def use(action, **extra):
                    # WSJT-X greys the "Open" entries out while its decoder runs
                    if action.startswith(("actionOpen", "actionDecode")):
                        await until(lambda: not status["decoding"] and all(
                            e["enabled"] for e in state["file"]["entries"] if e.get("id") == action),
                            f"{action} available")
                    await ws.send_json({"cmd": "file", "action": action, **extra})

                def monitoring():
                    return next(a for a in state["actions"] if a["id"] == "monitorButton")["on"]

                await ws.send_json({"cmd": "halt"})
                await until(lambda: "file" in state and not status["transmitting"]
                            and len(state["file"]["recordings"]) == 3, "menu and recordings reported")
                entries = [e for e in state["file"]["entries"] if "id" in e]
                for e in entries:
                    print(f"     {e['text']:45} web: {e['allowed']!s:5} enabled: {e['enabled']}")
                shown = {e["id"] for e in entries}

                await ws.send_json({"cmd": "check", "id": "autoButton", "value": True})
                await until(lambda: state["transmitControl"], "Enable Tx on")
                lists.decodes.clear()
                await use("actionOpen", recording="261130_101500.wav")
                await asyncio.sleep(3)
                assert not any("K1ABC" in d["message"] for d in lists.decodes)
                print("ok   no recordings played while Enable Tx is on")
                await ws.send_json({"cmd": "halt"})
                await until(lambda: not state["transmitControl"], "halted")

                await use("actionOpen", recording="261130_101500.wav")
                await until(lambda: any("CQ K1ABC FN42" in d["message"] for d in lists.decodes)
                            and not monitoring(), "Open: decoded, monitoring off")
                await use("actionOpen_next_in_directory")
                await until(lambda: any("CQ W9XYZ EN37" in d["message"] for d in lists.decodes), "Open next: decoded")
                # from the second recording on, only the third is left
                await use("actionDecode_remaining_files_in_directory")
                await until(lambda: any("G4WEB" in d["message"] for d in lists.decodes),
                            "Decode remaining: the third")
                # WSJT-X then says "No more files to open": nobody could answer that on
                # the web, so it must not stay, or the entries below would do nothing
                await asyncio.sleep(3)
                await ws.send_json({"cmd": "button", "id": "monitorButton"})
                await until(monitoring, "Monitor on again")

                await use("actionDelete_all_wav_files_in_SaveDir")
                await until(lambda: not state["file"]["recordings"], "Delete all recordings")
                assert not list(SAVE.glob("*.wav"))
                for action, name in ERASE.items():
                    if action not in shown:
                        print("     not in the menu now:", action)
                        continue
                    path = DATA / name
                    if not path.exists():
                        path.write_text("test\n")
                    await use(action)
                    for _ in range(40):
                        if not path.exists() or path.stat().st_size < 200:
                            break
                        await asyncio.sleep(0.25)
                    left = path.stat().st_size if path.exists() else None
                    # ALL.TXT and the logs may be started again at once
                    if not (left is None or left < 200):
                        async with session.get("http://127.0.0.1:8073/debug/screenshot.png") as r:
                            Path("logs/erase-failed.png").write_bytes(await r.read())
                    assert left is None or left < 200, (action, left)
                    print("ok  ", action, "erased", name)
                await ws.send_json({"cmd": "file", "action": "actionExit"})
                await asyncio.sleep(2)
                await until(lambda: any(e.get("id") == "actionExit" for e in state["file"]["entries"]),
                            "Exit is refused: still running")
                print("PASSED")
    finally:
        for name in RECORDINGS:
            (SAVE / name).unlink(missing_ok=True)
        for name, content in kept.items():
            if content is None:
                (DATA / name).unlink(missing_ok=True)
            else:
                (DATA / name).write_bytes(content)


asyncio.run(main())
