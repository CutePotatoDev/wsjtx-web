"use strict";

// Band buttons, band list, checkboxes, action buttons and Tx messages. WSJT-X owns them: this shows what it
// reports and passes the user's choice back.
const bands = (() => {
  const row = byId("bands");
  const list = byId("band-list");
  let state = null;
  let online = false;
  let shown = "";          // the buttons built, to rebuild only when they change

  const checks = [...document.querySelectorAll("[data-check]")];

  function renderChecks() {
    for (const box of checks) {
      const c = state && state.checks && state.checks.find((x) => x.id === box.dataset.check);
      box.disabled = !(online && c && c.enabled && !c.hidden);
      box.parentElement.style.visibility = c && c.hidden ? "hidden" : "";
      if (c) box.checked = c.checked;
    }
  }
  for (const box of checks) {
    box.addEventListener("change", () => {
      send("check", { id: box.dataset.check, value: box.checked });
    });
  }

  const actions = [...document.querySelectorAll("[data-action]")];

  // The free text field shows WSJT-X's Tx 5 unless the user is writing in it.
  const freeText = byId("tx5");
  freeText.addEventListener("input", () => { freeText.dataset.typed = "yes"; });
  freeText.addEventListener("keydown", (e) => {
    if (e.key === "Enter") freeText.dataset.typed = "";
  });
  function typed() {
    return freeText.dataset.typed ? freeText.value.trim() : "";
  }

  const cq = byId("cq-list");
  cq.addEventListener("change", () => {
    send("cq_row", { row: Number(cq.value) });
    cq.blur();
  });

  function renderCq() {
    const list = state && state.cq;
    cq.disabled = !(online && list && list.enabled && !list.hidden);
    byId("cq-box").style.visibility = list && list.hidden ? "hidden" : "";
    if (!list) return;
    setText(byId("cq-name"), list.rows[list.row] || "");
    if (document.activeElement !== cq) {
      if (cq.dataset.rows !== list.rows.join("\n")) {
        cq.dataset.rows = list.rows.join("\n");
        cq.replaceChildren(...list.rows.map((text, i) => new Option(text, i)));
      }
      cq.selectedIndex = list.row;
    }
  }

  function renderActions() {
    for (const button of actions) {
      const a = state && state.actions && state.actions.find((x) => x.id === button.dataset.action);
      button.disabled = !(online && a && a.enabled && !a.hidden);
      if (button.type === "radio") button.checked = Boolean(a && a.on);
      // Enable Tx is lit from the status message, which arrives sooner.
      // and the mode buttons from it too.
      if (button.dataset.action !== "autoButton" && !button.classList.contains("mode")) {
        button.classList.toggle("on", Boolean(a && a.on));
      }
    }
    logDialog.update(state && state.log, online);
    renderTitles();
    configs.update(state, online);
    fileMenu.update(state, online);
    filtersMenu.update(state, online);
    modeBar.update(state, online);
    settingsDialog.update(state && state.settings, online);
    rigDialog.update(state && state.rigError, online);
  }
  for (const button of actions) {
    const id = button.dataset.action;
    button.addEventListener("click", () => {
      if (id === "readFreq" && rigDialog.reopen()) return;   // answer it there
      // Transmit buttons ask for a state, the opposite of what the user sees,
      // so a late or repeated request cannot switch transmitting back on.
      if (id === "autoButton" || id === "tuneButton") {
        send("check", { id, value: !button.classList.contains("on") });
      } else if (id === "txb5" && typed()) {
        send("free_text", { text: typed() });     // also selects it, like Tx 5
        freeText.dataset.typed = "";
      } else send("button", { id });
    });
  }

  const lamp = document.querySelector(".lamp");
  const RIG = { ok: "Radio connected", warning: "Radio starting: click to read it",
    error: "Radio error: click to retry" };
  // Green, orange or red as in WSJT-X; grey when WSJT-X cannot be asked.
  function renderLamp() {
    const rig = online && state && state.rig;
    const name = rig && RIG[rig.state] ? rig.state : "";
    lamp.className = `lamp ${name}`;
    setText(lamp, rig ? rig.text : "");
    lamp.title = name ? RIG[name] : "Radio status unknown";
    lamp.setAttribute("aria-label", lamp.title);
  }

  // The titles and column headings WSJT-X shows over its two windows.
  function renderTitles() {
    const sections = document.querySelectorAll(".lists section");
    ((state && state.titles) || []).forEach(([title, heading], i) => {
      if (title) setText(sections[i].querySelector(".title"), title);
      if (heading) setText(sections[i].querySelector(".headings"), heading);
    });
  }

  function render() {
    renderLamp();
    renderActions();
    renderChecks();
    renderCq();
    txTabs.update(state, online);
    power.update(state, online);
    list.disabled = !(online && state && state.enabled);
    if (!state) {
      for (const button of row.children) button.disabled = true;
      return;
    }
    const wanted = state.buttons.map((b) => `${b.id}:${b.text}`).join();
    if (wanted !== shown) {
      shown = wanted;
      row.replaceChildren(...state.buttons.map((b) => {
        const button = document.createElement("button");
        button.type = "button";
        button.dataset.band = b.id;
        button.textContent = b.text;
        button.onclick = () => send("band_button", { id: b.id });
        return button;
      }));
    }
    state.buttons.forEach((b, i) => {
      row.children[i].disabled = !(online && b.enabled);
      row.children[i].classList.toggle("on", b.on);
      row.children[i].setAttribute("aria-pressed", b.on);
    });
    setText(byId("band-name"), state.band);
    if (document.activeElement !== list) {
      if (list.dataset.rows !== state.rows.join("\n")) {
        list.dataset.rows = state.rows.join("\n");
        list.replaceChildren(...state.rows.map((text, i) => new Option(text, i)));
      }
      // Nothing preselected: WSJT-X keeps its old row when the radio is tuned
      // by other means, and choosing that row again must still work.
      list.selectedIndex = -1;
    }
  }

  list.addEventListener("change", () => {
    send("band_row", { row: Number(list.value) });
    list.blur();
  });

  return {
    update(main) {
      state = main;
      render();
    },
    live(value) {
      if (online === value) return;
      online = value;
      render();
    },
  };
})();
