# WSJT-X web interface

Operate [WSJT-X](https://wsjt.sourceforge.io/wsjtx.html) from a browser on your home
network, from a desktop or a phone, without remote desktop.

The page is a copy of the real WSJT-X window with the same layout and colours: a
live waterfall, the Band Activity and Rx Frequency lists, band buttons, Tx messages,
menus, the Log QSO dialog and the logged QSOs. Everything you press happens in WSJT-X
itself, so a QSO you start carries on even if your phone locks or the Wi-Fi drops.

![The page on a desktop browser](screenshot-desktop.png)

<img src="screenshot-phone.png" width="260" alt="The page on a phone">

*Screenshots from the test stack with made-up stations, not real traffic.*

> **There is no password.** Anyone who can reach port 8073 can operate your radio.
> Use it on a trusted home network only, never on the internet.

## Contents

- [What you can do](#what-you-can-do)
- [How it works](#how-it-works)
- [Quick start](#quick-start)
- [Using it with a real radio](#using-it-with-a-real-radio)
- [Trying it without a radio](#trying-it-without-a-radio)
- [What is not there yet](#what-is-not-there-yet)
- [Tests](#tests)
- [What is in this repository](#what-is-in-this-repository)
- [Licence](#licence)

## What you can do

- **Waterfall and spectrum** with all their settings. Tap, drag or click to set the Rx
  and Tx frequency, with fine tuning and zoom strips for phones.
- **Decode lists** exactly as WSJT-X shows them, including its highlighting. Double-click
  a line to answer a station.
- **Full QSO operation:** Enable Tx, Halt Tx, Tune, Tx 1-6 (editable), CQ list, Auto Seq,
  Hold Tx Freq, Log QSO, Monitor, Stop, Decode, Erase.
- **Bands and modes:** band buttons, FT8, FT4, MSK144, Q65 and JT65 with their settings,
  band hopping, own frequencies.
- **Menus:** File, Configurations and Filters, and the **Settings** window (passwords and
  other secrets are never sent to the page).
- **Instruments:** receive level meter, audio output level slider, period progress bar,
  radio status lamp, the Rig Control Error window.
- **Logged QSOs** from your `wsjtx_log.adi`: search, tick the ones you want, and
  download them (or the whole log) as an ADI file.
- **Made for bad networks:** a page that was away (locked phone, weak Wi-Fi) reconnects
  quickly and catches up with everything it missed.
- **Phone layout** and a **UI cfg** button for page-only options (decode lines, text
  size, waterfall height). Light look only, with a "Classic look" switch.

## How it works

    browser  <-- HTTP + WebSocket -->  relay (server/)  <-- UDP -->  patched WSJT-X

- **All radio work stays in WSJT-X.** The page only shows and presses.
- **A small patch for WSJT-X 3.0.2** (`wsjtx-patch/`) adds one message type to its UDP
  interface. It reports the state of the windows and accepts button presses and
  settings. It is backward compatible, so other programs that use the normal WSJT-X UDP
  protocol keep working ([`PROTOCOL.md`](PROTOCOL.md)).
- **The relay** (`server/`, Python with aiohttp) passes messages between WSJT-X and
  the browsers, and keeps a short history so a returning page can catch up.
- **The page** (`web/`) is plain HTML, CSS and JavaScript with no build step.

## Quick start

On Debian 13:

    git clone git@github.com:CutePotatoDev/wsjtx-web.git
    cd wsjtx-web
    sudo install/setup-debian.sh      # packages (compiler, Qt, Python, Hamlib, ...)
    install/build-wsjtx.sh            # downloads WSJT-X 3.0.2, patches, builds, installs

The build script checks the source archive against a SHA-256, applies
`wsjtx-patch/wsjtx-3.0.2-web.patch`, builds in `~/wsjtx-build` and installs into
`~/wsjtx-prefix` (change with `WSJTX_BUILD` and `WSJTX_PREFIX`). It takes a while.

Other systems: apply the patch to an official 3.0.2 source tree
(`git apply wsjtx-patch/wsjtx-3.0.2-web.patch`) and build WSJT-X as usual. If GCC 14
crashes on `packjt.f90`, build with GCC 13 (`-DCMAKE_C_COMPILER=gcc-13
-DCMAKE_CXX_COMPILER=g++-13 -DCMAKE_Fortran_COMPILER=gfortran-13`).

## Using it with a real radio

1. Start the patched WSJT-X as usual (`~/wsjtx-prefix/bin/wsjtx`) and set it up:
   callsign, grid, radio control and sound card. In Settings > Reporting keep the UDP
   server at `127.0.0.1`, port `2237`.
2. Start the relay: `python3 server/app.py`. Options (`--help`): HTTP port (default
   8073), `--udp-port`, `--log-file` (your `wsjtx_log.adi`) and `--display` for the
   screenshot on the `/debug` page.
3. Open `http://THIS-COMPUTER:8073/` on any device in your home network.

`/debug` shows the raw UDP messages and a screenshot of the real WSJT-X window, which
helps when something looks wrong.

## Trying it without a radio

`development/start.sh` starts a complete test system on a virtual display: a dummy radio,
WSJT-X, the relay and ten made-up FT8 stations that call CQ and answer you. Sound goes
through the ALSA loopback card (`sudo modprobe snd-aloop`).

    development/start.sh          # open http://THIS-COMPUTER:8073/
    development/band.sh 40        # tune the dummy radio to another band
    development/stop.sh           # closes WSJT-X normally and stops everything

WSJT-X must use the loopback card (`plughw:CARD=Loopback,DEV=1`) for input and output,
and the rig "Hamlib NET rigctl" at `127.0.0.1:4532`.

## What is not there yet

- **Not tried with a real radio**, and not with a real phone locking and unlocking
  (simulated in the tests).
- **MSK144, Q65 and JT65 decoding is untested.** The test stations send FT8 only.
- **Not on the page:** Hound (H), Fox and message tab 2, the View, Mode, Decode, Save,
  Tools and Help menus, Lookup, Add, Ignore, the editable Report, the arrow buttons,
  the MSK144 Fast Graph and the waterfall palette designer.

## Tests

    python3 -m unittest discover -s development/tests     # 44 unit tests, no WSJT-X needed

The browser and end-to-end tests run against the test stack, from inside `development/`
(`python3 tests/run_browser.py`, `python3 tests/browser_soak.py 240`). They restart the
stack and put WSJT-X's settings and logs back as they were. More in
[`DEVELOPMENT.md`](DEVELOPMENT.md).

## What is in this repository

| Path | Contents |
|---|---|
| `server/` | the relay: UDP, WebSocket, commands, log file reader |
| `web/` | the page, and the `/debug` page |
| `wsjtx-patch/` | the patch for WSJT-X 3.0.2 |
| `install/` | package list and build script |
| `development/` | the test stack, fake radio and stations, and all tests |
| [`PROTOCOL.md`](PROTOCOL.md) | the UDP extension |
| [`DEVELOPMENT.md`](DEVELOPMENT.md) | notes for whoever continues the work |

## Licence

WSJT-X is GPL v3, so the patch is too, as a modification of WSJT-X. The licence of the
rest is to be decided by the author.
