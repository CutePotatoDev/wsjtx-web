"use strict";

// The receive level meter: paints the bar, peak mark, colour and reading that
// WSJT-X shows. null clears it (offline or unpatched WSJT-X).
const meter = (() => {
  // Where 0 dB sits above the bottom of the box, and pixels per dB, matching
  // the scale figures.
  const ZERO = 31;
  const PER_DB = 1.525;
  const bar = byId("meter-bar");
  const peak = byId("meter-peak");

  return {
    update(level) {
      bar.style.height = `${level ? level.bar * PER_DB : 0}px`;
      if (level) bar.style.background = `#${level.rgb.toString(16).padStart(6, "0")}`;
      peak.hidden = !(level && level.peak);
      if (level) peak.style.bottom = `${ZERO + level.peak * PER_DB - 4}px`;
      setText(byId("meter-db"), `${level ? level.reading : "\u2013"} dB`);
      byId("meter").setAttribute("aria-valuenow", level ? level.reading : 0);
    },
  };
})();
