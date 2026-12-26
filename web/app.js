"use strict";

// User interface only: shows what WSJT-X sends and passes clicks back. Anything
// the UDP messages do not carry stays blank.

let serverUp = false;
let wsjtxUp = null;  // unknown until the first snapshot
let status = null;
let socket = null;
// What this page has already shown, to ask only for the rest after a break.
const seen = { epoch: "", seq: 0 };
function send(cmd, values = {}) {
  if (socket && socket.readyState === WebSocket.OPEN) {
    const text = JSON.stringify({ cmd, ...values });
    socket.send(text);
    traffic.sent += text.length;
  } else notice("Not connected: nothing was sent.");
}

let noticeTimer = null;
function notice(text) {
  byId("notice").textContent = text;
  byId("notice").hidden = false;
  clearTimeout(noticeTimer);
  noticeTimer = setTimeout(() => { byId("notice").hidden = true; }, 5000);
}

// Controls work whenever WSJT-X is reachable.
function showControl() {
  const live = Boolean(serverUp && wsjtxUp);
  for (const el of document.querySelectorAll("[data-control]")) el.disabled = !live;
  document.body.classList.toggle("can-control", live);
  graphControls.live(live);
  bands.live(live);
  if (!live) meter.update(null);
}

// Keep the original proportions: enlarge on wide screens, shrink on phones.
// Wide screens are also limited by height, so the controls stay in view.
function fit() {
  const width = document.documentElement.clientWidth;
  const height = window.innerHeight;
  const zoom = width >= 860 ? Math.max(1, Math.min(width / 880, height / 900, 1.4))
    : Math.min(1, width / 505);
  const app = byId("app");
  app.style.zoom = zoom;
  app.style.width = `${width / zoom}px`;
  app.style.minHeight = `${height / zoom}px`;
  app.classList.toggle("narrow", width / zoom < 860);
}

// The traffic while the connection works, in the third status bar bubble: data
// each second, averaged over the last few so that it can be read.
const rate = { text: "", samples: [] };
function showTraffic() {
  const el = byId("traffic");
  const text = serverUp && wsjtxUp ? rate.text : "";
  setText(el, text);
}
setInterval(() => {
  rate.samples.push({ at: performance.now(), ...traffic });
  if (rate.samples.length > 4) rate.samples.shift();
  const [from, to] = [rate.samples[0], rate.samples[rate.samples.length - 1]];
  if (to.at === from.at) return;
  const kb = (key) => ((to[key] - from[key]) / 1024 / ((to.at - from.at) / 1000)).toFixed(1);
  rate.text = `\u2193 ${kb("received")} \u2191 ${kb("sent")} KB/s`;
  showTraffic();
}, 1000);

function showLink() {
  const el = byId("link");
  setText(el, !serverUp ? "Server disconnected"
    : wsjtxUp === null ? "Loading…"
    : wsjtxUp ? "WSJT-X online" : "WSJT-X offline");
  const className = serverUp && wsjtxUp ? "good" : "bad";
  if (el.className !== className) el.className = className;
  const live = Boolean(serverUp && wsjtxUp);
  document.body.classList.toggle("stale", !live);
  showTraffic();
  showControl();
}

function showStatus(s) {
  const first = status === null;
  status = s;
  const mhz = (s.dial_frequency / 1e6).toFixed(6);
  setText(byId("frequency"), `${mhz.slice(0, -3)} ${mhz.slice(-3)}`);
  setText(byId("rx_df"), `Rx  ${s.rx_df}  Hz`);
  setText(byId("tx_df"), `Tx  ${s.tx_df}  Hz`);
  setText(byId("report"), `Report ${s.report}`);
  // Do not overwrite a field while the user is typing in it.
  for (const key of ["dx_call", "dx_grid"]) {
    const field = byId(key);
    if (first || document.activeElement !== field) field.value = s[key];
  }
  waterfall.mark(s.rx_df, s.tx_df);
  tune.status(s.rx_df, s.tx_df);

  byId("fast-note").hidden = s.mode !== "MSK144";
  const mode = s.mode + s.sub_mode;
  setText(byId("mode"), mode);
  for (const button of document.querySelectorAll("button.mode")) {
    const on = button.id === "m-H" ? s.special_op_mode === 7 : button.id === `m-${s.mode}`;
    button.classList.toggle("on", on);
  }
  const state = byId("state");
  setText(state, s.transmitting ? `Tx: ${s.tx_message.trim()}`
    : s.decoding ? "Decoding" : "");
  const className = s.transmitting ? "tx" : s.decoding ? "rx" : "";
  if (state.className !== className) state.className = className;
  byId("enable-tx").classList.toggle("on", s.tx_enabled);
  configs.transmitting(s.transmitting);
  fileMenu.transmitting(s.transmitting);
  byId("watchdog").hidden = !s.tx_watchdog;
}

