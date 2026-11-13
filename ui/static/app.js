"use strict";
const $ = (s, r = document) => r.querySelector(s);
const el = (t, cls, html) => { const e = document.createElement(t); if (cls) e.className = cls; if (html != null) e.innerHTML = html; return e; };
const esc = s => String(s == null ? "" : s).replace(/[&<>]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c]));
async function api(path, opts) { const r = await fetch(path, opts); if (!r.ok) { let m = r.statusText; try { m = (await r.json()).error || m; } catch (e) {} throw new Error(m); } return r.json(); }

let PROJECTS = [];
const RUNS = [];           // {dir, label}

function exitBadge(code) { const c = (code === 0 || code) ? code : "unknown"; return `<span class="badge exit-${["0","10","20","30","40"].includes(String(c))?c:"unknown"}">exit ${c}</span>`; }
function statusBadge(s) { return `<span class="badge st-${esc(s)}">${esc(s)}</span>`; }

// ---------- views / nav ----------
function showView(name) {
  document.querySelectorAll(".view").forEach(v => v.classList.toggle("active", v.id === name));
  document.querySelectorAll("nav button[data-view]").forEach(b => b.classList.toggle("active", b.dataset.view === name));
}
document.querySelectorAll("nav button[data-view]").forEach(b => b.onclick = () => showView(b.dataset.view));
document.addEventListener("keydown", e => {
  if (e.target.tagName === "TEXTAREA" || e.target.tagName === "INPUT") return;
  const map = { "1": "projects", "2": "compare", "3": "notes", "4": "explore" };
  if (map[e.key]) showView(map[e.key]);
});

// ---------- theme ----------
const themeBtn = $("#themeBtn");
function setTheme(t) { if (t) document.documentElement.setAttribute("data-theme", t); try { localStorage.setItem("pvt-theme", t); } catch (e) {} }
themeBtn.onclick = () => { const cur = document.documentElement.getAttribute("data-theme"); setTheme(cur === "dark" ? "light" : "dark"); };
try { const t = localStorage.getItem("pvt-theme"); if (t) setTheme(t); } catch (e) {}

// ---------- projects ----------
async function loadProjects() {
  const data = await api("/api/projects");
  PROJECTS = data.projects;
  const grid = $("#projectGrid"); grid.innerHTML = "";
  PROJECTS.forEach(p => {
    const c = el("div", "card");
    c.innerHTML = `<b>${esc(p.name)}</b><div class="muted">${p.versions.length} versions · ${esc(p.dir)}</div>`;
    c.style.cursor = "pointer";
    c.onclick = () => renderVersions(p);
    grid.appendChild(c);
  });
  fillSelect($("#expProject"), PROJECTS.map(p => [p.dir, p.name]));
  $("#expProject").onchange = syncExpPatched; syncExpPatched();
  refreshRunSelects();
}

function renderVersions(p) {
  const d = $("#detail"); d.innerHTML = "";
  const card = el("div", "card");
  card.appendChild(el("h2", null, `${esc(p.name)} — versions`));
  const grid = el("div", "grid");
  p.versions.forEach(v => {
    const patch = p.patches && p.patches[v];
    const vc = el("div", "card");
    vc.innerHTML = `<b>${esc(v)}</b><div class="muted">${patch ? esc(patch) : "base (vulnerable)"}</div>`;
    const row = el("div", "row"); row.style.marginTop = "8px";
    if (v !== "base") {
      const bv = el("button", "act primary", "Run validation");
      bv.onclick = () => runValidate(p, v, bv);
      const bd = el("button", "act", "Discover");
      bd.onclick = () => runDiscover(p, v, bd);
      row.appendChild(bv); row.appendChild(bd);
    } else { row.appendChild(el("span", "muted", "the reference version")); }
    vc.appendChild(row); grid.appendChild(vc);
  });
  card.appendChild(grid); d.appendChild(card);
}

