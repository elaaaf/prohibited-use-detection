// Review dashboard: front end. Talks to dashboard/server.py.
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const COLORS = { teal: "#00A6AA", lime: "#CDCE00", yellow: "#F0B500", orange: "#F18F00", grey: "#80715D" };
const CAT_COLORS = [COLORS.orange, COLORS.teal, COLORS.yellow, COLORS.lime, COLORS.grey, "#5FC4C6", "#F6BE66"];

const S = {
  config: null, folder: "", model: "", view: "overview", dataRoot: "",
  items: [], list: [], pos: 0, currentId: null,
  filters: { status: "todo", verdict: "all", type: "all", cat: "all", score: 1, sort: "score-desc" },
  editing: false, draft: null, saving: false,
};

async function api(path, opts) {
  const r = await fetch(path, opts);
  if (!r.ok) {
    let msg = r.statusText;
    try { msg = (await r.json()).error || msg; } catch (_) { /* not JSON */ }
    throw new Error(msg);
  }
  return r.json();
}
const qs = (o) => new URLSearchParams(o).toString();
const base = () => ({ folder: S.folder, model: S.model });
function showError(msg) { const e = $("error"); e.textContent = msg; e.classList.toggle("hidden", !msg); }
function toast(msg) {
  const t = $("toast"); t.textContent = msg; t.classList.remove("hidden");
  clearTimeout(toast.timer); toast.timer = setTimeout(() => t.classList.add("hidden"), 2400);
}
function modelInfo() {
  const f = S.config.folders.find((x) => x.name === S.folder);
  return (f && f.models.find((m) => m.key === S.model)) || { key: S.model, name: S.model, type: "" };
}
const catName = (k) => (S.config.lc_names[k] || k || "None");
const typeLabel = (t) => ({ text: "Text", image: "Image", video: "Video" }[t] || t);

// ------------------------------------------------------------ start
async function init() {
  try {
    S.config = await api("/api/config");
  } catch (e) { showError("Could not load the settings: " + e.message); return; }
  S.dataRoot = localStorage.getItem("dataRoot") || S.config.dataset_root;
  if (!S.config.folders.length) {
    showError("No results found. Run the model first (slurm/run_model.sh), then reload this page.");
    return;
  }
  const fsel = $("folder");
  fsel.innerHTML = S.config.folders.map((f) => `<option>${esc(f.name)}</option>`).join("");
  S.folder = localStorage.getItem("folder");
  if (!S.config.folders.some((f) => f.name === S.folder)) S.folder = S.config.folders[0].name;
  fsel.value = S.folder;
  fillModels();
  fsel.onchange = () => { S.folder = fsel.value; localStorage.setItem("folder", S.folder); fillModels(); reload(); };
  $("model").onchange = () => { S.model = $("model").value; reload(); };
  document.querySelectorAll("[data-view]").forEach((b) => (b.onclick = () => setView(b.dataset.view)));
  setupMenus(); setupFilters(); setupReview(); setupSettings();
  setView(location.hash === "#review" ? "review" : "overview");
  reload();
}

function fillModels() {
  const f = S.config.folders.find((x) => x.name === S.folder);
  $("model").innerHTML = f.models.map((m) =>
    `<option value="${esc(m.key)}">${esc(m.name)}${m.type ? " · " + esc(m.type) : ""}</option>`).join("");
  if (!f.models.some((m) => m.key === S.model)) S.model = f.models[0].key;
  $("model").value = S.model;
}

function setView(v) {
  S.view = v;
  history.replaceState(null, "", v === "review" ? "#review" : "#");
  $("view-overview").classList.toggle("hidden", v !== "overview");
  $("view-review").classList.toggle("hidden", v !== "review");
  document.querySelectorAll(".pill, .rail-btn[data-view]").forEach((b) => b.classList.toggle("on", b.dataset.view === v));
  if (v === "overview") loadOverview(); else renderReview();
}

async function reload() {
  showError("");
  try { S.items = await api("/api/items?" + qs(base())); } catch (e) { showError(e.message); S.items = []; }
  fillFilterOptions();
  if (S.view === "overview") loadOverview(); else renderReview();
}

