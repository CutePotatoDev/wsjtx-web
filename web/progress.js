"use strict";

// The period progress bar: the value, text and colour of the WSJT-X one. Wide
// screens show it in the status bar, narrow ones as a strip under Rx Frequency.
// null empties it (offline or unpatched WSJT-X).
const progress = (() => {
  const bars = [...document.querySelectorAll(".progress")];

  return {
    update(p) {
      const part = p && p.maximum > 0 ? Math.min(1, Math.max(0, p.value / p.maximum)) : 0;
      for (const bar of bars) {
        const fill = bar.querySelector("i");
        fill.style.width = `${part * 100}%`;
        fill.style.background = p && p.rgb ? `#${p.rgb.toString(16).padStart(6, "0")}` : "";
        const text = bar.querySelector("span");
        if (text) setText(text, p ? p.text : "");
        bar.setAttribute("aria-valuemax", p ? p.maximum : 0);
        bar.setAttribute("aria-valuenow", p ? p.value : 0);
      }
    },
  };
})();
