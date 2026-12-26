"use strict";

// A drop-down under a menu bar button. render(list) fills it whenever it is
// open; closed() is told when it shuts.
function dropDown(opener, list, render, closed) {
  function close() {
    list.hidden = true;
    opener.setAttribute("aria-expanded", false);
    closed();
  }
  opener.addEventListener("click", () => {
    if (!list.hidden) {
      close();
      return;
    }
    list.hidden = false;
    list.style.left = `${opener.offsetLeft}px`;
    list.style.top = `${opener.offsetTop + opener.offsetHeight}px`;
    opener.setAttribute("aria-expanded", true);
    render();
    // a wide menu under a button near the right edge moves left to stay in view
    const room = list.offsetParent.clientWidth - list.offsetWidth;
    list.style.left = `${Math.max(0, Math.min(opener.offsetLeft, room))}px`;
  });
  // composedPath: the clicked entry may already have been rebuilt
  document.addEventListener("click", (e) => {
    const path = e.composedPath();
    if (!list.hidden && !path.includes(list) && !path.includes(opener)) close();
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !list.hidden) close();
  });
  return { close };
}

// One entry; disabled when it has nothing to do.
function menuEntry(label, className, title, act) {
  const button = document.createElement("button");
  button.type = "button";
  button.setAttribute("role", "menuitem");
  button.className = className;
  button.textContent = label;
  button.title = title || "";
  button.disabled = !act;
  if (act) button.onclick = act;
  return button;
}
