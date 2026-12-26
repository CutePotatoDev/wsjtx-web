"""The radio side of the fake rig: follows rigctld and captures transmissions."""
import array
import datetime as dt
import socket
import subprocess
import threading
import time
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TX_DIR = ROOT / "logs/tx"
PREFIX = Path.home() / "wsjtx-prefix/bin"
JT9_DIR = ROOT / "logs/jt9"
# Seconds into the slot at which decoding starts. FT8 audio ends at 13.14 s, but
# a clean signal decodes without its last symbols, and the reply must be quick.
SIGNAL_END = 12.4


class Radio(threading.Thread):
    """Polls PTT and frequency. While PTT is on, records what WSJT-X plays."""

    def __init__(self, port=4532, heard=None):
        super().__init__(daemon=True)
        self.port = port
        self.heard = heard           # called with (slot, message) for each transmission
        self.ptt = False
        self.frequency = None        # None until rigctld has answered
        self.closing = threading.Event()

    def run(self):
        while not self.closing.is_set():
            try:
                with socket.create_connection(("127.0.0.1", self.port), timeout=3) as s:
                    replies = s.makefile("r")
                    while not self.closing.is_set():
                        s.sendall(b"f\n")
                        self.frequency = int(float(replies.readline()))
                        s.sendall(b"t\n")
                        self.set_ptt(replies.readline().strip() not in ("0", ""))
                        time.sleep(0.1)
            except (OSError, ValueError) as error:
                print(f"rigctld not usable: {error}", flush=True)
                self.set_ptt(False)
                self.closing.wait(3)
        self.set_ptt(False)

    def set_ptt(self, on):
        if on == self.ptt:
            return
        self.ptt = on
        if on:
            TX_DIR.mkdir(parents=True, exist_ok=True)
            self.started = time.time()
            stamp = dt.datetime.fromtimestamp(self.started, dt.timezone.utc)
            self.path = TX_DIR / stamp.strftime("%y%m%d_%H%M%S.raw")
            self.recorder = subprocess.Popen(
                ["arecord", "-q", "-D", "plughw:CARD=Loopback,DEV=0", "-t", "raw",
                 "-f", "S16_LE", "-r", "12000", "-c", "1", self.path])
            self.released = threading.Event()
            threading.Thread(target=self.listen,
                             args=(self.path, self.started, self.released)).start()
            print(f"PTT on  {self.frequency} Hz", flush=True)
        else:
            self.released.set()
            self.recorder.terminate()
            self.recorder.wait(timeout=10)
            print(f"PTT off after {time.time() - self.started:.1f} s", flush=True)

    def listen(self, path, started, released):
        """Decode near the end of the signal, early enough to answer in the next slot."""
        # Keying may begin shortly before the slot boundary.
        slot = int((started + 1.0) // 15) * 15
        if released.wait(max(0, slot + SIGNAL_END - time.time())):
            if time.time() < slot + SIGNAL_END - 0.3:
                print("TX stopped early, not decoded", flush=True)
                return
        try:
            message = decode(path.read_bytes(), started - slot)
        except (OSError, subprocess.SubprocessError) as error:
            print(f"TX decode failed: {error}", flush=True)
            return
        took = time.time() - slot - SIGNAL_END
        print(f"TX heard: {message or 'nothing (FT8 only)'}  [{took:.1f} s]", flush=True)
        if message and self.heard:
            self.heard(slot, message)


def base_frequency(audio, rate=12000):
    """Audio frequency (lowest tone) of an FT8 signal in clean samples, or None.

    FT8 uses eight tones 6.25 Hz apart. Measure many short windows and take a low
    percentile: this does not depend on knowing where the symbols start.
    """
    onset = next((i for i, x in enumerate(audio) if abs(x) > 1000), None)
    if onset is None:
        return None
    found = []
    window = int(0.08 * rate)
    for start in range(onset + window, min(len(audio), onset + 8 * rate) - window, window):
        part = audio[start:start + window]
        if max(part) < 1000:
            continue
        # Rising zero crossings, interpolated between samples.
        rising = [i + a / (a - b) for i, (a, b) in enumerate(zip(part, part[1:])) if a < 0 <= b]
        if len(rising) >= 5:
            found.append((len(rising) - 1) * rate / (rising[-1] - rising[0]))
    if len(found) < 20:
        return None
    return round(sorted(found)[len(found) // 20])


def decode(raw, offset):
    """Message in captured 12 kHz audio that began `offset` seconds into a slot."""
    audio = array.array("h", raw[:len(raw) // 2 * 2])
    if offset >= 0:
        audio = array.array("h", bytes(2 * int(offset * 12000))) + audio
    else:
        audio = audio[int(-offset * 12000):]
    audio = (audio + array.array("h", bytes(2 * 180000)))[:180000]
    # jt9 is only quick when told the exact frequency: otherwise it takes ~18 s.
    base = base_frequency(audio)
    if base is None:
        return None
    JT9_DIR.mkdir(parents=True, exist_ok=True)     # keeps the FFT wisdom file
    slot = JT9_DIR / "000000_000000.wav"
    with wave.open(str(slot), "wb") as w:
        w.setparams((1, 2, 12000, 0, "NONE", ""))
        w.writeframes(audio.tobytes())
    out = subprocess.run(
        [PREFIX / "jt9", "-8", "-d", "1", "-w", "0", "-L", str(max(100, base - 50)),
         "-H", str(base + 100), "-f", str(base), "-F", "20",
         "-a", JT9_DIR, "-t", JT9_DIR, "-e", PREFIX, slot],
        capture_output=True, text=True, cwd=JT9_DIR, timeout=30).stdout
    found = [line.split("~", 1)[1].strip() for line in out.splitlines() if "~" in line]
    return found[0] if found else None
