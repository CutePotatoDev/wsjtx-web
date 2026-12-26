"use strict";

let paused = false;
const types = new Set();

const typeOf = (e) => (e.message ? e.message.type : "Invalid");

function hexDump(hex) {
  const bytes = hex.match(/../g) || [];
  const lines = [];
  for (let i = 0; i < bytes.length; i += 16) {
    const part = bytes.slice(i, i + 16);
    const ascii = part.map((h) => {
      const c = parseInt(h, 16);
      return c >= 32 && c < 127 ? String.fromCharCode(c) : ".";
    }).join("");
    lines.push(`${i.toString(16).padStart(4, "0")}  ${part.join(" ").padEnd(47)}  ${ascii}`);
  }
  return lines.join("\n");
}

function applyFilter(tr) {
  const wanted = byId("filter").value;
  tr.hidden = wanted !== "" && tr.dataset.type !== wanted;
}

function add(e) {
  const type = typeOf(e);
  if (!types.has(type)) {
    types.add(type);
    byId("filter").add(new Option(type, type));
  }
  const f = e.message && e.message.fields;
  const summary = e.error || (f ? JSON.stringify(f) : "");
  const time = new Date(e.time * 1000).toISOString().slice(11, 23);
  const tr = row([e.seq, time, e.direction === "rx" ? "← from WSJT-X" : "→ to WSJT-X",
    type, e.length, summary]);
  tr.dataset.type = type;
  tr.onclick = () => {
    for (const other of byId("raw").querySelectorAll(".selected")) other.classList.remove("selected");
    tr.classList.add("selected");
    byId("detail").textContent =
      `${e.error ? "Error: " + e.error : JSON.stringify(e.message, null, 2)}\n\n${hexDump(e.hex)}`;
  };
  applyFilter(tr);
  const body = byId("raw");
  const box = byId("raw-scroll");
  const pinned = box.scrollHeight - box.scrollTop - box.clientHeight < 30;
  body.appendChild(tr);
  while (body.rows.length > 300) body.deleteRow(0);
  if (pinned) box.scrollTop = box.scrollHeight;
}

byId("pause").onclick = () => {
  paused = !paused;
  byId("pause").textContent = paused ? "Resume" : "Pause";
};
byId("wipe").onclick = () => byId("raw").replaceChildren();
byId("filter").onchange = () => [...byId("raw").rows].forEach(applyFilter);

let shotUrl = null;
byId("shoot").onclick = async () => {
  const button = byId("shoot");
  button.disabled = true;
  byId("shot-info").textContent = "Capturing…";
  try {
    const response = await fetch("/debug/screenshot.png", { cache: "no-store" });
    if (!response.ok) throw new Error(`${response.status} ${await response.text()}`);
    const blob = await response.blob();
    if (shotUrl) URL.revokeObjectURL(shotUrl);
    shotUrl = URL.createObjectURL(blob);
    byId("shot").src = shotUrl;
    byId("shot").hidden = false;
    byId("open").href = "/debug/screenshot.png";
    byId("open").hidden = false;
    byId("shot-info").textContent = `Taken ${new Date().toLocaleTimeString()}`;
  } catch (error) {
    byId("shot-info").textContent = "Failed: " + error.message;
  } finally {
    button.disabled = false;
  }
};

connect("debug", (m) => {
  if (m.event === "snapshot") {
    byId("raw").replaceChildren();
    m.raw.forEach(add);
  } else if (m.event === "raw" && !paused) add(m.data);
}, (up) => {
  byId("link").textContent = up ? "Server connected" : "Server disconnected";
  byId("link").className = "badge " + (up ? "good" : "bad");
});
