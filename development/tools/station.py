"""Made-up FT8 stations on virtual bands. They exist only as audio in the sound card.

Each band has its own random stations. Their callsigns have a suffix starting
with Q (such as LY2QRX), which real licences avoid. They call CQ now and then
and answer in the slot after being spoken to:

  we send               station sends
  CQ me grid            me SIM grid        (one to three stations answer)
  SIM me grid           me SIM -nn
  SIM me -nn            me SIM R-nn
  SIM me R-nn           me SIM RR73
  SIM me RRR / RR73     me SIM 73
  SIM me 73             (done)

If a station hears nothing new it repeats, two slots later, a few times. After a
contact it goes straight back to calling CQ.
"""
import array
import random
import re
import subprocess
import tempfile
import threading
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

PREFIX = Path.home() / "wsjtx-prefix/bin"
SLOT = 15
TRIES = 3          # times a message is sent without an answer
TOO_LATE = 2.5     # s into a slot after which a reply waits for its next turn
CALLING = 0.75     # chance that an idle station calls CQ in one of its slots

# Dial frequencies with stations (FT8).
BANDS = {1840000: "160 m", 3573000: "80 m", 5357000: "60 m", 7074000: "40 m",
         10136000: "30 m", 14074000: "20 m", 18100000: "17 m", 21074000: "15 m",
         24915000: "12 m", 28074000: "10 m", 50313000: "6 m", 144174000: "2 m"}

# callsign start, grid squares it may be in
PLACES = (
    ("LY2", ("KO24", "KO15", "KO05", "KO25")), ("YL2", ("KO26", "KO16")),
    ("ES1", ("KO29", "KO38")), ("SP5", ("KO02", "JO90", "JO94")),
    ("OH2", ("KP20", "KP11")), ("SM5", ("JO89", "JO78")), ("DL4", ("JO62", "JO31", "JN58")),
    ("OK1", ("JO70", "JN79")), ("G4", ("IO91", "IO83")), ("F5", ("JN18", "JN23")),
    ("I2", ("JN45", "JN61")), ("EA4", ("IN80", "IM98")), ("UR5", ("KO50", "KN29")),
    ("PA3", ("JO22",)), ("HA5", ("JN97",)), ("LZ1", ("KN12",)), ("K1", ("FN42", "FN31")),
    ("W4", ("EM73", "FM18")), ("VE3", ("FN03",)), ("JA1", ("PM95",)),
    ("PY2", ("GG66",)), ("VK3", ("QF22",)), ("ZS6", ("KG33",)), ("4X1", ("KM72",)),
)

GRID = re.compile(r"[A-R]{2}\d\d")
REPORT = re.compile(r"[+-]\d\d")
LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def synthesize(message, frequency, level):
    """One slot of 12 kHz audio holding the message, made with ft8sim."""
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run([PREFIX / "ft8sim", message, str(frequency), "0.0", "0", "0", "1", "40"],
                       cwd=tmp, check=True, capture_output=True, timeout=30)
        with wave.open(str(Path(tmp) / "000000_000001.wav")) as w:
            audio = array.array("h", w.readframes(w.getnframes()))
    return array.array("h", (int(x * level) for x in audio))


def answer(call, report, tokens):
    """Reply of station `call` to a directed message [call, sender, extra?]."""
    sender = tokens[1]
    extra = tokens[2] if len(tokens) > 2 else ""
    if extra == "73":
        return None
    if extra in ("RRR", "RR73"):
        text = "73"
    elif extra.startswith("R") and REPORT.fullmatch(extra[1:]):
        text = "RR73"
    elif REPORT.fullmatch(extra):
        text = f"R{report:+03d}"
    elif not extra or GRID.fullmatch(extra):
        text = f"{report:+03d}"
    else:
        return None
    return f"{sender} {call} {text}"


class Station:
    def __init__(self, call, grid, frequency, level, report, parity):
        self.call, self.grid = call, grid
        self.frequency, self.level, self.report = frequency, level, report
        self.parity = parity     # 0: calls in even slots, 1: in odd ones
        self.pending = None      # (slot, message, tries left)
        self.decided = None      # last slot in which it chose whether to call