function setupMenus() {
  document.querySelectorAll(".menu > .btn").forEach((b) => (b.onclick = (ev) => {
    ev.stopPropagation(); const m = b.parentElement; const open = m.classList.contains("open");
    document.querySelectorAll(".menu").forEach((x) => x.classList.remove("open")); if (!open) m.classList.add("open");
  }));
  document.addEventListener("click", () => document.querySelectorAll(".menu").forEach((x) => x.classList.remove("open")));
  const go = (path) => () => { window.location = path + "?" + qs({ ...base(), data_root: S.dataRoot }); };
  $("dl-decisions").onclick = go("/api/download/decisions");
  $("dl-overview").onclick = go("/api/download/overview");
  $("dl-report-pdf").onclick = go("/api/report.pdf");
  $("dl-report-csv").onclick = go("/api/report.csv");
}

// ------------------------------------------------------------ overview
async function loadOverview() {
  const m = modelInfo();
  $("ov-sub").textContent = `${S.folder} · ${m.name}${m.type ? " · " + m.type : ""}`;
  let o;
  try { o = await api("/api/overview?" + qs({ ...base(), data_root: S.dataRoot })); } catch (e) { showError(e.message); return; }
  const reviewed = o.approved + o.rejected;
  const types = Object.entries(o.by_type).map(([t, n]) => `${n.toLocaleString()} ${t}`).join(" · ");
  const icon = (p) => `<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${p}</svg>`;
  const card = (color, ic, label, value, small, foot) => `<div class="card"><div class="stat-top">
      <span class="stat-icon" style="background:${color}">${icon(ic)}</span><span class="stat-label">${label}</span></div>
      <div class="stat-value">${value}${small ? `<small style="color:${color}">${small}</small>` : ""}</div>
      <div class="stat-foot">${foot}</div></div>`;
  $("ov-cards").innerHTML =
    card(COLORS.teal, '<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v14c0 1.7 3.6 3 8 3s8-1.3 8-3V5M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3"/>',
      "Items screened", o.items.toLocaleString(), "", esc(types)) +
    card(COLORS.orange, '<path d="M5 21V4M5 4h11l-2 4 2 4H5"/>', "Flagged for review", o.flagged.toLocaleString(),
      o.flagged_pct + "%", `${o.violations} violations · ${o.notes} notes`) +
    card(COLORS.yellow, '<path d="M9 11l3 3 8-8"/><path d="M20 12v7a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h9"/>', "Reviewed",
      reviewed.toLocaleString(), `of ${o.flagged}`, `${o.approved} approved · ${o.rejected} rejected`) +
    card(COLORS.grey, '<path d="M8 12l3 3 5-6"/><circle cx="12" cy="12" r="9"/>', "Agreement with the model",
      o.agreement_pct === null ? "–" : o.agreement_pct + "%", "",
      reviewed ? `${o.corrections.edited} answer${o.corrections.edited === 1 ? "" : "s"} edited by reviewers` : "Shown once items are reviewed");

  // donut + bars
  const parts = [["Approved", o.approved, COLORS.teal], ["Rejected", o.rejected, COLORS.orange], ["To review", o.to_review, COLORS.lime]];
  $("ov-donut").innerHTML = donut(parts, o.flagged, "flagged");
  $("ov-status-bars").innerHTML = parts.map(([l, n, c]) => `<div class="bar-row"><div class="bar-top"><span>${l}</span>
      <span>${n}/${o.flagged}</span></div><div class="bar-track"><div class="bar-fill" style="width:${o.flagged ? (100 * n) / o.flagged : 0}%;background-color:${c}"></div></div></div>`).join("");

  $("ov-cats").innerHTML = columns(o.flags_by_category);
  $("ov-summary").innerHTML = summaryHtml(o.summary);

  $("ov-facts").innerHTML = Object.entries(o.facts).map(([title, t]) => `<div class="card"><div class="card-head"><h3>${esc(title)}</h3></div>
      <table>${t.columns.some((c) => c) ? `<tr>${t.columns.map((c) => `<th>${esc(c)}</th>`).join("")}</tr>` : ""}
      ${t.rows.map((r) => `<tr>${r.map((x) => `<td>${esc(x)}</td>`).join("")}</tr>`).join("")}</table></div>`).join("");
}

