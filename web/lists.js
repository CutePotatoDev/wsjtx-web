"use strict";

// Band Activity and Rx Frequency: copies of the two WSJT-X windows. WSJT-X sends
// their changes; this applies them. Every line is kept here, but only those near
// the newest end (or the ones being read) are on screen: a page with thousands of
// elements responds slowly, above all on phones.
const SHOWN = 400;    // lines on screen while following the newest one
const STEP = 200;     // older lines added when scrolling reaches them
const history = { band: [], rx: [] };

// One line as WSJT-X shows it. textContent only: text comes off air.
function lineElement(d) {
  const div = document.createElement("div");
  if (d.b) div.style.backgroundColor = d.b;
  if (d.f) div.style.color = d.f;
  if (d.s) {
    let at = 0;
    for (const [length, colour, behind, bold] of d.s) {
      const span = document.createElement("span");
      span.textContent = d.t.slice(at, at + length);
      if (colour) span.style.color = colour;
      if (behind) span.style.backgroundColor = behind;
      if (bold) span.style.fontWeight = "bold";
      div.append(span);
      at += length;
    }
  } else div.textContent = d.t || "\u00a0";
  return div;
}

function elements(lines) {
  const added = document.createDocumentFragment();
  for (const d of lines) added.appendChild(lineElement(d));
  return added;
}

// Where the list was, to tell what moved it.
function remember(box) {
  box.lastTop = box.scrollTop;
  box.lastHeight = box.clientHeight;
}

function fromEnd(box) {
  return box.scrollHeight - box.scrollTop - box.clientHeight;
}

// A list follows its newest line (at the bottom, or at the top if WSJT-X puts new
// ones there) until the user scrolls away, also when the layout changes it.
function follow(box) {
  if (!box.follow) return;
  box.scrollTop = box.newestTop ? 0 : box.scrollHeight;
  remember(box);
}

// Change the list without moving the line being read.
function keepPlace(box, change) {
  const top = box.getBoundingClientRect().top;
  const anchor = [...box.children].find((el) => el.getBoundingClientRect().bottom > top);
  const was = anchor && anchor.offsetTop;     // unaffected by the page's zoom
  change();
  if (anchor && anchor.isConnected) box.scrollTop += anchor.offsetTop - was;
  remember(box);
}

// Let the lines farthest from the newest one go.
function trim(box) {
  while (box.childElementCount > SHOWN) {
    if (box.newestTop) box.lastElementChild.remove();
    else {
      box.firstElementChild.remove();
      box.from += 1;
    }
  }
}

// The whole list, from its newest end.
function setList(name, lines, newestTop) {
  const box = byId(name);
  history[name] = lines.slice();
  box.newestTop = newestTop;
  box.follow = true;
  box.from = newestTop ? 0 : Math.max(0, lines.length - SHOWN);
  box.replaceChildren(elements(lines.slice(box.from, box.from + SHOWN)));
  follow(box);
}

// One change: `remove` lines at `at` replaced by `lines`.
function splice({ list, at, remove, lines, top }) {
  const box = byId(list);
  const all = history[list];
  if (top !== box.newestTop) {          // the newest end moved: show it afresh
    all.splice(at, remove, ...lines);
    setList(list, all, top);
    return;
  }
  const first = box.from;
  const end = first + box.childElementCount;    // lines on screen: first..end
  const total = all.length;
  all.splice(at, remove, ...lines);
  const change = () => {
    if (at < first && at + remove <= first) box.from += lines.length - remove;
    else if (at < end || end === total) {
      const start = Math.max(at, first) - first;
      for (let n = Math.min(at + remove, end) - Math.max(at, first); n > 0; n -= 1) {
        box.children[start].remove();
      }
      // a whole list arriving at once: only its newest lines go on screen
      let added = lines;
      if (box.follow && added.length > SHOWN) {
        added = top ? lines.slice(0, SHOWN) : lines.slice(-SHOWN);
        if (!top) {
          box.replaceChildren();
          box.from = at + lines.length - SHOWN;
        } else while (box.childElementCount > start) box.lastElementChild.remove();
      } else if (at < first) box.from = at;
      box.insertBefore(elements(added), box.children[Math.min(start, box.childElementCount)] || null);
    }
    if (box.follow) trim(box);
  };
  if (box.follow) {
    change();
    follow(box);
  } else keepPlace(box, change);
}

function scrolled(name) {
  const box = byId(name);
  const all = history[name];
  // Scroll events arrive late, after more lines may have been added, so only a
  // move away from the newest end counts as the user leaving it, and not when
  // the list changed its height: then the layout moved it.
  const resized = box.clientHeight !== box.lastHeight;
  const near = box.newestTop ? box.scrollTop : fromEnd(box);
  const away = box.newestTop ? box.scrollTop > box.lastTop + 2 : box.scrollTop < box.lastTop - 2;
  if (near < 30) box.follow = true;
  else if (!resized && away) box.follow = false;
  remember(box);
  if (resized) follow(box);
  const count = box.childElementCount;
  if (box.follow) {
    if (count > SHOWN) {                 // back at the newest: let the old ones go
      trim(box);
      follow(box);
    }
  } else if (!box.newestTop && box.scrollTop < 200 && box.from > 0) {
    const start = Math.max(0, box.from - STEP);
    keepPlace(box, () => box.insertBefore(elements(all.slice(start, box.from)), box.firstChild));
    box.from = start;
  } else if (box.newestTop && fromEnd(box) < 200 && box.from + count < all.length) {
    box.appendChild(elements(all.slice(box.from + count, box.from + count + STEP)));
  }
}

for (const name of ["band", "rx"]) {
  const box = byId(name);
  Object.assign(box, { follow: true, newestTop: false, from: 0 });
  box.addEventListener("scroll", () => scrolled(name), { passive: true });
  new ResizeObserver(() => follow(box)).observe(box);
  // As in WSJT-X: a double click on a line calls that station.
  box.addEventListener("dblclick", (e) => {
    const div = e.target.closest(`#${name} > div`);
    if (!div) return;
    const index = box.from + Array.prototype.indexOf.call(box.children, div);
    const d = history[name][index];
    if (d && d.t) {
      send("line", { list: name, index, text: d.t, ctrl: e.ctrlKey, shift: e.shiftKey, alt: e.altKey });
    }
  });
}
