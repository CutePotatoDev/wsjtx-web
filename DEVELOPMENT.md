# Development notes

For whoever continues the work (a person or Claude Code). Read `README.md` first.

## Goal and the rules that came with it

Operate WSJT-X from a browser on the home network, without remote desktop. Full QSO
operation and a waterfall, on a page that copies the WSJT-X window with limited
features. The owner's standing requirements:

- **All processing and everything band-related happens in WSJT-X.** The page is only
  a UI; the relay holds no radio logic.
- **Home network only, no password.** HTTP on port 8073. `/debug` shows a screenshot
  and the raw UDP messages.
- **Every open page can control.** No "taking control" step.
- **A started QSO must complete** whatever the network does (locked phone, bad
  Wi-Fi). A returning page catches up with the current WSJT-X state and misses nothing.
  Only WSJT-X's own Tx watchdog stops a transmission.
- **The WSJT-X patch is backward compatible** with the normal UDP protocol (`PROTOCOL.md`).
- **Look:** light only, no dark mode, no milky white, no grey haze. Keep the original
  WSJT-X colours of Band Activity and the Rx line. Modern touches are small and easy
  to roll back (`web/modern.css` over `web/gui.css`; the "Classic look" button).
- **Mobile changes must keep the desktop layout the same.** Make minimal changes: when
  asked to move something, move only that.
- **No radio power (watts) display.** It was built and then removed on request. Do not
  add it back. The power slider is the audio output level, shown in dB.
- The period progress bar is exactly as in WSJT-X (stepped, value/max).
- The logged-QSO list shows 25 rows per "Show older" step.

## How the pieces fit

    browser  <-- WebSocket -->  server/app.py  <-- UDP -->  WSJT-X (patched)

- `server/protocol.py` builds and reads UDP messages; `server/commands.py` checks a
  browser request and turns it into a message (the whitelists of checkboxes, buttons,
  menu items and ranges are there); `server/app.py` is the relay and keeps the history
  (waterfall rows, list changes with a sequence number and epoch, so a page can
  resume); `server/logbook.py` reads `wsjtx_log.adi`.
- The patch adds `widgets/webbridge.cpp` (finds widgets of the main window by name,
  reports their state, presses and sets them), `weblists.cpp` (mirrors the two decode
  windows) and `websettings.cpp` (mirrors the Settings window). The rest of the patch is
  small hooks. Wire format: `PROTOCOL.md`.
- `web/` is plain JavaScript, one file per feature. `common.js` has the reconnecting
  WebSocket and `setText()` (writes only changed text, which halves paint cost).

## Changing the WSJT-X patch

`install/build-wsjtx.sh` leaves `~/wsjtx-build/wsjtx-3.0.2` as a git tree: a first
commit "WSJT-X 3.0.2 unmodified source", with the patch applied on top.

    cd ~/wsjtx-build/wsjtx-3.0.2
    git add -A && git commit -m "Web interface: ..."      # keep your work safe
    # edit, then
    cmake --build ~/wsjtx-build/build -j"$(nproc)"
    # stop the stack first, then
    cmake --install ~/wsjtx-build/build
    # regenerate the patch file in this repo
    git diff "$(git rev-list --max-parents=0 HEAD)" HEAD > <this repo>/wsjtx-patch/wsjtx-3.0.2-web.patch

Check that it still applies to an untouched source: unpack the official tarball in an
empty folder and run `git apply --check` there.

## Test stack and tests

Everything under `development/`. `start.sh` runs a dummy radio, WSJT-X on an Xvfb
display, the relay and ten made-up FT8 stations; see the README. Tests:

- `tests/test_*.py`: unit tests, quick, no WSJT-X (44).
- `tests/browser_*.py`: headless Chromium against the running stack.
  `python3 tests/run_browser.py [names]` runs them, restarts the stack and puts
  WSJT-X's settings and logs back.
- `tests/e2e_*.py`: check that a web control changes WSJT-X (20; each can take minutes).
- `tests/browser_soak.py`: memory and CPU of the page over time (no leak found).

The test stations transmit FT8 only, so MSK144, Q65 and JT65 decoding is untested.

## Habits that avoid trouble

- Before restarting WSJT-X check that no Log QSO dialog, Settings window or
  transmission is open, and that nobody is operating. `stop.sh` closes it normally so
  it saves its settings.
- After starting by hand, wait until rigctld, Xvfb and WSJT-X have really exited before
  `start.sh` again.
- Tests must put things back (Rx and Tx frequency, mode, settings, the log file) and
  never overwrite with older remembered values.
- Chromium profiles of tests go through `tests/tmpdir.py` (`/tmp` was a small tmpfs and
  filled up).
- Do not turn `rigctld` output into a pipe that nobody reads.
- WSJT-X's "No more files to open" box is closed automatically by the patch; before
  that it blocked every web action.

## State

Done: waterfall and its settings, Rx/Tx picking (also on phones), band buttons, all
checkboxes, Enable Tx, Tune, Tx 1-6 (editing, double click), Log QSO, Stop, Monitor,
Decode, CQ list, the level meter, the radio lamp and Rig Control Error window,
Configurations, File and Filters menus, the Settings window (secrets hidden), decode
highlighting, both decode lists as WSJT-X shows them, the five mode buttons and their
settings row, message tab 1 and tab 3 (band hopping), the period progress bar, the
audio level slider, traffic in the status bar, the logged-QSO list with search, ticking
and ADI download, "UI cfg" (browser-only look settings).

Not on the page: Hound (H), Fox and message tab 2, the View, Mode, Decode, Save, Tools
and Help menus, Lookup, Add, Ignore, the editable Report and the arrow buttons, the
Menus checkbox (removed), the MSK144 Fast Graph, the palette designer.

Not tried: a real radio, a real phone's lock/unlock behaviour (simulated in
`tests/browser_wake.py`), MSK144/Q65/JT65 decoding.

Ideas the owner heard: start at boot and restart after a crash, restart WSJT-X from the
page, calling alerts (sound, flashing title), Lookup/Add/Ignore, Decode menu options.