function donut(parts, total, label) {
  const r = 70, c = 2 * Math.PI * r; let off = 0;
  const segs = parts.filter((p) => p[1] > 0).map(([, n, col]) => {
    const len = (n / Math.max(total, 1)) * c; const gap = parts.filter((p) => p[1] > 0).length > 1 ? 6 : 0;
    const s = `<circle cx="100" cy="100" r="${r}" fill="none" stroke="${col}" stroke-width="16" stroke-linecap="round"
      stroke-dasharray="${Math.max(len - gap, 0.1)} ${c}" stroke-dashoffset="${-off}" transform="rotate(-90 100 100)"/>`;
    off += len; return s;
  }).join("");
  return `<svg viewBox="0 0 200 200" role="img" aria-label="Review status">
    <circle cx="100" cy="100" r="${r}" fill="none" stroke="#F0F0EE" stroke-width="16"/>${segs}
    <text x="100" y="104" text-anchor="middle" font-size="36" font-weight="300" fill="#1F2A2E">${total}</text>
    <text x="100" y="126" text-anchor="middle" font-size="12" fill="#6B7278">${label}</text></svg>`;
}

function columns(rows) {
  if (!rows.length) return `<p class="mini">Nothing flagged.</p>`;
  const max = Math.max(...rows.map((r) => r.flagged)); const W = 360, H = 260, top = 24, bottom = 58;
  const bw = Math.min(56, (W - 20) / rows.length - 14); const step = (W - 20) / rows.length;
  const bars = rows.map((r, i) => {
    const h = ((H - top - bottom) * r.flagged) / max; const x = 10 + i * step + (step - bw) / 2; const y = H - bottom - h;
    const words = r.group.split(" "); const lines = []; let cur = "";
    words.forEach((w) => { if ((cur + " " + w).trim().length > 12 && cur) { lines.push(cur); cur = w; } else cur = (cur + " " + w).trim(); });
    if (cur) lines.push(cur);
    return `<rect x="${x}" y="${y}" width="${bw}" height="${h}" rx="12" fill="${CAT_COLORS[i % CAT_COLORS.length]}"><title>${esc(r.group)}: ${r.flagged}</title></rect>
      <text x="${x + bw / 2}" y="${y - 7}" text-anchor="middle" font-size="12" font-weight="500" fill="#1F2A2E">${r.flagged}</text>
      ${lines.slice(0, 3).map((l, k) => `<text x="${x + bw / 2}" y="${H - bottom + 16 + k * 13}" text-anchor="middle" font-size="10.5" fill="#6B7278">${esc(l)}</text>`).join("")}`;
  }).join("");
  return `<svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="xMidYMid meet" role="img" aria-label="Flags by category">
    <line x1="0" x2="${W}" y1="${H - bottom}" y2="${H - bottom}" stroke="#ECECE9"/>${bars}</svg>`;
}