// ---------- jobs ----------
function startLog() { $("#logCard").style.display = "block"; $("#log").textContent = ""; }
function appendLog(lines) { $("#log").textContent = lines.join("\n"); $("#log").scrollTop = 1e9; }
async function pollJob(jobId, onDone) {
  const t = setInterval(async () => {
    let job; try { job = await api("/api/jobs?id=" + jobId); } catch (e) { return; }
    appendLog(job.log || []);
    if (job.status === "done" || job.status === "error") { clearInterval(t); onDone(job); }
  }, 800);
}
async function runValidate(p, version, btn) {
  btn.disabled = true; startLog();
  try {
    const { job_id } = await api("/api/run", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ target_dir: p.dir, base: "base", patched: version, action: "validate" }) });
    pollJob(job_id, async job => {
      btn.disabled = false;
      if (job.result_dir) { RUNS.push({ dir: job.result_dir, label: `${p.name}/${version}` }); refreshRunSelects(); showReport(job.result_dir, `${p.name} — ${version}`, p); }
    });
  } catch (e) { appendLog(["error: " + e.message]); btn.disabled = false; }
}
async function runDiscover(p, version, btn) {
  btn.disabled = true; startLog();
  try {
    const { job_id } = await api("/api/run", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ target_dir: p.dir, base: "base", patched: version, action: "discover", budget: 150, seed: 0 }) });
    pollJob(job_id, async job => {
      btn.disabled = false;
      if (job.result_dir) { try { renderDiscovered(await api("/api/discovered?dir=" + encodeURIComponent(job.result_dir))); } catch (e) { appendLog(["(no discovered.json)"]); } }
    });
  } catch (e) { appendLog(["error: " + e.message]); btn.disabled = false; }
}

// ---------- report detail ----------
async function showReport(dir, title, project) {
  let r; try { r = await api("/api/report?dir=" + encodeURIComponent(dir)); } catch (e) { return; }
  const d = $("#detail");
  const c = el("div", "card");
  c.innerHTML = `<h2>${esc(title)} ${exitBadge(r.exit_code)} <span class="muted">${esc(r.exit_label)}</span></h2>`;
  // exit-code explanation
  const f = r.flags || {};
  const order = [["build_config_error", 30], ["security_failure", 10], ["functional_regression", 20], ["inconclusive", 40]];
  const won = order.find(([k]) => f[k]);
  const fl = el("div", "kv");
  order.forEach(([k, code]) => fl.innerHTML += `<div>${k} (→${code})</div><div class="${f[k] ? "flag-on" : "flag-off"}">${f[k]}</div>`);
  fl.innerHTML += `<div>result</div><div><b>exit ${r.exit_code}</b> — ${won ? "flag " + won[0] + " wins by priority 30>10>20>40>0" : "no flag → PASS"}</div>`;
  c.appendChild(el("h3", null, "Exit code")); c.appendChild(fl);
  if (r.reasons && r.reasons.length) c.appendChild(el("div", "muted", "reasons: " + r.reasons.map(esc).join("; ")));

  // findings
  c.appendChild(el("h3", null, "Findings"));
  if (!(r.findings || []).length) c.appendChild(el("div", "muted", "none"));
  else {
    const t = el("table"); t.innerHTML = "<tr><th>status</th><th>signature</th><th>type</th><th>mech</th><th>relation</th><th>replays</th><th>min</th></tr>";
    r.findings.forEach(fd => {
      const rel = fd.relation || {};
      t.innerHTML += `<tr><td>${statusBadge(fd.status)}</td><td><code>${esc(fd.signature)}</code><br><span class="muted">${esc(fd.input_id||"")}</span></td>
        <td>${esc(fd.error_type)}</td><td>${esc(fd.mechanism)}</td>
        <td>${esc(rel.relation)}<br><span class="muted">${(rel.evidence||[]).map(esc).join("; ")}</span></td>
        <td>${fd.replays ? (fd.replays.flaky ? "FLAKY" : (fd.replays.replays||[]).length + " ok") : "-"}</td>
        <td>${fd.original_len != null ? fd.original_len + "→" + fd.minimized_len : "-"}</td></tr>`;
    });
    c.appendChild(t);
  }
  // functional
  c.appendChild(el("h3", null, "Functional / boundary / invalid"));
  const ft = el("table"); ft.innerHTML = "<tr><th>id</th><th>kind</th><th>base</th><th>patched</th><th>verdict</th></tr>";
  (r.functional || []).forEach(x => ft.innerHTML += `<tr><td>${esc(x.id)}</td><td>${esc(x.kind)}</td><td>${x.base_pass?"pass":"fail"}</td><td>${x.patched_pass?"pass":"fail"}</td><td>${x.is_regression?statusBadge("FUNCTIONAL_REGRESSION"):(x.patched_pass?"ok":(x.base_pass?"fail":"base-fail"))}</td></tr>`);
  c.appendChild(ft);
  // hardening
  c.appendChild(el("h3", null, "Hardening (release build)"));
  const hd = r.hardening || {}; const ht = el("table"); ht.innerHTML = "<tr><th>property</th><th>base</th><th>patched</th></tr>";
  const props = Object.keys((hd.base && hd.base.properties) || {});
  props.forEach(k => { const b = hd.base.properties[k], p2 = (hd.patched.properties||{})[k]||{}; ht.innerHTML += `<tr><td>${esc(k)}</td><td>${esc(b.value)} <span class="muted">${esc(b.evidence)}</span></td><td>${esc(p2.value)}</td></tr>`; });
  c.appendChild(ht);
  if ((hd.warnings||[]).length) c.appendChild(el("div", "flag-on", "warnings: " + hd.warnings.map(esc).join("; ")));
  c.appendChild(el("div", "muted", "PIE does not prove runtime ASLR; a canary symbol does not mean every function is protected."));

  // diff
  if (project) { c.appendChild(el("h3", null, "Diff")); const pre = el("pre", "log diff"); pre.textContent = "loading…"; c.appendChild(pre);
    try { const version = title.split("—").pop().trim(); const txt = await (await fetch(`/api/diff?target_dir=${encodeURIComponent(project.dir)}&version=${encodeURIComponent(version)}`)).text();
      pre.innerHTML = txt.split("\n").map(l => { const cl = l.startsWith("+")&&!l.startsWith("+++")?"add":l.startsWith("-")&&!l.startsWith("---")?"del":l.startsWith("@@")?"fn":""; return `<span class="${cl}">${esc(l)}</span>`; }).join("\n"); } catch (e) { pre.textContent = "(diff unavailable)"; }
  }
  d.innerHTML = ""; d.appendChild(c);
}

