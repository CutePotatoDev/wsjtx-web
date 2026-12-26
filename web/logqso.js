"use strict";

// The Log QSO dialog. It is open here exactly while it is open in WSJT-X, which
// does the logging; this shows its fields and passes back OK or Cancel.
const logDialog = (() => {
  const overlay = byId("log-dialog");
  const form = overlay.querySelector("form");
  const inputs = [...form.querySelectorAll("input")];
  let showing = "";          // which QSO the fields were filled for

  function update(log, online) {
    if (!(log && log.open)) {
      overlay.hidden = true;
      showing = "";
      return;
    }
    overlay.hidden = false;
    for (const el of form.querySelectorAll("button")) el.disabled = !online;
    const qso = `${log.start}|${log.end}|${log.band}`;
    if (qso === showing) return;     // keep what the user is typing
    showing = qso;
    for (const input of inputs) input.value = log[input.name] ?? "";
  }

  function answer(accept) {
    const fields = {};
    for (const input of inputs) {
      if (!input.readOnly) fields[input.name] = input.value;
    }
    send("log", { accept, fields: accept ? fields : {} });
  }

  form.addEventListener("submit", (e) => {
    e.preventDefault();
    answer(true);
  });
  byId("log-cancel").onclick = () => answer(false);
  overlay.addEventListener("keydown", (e) => {
    if (e.key === "Escape") answer(false);
  });

  return { update };
})();