function summaryHtml(md) {
  if (!md) {
    return `<div class="empty-note">No AI summary yet. On Ibex, from the repo root, run
      <code>sbatch slurm/summarise.sh ${esc(S.folder)}</code> (a few minutes on a GPU), then reload this page.</div>`;
  }
  const made = md.match(/<!-- generated by (.*?) on (.*?), from (\d+) items/);
  const body = md.replace(/<!--[\s\S]*?-->/g, "").trim();
  const inline = (s) => esc(s).replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>").replace(/`(.+?)`/g, "<code>$1</code>");
  // split into sections at lines that start with a bold title ("**Title**" or "**Title**: text") or a heading
  const sections = []; let cur = null;
  body.split("\n").forEach((line) => {
    const t = line.trim();
    const m = t.match(/^\*\*(.+?)\*\*:?\s*(.*)$/) || t.match(/^#+\s+(.*)()$/);
    if (m && !/^[-*] /.test(t)) { cur = { title: m[1].replace(/:$/, ""), lines: m[2] ? [m[2]] : [] }; sections.push(cur); return; }
    if (!cur) { cur = { title: "", lines: [] }; sections.push(cur); }
    cur.lines.push(t);
  });
  const block = (lines) => {
    let html = "", inList = false;
    lines.forEach((t) => {
      if (/^[-*] /.test(t)) { if (!inList) { html += "<ul>"; inList = true; } html += `<li>${inline(t.replace(/^[-*]\s+/, ""))}</li>`; return; }
      if (inList) { html += "</ul>"; inList = false; }
      if (t) html += `<p>${inline(t)}</p>`;
    });
    return html + (inList ? "</ul>" : "");
  };
  let html = `<div class="sum-cols">` + sections.filter((x) => x.title || x.lines.some((l) => l))
    .map((x) => `<div class="sum-sec">${x.title ? `<h4>${esc(x.title)}</h4>` : ""}${block(x.lines)}</div>`).join("") + `</div>`;
  if (made) html += `<p class="made">Written by ${esc(made[1])} on ${esc(made[2])}, from ${esc(made[3])} items. It describes the model's results, not the reviewers' decisions.</p>`;
  return html;
}

// ------------------------------------------------------------ review: filters and list
function setupFilters() {
  const seg = (id, key) => $(id).querySelectorAll("button").forEach((b) => (b.onclick = () => {
    $(id).querySelectorAll("button").forEach((x) => x.classList.toggle("on", x === b));
    S.filters[key] = b.dataset.v; S.pos = 0; S.currentId = null; renderReview();
  }));
  seg("f-status", "status"); seg("f-verdict", "verdict");
  [["f-type", "type"], ["f-cat", "cat"], ["f-score", "score"], ["f-sort", "sort"]].forEach(([id, key]) =>
    ($(id).onchange = () => { S.filters[key] = $(id).value; S.pos = 0; S.currentId = null; renderReview(); }));
}

function fillFilterOptions() {
  const types = [...new Set(S.items.map((i) => i.type))].sort();
  $("f-type").innerHTML = `<option value="all">All</option>` + types.map((t) => `<option value="${esc(t)}">${esc(typeLabel(t))}</option>`).join("");
  const cats = [...new Set(S.items.map((i) => i.lc_item))].sort();
  $("f-cat").innerHTML = `<option value="all">All</option>` + cats.map((c) => `<option value="${esc(c)}">${esc(catName(c))}</option>`).join("");
  if (!types.includes(S.filters.type)) S.filters.type = "all";
  if (!cats.includes(S.filters.cat)) S.filters.cat = "all";
  $("f-type").value = S.filters.type; $("f-cat").value = S.filters.cat;
  $("r-cat").innerHTML = Object.entries(S.config.lc_names).map(([k, v]) => `<option value="${k}">${esc(v)} (${k})</option>`).join("");
}

function filtered() {
  const f = S.filters;
  let l = S.items.filter((i) =>
    (f.status === "all" || (f.status === "todo" ? !i.status : !!i.status)) &&
    (f.verdict === "all" || i.verdict === f.verdict) &&
    (f.type === "all" || i.type === f.type) &&
    (f.cat === "all" || i.lc_item === f.cat) &&
    (Number(i.score || 0) >= Number(f.score)));
  const sc = (i) => Number(i.score || 0); const vr = (i) => (i.verdict === "violation" ? 0 : 1);
  const by = {
    "score-desc": (a, b) => sc(b) - sc(a) || vr(a) - vr(b) || a.id.localeCompare(b.id),
    "score-asc": (a, b) => sc(a) - sc(b) || a.id.localeCompare(b.id),
    verdict: (a, b) => vr(a) - vr(b) || sc(b) - sc(a) || a.id.localeCompare(b.id),
    type: (a, b) => a.type.localeCompare(b.type) || sc(b) - sc(a),
    id: (a, b) => a.id.localeCompare(b.id),
  }[f.sort];
  return l.sort(by);
}

function renderReview() {
  const m = modelInfo();
  const todo = S.items.filter((i) => !i.status).length;
  $("rv-sub").textContent = `${S.folder} · ${m.name} · ${todo} of ${S.items.length} flagged items still to review`;
  S.list = filtered();
  if (S.currentId) { const k = S.list.findIndex((i) => i.id === S.currentId); if (k >= 0) S.pos = k; }
  S.pos = Math.min(S.pos, Math.max(S.list.length - 1, 0));
  const empty = !S.list.length;
  $("rv-empty").classList.toggle("hidden", !empty);
  $("rv-main").classList.toggle("hidden", empty);
  $("rv-empty").textContent = S.filters.status === "todo" && !todo ? "All done: nothing left to review." : "No items match these filters.";
  renderQueue();
  if (!empty) renderItem();
}

function renderQueue() {
  $("q-count").textContent = `${S.list.length} item${S.list.length === 1 ? "" : "s"}`;
  const st = (i) => i.status ? `<span class="tag ${i.status === "approved" ? "teal" : "orange"}">${i.status}</span>` : `<span class="tag yellow">to review</span>`;
  $("q-table").innerHTML = `<div class="q-row head"><span>Type</span><span>Verdict</span><span>Model's reason</span><span>Category</span><span>Score</span><span>Status</span></div>` +
    S.list.map((i, k) => `<div class="q-row ${k === S.pos ? "cur" : ""}" data-k="${k}"><span>${esc(typeLabel(i.type))}</span>
      <span>${verdictTag(i.verdict)}</span><span class="ell">${esc(i.reason)}</span><span class="ell">${esc(catName(i.lc_item))}</span>
      <span>${esc(i.score)}</span><span>${st(i)}</span></div>`).join("");
  $("q-table").querySelectorAll(".q-row[data-k]").forEach((r) => (r.onclick = () => go(Number(r.dataset.k))));
}

const verdictTag = (v) => v === "violation" ? `<span class="tag orange">Violation</span>` : `<span class="tag lime">Note</span>`;

function go(k) {
  if (k < 0 || k >= S.list.length) return;
  S.pos = k; S.currentId = S.list[k].id; S.editing = false; S.draft = null; renderQueue(); renderItem();
  const cur = $("q-table").querySelector(".q-row.cur"); if (cur) cur.scrollIntoView({ block: "nearest" });
}

// ------------------------------------------------------------ review: one item
function highlight(text, phrases) {
  let html = esc(text);
  const ps = [...new Set(phrases.map((p) => p.trim()).filter((p) => p.length > 1))].sort((a, b) => b.length - a.length);
  if (!ps.length) return html;
  const re = new RegExp("(" + ps.map((p) => esc(p).replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|") + ")", "gi");
  return html.replace(re, '<mark title="Flagged by the model">$1</mark>');
}

async function renderItem() {
  const it = S.list[S.pos]; S.currentId = it.id;
  const m = modelInfo();
  $("it-type").textContent = typeLabel(it.type); $("it-type").className = "tag teal";
  $("it-status").outerHTML = `<span id="it-status" class="tag ${it.status === "approved" ? "teal" : it.status === "rejected" ? "orange" : "yellow"}">${it.status || "to review"}</span>`;
  $("it-pos").textContent = `Item ${S.pos + 1} of ${S.list.length}`;
  $("it-id").textContent = it.id;
  $("prev").disabled = S.pos === 0; $("next").disabled = S.pos >= S.list.length - 1;

  const c = $("it-content");
  const src = (t) => "/api/media?" + qs({ data_root: S.dataRoot, file: it.file, type: t });
  if (it.type === "text") {
    c.innerHTML = `<div class="text">${highlight(it.content, it.evidence)}</div>`;
  } else if (it.type === "image") {
    c.innerHTML = `<img alt="Item image" src="${src("image")}">`;
    c.querySelector("img").onerror = () => (c.innerHTML = `<p class="missing">Image not found in ${esc(S.dataRoot)}. Check the dataset folder in Settings.</p>`);
  } else {
    c.innerHTML = `<video controls preload="metadata" src="${src("video")}"></video><div class="frames" id="frames"></div>`;
    api("/api/frames?" + qs({ data_root: S.dataRoot, file: it.file, n: 4 }))
      .then((fr) => { if (S.currentId === it.id) $("frames").innerHTML = fr.map((u) => `<img alt="frame" src="${u}">`).join(""); })
      .catch((e) => { if (S.currentId === it.id) $("frames").innerHTML = `<p class="missing">${esc(e.message)}</p>`; });
  }

  // the model's answer
  $("m-title").textContent = `${m.name} says`;
  $("m-type").textContent = m.type || "";
  $("m-verdict").outerHTML = `<span id="m-verdict">${verdictTag(it.verdict)}</span>`;
  $("m-score").textContent = it.score || "–";
  $("m-cat").textContent = catName(it.lc_item);
  $("m-reason").textContent = it.reason || "–";
  $("m-note-wrap").classList.toggle("hidden", !it.note);
  $("m-note").textContent = it.note || "";
  $("m-evidence-wrap").classList.toggle("hidden", !it.evidence.length);
  $("m-evidence").innerHTML = it.evidence.map((e) => `<span>${esc(e)}</span>`).join("");
  $("m-reasoning").innerHTML = it.reasoning.length ? it.reasoning.map((s) => `<li>${esc(s)}</li>`).join("")
    : `<li class="mini">No reasoning saved for this answer (made before reasoning was added).</li>`;

  // the reviewer's version
  if (!S.draft || S.draft.id !== it.id) {
    const r = it.review;
    S.draft = { id: it.id, lc_item: (r && r.lc_item) || it.lc_item, score: (r && r.score) || it.score || "3",
                reason: r && r.reason ? r.reason : it.reason, comment: (r && r.comment) || "" };
    $("r-comment").value = S.draft.comment;
  }
  renderReviewBox();
}

function isEdited() { return isEditedFor(S.list[S.pos], S.draft); }
function isEditedFor(it, d) {
  return d.lc_item !== it.lc_item || String(d.score) !== String(it.score) || d.reason.trim() !== (it.reason || "").trim();
}

function renderReviewBox() {
  const it = S.list[S.pos], d = S.draft, edited = isEdited();
  $("r-edited").classList.toggle("hidden", !edited);
  $("r-edit").classList.toggle("hidden", S.editing);
  $("r-reset").classList.toggle("hidden", !edited && !S.editing);
  $("r-form").classList.toggle("hidden", !S.editing);
  $("r-view").classList.toggle("hidden", S.editing);
  $("r-view").innerHTML = edited
    ? `<p class="label">Category</p><p class="value">${esc(catName(d.lc_item))}</p>
       <p class="label">Score</p><p class="value">${esc(d.score)} / 5</p>
       <p class="label">Reason</p><p class="value">${esc(d.reason) || "–"}</p>`
    : `<p class="mini">Same as the model's answer. Click <b>Edit</b> only if something needs changing.</p>`;
  if (S.editing) {
    $("r-cat").value = d.lc_item;
    $("r-score").querySelectorAll("button").forEach((b) => b.classList.toggle("on", b.dataset.v === String(d.score)));
    $("r-reason").value = d.reason;
  }
  const r = it.review;
  $("r-prev").textContent = r ? `Already decided: ${r.decision} (${r.time.replace("T", " ").replace("+00:00", " UTC")}). Choosing again replaces it.` : "";
  $("r-approve").disabled = $("r-reject").disabled = S.editing;
}

function setupReview() {
  $("prev").onclick = () => go(S.pos - 1);
  $("next").onclick = () => go(S.pos + 1);
  $("r-edit").onclick = () => { S.editing = true; renderReviewBox(); };
  $("r-done").onclick = () => {
    S.draft.lc_item = $("r-cat").value; S.draft.reason = $("r-reason").value; S.editing = false; renderReviewBox();
  };
  $("r-reset").onclick = () => {
    const it = S.list[S.pos];
    Object.assign(S.draft, { lc_item: it.lc_item, score: it.score || "3", reason: it.reason || "" });
    S.editing = false; renderReviewBox();
  };
  $("r-score").querySelectorAll("button").forEach((b) => (b.onclick = (ev) => {
    ev.preventDefault(); S.draft.score = b.dataset.v;
    $("r-score").querySelectorAll("button").forEach((x) => x.classList.toggle("on", x === b));
  }));
  $("r-comment").oninput = () => (S.draft.comment = $("r-comment").value);
  $("r-approve").onclick = () => save("approve");
  $("r-reject").onclick = () => save("reject");
  document.addEventListener("keydown", (e) => {
    if (S.view !== "review" || ["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement.tagName)) return;
    if (e.key === "ArrowRight") go(S.pos + 1);
    if (e.key === "ArrowLeft") go(S.pos - 1);
  });
}

async function save(decision) {
  if (S.saving) return;
  S.saving = true;
  const it = S.list[S.pos], d = S.draft;
  try {
    await api("/api/decision", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...base(), id: it.id, decision, lc_item: d.lc_item, score: String(d.score), reason: d.reason, comment: d.comment || "" }) });
  } catch (e) { showError("Not saved: " + e.message); S.saving = false; return; }
  S.saving = false;
  toast(`Saved: ${decision === "approve" ? "approved" : "rejected"}${isEditedFor(it, d) ? " (edited)" : ""}`);
  const keepPos = S.pos; S.draft = null; S.currentId = null;
  S.items = await api("/api/items?" + qs(base()));
  S.list = filtered();
  S.pos = S.filters.status === "todo" ? Math.min(keepPos, S.list.length - 1) : Math.min(keepPos + 1, S.list.length - 1);
  S.currentId = S.list[S.pos] ? S.list[S.pos].id : null;
  renderReview();
}

// ------------------------------------------------------------ settings
function setupSettings() {
  $("open-settings").onclick = () => { $("s-root").value = S.dataRoot; $("settings").classList.remove("hidden"); };
  $("s-cancel").onclick = () => $("settings").classList.add("hidden");
  $("s-save").onclick = () => {
    S.dataRoot = $("s-root").value.trim() || S.config.dataset_root;
    localStorage.setItem("dataRoot", S.dataRoot);
    $("settings").classList.add("hidden"); toast("Dataset folder saved"); setView(S.view);
  };
}

init();