function renderDiscovered(disc) {
  const d = $("#detail"); const c = el("div", "card");
  c.innerHTML = `<h2>Discovery <span class="badge exit-unknown">advisory</span></h2>
    <div><b>Hypothesis:</b> ${esc(disc.hypothesis.text)}</div>
    <div class="muted">fuzzer: ${esc(disc.fuzzer||"none")} — ${esc(disc.fuzzer_note)} · budget used ${disc.budget_used}</div>`;
  const t = el("table"); t.innerHTML = "<tr><th>id</th><th>signature</th><th>len</th><th>base</th><th>patched</th><th>through changed fn</th></tr>";
  (disc.candidates||[]).forEach(x => t.innerHTML += `<tr><td>${esc(x.id)}</td><td><code>${esc(x.signature)}</code></td><td>${x.length}${x.minimized_len!=null?"→"+x.minimized_len:""}</td><td>${esc(x.base_outcome)}</td><td>${esc(x.patched_outcome)}</td><td>${x.through_changed_func}</td></tr>`);
  c.appendChild(t);
  c.appendChild(el("div", "muted", disc.note || ""));
  d.innerHTML = ""; d.appendChild(c);
}

// ---------- compare ----------
function fillSelect(sel, pairs) { sel.innerHTML = ""; pairs.forEach(([v, label]) => { const o = el("option"); o.value = v; o.textContent = label; sel.appendChild(o); }); }
function refreshRunSelects() { const pairs = RUNS.map(r => [r.dir, r.label + " (" + r.dir.split("/")[1] + ")"]); fillSelect($("#cmpA"), pairs); fillSelect($("#cmpB"), pairs); }
$("#cmpBtn").onclick = async () => {
  const out = $("#cmpOut"); out.innerHTML = "loading…";
  try {
    const [a, b] = await Promise.all([api("/api/report?dir=" + encodeURIComponent($("#cmpA").value)), api("/api/report?dir=" + encodeURIComponent($("#cmpB").value))]);
    const row = (label, fa, fb) => `<tr><td>${esc(label)}</td><td>${fa}</td><td>${fb}</td></tr>`;
    out.innerHTML = `<table><tr><th></th><th>A</th><th>B</th></tr>
      ${row("exit", exitBadge(a.exit_code), exitBadge(b.exit_code))}
      ${row("statuses", (a.findings||[]).map(f=>statusBadge(f.status)).join(" "), (b.findings||[]).map(f=>statusBadge(f.status)).join(" "))}
      ${row("security flag", a.flags.security_failure, b.flags.security_failure)}
      ${row("regression flag", a.flags.functional_regression, b.flags.functional_regression)}
      ${row("hardening warnings", (a.hardening.warnings||[]).length, (b.hardening.warnings||[]).length)}</table>`;
  } catch (e) { out.innerHTML = "error: " + esc(e.message); }
};

