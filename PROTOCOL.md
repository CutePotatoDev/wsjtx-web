# The UDP extension

WSJT-X already speaks a binary UDP protocol (see `NetworkMessage.hpp`). The patch adds
one message type, **128**, with a *subtype*. Programs that do not know it ignore it,
so the patch stays compatible with the standard protocol (existing clients such as
GridTracker or JTAlert are not affected).

The relay (`server/`) sends requests and WSJT-X answers. Everything about the radio
and the bands happens inside WSJT-X; the relay only translates.

| Subtype | Direction | Meaning |
|---|---|---|
| 1 | to WSJT-X | lease: "send me waterfall rows for the next seconds" |
| 2 | from | waterfall row |
| 3 | to | set a waterfall setting |
| 4 | from | waterfall settings (JSON) |
| 5 | to | press a button |
| 6 | from | main window state (JSON): bands, checkboxes, buttons, rig, messages, menus |
| 7 | from | band row |
| 8 | to | set a checkbox or toggle (never a blind toggle) |
| 10 | from | receive level meter |
| 11 | to | answer of the Log QSO dialog |
| 12 | from | CQ list row |
| 13 | to | Configurations menu |
| 14 | to | File menu |
| 15 | to | Settings window |
| 16 | from | change of the Band Activity or Rx Frequency list (splice) |
| 17 | to | send the lists again |
| 18 | to | double-click a line of a list |
| 19 | to | Filters menu entry on or off |
| 20 | to | step a mode spin box (±1) |
| 21 | from | the Tx/Rx period progress bar |
| 22 | to | write a Tx message (Tx1..Tx6) |
| 23 | to | double-click a Tx button or radio button |
| 24 | to | set a number (own frequencies 1-8 in kHz, or the audio output attenuation) |

The code is in `widgets/webbridge.cpp` of the patch. It watches Qt widgets of the
main window and reports their state; it does not duplicate WSJT-X logic.
