// Practice sheets: /sheets lists them (built-in + yours) and imports new ones; /sheets/ID shows one with your progress.
import { $, api, el, getMe, mountTopbar, toast } from "./api.js";
import { icon } from "./icons.js";

mountTopbar("/sheets");
const app = $("#app");
const me = await getMe();
const sheetId = decodeURIComponent(location.pathname.split("/")[2] || "");
if (!me.user && !sheetId) location.href = "/login?next=/sheets";

function bar(solved, total) {
  const pct = total ? Math.round((100 * solved) / total) : 0;
  return el("div.progress", { role: "progressbar", "aria-valuemin": 0, "aria-valuemax": total, "aria-valuenow": solved,
    "aria-label": `${solved} of ${total} solved` }, el("span", { style: `width: ${pct}%` }));
}

async function checkCodeforces(after) {
  try { await api("/api/sheets/refresh", { method: "POST" }); toast("Checked Codeforces"); await after(); }
  catch (e) { toast(e.message, true); }
}

// ---------- list ----------

let list = null;
let importing = false;
const draft = { title: "", text: "" };
let previewBox = el("div.stack");

function sheetCard(s) {
  return el("a.card.sheet-card", { href: `/sheets/${s.id}` },
    el("div.sheet-card-top", el("div.mode-icon", icon("book")), s.builtin ? el("span.mode-tag", "built-in") : null),
    el("h2", s.title),
    s.description ? el("p.small.muted", s.description) : el("p.small.muted", `${s.sections} section${s.sections === 1 ? "" : "s"}`),
    el("div.sheet-progress", bar(s.solved, s.total), el("span.mono.small", `${s.solved}/${s.total}`)));
}

function importPanel() {
  const preview = async (dry) => {
    try {
      const r = await api("/api/sheets", { method: "POST", body: { title: draft.title, text: draft.text, dry_run: dry } });
      if (!dry) { location.href = `/sheets/${r.id}`; return; }
      previewBox.replaceChildren(...[
        el("p.small", el("strong", `${r.total} problems`), ` in ${r.sections.length} section${r.sections.length === 1 ? "" : "s"}: `,
          r.sections.map((s) => `${s.title} (${s.count})`).join(", ")),
        r.unknown.length ? el("p.small.warn", `Skipped, not found on Codeforces: ${r.unknown.slice(0, 20).join(", ")}${r.unknown.length > 20 ? "…" : ""}`) : null,
        el("div.actions", el("button.btn.primary", { type: "button", onclick: () => preview(false) }, "Save sheet"))].filter(Boolean));
    } catch (e) { previewBox.replaceChildren(el("p.small.danger", e.message)); }
  };
  return el("section.panel",
    el("div.panel-head", el("h2", "Import a sheet")),
    el("div.panel-body.stack",
      el("div.field", el("label", { for: "sheet-title" }, "Name"),
        el("input", { id: "sheet-title", maxlength: 80, placeholder: "My sheet", value: draft.title, oninput: (e) => { draft.title = e.target.value; } })),
      el("div.field", el("label", { for: "sheet-text" }, "Problems"),
        el("textarea.sheet-text", { id: "sheet-text", placeholder: "Paste problem links or IDs, e.g.\nhttps://codeforces.com/problemset/problem/1850/A\n2043C\n\nLines starting with # make sections (# 800, # Greedy...).\nWithout them, problems are grouped by rating.",
          oninput: (e) => { draft.text = e.target.value; } }, draft.text)),
      el("p.small.muted", "Copy a whole sheet page (any list with Codeforces links) and paste it here; the problem links are picked out of the page text. Codeforces problems only: CSES and other sites can't be tracked."),
      el("div.actions",
        el("button.btn", { type: "button", onclick: () => preview(true) }, "Preview"),
        el("button.btn.ghost", { type: "button", onclick: () => { importing = false; renderList(); } }, "Cancel")),
      previewBox));
}

function renderList() {
  app.replaceChildren(el("div.page",
    el("div.page-head",
      el("div", el("h1", "Practice sheets"),
        el("p.lede", "Problem lists by rating, with your progress from Codeforces. Practise straight from a sheet: it picks problems you haven't solved.")),
      el("div.actions",
        el("button.btn", { type: "button", disabled: !list.can_refresh, onclick: () => checkCodeforces(loadList),
          title: "Checks Codeforces for new accepted submissions" }, "Check Codeforces"),
        importing ? null : el("button.btn.primary", { type: "button", onclick: () => { importing = true; renderList(); } }, "Import a sheet"))),
    el("div.stack",
      importing ? importPanel() : null,
      el("div.card-grid.sheet-grid", list.builtin.map(sheetCard)),
      el("h2.section-title", "Your sheets"),
      list.mine.length ? el("div.card-grid.sheet-grid", list.mine.map(sheetCard))
        : el("div.empty-state.boxed", el("div.empty-icon", icon("book")), el("strong", "No sheets yet"),
          el("p", "Import a list from a friend, a sheet from a blog, or your own problems."),
          importing ? null : el("button.btn.small.primary", { type: "button", onclick: () => { importing = true; renderList(); } }, "Import a sheet")))));
}