// ---------- notes ----------
async function loadNotes() { const { notes } = await api("/api/notes"); const l = $("#noteList"); l.innerHTML = "";
  notes.slice().reverse().forEach(n => { const c = el("div", "card note"); c.innerHTML = `<div class="muted">${esc(n.ref||n.scope)} · ${new Date((n.ts||0)*1000).toLocaleString()}</div><div>${esc(n.text)}</div>`; l.appendChild(c); });
  window._notes = notes; }
$("#noteSave").onclick = async () => { await api("/api/notes", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ref: $("#noteRef").value, text: $("#noteText").value }) }); $("#noteText").value = ""; loadNotes(); };
$("#noteExport").onclick = () => { const md = "# pvt notes\n\n" + (window._notes||[]).map(n => `- **${n.ref||n.scope}**: ${n.text}`).join("\n"); const b = new Blob([md], { type: "text/markdown" }); const a = el("a"); a.href = URL.createObjectURL(b); a.download = "pvt-notes.md"; a.click(); };

// ---------- explore ----------
function syncExpPatched() { const p = PROJECTS.find(x => x.dir === $("#expProject").value); if (p) fillSelect($("#expPatched"), p.versions.filter(v => v !== "base").map(v => [v, v])); }
$("#expRun").onclick = async () => {
  const out = $("#expOut"); out.innerHTML = "running…"; startLog();
  try {
    const { job_id } = await api("/api/explore", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ target_dir: $("#expProject").value, base: "base", patched: $("#expPatched").value, input_text: $("#expInput").value }) });
    pollJob(job_id, async job => {
      if (!job.result_dir) { out.innerHTML = "no result"; return; }
      const r = await api("/api/report?dir=" + encodeURIComponent(job.result_dir));
      const d = (r.test_runs||[]).filter(t => t.source === "discovered");
      out.innerHTML = d.length ? d.map(t => `<div class="card"><b>${esc(t.input_id)}</b><div class="kv">
        <div>base (sanitized)</div><div>${esc(t.base.sanitized)} · ${esc(t.base.classification.signature||"no error")}</div>
        <div>patched (sanitized)</div><div>${esc(t.patched.sanitized)} · ${esc(t.patched.classification.signature||"no error")}</div></div></div>`).join("")
        : "input ran but was not classified as an error on base.";
    });
  } catch (e) { out.innerHTML = "error: " + esc(e.message); }
};
$("#expDiscover").onclick = async () => {
  const out = $("#expOut"); out.innerHTML = "discovering…"; startLog();
  try {
    const { job_id } = await api("/api/run", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ target_dir: $("#expProject").value, base: "base", patched: $("#expPatched").value, action: "discover", budget: 150, seed: 0 }) });
    pollJob(job_id, async job => { if (job.result_dir) { const disc = await api("/api/discovered?dir=" + encodeURIComponent(job.result_dir)); out.innerHTML = `<div class="card"><b>Hypothesis:</b> ${esc(disc.hypothesis.text)}<br><span class="muted">${(disc.candidates||[]).length} confirmed candidate(s)</span></div>`; } });
  } catch (e) { out.innerHTML = "error: " + esc(e.message); }
};

loadProjects(); loadNotes();
