"use strict";

// Choosing Rx and Tx frequencies. WSJT-X does the setting; this only turns
// clicks, taps, drags and buttons into requests.
//   Wide screens: click Rx, Shift or right click Tx, Ctrl click both.
//   Narrow screens: "Drag sets" chooses; tap, or hold and slide, then lift.
//   Narrow screens also get a Tune section that folds away.
const tune = (() => {
  const HOLD = 300;          // ms before a still finger starts a preview
  const REPEAT_AFTER = 400;  // ms a step button is held before it repeats
  const REPEAT = 150;        // ms between repeats
  const PENDING = 2500;      // ms to show a request before trusting Status again
  const SPAN = 300;          // Hz across a zoom strip

  const current = { rx: null, tx: null };   // as WSJT-X last reported
  const wanted = { rx: null, tx: null };    // requested and not yet reported
  let sets = "rx";

  const live = () => serverUp && wsjtxUp;
  const clamp = (hz) => Math.min(5000, Math.max(0, hz));
  const value = (name) => (wanted[name] ? wanted[name].hz : current[name]);
  const input = (name) => byId(`tune-${name}`);

  function show() {
    for (const name of ["rx", "tx"]) {
      if (document.activeElement !== input(name)) input(name).value = value(name) ?? "";
    }
    drawZooms();
  }

  const strips = [...document.querySelectorAll("canvas[data-zoom]")];
  const views = new Map();   // strip -> frequency at its left edge

  // Each strip is centred on its signal, but holds still while a finger is on it.
  function drawZooms() {
    for (const strip of strips) {
      const name = strip.dataset.zoom;
      if (!strip.clientWidth || value(name) === null) continue;
      if (strip.width !== strip.clientWidth) strip.width = strip.clientWidth;
      if (!(drag && drag.el === strip)) {
        views.set(strip, value(name) + waterfall.width(name) / 2 - SPAN / 2);
      }
      waterfall.zoom(strip, views.get(strip), SPAN, name);
    }
  }

  // Ask WSJT-X to set "rx", "tx" or "both" to a frequency.
  function set(what, hz) {
    if (!live() || !Number.isFinite(hz)) return;
    hz = clamp(Math.round(hz));
    for (const name of what === "both" ? ["rx", "tx"] : [what]) {
      if (graphControls.canPick()) send("graph", { name: `${name}Freq`, value: hz });
      else if (name === "rx") send("rx_df", { rx_df: Math.max(100, hz) });
      else {
        notice("Setting Tx needs the patched WSJT-X.");
        continue;
      }
      clearTimeout(wanted[name]?.timer);
      wanted[name] = { hz, timer: setTimeout(() => { wanted[name] = null; show(); }, PENDING) };
    }
    show();
  }

  // ---- Tune section ---------------------------------------------------
  for (const button of document.querySelectorAll("[data-tune]")) {
    let timer = null;
    const step = () => {
      const name = button.dataset.tune;
      if (value(name) !== null) set(name, value(name) + Number(button.dataset.by));
    };
    const stop = () => { clearTimeout(timer); timer = null; };
    const again = () => { step(); timer = setTimeout(again, REPEAT); };
    button.addEventListener("pointerdown", (e) => {
      if (e.button !== 0 || button.disabled) return;
      step();
      stop();
      timer = setTimeout(again, REPEAT_AFTER);
    });
    for (const name of ["pointerup", "pointerleave", "pointercancel"]) {
      button.addEventListener(name, stop);
    }
    // Keyboard use: a click that no pointer caused.
    button.addEventListener("click", (e) => { if (e.detail === 0) step(); });
    button.addEventListener("contextmenu", (e) => e.preventDefault());
    window.addEventListener("blur", stop);
    document.addEventListener("visibilitychange", stop);
  }
  for (const name of ["rx", "tx"]) {
    input(name).addEventListener("change", () => {
      if (input(name).value !== "") set(name, Number(input(name).value));
      input(name).blur();
      show();
    });
  }
  byId("tx-from-rx").onclick = () => { if (value("rx") !== null) set("tx", value("rx")); };
  byId("rx-from-tx").onclick = () => { if (value("tx") !== null) set("rx", value("tx")); };
  // Narrow screens: Tune and Waterfall settings, only one open at a time.
  const panels = [
    ["tune-toggle", (open) => { byId("tune").hidden = !open; }],
    ["graph-toggle", (open) => byId("graph-controls").classList.toggle("open", open)],
  ];
  for (const [id] of panels) {
    byId(id).onclick = () => {
      const opening = byId(id).getAttribute("aria-expanded") !== "true";
      for (const [other, shown] of panels) {
        const open = opening && other === id;
        byId(other).setAttribute("aria-expanded", open);
        shown(open);
      }
      drawZooms();
    };
  }
  for (const button of document.querySelectorAll("[data-pick]")) {
    button.onclick = () => {
      sets = button.dataset.pick;
      for (const other of document.querySelectorAll("[data-pick]")) {
        other.setAttribute("aria-pressed", other === button);
      }
    };
  }

  // ---- the waterfall, spectrum and scale ------------------------------
  const readout = document.body.appendChild(document.createElement("div"));
  readout.id = "pick-readout";
  readout.hidden = true;
  const narrow = () => byId("app").classList.contains("narrow");
  let drag = null;           // the finger being followed on a narrow screen
  let skipClick = false;
  let touched = false;

  // The frequency under a pointer, on a strip or on the full-width graphs.
  function under(el, e) {
    if (!el.dataset.zoom) return waterfall.frequency({ clientX: e.clientX, currentTarget: el });
    const box = el.getBoundingClientRect();
    return Math.round(views.get(el) + (e.clientX - box.left) / box.width * SPAN);
  }

  function preview(e) {
    const target = drag.el.dataset.zoom || sets;   // a strip sets its own frequency
    drag.target = target;
    drag.hz = clamp(under(drag.el, e));
    drag.previewing = true;
    waterfall.preview(drag.hz);
    readout.textContent =
      `${target === "both" ? "Rx+Tx" : target === "tx" ? "Tx" : "Rx"}  ${drag.hz} Hz`;
    readout.className = target;
    readout.hidden = false;
    const half = readout.offsetWidth / 2;
    readout.style.left =
      `${Math.min(window.innerWidth - half - 4, Math.max(half + 4, e.clientX))}px`;
    // Above the finger; below it when there is no room above.
    const above = e.clientY - 90;
    readout.style.top = `${above > 4 ? above : e.clientY + 50}px`;
  }

  function finish() {
    if (!drag) return;
    clearTimeout(drag.timer);
    if (drag.previewing) {
      readout.hidden = true;
      waterfall.preview(null);
    }
    drag = null;
    drawZooms();
  }

  for (const el of [...document.querySelectorAll(".scale, .plot, #spectrum"), ...strips]) {
    el.addEventListener("pointerdown", (e) => {
      touched = e.pointerType !== "mouse";
      skipClick = false;
      finish();
      if (!narrow() || e.button !== 0 || !live()) return;
      drag = { el, id: e.pointerId, x: e.clientX, y: e.clientY, last: e, previewing: false };
      el.setPointerCapture(e.pointerId);
      drag.timer = setTimeout(() => preview(drag.last), HOLD);
    });
    el.addEventListener("pointermove", (e) => {
      if (!drag || e.pointerId !== drag.id) return;
      drag.last = e;
      const dx = Math.abs(e.clientX - drag.x);
      const dy = Math.abs(e.clientY - drag.y);
      // Sideways picks a frequency; up and down is left to page scrolling.
      if (drag.previewing || (dx > 6 && dx > dy)) {
        clearTimeout(drag.timer);
        preview(e);
      } else if (dy > 8 && dy >= dx) {
        skipClick = true;             // a swipe never sets anything
        finish();
      }
    });
    el.addEventListener("pointerup", (e) => {
      if (!drag || e.pointerId !== drag.id) return;
      if (drag.previewing) {
        skipClick = true;             // the release is not also a tap
        set(drag.target, drag.hz);
      }
      finish();
    });
    el.addEventListener("pointercancel", finish);   // the page started scrolling
    el.addEventListener("click", (e) => {
      if (skipClick) {
        skipClick = false;
        return;
      }
      const what = el.dataset.zoom
        || (e.ctrlKey || e.metaKey ? "both" : e.shiftKey ? "tx" : narrow() ? sets : "rx");
      set(what, under(el, e));
    });
    el.addEventListener("contextmenu", (e) => {
      e.preventDefault();
      if (!touched) set(el.dataset.zoom || "tx", under(el, e));  // a long press is a drag
    });
  }

  waterfall.watch(drawZooms);
  new ResizeObserver(drawZooms).observe(byId("tune"));

  return {
    status(rx, tx) {
      Object.assign(current, { rx, tx });
      for (const name of ["rx", "tx"]) {
        if (wanted[name] && wanted[name].hz === current[name]) {
          clearTimeout(wanted[name].timer);
          wanted[name] = null;
        }
      }
      show();
    },
  };
})();
