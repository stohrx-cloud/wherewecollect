// wherewecollect feed. Reads data/*.json; saves through the GitHub API with a key kept on this device only.
// Everything from the crawl is untrusted text: it goes through esc() and links through safe().
const $ = (s, r = document) => r.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const safe = u => (/^https?:\/\//i.test(u || "") ? esc(u) : "");
const [OWNER, REPO] = location.hostname.endsWith(".github.io")
  ? [location.hostname.split(".")[0], location.pathname.split("/")[1]]
  : ["stohrx-cloud", "wherewecollect"];
const API = `https://api.github.com/repos/${OWNER}/${REPO}/contents/data/`;
const KINDS = { release: "Release", collab: "Collab", visual: "Visual", news: "News", linkup: "Link up", tip: "Tip" };
const today = () => new Date().toLocaleDateString("en-CA"); // YYYY-MM-DD, local
const norm = s => String(s).toLowerCase().replace(/[^a-z0-9]/g, "");

let key = localStorage.getItem("wwc_key") || "";
const S = { tab: "timeline", filter: "all", items: [], tips: [], queue: [], artists: { artists: [], dismissed: [] }, suggested: [], status: {} };

// ---------- data ----------
const headers = () => ({ Authorization: `Bearer ${key}`, Accept: "application/vnd.github+json" });
const decode = b64 => new TextDecoder().decode(Uint8Array.from(atob(b64.replace(/\s/g, "")), c => c.charCodeAt(0)));
const encode = str => { let bin = ""; for (const b of new TextEncoder().encode(str)) bin += String.fromCharCode(b); return btoa(bin); };

async function apiGet(name) {
  const r = await fetch(API + name, { headers: headers(), cache: "no-store" });
  if (!r.ok) throw new Error(r.status === 401 ? "The access key was rejected" : `Couldn't read ${name} (${r.status})`);
  const j = await r.json();
  return { data: JSON.parse(decode(j.content)), sha: j.sha };
}
async function staticGet(name, fallback) {
  try { const r = await fetch(`data/${name}?t=${Date.now()}`); return r.ok ? await r.json() : fallback; } catch { return fallback; }
}
// Files the phone owns are read through the API when a key is set, so a save shows up at once (Pages lags a minute).
async function load(name, fallback, mine) {
  if (mine && key) { try { return (await apiGet(name)).data; } catch (e) { toast(e.message); } }
  return staticGet(name, fallback);
}
async function update(name, change, message) {
  if (!key) { settings(); throw new Error("Add your access key first"); }
  for (let attempt = 0; ; attempt++) {
    const { data, sha } = await apiGet(name);
    const next = change(data);
    const r = await fetch(API + name, { method: "PUT", headers: headers(),
      body: JSON.stringify({ message, sha, content: encode(JSON.stringify(next, null, 1)) }) });
    if (r.ok) return next;
    if ((r.status === 409 || r.status === 422) && attempt < 2) continue; // someone else saved in between: reread and reapply
    throw new Error(r.status === 403 || r.status === 404 ? "The access key can't write to this repository" : `Couldn't save (${r.status})`);
  }
}
async function save(name, stateKey, change, message, done) {
  try { S[stateKey] = await update(name, change, message); if (done) toast(done); render(); return true; }
  catch (e) { toast(e.message); return false; }
}

// ---------- views ----------
function toast(msg) {
  const t = $("#toast"); t.textContent = msg; t.classList.add("on");
  clearTimeout(toast.t); toast.t = setTimeout(() => t.classList.remove("on"), 2600);
}
const day = d => new Date(d + "T12:00").toLocaleDateString("en-CA", { weekday: "short", month: "short", day: "numeric" });
const all = () => [...S.items, ...S.tips];
const queued = id => S.queue.find(q => q.item.id === id);

function status() {
  const el = $("#status"), s = S.status;
  if (!s.ran) { el.textContent = "No morning check has run yet."; el.className = "warn"; return; }
  const ran = new Date(s.ran), stale = Date.now() - ran > 36 * 3600e3;
  const when = ran.toLocaleString("en-CA", { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
  const errs = s.errors || [];
  el.className = stale ? "warn" : "";
  el.innerHTML = `Last checked ${esc(when)}${stale ? "<br>The morning check hasn't run since." : ""}` +
    (errs.length ? `<br><details><summary>${errs.length} source${errs.length > 1 ? "s" : ""} failed</summary><br>${errs.map(esc).join("<br>")}</details>` : "") +
    (key ? "" : "<br>Read-only until you add your key.");
}

const short = d => new Date(d + "T12:00").toLocaleDateString("en-CA", { month: "short", day: "numeric" });
const long = d => new Date(d + "T12:00").toLocaleDateString("en-CA", { weekday: "long", month: "long", day: "numeric" });
const outlet = i => (i.links || [])[0]?.label || "";
function meta(i) {
  const when = (i.date > today() ? "Out " : "") + short(i.date);
  const who = (i.with || []).length ? "with " + i.with.join(", ") : "";
  return [i.kind === "news" ? outlet(i) : "", when, i.kind === "news" ? "" : who].filter(Boolean).join(", ");
}
function row(i) {
  const q = queued(i.id);
  return `<button class="row ${i.standout ? "star" : ""}" data-item="${esc(i.id)}">
    ${safe(i.image) ? `<img class="thumb" src="${safe(i.image)}" alt="" loading="lazy">` : `<span class="thumb none">${esc((KINDS[i.kind] || "?")[0])}</span>`}
    <span class="t"><b>${esc(i.title)}</b><small>${esc(meta(i))}</small></span>
    <span class="k">${q ? `<em>${q.status === "done" ? "Ready" : "Queued"}</em>` : esc(KINDS[i.kind] || i.kind)}</span></button>`;
}

function timeline() {
  const f = S.filter;
  const list = all().filter(i => f === "all" || (f === "standout" ? i.standout : i.kind === f));
  const chips = [["all", "All"], ["standout", "Standouts"], ["release", "Releases"], ["collab", "Collabs"], ["visual", "Visuals"], ["linkup", "Link ups"], ["news", "News"]]
    .map(([k, l]) => `<button class="chip ${f === k ? "on" : ""}" data-filter="${k}">${l}</button>`).join("");
  const days = {};
  for (const i of list) ((days[i.found] ??= {})[i.artist] ??= []).push(i);
  const body = Object.keys(days).sort().reverse().map(d => `<section><h2>${esc(day(d))}</h2>` +
    Object.keys(days[d]).sort((a, b) => a.localeCompare(b)).map(a => `<h3>${esc(a)}</h3>` +
      days[d][a].sort((x, y) => (y.standout - x.standout) || y.date.localeCompare(x.date)).map(row).join("")).join("") + `</section>`).join("");
  return `<div class="chips">${chips}</div>${body || `<p class="empty">Nothing in this view yet.</p>`}<button class="btn alt" data-act="tip">Add a tip</button>`;
}

function queue() {
  const card = q => `<div class="card"><strong>${esc(q.item.title)}</strong>
    <p class="dim">${esc(q.item.artist)}, ${q.format === "single" ? "single post" : "carousel"}, asked ${esc(day(q.requested))}</p>
    ${q.note ? `<p>${esc(q.note)}</p>` : ""}
    ${(q.slides || []).length ? `<div class="slides">${q.slides.filter(s => /^out\/[\w./-]+$/.test(s)).map(s => `<a href="${esc(s)}" target="_blank"><img src="${esc(s)}" alt="Slide" loading="lazy"></a>`).join("")}</div>` : ""}
    ${q.caption ? `<pre>${esc(q.caption)}</pre>` : ""}
    <div class="acts">${q.caption ? `<button class="small go" data-copy="${esc(q.id)}">Copy caption</button>` : ""}
    <button class="small" data-unqueue="${esc(q.id)}">Remove</button></div></div>`;
  const wait = S.queue.filter(q => q.status !== "done"), done = S.queue.filter(q => q.status === "done").reverse();
  return `<h2>Waiting</h2>${wait.map(card).join("") || `<p class="empty">Nothing queued. Open a headline and tap Make a post.</p>`}
    ${wait.length ? `<p class="dim" style="margin-top:14px">To build these, tell Claude: "Scan wherewecollect and build the queued posts."</p>` : ""}
    <h2>Ready</h2>${done.map(card).join("") || `<p class="empty">Finished posts show up here. Tap a slide to open it, then save it to Photos.</p>`}`;
}

function artists() {
  const tracked = new Set(S.artists.artists.map(a => norm(a.name))), gone = new Set(S.artists.dismissed.map(norm));
  const sug = S.suggested.filter(s => !tracked.has(norm(s.name)) && !gone.has(norm(s.name)));
  return (sug.length ? `<h2>Suggested</h2>` + sug.map(s => `<div class="card"><strong>${esc(s.name)}</strong>
      <p class="dim">${esc(s.reason)}${safe(s.source) ? ` <a href="${safe(s.source)}" target="_blank" rel="noopener">source</a>` : ""}</p>
      <div class="acts"><button class="small go" data-accept="${esc(s.name)}">Add</button><button class="small" data-dismiss="${esc(s.name)}">Dismiss</button></div></div>`).join("") : "") +
    `<h2>Tracking ${S.artists.artists.length}</h2>` +
    [...S.artists.artists].sort((a, b) => a.name.localeCompare(b.name)).map(a =>
      `<div class="row"><span class="t">${esc(a.name)}</span><button class="small" data-remove="${esc(a.name)}">Remove</button></div>`).join("") +
    `<form id="add"><label>Add an artist<input type="text" name="name" required placeholder="Artist name" autocomplete="off"></label>
      <label>Apple Music link (optional, avoids a wrong match)<input type="url" name="apple" placeholder="https://music.apple.com/..."></label>
      <label>YouTube channel link (optional, for videos)<input type="url" name="youtube" placeholder="https://www.youtube.com/@..."></label>
      <button class="btn">Add artist</button></form>`;
}

function render() {
  status();
  $("#view").innerHTML = { timeline, queue, artists }[S.tab]();
  document.querySelectorAll("nav button").forEach(b => b.classList.toggle("on", b.dataset.tab === S.tab));
}

// ---------- sheets ----------
const sheet = $("#sheet");
function open(html) { sheet.innerHTML = `<button class="ghost x" data-act="close">Close</button>${html}`; if (!sheet.open) sheet.showModal(); }

function itemSheet(id) {
  const i = all().find(x => x.id === id); if (!i) return;
  const q = queued(id), d = i.details || {}, tracks = d.tracks || [];
  const facts = [
    [i.date > today() ? "Out" : i.kind === "news" ? "Published" : "Released", long(i.date)],
    (i.with || []).length ? ["With", i.with.join(", ")] : null,
    i.project ? ["Project", i.project] : null,
    d.genre ? ["Genre", d.genre] : null,
    i.kind === "news" && outlet(i) ? ["Source", outlet(i)] : null,
  ].filter(Boolean);
  const more = all().filter(x => x.artist === i.artist && x.id !== id).sort((a, b) => b.date.localeCompare(a.date)).slice(0, 5);
  open(`${safe(i.image) ? `<img class="cover" src="${safe(i.image)}" alt="">` : ""}
    <p class="who">${esc(i.artist)}</p>
    <h2>${esc(i.title)}</h2>
    ${i.summary ? `<p class="sum">${esc(i.summary)}</p>` : ""}
    <dl>${facts.map(([k, v]) => `<dt>${k}</dt><dd>${esc(v)}</dd>`).join("")}</dl>
    ${safe(d.preview) ? `<audio controls preload="none" src="${safe(d.preview)}"></audio>` : ""}
    ${tracks.length > 1 ? `<h4>${tracks.length} tracks</h4><ol>${tracks.map(t => `<li>${esc(t.name)}${t.with.length ? ` <small>with ${esc(t.with.join(", "))}</small>` : ""}</li>`).join("")}</ol>` : ""}
    ${d.description ? `<h4>From the video description</h4><p class="desc">${esc(d.description)}</p>` : ""}
    <div class="links">${(i.links || []).filter(l => safe(l.url)).map(l => `<a href="${safe(l.url)}" target="_blank" rel="noopener">Open in ${esc(l.label)}</a>`).join("")}</div>
    ${q ? `<p class="note">${q.status === "done" ? "The post is ready in the Queue tab." : "Queued. It's waiting in the Queue tab."}</p>`
        : `<form id="make" data-id="${esc(id)}">
        <h4>Make a post</h4>
        <div class="opts"><label><input type="radio" name="format" value="carousel" checked><span>Carousel</span></label>
          <label><input type="radio" name="format" value="single"><span>Single post</span></label></div>
        <label>Note for the post (optional)<textarea name="note" placeholder="Angle, who to tag, what to leave out"></textarea></label>
        <button class="btn">Add to queue</button></form>`}
    ${more.length ? `<h4>More from ${esc(i.artist)}</h4>${more.map(row).join("")}` : ""}`);
  sheet.scrollTop = 0;
}

function tipSheet() {
  open(`<h2>Add a tip</h2><p class="dim">Something you saw yourself. Tips are saved in the public repository.</p>
    <form id="tip"><label>Artist<input type="text" name="artist" required list="names" autocomplete="off"></label>
    <datalist id="names">${S.artists.artists.map(a => `<option value="${esc(a.name)}">`).join("")}</datalist>
    <label>What happened<input type="text" name="title" required placeholder="In the studio with ..." autocomplete="off"></label>
    <label>Kind<select name="kind"><option value="linkup">Link up</option><option value="release">Release</option>
      <option value="collab">Collab</option><option value="visual">Visual</option><option value="news">News</option></select></label>
    <label>Link (optional)<input type="url" name="link" placeholder="https://"></label>
    <label>Note (optional)<textarea name="note"></textarea></label><button class="btn">Add to timeline</button></form>`);
}

function settings() {
  open(`<h2>Access key</h2>
    <p class="dim">Saving (queue, tips, artists) needs a GitHub access key for this repository. It's stored only on this device.</p>
    <form id="key"><label>Key<input type="password" name="key" value="${esc(key)}" placeholder="github_pat_..." autocomplete="off"></label>
    <button class="btn">Save key</button></form>
    ${key ? `<button class="btn alt" data-act="forget">Remove key from this device</button>` : ""}`);
}

// ---------- events ----------
document.addEventListener("click", async e => {
  const t = e.target.closest("button,[data-item]"); if (!t || t.disabled) return;
  const d = t.dataset;
  if (d.accept || d.dismiss) t.disabled = true;
  if (d.tab) { S.tab = d.tab; render(); scrollTo(0, 0); }
  else if (d.filter) { S.filter = d.filter; render(); }
  else if (d.item) itemSheet(d.item);
  else if (d.act === "close") sheet.close();
  else if (d.act === "tip") tipSheet();
  else if (d.act === "settings") settings();
  else if (d.act === "forget") { key = ""; localStorage.removeItem("wwc_key"); sheet.close(); render(); toast("Key removed"); }
  else if (d.unqueue) { if (confirm("Remove this from the queue?")) save("queue.json", "queue", q => q.filter(x => x.id !== d.unqueue), "queue: remove", "Removed"); }
  else if (d.copy) { await navigator.clipboard.writeText(S.queue.find(q => q.id === d.copy).caption); toast("Caption copied"); }
  else if (d.accept) save("artists.json", "artists", a => a.artists.some(x => norm(x.name) === norm(d.accept)) ? a : ({ ...a, artists: [...a.artists, { name: d.accept, apple: "", youtube: "", added: today() }] }), "artists: add", "Added. It's checked from tomorrow morning.");
  else if (d.dismiss) save("artists.json", "artists", a => ({ ...a, dismissed: [...a.dismissed, d.dismiss] }), "artists: dismiss");
  else if (d.remove) { if (confirm(`Stop tracking ${d.remove}?`)) save("artists.json", "artists", a => ({ ...a, artists: a.artists.filter(x => x.name !== d.remove) }), "artists: remove", "Removed"); }
});
sheet.addEventListener("click", e => { if (e.target === sheet) sheet.close(); }); // tap outside

document.addEventListener("submit", async e => {
  e.preventDefault();
  const f = e.target, v = Object.fromEntries(new FormData(f)), btn = $("button.btn", f);
  btn.disabled = true;
  let ok = false;
  if (f.id === "key") {
    key = v.key.trim(); localStorage.setItem("wwc_key", key);
    try { await apiGet("queue.json"); ok = true; toast("Key saved"); await boot(); } catch (err) { toast(err.message); }
  } else if (f.id === "make") {
    const item = all().find(x => x.id === f.dataset.id);
    ok = await save("queue.json", "queue", q => q.some(x => x.item.id === item.id) ? q : [...q,
      { id: "q" + Date.now(), item, format: v.format, note: v.note.trim(), status: "queued", requested: today(), slides: [], caption: "" }],
      "queue: add", "Added to the queue");
  } else if (f.id === "tip") {
    const tip = { id: "tip:" + Date.now(), artist: v.artist.trim(), kind: v.kind, title: v.title.trim(), date: today(), found: today(),
      summary: v.note.trim(), image: "", links: v.link ? [{ label: "Link", url: v.link }] : [], with: [], project: "", standout: false, by: "owner" };
    ok = await save("tips.json", "tips", t => [...t, tip], "tip: add", "Added to the timeline");
  } else if (f.id === "add") {
    const name = v.name.trim();
    if (S.artists.artists.some(a => norm(a.name) === norm(name))) toast("Already tracking " + name);
    else ok = await save("artists.json", "artists", a => a.artists.some(x => norm(x.name) === norm(name)) ? a : ({ ...a, artists: [...a.artists, { name, apple: v.apple.trim(), youtube: v.youtube.trim(), added: today() }] }),
      "artists: add", "Added. It's checked from tomorrow morning.");
  }
  btn.disabled = false;
  if (ok && sheet.open) sheet.close();
});

async function boot() {
  [S.items, S.suggested, S.status, S.tips, S.queue, S.artists] = await Promise.all([
    load("items.json", []), load("suggested.json", []), load("status.json", {}),
    load("tips.json", [], true), load("queue.json", [], true), load("artists.json", { artists: [], dismissed: [] }, true)]);
  // Deep links: #tab=queue, #item=<id>
  const h = new URLSearchParams(location.hash.slice(1));
  if (h.get("tab") in { timeline, queue, artists }) S.tab = h.get("tab");
  render();
  if (h.get("item")) itemSheet(h.get("item"));
}
boot();
