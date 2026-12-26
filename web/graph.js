"use strict";

// The settings below the waterfall. WSJT-X owns every value: this shows what it
// reports and asks it to change them. Nothing is processed here.
const graphControls = (() => {
  const inputs = [...document.querySelectorAll("[data-graph]")];
  const steps = [...document.querySelectorAll("button[data-step]")];
  const editing = new Set();     // fields being changed: do not overwrite them
  // Spectrum modes WSJT-X draws separately, so the web page cannot show them.
  const NOT_SHOWN = ["Q65_Sync", "Total power (dB)"];
  let state = null;
  let online = false;

  // The number field a - or + button belongs to (gains and zeros also have a slider).
  const field = (button) => button.parentElement.querySelector("input");

  function options(select, texts) {
    if ([...select.options].map((o) => o.text).join("\n") === texts.join("\n")) return;
    select.replaceChildren(...texts.map((text, i) => {
      const option = new Option(text, i);
      option.disabled = NOT_SHOWN.includes(text);
      return option;
    }));
  }

  function render() {
    for (const el of inputs) {
      const control = state && state[el.dataset.graph];
      el.disabled = !(online && control && control.enabled && !control.hidden);
      if (!control) continue;
      el.closest(".item").hidden = control.hidden;
      if (editing.has(el)) continue;
      if (el.type === "checkbox") el.checked = control.value === 1;
      else {
        if (el.tagName === "SELECT") options(el, control.options);
        else Object.assign(el, { min: control.min, max: control.max });
        el.value = control.value;
      }
    }
    for (const button of steps) button.disabled = field(button).disabled;
    if (state) {
      waterfall.options({
        specPercent: state.specPercent.value,
        bars: state.bars.value === 1,
        freq: state.freq.value === 1,
        bands: state.bands || null,
      });
    }
  }

  function change(el) {
    editing.delete(el);
    const value = el.type === "checkbox" ? Number(el.checked) : Number(el.value);
    if (el.value === "" || !Number.isInteger(value)) return render();
    send("graph", { name: el.dataset.graph, value });
  }

  for (const el of inputs) {
    el.addEventListener("input", () => editing.add(el));
    el.addEventListener("change", () => change(el));
    el.addEventListener("blur", () => { if (editing.delete(el)) render(); });
  }
  for (const button of steps) {
    button.addEventListener("click", () => {
      const el = field(button);
      const wanted = Number(el.value) + Number(button.dataset.step);
      el.value = Math.min(Number(el.max), Math.max(Number(el.min), wanted));
      change(el);
    });
  }

  return {
    // Does this WSJT-X accept a Tx frequency from the waterfall?
    canPick: () => Boolean(state && state.bands),
    update(controls) {
      state = controls;
      render();
    },
    live(value) {
      if (online === value) return;
      online = value;
      render();
    },
  };
})();
