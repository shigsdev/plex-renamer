/* Themed playlists — front-end. Vanilla JS, safe DOM building (textContent only).
   Pick a theme + libraries, stream the scan, review matches (movies and TV in
   separate groups, TV grouped by show), then create/update the playlists.
   The Plex URL/token never reach this page; all Plex calls happen server-side. */

let THEMES = [];
let LIBS = [];
let GROUPS = [];  // [{kind: "Movies"|"TV", name, exists, already, items: [...]}]

const $ = (s) => document.querySelector(s);

function h(tag, attrs = {}, kids = []) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") node.className = v;
    else if (k === "text") node.textContent = v;
    else if (k.startsWith("on") && typeof v === "function") node.addEventListener(k.slice(2), v);
    else if (k === "checked" || k === "disabled") node[k] = !!v;
    else if (v !== null && v !== undefined) node.setAttribute(k, v);
  }
  for (const kid of [].concat(kids))
    if (kid != null) node.appendChild(typeof kid === "string" ? document.createTextNode(kid) : kid);
  return node;
}

function setStatus(msg, busy = false) {
  const s = $("#status");
  s.textContent = msg;
  s.classList.toggle("busy", busy);
}

function showBanner(msg, kind = "ok") {
  const b = $("#banner");
  b.textContent = msg;
  b.className = `banner ${kind}`;
}

function showProgress(i, total, text) {
  $("#progress").classList.remove("hidden");
  $("#pfill").style.width = (total ? Math.round((i / total) * 100) : 0) + "%";
  $("#ptext").textContent = text || "";
}

const lines = (s) => s.split("\n").map((x) => x.trim()).filter(Boolean);

/* Read a newline-delimited JSON stream; calls onEvent for each line, returns the last event. */
async function streamNDJSON(url, body, onEvent) {
  const resp = await fetch(url, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  if (!resp.ok) {
    const err = await resp.json().catch(() => ({}));
    return { error: err.error || `Request failed (${resp.status}).` };
  }
  const reader = resp.body.getReader();
  const dec = new TextDecoder();
  let buf = "", last = null;
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buf += dec.decode(value, { stream: true });
    let nl;
    while ((nl = buf.indexOf("\n")) >= 0) {
      const line = buf.slice(0, nl).trim();
      buf = buf.slice(nl + 1);
      if (!line) continue;
      last = JSON.parse(line);
      onEvent(last);
    }
  }
  // A stream that stops without a final "done"/"error" line means the server hit
  // something unexpected — say so instead of failing silently.
  if (!last || !(last.done || last.error))
    return { error: "The server stopped before finishing. Check the terminal running the app." };
  return last;
}

/* ---- themes ---- */
async function loadThemes(select) {
  const data = await (await fetch("/api/playlists/themes")).json();
  THEMES = data.themes;
  const sel = $("#theme");
  const keep = select || sel.value;
  sel.replaceChildren(...THEMES.map((t) =>
    h("option", { value: t.name, text: t.builtin ? t.name : `${t.name} (yours)` })));
  if (keep && THEMES.some((t) => t.name.toLowerCase() === keep.toLowerCase()))
    sel.value = THEMES.find((t) => t.name.toLowerCase() === keep.toLowerCase()).name;
}

function openEditor(theme) {
  $("#tName").value = theme ? theme.name : "";
  $("#tWords").value = theme ? theme.words.join("\n") : "";
  $("#tTags").value = theme ? theme.tmdb_keywords.join("\n") : "";
  $("#tExclude").value = theme ? theme.exclude_words.join("\n") : "";
  $("#tHints").value = theme ? (theme.hint_words || []).join("\n") : "";
  $("#deleteTheme").classList.toggle("hidden", !theme || theme.builtin);
  $("#themeEditor").classList.remove("hidden");
}

$("#editTheme").addEventListener("click", () =>
  openEditor(THEMES.find((t) => t.name === $("#theme").value)));