def random_stations(count, rng):
    """`count` stations with different calls, spread over the audio range."""
    if not 1 <= count <= 20:
        raise ValueError("1 to 20 stations")
    calls = {}
    while len(calls) < count:
        prefix, grids = rng.choice(PLACES)
        call = prefix + "Q" + rng.choice(LETTERS) + rng.choice(LETTERS)
        calls[call] = rng.choice(grids)
    frequencies = rng.sample(range(300, 2700, 120), count)
    return [Station(call, grid, frequency + rng.randrange(0, 40),
                    level=round(10 ** rng.uniform(-1.8, -0.45), 3),   # weak to strong
                    report=rng.randint(-18, 9), parity=i % 2)
            for i, ((call, grid), frequency) in enumerate(zip(calls.items(), frequencies))]


class Band:
    def __init__(self, count=10, seed=None, calling=CALLING, make=synthesize, say=print):
        self.rng = random.Random(seed)
        self.stations = random_stations(count, self.rng)
        self.calling = calling            # 0: never call CQ
        self.make, self.say = make, say
        self.cache = {}
        self.on_air = {}                  # call -> (slot, audio)
        self.lock = threading.Lock()
        self.prepare([(s, self.cq(s)) for s in self.stations])

    def cq(self, station):
        return f"CQ {station.call} {station.grid}"

    def audio(self, station, message):
        key = (message, station.frequency)
        if key not in self.cache:
            self.cache[key] = self.make(message, station.frequency, station.level)
        return self.cache[key]

    def prepare(self, wanted):
        """Make audio ahead of time, several messages at once."""
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(lambda pair: self.audio(*pair), wanted))

    def heard(self, slot, message):
        """WSJT-X transmitted `message` in the slot starting at `slot`."""
        tokens = message.replace("<", "").replace(">", "").split()
        if len(tokens) < 2:
            return
        calls = {s.call: s for s in self.stations}
        replies = []
        if tokens[0] == "CQ":
            # "CQ me grid" or "CQ DX me grid": the call is the first word with a digit
            me = next((t for t in tokens[1:] if any(c.isdigit() for c in t) and len(t) > 2), None)
            if me:
                chosen = self.rng.sample(self.stations,
                                         min(len(self.stations), self.rng.randint(1, 3)))
                replies = [(s, f"{me} {s.call} {s.grid}") for s in chosen]
        elif tokens[0] in calls:
            station = calls[tokens[0]]
            reply = answer(station.call, station.report, tokens)
            replies = [(station, reply)] if reply else []
        else:
            return
        self.prepare(replies)             # the slow part, outside the lock
        with self.lock:
            for station in self.stations:
                station.pending = None    # we are talking to someone else now
                # An old repeat may have started while the reply was being made.
                if self.on_air.get(station.call, (0,))[0] >= slot + SLOT:
                    del self.on_air[station.call]
            for station, reply in replies:
                tries = 1 if reply.endswith(" 73") else TRIES
                station.pending = (slot + SLOT, reply, tries)

    def chunk(self, slot, start, length):
        """Station audio for samples [start, start+length) of a slot, or None."""
        parts = []
        with self.lock:
            for station in self.stations:
                self._begin(station, slot, start / 12000)
                playing = self.on_air.get(station.call)
                if playing and playing[0] == slot:
                    parts.append(playing[1][start:start + length])
        return [sum(values) for values in zip(*parts)] if parts else None

    def _begin(self, station, slot, elapsed):
        """Start the station's transmission for this slot, if it has one."""
        if self.on_air.get(station.call, (None,))[0] == slot:
            return
        if station.pending and station.pending[0] <= slot:
            due, message, tries = station.pending
            if due < slot or elapsed > TOO_LATE:
                while due <= slot:
                    due += 2 * SLOT
                station.pending = (due, message, tries)
                return
            station.pending = (slot + 2 * SLOT, message, tries - 1) if tries > 1 else None
        else:
            if (station.pending or station.decided == slot or elapsed > TOO_LATE
                    or slot // SLOT % 2 != station.parity):
                return
            station.decided = slot
            if self.rng.random() >= self.calling:
                return
            message = self.cq(station)
        self.on_air[station.call] = (slot, self.audio(station, message))
        late = f" ({elapsed:.1f} s late)" if elapsed > 0.5 else ""
        self.say(f"SIM {station.call} {station.frequency} Hz: {message}{late}")