async function loadList() {
  list = await api("/api/sheets");
  renderList();
}

// ---------- one sheet ----------

let sheet = null;
let hideSolved = false;
let showTags = false;
const open = new Set();

function problemRow(p) {
  const mark = p.state === "solved" ? el("span.sheet-mark.solved", { title: "Solved" }, "✓")
    : p.state === "tried" ? el("span.sheet-mark.tried", { title: "Tried, not solved yet" }, "•") : el("span.sheet-mark");
  return el("tr", { class: p.state ? `is-${p.state}` : null },
    el("td", mark),
    el("td", p.url ? el("a", { href: p.url, target: "_blank", rel: "noopener" }, p.name) : p.name, el("span.muted.small.mono", `  ${p.key}`)),
    el("td.num", p.rating ? String(p.rating) : "—"),
    showTags ? el("td", el("div.chips", p.tags.slice(0, 4).map((t) => el("span.chip", t)))) : null);
}

function sectionBlock(s, i) {
  const rows = hideSolved ? s.problems.filter((p) => p.state !== "solved") : s.problems;
  const details = el("details.panel.sheet-section", { open: open.has(i), ontoggle: (e) => { if (e.target.open) open.add(i); else open.delete(i); } },
    el("summary.panel-head",
      el("h2", s.title),
      el("div.sheet-progress", bar(s.solved, s.problems.length), el("span.mono.small", `${s.solved}/${s.problems.length}`))),
    el("div.panel-body.stack",
      me.user && s.solved < s.problems.length
        ? el("div.actions", el("a.btn.small", { href: `/practice?sheet=${encodeURIComponent(sheet.id)}&sections=${i}` }, icon("target", 14), "Practise this section"))
        : null,
      rows.length ? el("div.table-wrap", el("table",
        el("thead", el("tr", el("th", { "aria-label": "Status" }, ""), el("th", "Problem"), el("th.num", "Rating"), showTags ? el("th", "Tags") : null)),
        el("tbody", rows.map(problemRow))))
        : el("p.small.muted", "All solved here.")));
  return details;
}

function renderSheet() {
  const s = sheet;
  app.replaceChildren(el("div.page",
    el("div.page-head",
      el("div", el("h1", s.title),
        el("p.lede", s.description || (s.owner_handle ? `Imported by ${s.owner_handle}.` : ""),
          s.source ? [" ", el("a", { href: s.source, target: "_blank", rel: "noopener" }, "Original sheet")] : null),
        el("div.sheet-progress.big", bar(s.solved, s.total), el("span.mono", `${s.solved}/${s.total} solved`))),
      el("div.actions",
        me.user ? el("a.btn.primary", { href: `/practice?sheet=${encodeURIComponent(s.id)}` }, "Practise from this sheet") : null,
        me.user ? el("button.btn", { type: "button", disabled: !s.can_refresh, onclick: () => checkCodeforces(loadSheet) }, "Check Codeforces") : null,
        s.builtin ? null : el("button.btn.ghost", { type: "button", onclick: async () => {
          try { await navigator.clipboard.writeText(location.href); toast("Link copied"); } catch { prompt("Copy this link", location.href); }
        } }, "Copy link"),
        s.mine ? el("button.btn.ghost.danger", { type: "button", onclick: remove }, "Delete") : null)),
    el("div.stack",
      me.user ? null : el("p.note", el("a", { href: `/login?next=${encodeURIComponent(location.pathname)}` }, "Log in"), " to see your progress."),
      el("div.row",
        el("label.check", el("input", { type: "checkbox", checked: hideSolved, onchange: (e) => { hideSolved = e.target.checked; renderSheet(); } }), "Hide solved"),
        el("label.check", el("input", { type: "checkbox", checked: showTags, onchange: (e) => { showTags = e.target.checked; renderSheet(); } }), "Show tags"),
        el("a.small", { href: "/sheets" }, "All sheets")),
      s.sections.map(sectionBlock))));
}

async function remove() {
  if (!confirm(`Delete "${sheet.title}"? Your progress isn't lost: it comes from Codeforces.`)) return;
  try { await api(`/api/sheets/${encodeURIComponent(sheet.id)}`, { method: "DELETE" }); location.href = "/sheets"; }
  catch (e) { toast(e.message, true); }
}

async function loadSheet() {
  try { sheet = await api(`/api/sheets/${encodeURIComponent(sheetId)}`); }
  catch (e) {
    app.replaceChildren(el("div.page", el("div.empty-state.boxed", el("strong", "Sheet not found"), el("p", e.message),
      el("a.btn.small", { href: "/sheets" }, "All sheets"))));
    return;
  }
  if (!open.size) {  // open the first section with something left to solve
    const i = sheet.sections.findIndex((x) => x.solved < x.problems.length);
    open.add(i < 0 ? 0 : i);
  }
  document.title = `${sheet.title} · Clashforces`;
  renderSheet();
}

if (sheetId) await loadSheet();
else await loadList();
