/* Home Media Management — tab switching for the home page.
   Each tool is an <iframe> that loads on first use and then stays alive while
   hidden, so a running scan keeps going when you switch tabs. The current tab
   lives in the URL hash (/#playlists) for refresh, bookmarks and Back. */
(() => {
  const tabs = [...document.querySelectorAll('[role="tab"][data-tab]')];
  const frames = [...document.querySelectorAll("iframe[data-tab]")];
  const ids = tabs.map(t => t.dataset.tab);
  const DEFAULT = "renamer";
  const REFRESH_ON_SHOW = new Set(["logs"]);  // cheap pages that must be current

  function show(id) {
    if (!ids.includes(id)) id = DEFAULT;
    for (const t of tabs) {
      const on = t.dataset.tab === id;
      t.setAttribute("aria-selected", on ? "true" : "false");
      t.tabIndex = on ? 0 : -1;
    }
    for (const f of frames) {
      const on = f.dataset.tab === id;
      if (on) {
        if (!f.getAttribute("src")) {
          f.src = f.dataset.src;
        } else if (f.hidden && REFRESH_ON_SHOW.has(id)) {
          f.contentWindow.location.reload();
        }
      }
      f.hidden = !on;
      f.inert = !on;  // no keyboard focus inside a hidden tab
    }
    document.title = id === DEFAULT ? "Home Media Management"
      : `Home Media Management — ${tabs[ids.indexOf(id)].textContent}`;
  }

  for (const t of tabs) {
    t.addEventListener("click", () => {
      if (location.hash.slice(1) === t.dataset.tab) show(t.dataset.tab);
      else location.hash = t.dataset.tab;
    });
    // Arrow keys move focus between tabs; Enter/Space opens one. (Opening on
    // every arrow press would load each tool in passing and flood Back.)
    t.addEventListener("keydown", e => {
      const step = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
      if (!step) return;
      e.preventDefault();
      tabs[(tabs.indexOf(t) + step + tabs.length) % tabs.length].focus();
    });
  }

  window.addEventListener("hashchange", () => show(location.hash.slice(1)));
  show(location.hash.slice(1));
})();