function addChange(change) {
  seen.seq = Math.max(seen.seq, change.seq);
  splice(change);
}

function addRows(rows, palette) {
  for (const r of rows) seen.seq = Math.max(seen.seq, r.seq);
  waterfall.add(rows, palette);
}

function showVersion(heartbeat) {
  setText(byId("version"), "v" + heartbeat.version);
}

function onEvent(m) {
  if (m.event === "snapshot") {
    document.body.classList.remove("loading");
    if (!m.resume) {  // first load, or too much has changed: start over
      status = null;
      waterfall.reset();
      seen.seq = 0;
    }
    seen.epoch = m.epoch;
    wsjtxUp = m.online;
    if (m.heartbeat) showVersion(m.heartbeat);
    if (m.status) showStatus(m.status);
    if (m.lists) {
      for (const [name, list] of Object.entries(m.lists)) setList(name, list.lines, list.top);
    } else for (const change of m.changes) addChange(change);
    if (m.logbook) logList.update(m.logbook);   // sent when the page's is old
    graphControls.update(m.graph);
    bands.update(m.main);
    meter.update(m.online ? m.level : null);
    progress.update(m.online ? m.progress : null);
    addRows(m.waterfall, m.palette);
    seen.seq = Math.max(seen.seq, m.seq);
  } else if (m.event === "waterfall") addRows([m.data]);
  else if (m.event === "graph") graphControls.update(m.data);
  else if (m.event === "main") bands.update(m.data);
  else if (m.event === "level") meter.update(m.data);
  else if (m.event === "progress") progress.update(m.data);
  else if (m.event === "lines") addChange(m.data);
  else if (m.event === "notice") notice(m.data);
  else if (m.event === "status") showStatus(m.data);
  else if (m.event === "logbook") logList.update(m.data);
  else if (m.event === "online") {
    wsjtxUp = m.data;
    if (!wsjtxUp) progress.update(null);
  }
  else if (m.event === "heartbeat") showVersion(m.data);
  showLink();
}

const MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(" ");
setInterval(() => {
  const now = new Date();  // the browser's clock, shown as UTC
  // only when it changes: writing the same text again still repaints it
  const date = `${now.getUTCFullYear()} ${MONTHS[now.getUTCMonth()]} ` +
    String(now.getUTCDate()).padStart(2, "0");
  const clock = now.toISOString().slice(11, 19);
  setText(byId("date"), date);
  setText(byId("clock"), clock);
}, 250);

byId("log-toggle").onclick = () => { byId("log").hidden = !byId("log").hidden; };
// Observing the page also catches a scrollbar appearing, which "resize" misses.
new ResizeObserver(fit).observe(document.documentElement);
window.addEventListener("resize", fit);

byId("halt").onclick = () => send("halt");
byId("erase").onclick = () => send("erase");

function sendDx() {
  send("dx", { dx_call: byId("dx_call").value, dx_grid: byId("dx_grid").value });
}
function sendText() {
  const text = byId("tx5").value.trim();
  if (text) send("free_text", { text });
}
byId("generate").onclick = sendDx;
for (const [id, action] of [["dx_call", sendDx], ["dx_grid", sendDx], ["tx5", sendText]]) {
  byId(id).addEventListener("keydown", (e) => { if (e.key === "Enter") action(); });
}
connect("main", onEvent, (up) => {
  serverUp = up;
  if (!up) wsjtxUp = null;
  showLink();
}, (ws) => { socket = ws; },
() => `&epoch=${seen.epoch}&since=${seen.seq}&log=${logList.version()}`);
