"use strict";

// Paints the waterfall rows exactly as WSJT-X sends them: no signal processing.
// Each row carries its colours, spectrum heights, frequency range and any time
// stamp WSJT-X drew.
const waterfall = (() => {
  const fall = document.getElementById("fall");
  const spectrum = document.getElementById("spectrum");
  const scale = document.querySelector(".scale");
  const range = { start: 0, span: 3100 };  // Hz; replaced by the first row
  const markers = { rx: null, tx: null };
  let lastSpectrum = null;
  const plot = document.querySelector(".plot");
  const ROWS = 210;         // rows the canvas holds
  let height = 210;         // waterfall and spectrum together, as shown
  // bands: bar positions in Hz from the Rx and Tx frequency, as WSJT-X draws
  // them for the mode. null: unpatched WSJT-X, so widths are unknown.
  const show = { specPercent: 30, bars: false, freq: false, bands: null };
  let hover = null;                       // frequency under the pointer
  let picking = false;                    // a drag shows its bars in any case
  const watchers = [];                    // told after every redraw
  const lines = {};                       // the bars drawn over the waterfall
  for (const name of ["rx", "tx", "hover"]) {
    lines[name] = [0, 1].map(() => {
      const bar = plot.appendChild(document.createElement("b"));
      bar.className = `bar ${name}`;
      bar.hidden = true;
      return bar;
    });
  }
  const tip = document.body.appendChild(document.createElement("div"));
  tip.id = "freq-tip";
  tip.hidden = true;

  // The lower graph takes its share of the height; the waterfall is cropped.
  function layout() {
    const lower = Math.round(height * show.specPercent / 100);
    plot.style.height = `${height - lower}px`;
    spectrum.style.height = `${lower}px`;
    spectrum.height = Math.max(1, lower);
    spectrum.hidden = fall.hidden || lower === 0;
  }

  // Base64 to bytes. This runs for every row, so it avoids slow helpers.
  const bytes = Uint8Array.fromBase64 ? (base64) => Uint8Array.fromBase64(base64)
    : (base64) => {
      const text = atob(base64);
      const out = new Uint8Array(text.length);
      for (let i = 0; i < text.length; i += 1) out[i] = text.charCodeAt(i);
      return out;
    };

  // A row's colours as RGB bytes. History rows come as one palette index per
  // pixel instead, a third of the size.
  function colours(row, palette) {
    if (row.rgb !== undefined) return bytes(row.rgb);
    const index = bytes(row.idx);
    const rgb = new Uint8Array(index.length * 3);
    for (let i = 0, to = 0; i < index.length; i += 1, to += 3) {
      const from = index[i] * 3;
      rgb[to] = palette[from];
      rgb[to + 1] = palette[from + 1];
      rgb[to + 2] = palette[from + 2];
    }
    return rgb;
  }

  const pixels = (row) => (row.rgb !== undefined ? bytes(row.rgb).length / 3
    : bytes(row.idx).length);
  const x = (hz, width) => (hz - range.start) / range.span * width;

  function buildScale() {
    for (const old of scale.querySelectorAll("i")) old.remove();
    const end = range.start + range.span;
    for (let hz = Math.ceil(range.start / 100) * 100; hz <= end; hz += 100) {
      const tick = document.createElement("i");
      tick.style.left = `${x(hz, 100)}%`;
      if (hz % 500 === 0) {
        tick.className = "major";
        const label = document.createElement("span");
        label.textContent = hz || "";
        tick.appendChild(label);
      }
      scale.appendChild(tick);
    }
  }

  // The two edges in Hz of the Rx, Tx or pointer bars, or null for none.
  function edges(name) {
    const hz = name === "hover" ? hover : markers[name];
    if (hz === null) return null;
    if (!show.bands) return [hz];
    const offsets = show.bands[name === "tx" ? "tx" : "rx"];
    return offsets.length === 2 ? offsets.map((offset) => hz + offset) : null;
  }

  const inside = (hz) => hz >= range.start && hz <= range.start + range.span;
  const visible = (name) => show.bars || (picking && name === "hover");

  function placeLines() {
    for (const [name, bars] of Object.entries(lines)) {
      const at = visible(name) ? edges(name) : null;
      bars.forEach((bar, i) => {
        bar.hidden = !at || at[i] === undefined || !inside(at[i]);
        if (!bar.hidden) bar.style.left = `${x(at[i], 100)}%`;
      });
    }
  }

  // The "goal posts" on the scale span the width of the signal.
  function placeMarkers() {
    for (const name of ["rx", "tx"]) {
      const el = document.getElementById(`${name}-mark`);
      const at = edges(name);
      el.hidden = !at || !inside(at[0]);
      if (el.hidden) continue;
      el.style.left = `${x(at[0], 100)}%`;
      el.style.width = at.length === 2 ? `${x(at[1], 100) - x(at[0], 100)}%` : "";
    }
    placeLines();
  }

  function drawSpectrum() {
    const g = spectrum.getContext("2d");
    const { width, height } = spectrum;
    g.clearRect(0, 0, width, height);
    g.fillStyle = "#ffffff30";
    for (let hz = Math.ceil(range.start / 500) * 500; hz < range.start + range.span; hz += 500) {
      g.fillRect(Math.round(x(hz, width)), 0, 1, height);
    }
    for (let y = height / 4; y < height; y += height / 4) g.fillRect(0, Math.round(y), width, 1);
    for (const [name, colour] of [["rx", "#0f0"], ["tx", "#f00"], ["hover", "#fff"]]) {
      const at = visible(name) ? edges(name) : null;
      if (!at) continue;
      g.fillStyle = colour;
      for (const hz of at) g.fillRect(Math.round(x(hz, width)), 0, 1, height);
    }
    if (lastSpectrum) {
      g.strokeStyle = "#0f0";
      g.beginPath();
      lastSpectrum.forEach((v, i) => g.lineTo(i + 0.5, height - v / 255 * height));
      g.stroke();
    }
    for (const redrawn of watchers) redrawn();
  }

  // Enlarge the part from `low` to `low + span` Hz onto another canvas: the
  // latest waterfall rows above, the spectrum below. Pixels are only scaled.
  function zoom(canvas, low, span, name) {
    const g = canvas.getContext("2d");
    const { width, height } = canvas;
    const upper = Math.round(height * 0.62);
    const at = (hz) => (hz - low) / span * width;
    g.fillStyle = "#000";
    g.fillRect(0, 0, width, upper);
    g.fillStyle = "#000080";
    g.fillRect(0, upper, width, height - upper);
    if (!fall.hidden) {
      const perHz = fall.width / range.span;
      const from = Math.max(low, range.start);
      const to = Math.min(low + span, range.start + range.span);
      if (to > from) {
        g.imageSmoothingEnabled = false;
        g.drawImage(fall, (from - range.start) * perHz, 0, (to - from) * perHz, upper / 2,
          at(from), 0, at(to) - at(from), upper);
      }
      if (lastSpectrum) {
        g.strokeStyle = "#0f0";
        g.beginPath();
        lastSpectrum.forEach((v, i) => {
          const px = at(range.start + (i + 0.5) / perHz);
          if (px >= -20 && px <= width + 20) {
            g.lineTo(px, height - v / 255 * (height - upper));
          }
        });
        g.stroke();
      }
    }
    g.fillStyle = "#ffffffb0";
    g.font = "11px sans-serif";
    g.textBaseline = "top";
    for (let hz = Math.ceil(low / 100) * 100; hz < low + span; hz += 100) {
      g.fillRect(Math.round(at(hz)), upper, 1, 4);
      g.fillText(hz, at(hz) + 2, upper + 3);
    }
    for (const [which, colour] of [[name, name === "rx" ? "#0f0" : "#f00"], ["hover", "#fff"]]) {
      const lines = which === "hover" && !picking ? null : edges(which);
      if (!lines) continue;
      g.fillStyle = colour;
      for (const hz of lines) g.fillRect(Math.round(at(hz)) - 1, 0, 2, height);
    }
  }

  // A new frequency range: old rows no longer line up, so start again.
  function fit(row, width) {
    const span = width * row.step;
    if (fall.width === width && range.start === row.start
        && Math.abs(range.span - span) <= 0.01) return;
    fall.width = spectrum.width = width;
    Object.assign(range, { start: row.start, span });
    lastSpectrum = null;
    buildScale();
    placeMarkers();
  }

  const sameRange = (a, b, width) => a.start === b.start && a.step === b.step
    && pixels(a) === width;

  // Rows oldest first, painted in one step: the newest ends up at the top. Only
  // rows that fit on screen and share the newest row's range are worth painting.
  function add(rows, palette64) {
    if (!rows.length) return;
    const newest = rows[rows.length - 1];
    let shown = rows.slice(-ROWS);
    const width = pixels(newest);
    if (!Number.isInteger(width) || width < 1) return;
    if (shown.length > 1) {
      shown = shown.slice(shown.findLastIndex((row) => !sameRange(row, newest, width)) + 1);
    }
    const palette = palette64 ? bytes(palette64) : null;
    fit(newest, width);
    document.getElementById("plot-note").hidden = true;
    fall.hidden = false;
    spectrum.hidden = show.specPercent === 0;
    const g = fall.getContext("2d");
    const count = shown.length;
    g.drawImage(fall, 0, count);  // move everything down
    const block = g.createImageData(width, count);
    shown.forEach((row, i) => {
      const rgb = colours(row, palette);
      let to = (count - 1 - i) * width * 4;
      for (let from = 0; from < width * 3; from += 3, to += 4) {
        block.data[to] = rgb[from];
        block.data[to + 1] = rgb[from + 1];
        block.data[to + 2] = rgb[from + 2];
        block.data[to + 3] = 255;
      }
      if (row.spectrum) lastSpectrum = bytes(row.spectrum);
    });
    g.putImageData(block, 0, 0);
    // Time stamps go over the older rows below them, as WSJT-X draws them.
    g.fillStyle = "#fff";
    g.font = "12px Arial, sans-serif";
    g.textBaseline = "top";
    shown.forEach((row, i) => {
      if (row.label) g.fillText(row.label, 5, count - i);
    });
    drawSpectrum();
  }

  // Frequency under a mouse event on the scale or the plots.
  function frequency(event) {
    const box = event.currentTarget.getBoundingClientRect();
    return Math.round(range.start + (event.clientX - box.left) / box.width * range.span);
  }

  for (const el of [plot, spectrum]) {
    el.addEventListener("pointermove", (e) => {
      if (e.pointerType === "mouse" && !picking) {   // white guide bars, as in WSJT-X
        hover = frequency(e);
        placeLines();
        drawSpectrum();
      }
      tip.hidden = !show.freq || fall.hidden;
      tip.textContent = frequency(e);
      tip.style.left = `${e.clientX + 12}px`;
      tip.style.top = `${e.clientY - 28}px`;
    });
    el.addEventListener("pointerleave", () => {
      tip.hidden = true;
      if (picking) return;
      hover = null;
      placeLines();
      drawSpectrum();
    });
  }
  layout();

  return {
    // At most the 210 rows there are; a lower one shows the newest.
    setHeight(value) {
      height = value;
      layout();
    },
    add,
    frequency,
    zoom,
    watch(redrawn) {
      watchers.push(redrawn);
    },
    // Width of the Rx or Tx signal in Hz, as WSJT-X draws it.
    width(name) {
      const offsets = show.bands ? show.bands[name] : [];
      return offsets.length === 2 ? offsets[1] - offsets[0] : 0;
    },
    // White bars at a frequency being chosen by dragging; null ends it.
    preview(hz) {
      picking = hz !== null;
      hover = hz;
      if (picking) tip.hidden = true;
      placeLines();
      drawSpectrum();
    },
    options(wanted) {
      if (JSON.stringify({ ...show, ...wanted }) === JSON.stringify(show)) return;
      const resize = show.specPercent !== wanted.specPercent;
      Object.assign(show, wanted);
      if (resize) layout();
      if (!show.freq) tip.hidden = true;
      placeMarkers();
      drawSpectrum();
    },
    reset() {
      fall.getContext("2d").clearRect(0, 0, fall.width, fall.height);
      lastSpectrum = null;
      drawSpectrum();
    },
    mark(rx, tx) {
      Object.assign(markers, { rx, tx });
      placeMarkers();
      drawSpectrum();
    },
  };
})();