$("#newTheme").addEventListener("click", () => openEditor(null));
$("#cancelTheme").addEventListener("click", () => $("#themeEditor").classList.add("hidden"));

$("#saveTheme").addEventListener("click", async () => {
  const body = {
    name: $("#tName").value.trim(), words: lines($("#tWords").value),
    tmdb_keywords: lines($("#tTags").value), exclude_words: lines($("#tExclude").value),
    hint_words: lines($("#tHints").value),
  };
  const r = await fetch("/api/playlists/themes", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  const data = await r.json();
  if (!r.ok) { showBanner(data.error || "Couldn't save the theme.", "err"); return; }
  await loadThemes(body.name);
  $("#themeEditor").classList.add("hidden");
  showBanner(`Saved theme "${body.name}".`);
});

$("#deleteTheme").addEventListener("click", async () => {
  const name = $("#tName").value.trim();
  const r = await fetch(`/api/playlists/themes/${encodeURIComponent(name)}`, { method: "DELETE" });
  const data = await r.json();
  await loadThemes();
  $("#themeEditor").classList.add("hidden");
  showBanner(data.deleted ? `Removed your version of "${name}".` : `"${name}" has no saved version to remove.`);
});

/* ---- libraries ---- */
async function loadLibraries() {
  const r = await fetch("/api/playlists/libraries");
  const data = await r.json();
  const box = $("#libs");
  if (!r.ok) {
    box.replaceChildren(h("span", { class: "muted", text: data.error || "Couldn't reach Plex." }));
    $("#scan").disabled = true;
    return;
  }
  LIBS = data.libraries;
  box.replaceChildren(...LIBS.map((l) => h("label", { class: "libitem" }, [
    h("input", { type: "checkbox", value: l.key }),
    ` ${l.title} `,
    h("span", { class: "muted", text: l.type === "movie" ? "(movies)" : "(TV)" }),
  ])));
}

/* ---- scan ---- */
$("#scan").addEventListener("click", async () => {
  const libraries = [...document.querySelectorAll("#libs input:checked")].map((c) => c.value);
  if (!libraries.length) { setStatus("Tick at least one library."); return; }
  $("#banner").classList.add("hidden");
  $("#scan").disabled = true;
  setStatus("Searching…", true);
  showProgress(0, 0, "Starting…");

  let final;
  try {
    final = await streamNDJSON("/api/playlists/scan", { theme: $("#theme").value, libraries },
      (ev) => {
        if (ev.status) showProgress(0, 0, ev.status);
        else if ("i" in ev) showProgress(ev.i, ev.total, `Checked ${ev.i} of ${ev.total} items…`);
      });
  } catch (e) {
    final = { error: e.message };
  }
  $("#scan").disabled = false;
  $("#progress").classList.add("hidden");
  setStatus("");
  if (final.error) { showBanner(`Search failed: ${final.error}`, "err"); return; }

  GROUPS = [];
  if (final.movies) GROUPS.push({ kind: "Movies", ...final.movies });
  if (final.tv) GROUPS.push({ kind: "TV", ...final.tv });
  renderSummary(final.summary);
  renderGroups();
});

function renderSummary(s) {
  const pills = [
    h("span", { class: "pill high", text: `${s.matches} matches` }),
    h("span", { class: "pill skip", text: `${s.scanned} items checked` }),
  ];
  const tmdbText = { ok: "TMDB tags used", "no key": "no TMDB key", unavailable: "TMDB unavailable — text matches only" };
  pills.push(h("span", { class: `pill ${s.tmdb === "ok" ? "date" : "guess"}`, text: tmdbText[s.tmdb] || s.tmdb }));
  if (s.unresolved_tags && s.unresolved_tags.length)
    pills.push(h("span", { class: "pill guess", text: `TMDB tags not found: ${s.unresolved_tags.join(", ")}` }));
  if (s.no_tmdb_id)
    pills.push(h("span", { class: "pill guess", text: `${s.no_tmdb_id} items without a TMDB ID (text only)` }));
  $("#summary").replaceChildren(...pills);
  $("#summary").classList.remove("hidden");
}

/* ---- review list ---- */
function itemRow(item) {
  const se = item.kind === "episode"
    ? `S${String(item.season).padStart(2, "0")}E${String(item.episode).padStart(2, "0")} `
    : "";
  const label = item.kind === "movie" ? `${item.title}${item.year ? ` (${item.year})` : ""}` : `${se}${item.title}`;
  const tierText = { strong: "", possible: "possible", episode: "", show: "whole show" }[item.tier];
  return h("tr", { class: item.in_playlist ? "skiprow" : "" }, [
    h("td", {}, h("input", {
      type: "checkbox", checked: item.ticked, disabled: item.in_playlist,
      onchange: (e) => { item.ticked = e.target.checked; updateCount(); syncShowBoxes(); },
    })),
    h("td", { text: label }),
    h("td", { class: "c-note", text: item.in_playlist ? "already in playlist" : item.reasons.join(" · ") }),
    h("td", {}, tierText ? h("span", { class: "badge guess", text: tierText }) : null),
  ]);
}

function groupHeader(g) {
  const input = h("input", { type: "text", value: g.name, class: "newname",
    oninput: (e) => { g.name = e.target.value; } });
  const state = g.exists ? `exists · ${g.already} already in playlist` : "new playlist";
  return h("div", { class: "sechead" }, [
    h("strong", { text: `${g.kind}: ` }), input, " ",
    h("span", { class: `badge ${g.exists ? "high" : "guess"}`, text: state }),
  ]);
}

function renderGroups() {
  const out = $("#results");
  out.replaceChildren();
  for (const g of GROUPS) {
    const card = h("section", { class: "moviecard" }, [groupHeader(g)]);
    if (!g.items.length) {
      card.appendChild(h("p", { class: "muted", text: "No matches in these libraries." }));
    } else if (g.kind === "Movies") {
      card.appendChild(h("table", {}, h("tbody", {}, g.items.map(itemRow))));
    } else {
      const byShow = new Map();
      for (const it of g.items) {
        if (!byShow.has(it.show)) byShow.set(it.show, []);
        byShow.get(it.show).push(it);
      }
      for (const [show, eps] of byShow) {
        const box = h("input", { type: "checkbox", class: "groupcheck showbox",
          onchange: (e) => {
            for (const it of eps) if (!it.in_playlist) it.ticked = e.target.checked;
            renderGroups();
          } });
        box._eps = eps;
        card.appendChild(h("details", { open: "" }, [
          h("summary", {}, [box, ` ${show} `, h("span", { class: "muted", text: `${eps.length} episode(s)` })]),
          h("table", {}, h("tbody", {}, eps.map(itemRow))),
        ]));
      }
    }
    out.appendChild(card);
  }
  syncShowBoxes();
  updateCount();
  $("#controls").classList.toggle("hidden", !GROUPS.length);
}

function syncShowBoxes() {
  for (const box of document.querySelectorAll(".showbox")) {
    const open = box._eps.filter((it) => !it.in_playlist);
    const ticked = open.filter((it) => it.ticked).length;
    box.checked = open.length > 0 && ticked === open.length;
    box.indeterminate = ticked > 0 && ticked < open.length;
  }
}

/* With a backup server set up, Create also copies each existing playlist to
   it, so a backup that was down (or added later) can catch up with nothing new
   ticked. */
const BACKUP = document.body.dataset.backup === "1";

function pending() {
  return GROUPS.map((g) => {
    const items = g.items.filter((it) => it.ticked && !it.in_playlist);
    return { name: g.name.trim(), keys: items.map((it) => it.key), exists: g.exists,
             titles: Object.fromEntries(items.map((it) => [it.key, it.show ? `${it.show} — ${it.title}` : it.title])) };
  }).filter((p) => p.name && (p.keys.length || (BACKUP && p.exists)));
}

function updateCount() {
  const reqs = pending();
  const n = reqs.reduce((a, p) => a + p.keys.length, 0);
  $("#tickedCount").textContent = n === 0 && reqs.length
    ? "Nothing new ticked: Create / update will copy the playlist(s) to the backup server"
    : `${n} item(s) ticked to add`;
  $("#apply").disabled = reqs.length === 0;
}

/* ---- create / update ---- */
$("#apply").addEventListener("click", async () => {
  const reqs = pending();
  if (!reqs.length) return;
  $("#apply").disabled = true;
  setStatus("Updating Plex…", true);
  showProgress(0, reqs.length, "Starting…");
  let final;
  try {
    final = await streamNDJSON("/api/playlists/apply", { playlists: reqs },
      (ev) => {
        if (ev.status) showProgress(reqs.length, reqs.length, ev.status);
        else if ("i" in ev) showProgress(ev.i, ev.total, `Updated "${ev.name}"`);
      });
  } catch (e) {
    final = { error: e.message };
  }
  $("#progress").classList.add("hidden");
  setStatus("");
  if (final.error) {
    showBanner(`Plex error: ${final.error}.` + (final.log ? " What was already added can be undone." : ""), "err");
  } else {
    const parts = final.playlists.map((p) => `${p.added} → "${p.name}"${p.created ? " (new)" : ""}`);
    showBanner(`✓ Done. Added ${final.added} item(s): ${parts.join("; ")}.` + backupNote(final.backup),
      final.backup && final.backup.error ? "err" : "ok");
    for (const g of GROUPS)
      for (const it of g.items) if (it.ticked) { it.in_playlist = true; it.ticked = false; }
    for (const g of GROUPS) { g.exists = true; g.already = g.items.filter((it) => it.in_playlist).length; }
    renderGroups();
  }
  $("#apply").disabled = false;
  updateCount();
});

/* The backup server's part of an apply result (null = no backup set up). */
function backupNote(b) {
  if (!b) return "";
  let note = b.error
    ? (b.added ? ` Backup stopped partway (added ${b.added}): ${b.error}.` : ` Backup skipped: ${b.error}.`)
    : ` Backup: added ${b.added}.`;
  if (b.missing.length) {
    const shown = b.missing.slice(0, 10).join(", ");
    const more = b.missing.length > 10 ? ` and ${b.missing.length - 10} more` : "";
    note += ` Not on the backup: ${shown}${more}.`;
  }
  return note;
}

/* ---- undo ---- */
$("#undo").addEventListener("click", async () => {
  // One click = one batch: block repeat clicks until this undo finishes.
  $("#undo").disabled = true;
  let r, data;
  try {
    r = await fetch("/api/playlists/undo", { method: "POST" });
    data = await r.json().catch(() => ({ error: `Undo failed (${r.status}).` }));
  } catch (e) {
    r = { ok: false }; data = { error: e.message };
  } finally {
    $("#undo").disabled = false;
  }
  if (!r.ok) { showBanner(data.error || "Undo failed.", data.error === "Nothing to undo." ? "ok" : "err"); return; }
  const del = data.deleted_playlists.length ? ` Deleted: ${data.deleted_playlists.join(", ")}.` : "";
  let retry = data.backup_error
    ? ` The backup wasn't undone yet (${data.backup_error}); click Undo again to retry,`
      + " or remove PLEX_BACKUP_URL from .env if that server is gone for good." : "";
  if (data.backup_skipped)
    retry += ` ${data.backup_skipped} item(s) on the old backup server were left as they are (it's no longer set up).`;
  showBanner(`↩ Undone: removed ${data.removed} item(s).${del}${retry} Run the search again to refresh the list.`,
    data.backup_error ? "err" : "ok");
});

loadThemes();
loadLibraries();
