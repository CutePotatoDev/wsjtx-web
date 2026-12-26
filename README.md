# WSJT-X web interface

Operate WSJT-X (weak-signal amateur radio software) from a browser on your home
network, without remote desktop: waterfall, decode lists, full QSO operation,
the logged QSOs, and the main menus of the real window.

    browser  <-- HTTP + WebSocket -->  server/app.py  <-- UDP -->  patched WSJT-X

- **All radio work stays in WSJT-X.** The page is only a view and a remote control.
- **The WSJT-X patch** (`wsjtx-patch/`) adds one UDP message type to WSJT-X 3.0.2 that
  reports the state of its windows and accepts button presses. It is backward
  compatible with the normal WSJT-X UDP protocol (`PROTOCOL.md`).
- **The relay** (`server/`, Python and aiohttp) keeps a short history, so a page that
  was away (locked phone, bad Wi-Fi) catches up on what it missed. A QSO carries on
  in WSJT-X whatever the pages do.
- **The page** (`web/`) is plain HTML, CSS and JavaScript with no build step.

> **No password.** Anyone who can reach port 8073 can operate your radio. Use it on a
> trusted home network only, never on the internet.

## What is not on the page

Hound (H) and Fox, the View, Mode, Decode, Save, Tools and Help menus, Lookup, Add
and Ignore, the editable Report and the arrow buttons, the MSK144 Fast Graph.
MSK144, Q65 and JT65 decoding is untested (the test stations are FT8 only), and
nothing has been tested with a real radio yet.

## Install (Debian 13)

    sudo install/setup-debian.sh        # packages
    install/build-wsjtx.sh              # download 3.0.2, apply the patch, build, install

`build-wsjtx.sh` checks the source archive against a SHA-256, applies
`wsjtx-patch/wsjtx-3.0.2-web.patch`, builds in `~/wsjtx-build` and installs to
`~/wsjtx-prefix` (change with `WSJTX_BUILD` and `WSJTX_PREFIX`). Other systems: apply
the patch to an official 3.0.2 source tree (`git apply wsjtx-patch/wsjtx-3.0.2-web.patch`)
and build WSJT-X as usual. On a compiler crash with GCC 14 in `packjt.f90`, use
GCC 13 (`-DCMAKE_C_COMPILER=gcc-13 -DCMAKE_CXX_COMPILER=g++-13 -DCMAKE_Fortran_COMPILER=gfortran-13`).

## Use with a real radio

1. Run the patched WSJT-X normally and set it up as usual (radio, audio, callsign).
   In Settings > Reporting keep the UDP server at `127.0.0.1` port `2237`.
2. Start the relay: `python3 server/app.py` (`--help` lists the options: port 8073,
   `--udp-port`, `--log-file`, `--display` for the screenshot on the `/debug` page).
3. Open `http://HOST:8073/` in a browser. `/debug` shows the raw UDP messages and a
   screenshot of the WSJT-X window.

## Test stack without a radio

`development/start.sh` starts a complete test system on a virtual display (Xvfb): a dummy radio
(`rigctld -m 1`), WSJT-X, the relay and ten made-up FT8 stations (`development/tools/virtual_band.py`)
that call CQ and answer. Sound goes through the ALSA loopback card
(`sudo modprobe snd-aloop`), which WSJT-X must use for input and output
(`plughw:CARD=Loopback,DEV=1`); the rig is "Hamlib NET rigctl" at `127.0.0.1:4532`.
`development/stop.sh` stops it, `development/band.sh 40` tunes the dummy radio to another band.

## Tests

    python3 -m unittest discover -s development/tests   # unit tests, no WSJT-X needed
    cd development
    python3 tests/run_browser.py                # browser tests against the test stack
    python3 tests/browser_soak.py 240           # memory and CPU of the page over time

The browser runner restarts the stack and puts WSJT-X's settings and logs back as
they were. Chromium is used headless.

## Layout

| Path | Contents |
|---|---|
| `server/` | the relay: UDP, WebSocket, commands, log file reader |
| `web/` | the page (`index.html`, `gui.css`, `modern.css`, scripts) and `/debug` |
| `wsjtx-patch/` | the patch for WSJT-X 3.0.2 |
| `install/` | package list and build script |
| `development/` | everything for developing and testing, below |
| `development/start.sh`, `stop.sh`, `band.sh` | start and stop the test stack, tune its dummy radio |
| `development/tools/` | fake radio and virtual stations |
| `development/tests/` | unit, browser and end-to-end tests |
| `PROTOCOL.md` | the UDP extension |
| `DEVELOPMENT.md` | notes for whoever continues the work |

## Licence

WSJT-X is GPL v3, so the patch is too (it is a modification of WSJT-X). Licence of the
rest: to be decided by the author.
