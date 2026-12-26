#!/usr/bin/env python3
"""The virtual radio's receiver: noise and made-up stations on each FT8 band.

It follows WSJT-X's dial frequency (through rigctld), is silent while WSJT-X
transmits, and lets the stations hear and answer those transmissions. Nothing
goes on the air.
"""
import argparse
import array
import datetime as dt
import random
import signal
import subprocess
import threading
import time

from radio import Radio
from station import BANDS, Band

RATE, SLOT, CHUNK, LEAD = 12000, 15, 0.1, 0.2
NOISE = 900                     # standard deviation of the background noise


def sleep_until(moment):
    delay = moment - time.time()
    if delay > 0:
        time.sleep(delay)


class World:
    """One set of stations per band, made when the band is first visited."""

    def __init__(self, count, seed):
        self.count, self.seed = count, seed
        self.bands = {}
        self.making = set()

    def at(self, frequency):
        if frequency not in BANDS:
            return None
        if frequency not in self.bands and frequency not in self.making:
            self.making.add(frequency)
            threading.Thread(target=self.make, args=(frequency,), daemon=True).start()
        return self.bands.get(frequency)

    def make(self, frequency):
        band = Band(self.count, seed=f"{self.seed}-{frequency}",
                    say=lambda text: print(text, flush=True))
        self.bands[frequency] = band
        print(f"{BANDS[frequency]} ({frequency / 1e6:.3f} MHz) stations: "
              + ", ".join(f"{s.call} {s.frequency}" for s in band.stations), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--stations", type=int, default=10, help="per band (1-20)")
    parser.add_argument("--seed", help="give the same stations every time")
    args = parser.parse_args()
    if not 1 <= args.stations <= 20:
        parser.error("1 to 20 stations")
    seed = args.seed or str(random.randrange(10 ** 9))
    print(f"virtual bands: {args.stations} stations on each, seed {seed}", flush=True)

    world = World(args.stations, seed)
    radio = Radio()

    def heard(slot, message):
        band = world.at(radio.frequency)
        if band:
            band.heard(slot, message)

    radio.heard = heard
    player = subprocess.Popen(
        ["aplay", "-q", "-D", "plughw:CARD=Loopback,DEV=0", "-t", "raw", "-f", "S16_LE",
         "-r", str(RATE), "-c", "1", f"--buffer-time={int(LEAD * 1e6)}"],
        stdin=subprocess.PIPE, bufsize=0)
    step = int(RATE * CHUNK)
    noise = array.array("h", (int(random.gauss(0, NOISE)) for _ in range(RATE * SLOT)))
    silence = bytes(2 * step)
    signal.signal(signal.SIGTERM, signal.default_int_handler)  # tidy up on stop
    radio.start()
    slot = (int(time.time() + LEAD) // SLOT + 1) * SLOT
    try:
        while True:
            shift = random.randrange(0, len(noise), step)     # vary the noise
            for start in range(0, RATE * SLOT, step):
                sleep_until(slot + start / RATE - LEAD)
                band = world.at(radio.frequency)   # also while sending, to prepare
                if radio.ptt:
                    block = silence
                else:
                    at = (start + shift) % len(noise)
                    mixed = noise[at:at + step]
                    extra = band.chunk(slot, start, step) if band else None
                    if extra:
                        mixed = array.array("h", (max(-32768, min(32767, a + b))
                                                  for a, b in zip(mixed, extra)))
                    block = mixed.tobytes()
                player.stdin.write(block)
            print(dt.datetime.fromtimestamp(slot, dt.timezone.utc).strftime("%H%M%S")
                  + f" end of slot, dial {radio.frequency}", flush=True)
            slot += SLOT
    except KeyboardInterrupt:
        pass
    except BrokenPipeError:
        raise SystemExit("aplay stopped; is the loopback sound card present?")
    finally:
        radio.closing.set()
        radio.join(timeout=15)
        if player.poll() is None:
            player.stdin.close()
            player.wait(timeout=20)


if __name__ == "__main__":
    main()
