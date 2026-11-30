"use strict";
const $ = (s, r = document) => r.querySelector(s);
const el = (t, c, h) => { const e = document.createElement(t); if (c) e.className = c; if (h != null) e.innerHTML = h; return e; };
const esc = s => String(s == null ? "" : s).replace(/[&<>]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c]));
async function api(p, o) { const r = await fetch(p, o); const j = await r.json().catch(() => ({})); if (!r.ok) throw new Error(j.error || r.statusText); return j; }
async function apiText(p) { const r = await fetch(p); return r.text(); }
function toast(m) { const t = $("#toast"); t.textContent = m; t.classList.add("show"); setTimeout(() => t.classList.remove("show"), 2200); }
const ago = ts => { if (!ts) return ""; const s = Math.max(1, (Date.now() / 1000 - ts)); if (s < 60) return Math.floor(s) + "s ago"; if (s < 3600) return Math.floor(s / 60) + "m ago"; return new Date(ts * 1000).toLocaleString(); };

const TAGS = { 0: ["pass", "PASS / fixed"], 10: ["vuln", "vuln remains / new issue"], 20: ["reg", "functional regression"], 30: ["build", "build/config error"], 40: ["incon", "inconclusive"] };
function tagInfo(exit) { return exit == null ? ["notrun", "not run"] : (TAGS[exit] || ["incon", "exit " + exit]); }
function tagHTML(exit) { const [c, l] = tagInfo(exit); return `<span class="tag ${c}">${l}</span>`; }

let PROJECTS = [];
const RUNS = [];      // completed validate runs this session: {dir,label}

// ---------- theme ----------
function setTheme(t) { document.documentElement.setAttribute("data-theme", t); try { localStorage.setItem("pvt-theme", t); } catch (e) {} }
$("#btnTheme").onclick = () => setTheme(document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark");
try { const t = localStorage.getItem("pvt-theme"); if (t) setTheme(t); } catch (e) {}

// ---------- overlays ----------
function openOverlay(id) { $(id).classList.add("open"); }
document.querySelectorAll("[data-close]").forEach(b => b.onclick = () => b.closest(".overlay").classList.remove("open"));
document.querySelectorAll(".overlay").forEach(o => o.onclick = e => { if (e.target === o) o.classList.remove("open"); });
$("#btnCompare").onclick = () => { refreshCmp(); openOverlay("#compareOverlay"); };
$("#btnNotes").onclick = () => { loadNotes(); openOverlay("#notesOverlay"); };
$("#btnAddProject").onclick = () => openOverlay("#addProjectOverlay");

// ---------- projects ----------
async function loadProjects() {
  try { PROJECTS = (await api("/api/projects")).projects; } catch (e) { $("#projectList").innerHTML = `<p class="flag-on">${esc(e.message)}</p>`; return; }
  const root = $("#projectList"); root.innerHTML = "";
  PROJECTS.forEach(p => root.appendChild(renderProject(p)));
  const patches = PROJECTS.flatMap(p => p.patches);
  const count = code => patches.filter(p => p.last && p.last.exit === code).length;
  $("#overview").innerHTML = `<div><strong>${PROJECTS.length}</strong><span>targets</span></div>
    <div><strong>${patches.length}</strong><span>patches</span></div>
    <div><strong>${count(0)}</strong><span>passing reports</span></div>
    <div><strong>${patches.filter(p => p.last && p.last.exit !== 0).length}</strong><span>other verdicts</span></div>`;
  loadRunLibrary();
}

async function loadRunLibrary() {
  const list = $("#runList");
  try {
    const runs = (await api("/api/runs")).runs;
    RUNS.length = 0;
    runs.forEach(r => RUNS.push({ dir: r.dir, label: `${r.target}/${r.label}` }));
    list.innerHTML = "";
    if (!runs.length) list.innerHTML = '<p class="muted">No reports yet. Run a validation to create one.</p>';
    runs.forEach(r => {
      const button = el("button", "run-item", `<span><b>${esc(r.target)}</b><span class="run-label">${esc(r.label)}</span>
        <small>${r.sample ? "Bundled example" : "Saved run"} · ${r.findings} findings</small></span>${tagHTML(r.exit)}`);
      button.onclick = () => {
        $("#reportTitle").textContent = `${r.target} / ${r.label}`;
        openOverlay("#reportOverlay");
        showReport($("#reportContent"), r.dir);
      };
      list.appendChild(button);
    });
  } catch (e) { list.innerHTML = `<p class="flag-on">${esc(e.message)}</p>`; }
}

function renderProject(p) {
  const sec = el("div", "project");
  sec.appendChild(el("div", "phead", `
    <span class="caret">▶</span>
    <div><div class="pname">${esc(p.name)}${p.external ? ' <span class="chip">external</span>' : ''}</div>
      <div class="pdesc">${esc(p.description)}</div></div>
    <div class="psum"><span class="chip">${p.summary.n_patches} patches</span>
      <span class="chip">${p.summary.n_failing} failing</span></div>`));
  const body = el("div", "pbody");
  // toolbar
  const tb = el("div", "toolbar", `<span class="small muted">sort</span>`);
  const sortSel = el("select", "field", `<option value="name">name</option><option value="status">status</option>`);
  const filtSel = el("select", "field", `<option value="">all</option><option value="pass">PASS</option><option value="vuln">vuln</option><option value="reg">regression</option><option value="notrun">not run</option>`);
  tb.append(sortSel, el("span", "small muted", "filter"), filtSel);
  const addBtn = el("button", "btn ghost", "+ Add patch"); addBtn.style.marginLeft = "auto";
  addBtn.onclick = () => addPatch(p);
  tb.appendChild(addBtn);
  body.appendChild(tb);
  const list = el("div"); body.appendChild(list);
  const draw = () => {
    let patches = p.patches.slice();
    const f = filtSel.value;
    if (f) patches = patches.filter(pt => tagInfo(pt.last ? pt.last.exit : null)[0] === f);
    patches.sort((a, b) => sortSel.value === "status"
      ? ((a.last ? a.last.exit : 99) - (b.last ? b.last.exit : 99)) || a.label.localeCompare(b.label)
      : a.label.localeCompare(b.label));
    list.innerHTML = ""; patches.forEach(pt => list.appendChild(renderCard(p, pt)));
  };
  sortSel.onchange = draw; filtSel.onchange = draw; draw();
  sec.querySelector(".phead").onclick = () => sec.classList.toggle("open");
  if (p.name === "jq" || p.name === "recsum" || PROJECTS.length <= 2) sec.classList.add("open");
  sec.appendChild(body);
  return sec;
}

function renderCard(project, patch) {
  const card = el("div", "card");
  const last = patch.last;
  const sub = patch.kind === "builtin" ? (patch.patch_file || "base (reference)") : (patch.patch_path || "added patch");
  card.appendChild(el("div", "chead", `
    <div><div class="cname">${esc(patch.label)}</div><div class="small muted">${esc(sub)}</div></div>
    <div class="cmeta">${tagHTML(last ? last.exit : null)}
      <span>${last && last.findings != null ? last.findings + " findings" : "—"}</span>
      <span>${last ? (last.sample ? "sample report" : ago(last.ts)) : "never run"}</span></div>`));
  const body = el("div", "cbody");
  // actions
  const actions = el("div", "actions");
  const bRun = mkBtn("Run validation", "solid", "runs pvt validate for this patch", () => runValidate(project, patch, card, body));
  const bDisc = mkBtn("Discover / fuzz", "", "advisory — proposes inputs; does not change the verdict", () => runDiscover(project, patch, body));
  const bTest = mkBtn("Test an input", "", "exploration only — run one input on base & patched", () => testInput(project, patch, body));
  const bDiff = mkBtn("View diff & bugs", "", "see the code change beside the findings", () => viewDiff(project, patch, body));
  actions.append(bRun, bDisc, bTest, bDiff);
  body.appendChild(actions);
  body.appendChild(el("pre", "log", "")); // log panel (hidden until used)
  body.querySelector(".log").style.display = "none";
  const blocks = el("div", "blocks"); body.appendChild(blocks);
  card.appendChild(body);
  card.querySelector(".chead").onclick = () => {
    card.classList.toggle("open");
    if (card.classList.contains("open") && last && last.result_dir && !blocks.dataset.loaded) {
      blocks.dataset.loaded = "1"; showReport(blocks, last.result_dir, project);
    }
  };
  return card;
}
function mkBtn(label, cls, tip, fn) { const b = el("button", "btn " + cls, label); b.title = tip; b.onclick = fn; return b; }

function logPanel(body) { const p = body.querySelector(".log"); p.style.display = "block"; p.textContent = ""; return p; }
async function pollJob(jid, onLog, onDone) {
  const t = setInterval(async () => {
    let j; try { j = await api("/api/jobs?id=" + jid); } catch (e) { return; }
    onLog((j.log || []).join("\n"));
    if (j.status === "done" || j.status === "error") { clearInterval(t); onDone(j); }
  }, 700);
}

function patchRunBody(patch) { return patch.kind === "added" ? { patch_path: patch.patch_path } : { patched: patch.label }; }

async function runValidate(project, patch, card, body) {
  const log = logPanel(body); const blocks = body.querySelector(".blocks");
  try {
    const { job_id } = await api("/api/run", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ target_dir: project.dir, label: patch.label, action: "validate", ...patchRunBody(patch) }) });
    await pollJob(job_id, l => log.textContent = l, async j => {
      if (j.result_dir) {
        RUNS.push({ dir: j.result_dir, label: `${project.name}/${patch.label}` });
        patch.last = { exit: j.exit_code, result_dir: j.result_dir, ts: Date.now() / 1000, findings: null };
        // refresh the card header tag
        const meta = card.querySelector(".cmeta"); meta.innerHTML = `${tagHTML(j.exit_code)}<span>…</span><span>just now</span>`;
        blocks.dataset.loaded = "1"; await showReport(blocks, j.result_dir, project);
        const fc = blocks.querySelectorAll(".finding").length;
        meta.innerHTML = `${tagHTML(j.exit_code)}<span>${fc} findings</span><span>just now</span>`;
        loadRunLibrary();
      } else { blocks.innerHTML = `<p class="flag-on">run failed — see log above</p>`; }
    });
  } catch (e) { log.textContent = "error: " + e.message; }
}

async function runDiscover(project, patch, body) {
  const log = logPanel(body); const blocks = body.querySelector(".blocks");
  blocks.innerHTML = `<div class="block"><h4>Discover / fuzz — advisory, does not change the verdict</h4><p class="muted small">running…</p></div>`;
  try {
    const { job_id } = await api("/api/run", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ target_dir: project.dir, action: "discover", budget: 150, seed: 0, ...patchRunBody(patch) }) });
    await pollJob(job_id, l => log.textContent = l, async j => {
      if (!j.result_dir) { blocks.innerHTML = `<p class="flag-on">discover failed — see log</p>`; return; }
      const d = await api("/api/discovered?dir=" + encodeURIComponent(j.result_dir));
      const b = el("div", "block"); b.innerHTML = `<h4>Discover / fuzz <span class="tag incon">advisory — does not change the verdict</span></h4>
        <div class="small"><b>Hypothesis:</b> ${esc(d.hypothesis.text)}</div>
        <div class="small muted">fuzzer: ${esc(d.fuzzer || "none")} — ${esc(d.fuzzer_note)}; budget used ${d.budget_used}</div>`;
      if (!(d.candidates || []).length) b.innerHTML += `<p class="muted small">No confirmed candidate within the budget. Group-authored tests remain the primary source.</p>`;
      (d.candidates || []).forEach(c => {
        const row = el("div", "finding"); row.innerHTML = `<div class="fhead"><code>${esc(c.signature)}</code>
          <span class="chip">len ${c.length}${c.minimized_len != null ? "→" + c.minimized_len : ""}</span>
          <span class="chip">base ${esc(c.base_outcome)}</span><span class="chip">patched ${esc(c.patched_outcome)}</span>
          <span class="chip">${c.through_changed_func ? "through changed fn" : "not through changed fn"}</span></div>`;
        const save = el("button", "btn ghost", "save candidate"); save.style.margin = "6px 12px 10px";
        save.onclick = async () => { await api("/api/save-candidate", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ dir: j.result_dir, cand_id: c.id }) }); toast("saved to ui/data/candidates/"); };
        row.appendChild(save); b.appendChild(row);
      });
      blocks.innerHTML = ""; blocks.appendChild(b);
    });
  } catch (e) { log.textContent = "error: " + e.message; }
}

function testInput(project, patch, body) {
  const blocks = body.querySelector(".blocks");
  blocks.innerHTML = "";
  const b = el("div", "block"); b.innerHTML = `<h4>Test an input <span class="tag incon">exploration only</span></h4>
    <p class="muted small">Runs one input through the real pipeline on base and patched and shows the classification.</p>`;
  const ta = el("textarea"); ta.placeholder = "paste input bytes (text)…";
  const go = el("button", "btn solid", "Run on base & patched"); go.style.marginTop = "8px";
  const out = el("div"); out.style.marginTop = "10px";
  const log = logPanel(body);
  go.onclick = async () => {
    out.innerHTML = `<p class="muted small">running…</p>`;
    try {
      const { job_id } = await api("/api/explore", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ target_dir: project.dir, input_text: ta.value, ...patchRunBody(patch) }) });
      await pollJob(job_id, l => log.textContent = l, async j => {
        if (!j.result_dir) { out.innerHTML = `<p class="flag-on">run failed — see log</p>`; return; }
        const r = await api("/api/report?dir=" + encodeURIComponent(j.result_dir));
        const d = (r.test_runs || []).filter(t => t.source === "discovered");
        out.innerHTML = d.length ? d.map(t => `<table>
          <tr><th></th><th>sanitized (classified)</th><th>release (termination)</th></tr>
          <tr><td>base</td><td>${esc(t.base.classification.signature || "no error")}</td><td>${esc(t.base.release)}</td></tr>
          <tr><td>patched</td><td>${esc(t.patched.classification.signature || "no error")}</td><td>${esc(t.patched.release)}</td></tr></table>`).join("")
          : `<p class="muted small">input ran but was not classified as an error on base.</p>`;
      });
    } catch (e) { out.innerHTML = `<p class="flag-on">${esc(e.message)}</p>`; }
  };
  b.append(ta, go, out); blocks.appendChild(b);
}

async function viewDiff(project, patch, body) {
  const blocks = body.querySelector(".blocks");
  const b = el("div", "block"); b.innerHTML = `<h4>Diff &amp; bugs</h4>`;
  const wrap = el("div"); wrap.style.cssText = "display:grid;grid-template-columns:1fr;gap:12px";
  const pre = el("pre", "code diff"); pre.textContent = "loading diff…";
  const findingsCol = el("div");
  wrap.append(pre, findingsCol); b.appendChild(wrap); blocks.innerHTML = ""; blocks.appendChild(b);
  // diff
  let changed = new Set();
  try {
    const url = patch.kind === "added" ? `/api/diff?patch_path=${encodeURIComponent(patch.patch_path)}`
      : `/api/diff?target_dir=${encodeURIComponent(project.dir)}&version=${encodeURIComponent(patch.label)}`;
    const txt = await apiText(url);
    pre.innerHTML = txt.split("\n").map(l => {
      const m = l.match(/@@.*@@\s*(.*)/); if (m) { const fn = (m[1].match(/([A-Za-z_]\w*)\s*\(/) || [])[1]; if (fn) changed.add(fn); }
      const c = l.startsWith("+") && !l.startsWith("+++") ? "add" : l.startsWith("-") && !l.startsWith("---") ? "del" : l.startsWith("@@") ? "hunk" : "";
      return `<span class="${c}">${esc(l)}</span>`;
    }).join("\n");
  } catch (e) { pre.textContent = "(diff unavailable)"; }
  // findings beside it (from last run, if any)
  if (patch.last && patch.last.result_dir) {
    try {
      const r = await api("/api/report?dir=" + encodeURIComponent(patch.last.result_dir));
      findingsCol.innerHTML = `<h4>Findings from the last run</h4>` + ((r.findings || []).map(f =>
        `<div class="finding"><div class="fhead">${tagForStatus(f.status)}<code>${esc(f.signature)}</code>
         <span class="small muted">${esc((f.relation || {}).relation || "")}</span></div></div>`).join("") || `<p class="muted small">no findings</p>`);
    } catch (e) {}
  } else findingsCol.innerHTML = `<p class="muted small">Run validation to see the findings beside the diff.</p>`;
}

function tagForStatus(s) {
  const m = { FIXED: "pass", INCOMPLETE_FIX: "vuln", NEW_ISSUE: "vuln", FUNCTIONAL_REGRESSION: "reg", INCONCLUSIVE: "incon" };
  return `<span class="tag ${m[s] || "incon"}">${esc(s)}</span>`;
}

// ---------- report rendering (blocks) ----------
async function showReport(container, dir, project) {
  let r; try { r = await api("/api/report?dir=" + encodeURIComponent(dir)); } catch (e) { container.innerHTML = `<p class="flag-on">${esc(e.message)}</p>`; return; }
  container.innerHTML = "";
  const summary = el("div", "report-summary", `<div><span>Verdict</span>${tagHTML(r.exit_code)}<small>Exit ${esc(r.exit_code)} · ${esc(r.exit_label)}</small></div>
    <div><span>Security findings</span><strong>${(r.findings || []).length}</strong></div>
    <div><span>Test executions</span><strong>${(r.test_runs || []).length}</strong></div>
    <div><span>Functional checks</span><strong>${(r.functional || []).length}</strong></div>`);
  container.appendChild(summary);
  const exportButton = mkBtn("Download JSON", "ghost", "Save the complete machine-readable report", () => {
    const url = URL.createObjectURL(new Blob([JSON.stringify(r, null, 2)], { type: "application/json" }));
    const a = el("a"); a.href = url; a.download = `${r.target || "pvt"}-report.json`; a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  });
  container.appendChild(el("div", "report-actions"));
  container.lastChild.appendChild(exportButton);

  const statuses = el("div", "block"); statuses.innerHTML = "<h4>Finding statuses</h4>";
  if (!(r.statuses || []).length) statuses.innerHTML += '<p class="muted small">No individual statuses recorded.</p>';
  (r.statuses || []).forEach(s => statuses.appendChild(el("div", "status-row", `${tagForStatus(s.status)}
    <span><b>${esc(s.input_id || s.signature || "Overall")}</b><small>${esc(s.detail)}</small></span>`)));
  container.appendChild(statuses);

  // Findings
  const fb = el("div", "block"); fb.innerHTML = `<h4>Findings</h4>`;
  if (!(r.findings || []).length) fb.innerHTML += `<p class="muted small">No confirmed security findings.</p>`;
  (r.findings || []).forEach(f => fb.appendChild(renderFinding(f, r, dir, project)));
  container.appendChild(fb);

  // Functional
  const funcB = el("div", "block"); funcB.innerHTML = `<h4>Functional / boundary / invalid</h4>`;
  const ft = el("table"); ft.innerHTML = `<tr><th>test</th><th>kind</th><th>build</th><th>base</th><th>patched</th><th>result</th></tr>`;
  for (const test of r.functional || []) {
    for (const [profile, result] of Object.entries(test.profiles || {release: test})) {
      let label = result.base_pass && result.patched_pass ? "ok" : "fail";
      if (result.complete === false) label = tagForStatus("INCONCLUSIVE");
      if (result.is_regression) label = tagForStatus("FUNCTIONAL_REGRESSION");
      ft.innerHTML += `<tr><td>${esc(test.id)}</td><td>${esc(test.kind)}</td><td>${esc(profile)}</td>
        <td>${result.base_pass ? "pass" : "fail"}</td><td>${result.patched_pass ? "pass" : "fail"}</td>
        <td>${label}</td></tr>`;
    }
  }
  funcB.appendChild(ft); container.appendChild(funcB);
  for (const test of r.functional || []) {
    const profiles = Object.entries(test.profiles || {});
    if (!profiles.some(([, result]) => result.runs)) continue;
    const details = el("details", "run-detail");
    details.innerHTML = `<summary><b>${esc(test.id)}</b><span class="chip">${esc(test.kind)}</span><span>View observed outputs</span></summary>`;
    const table = el("table");
    table.innerHTML = '<tr><th>Build</th><th>Version</th><th>Run</th><th>Termination</th><th>stdout</th><th>stderr</th></tr>';
    for (const [profile, result] of profiles) {
      for (const version of ["base", "patched"]) {
        (result.runs?.[version] || []).forEach((run, index) => {
          table.innerHTML += `<tr><td>${esc(profile)}</td><td>${version}</td><td>${index + 1}</td>
            <td>${esc(run.termination)}</td><td><pre class="cell-output">${esc(run.stdout)}</pre></td>
            <td><pre class="cell-output">${esc(run.stderr)}</pre></td></tr>`;
        });
      }
    }
    details.appendChild(el("div", "table-scroll")); details.lastChild.appendChild(table); funcB.appendChild(details);
  }

  // Hardening
  const hb = el("div", "block"); hb.innerHTML = `<h4>Hardening (release build)</h4>`;
  const hd = r.hardening || {}; const ht = el("table"); ht.innerHTML = `<tr><th>property</th><th>base</th><th>patched</th><th>evidence (base)</th></tr>`;
  Object.keys((hd.base && hd.base.properties) || {}).forEach(k => { const bb = hd.base.properties[k], pp = ((hd.patched || {}).properties || {})[k] || {};
    ht.innerHTML += `<tr><td>${esc(k)}</td><td>${esc(bb.value)}</td><td>${esc(pp.value)}</td><td class="small muted">${esc(bb.evidence)}<br>${esc(pp.evidence)}</td></tr>`; });
  hb.appendChild(ht);
  if ((hd.warnings || []).length) hb.appendChild(el("p", "flag-on small", "warnings: " + hd.warnings.map(esc).join("; ")));
  hb.appendChild(el("p", "muted small", "PIE does not prove runtime ASLR; a canary symbol does not mean every function is protected."));
  container.appendChild(hb);

  // Exit-code explanation
  const xb = el("div", "block"); xb.innerHTML = `<h4>Exit code — ${tagHTML(r.exit_code)} <span class="muted small">${esc(r.exit_label)}</span></h4>`;
  const f = r.flags || {}; const order = [["build_config_error", 30], ["security_failure", 10], ["functional_regression", 20], ["inconclusive", 40]];
  const won = order.find(([k]) => f[k]);
  const kv = el("div", "kv");
  order.forEach(([k, code]) => kv.innerHTML += `<div>${k} (→ exit ${code})</div><div class="${f[k] ? "flag-on" : "flag-off"}">${f[k]}</div>`);
  kv.innerHTML += `<div><b>final</b></div><div><b>exit ${r.exit_code}</b> — ${won ? "flag <code>" + won[0] + "</code> wins by priority 30 &gt; 10 &gt; 20 &gt; 40 &gt; 0" : "no flag set → PASS"}</div>`;
  xb.appendChild(kv);
  if ((r.reasons || []).length) xb.appendChild(el("p", "muted small", "reasons: " + r.reasons.map(esc).join("; ")));
  container.appendChild(xb);

  const runs = el("div", "block"); runs.innerHTML = `<h4>Security input executions</h4>
    <p class="muted small">Each input is run on both versions in sanitized and release builds. Expand a row for termination, stdout and stderr.</p>`;
  (r.test_runs || []).forEach(t => {
    const details = el("details", "run-detail");
    const base = t.base || {}, patched = t.patched || {};
    details.innerHTML = `<summary><b>${esc(t.input_id)}</b><span class="chip">${esc(t.source)}</span>
      <span>Base ${esc(base.sanitized)}</span><span>Patched ${esc(patched.sanitized)}</span></summary>`;
    const table = el("table"); table.innerHTML = '<tr><th>Version</th><th>Build</th><th>Termination</th><th>Error type</th><th>Mechanism</th><th>stdout</th><th>stderr</th></tr>';
    for (const [version, item] of [["Base", base], ["Patched", patched]]) {
      for (const profile of ["sanitized", "release"]) {
        const run = ((item.profiles || {})[profile] || {});
        const classification = run.classification || (profile === "sanitized" ? item.classification : {}) || {};
        table.innerHTML += `<tr><td>${version}</td><td>${profile}</td><td>${esc(run.termination || item[profile])}</td>
          <td>${esc(classification.error_type || "—")}</td><td>${esc(classification.mechanism || "—")}</td>
          <td><pre class="cell-output">${esc(run.stdout || "")}</pre></td><td><pre class="cell-output">${esc(run.stderr || "")}</pre></td></tr>`;
      }
    }
    details.appendChild(el("div", "table-scroll")); details.lastChild.appendChild(table); runs.appendChild(details);
  });
  if (!(r.test_runs || []).length) runs.appendChild(el("p", "muted small", "No security executions recorded."));
  container.appendChild(runs);

  const builds = el("div", "block"); builds.innerHTML = "<h4>Build provenance</h4>";
  for (const [version, item] of Object.entries(r.builds || {})) {
    const details = el("details", "run-detail"); details.innerHTML = `<summary><b>${esc(version)}</b><code>${esc(item.commit || "unknown commit")}</code></summary>`;
    const rows = Object.entries(item.binaries || {}).map(([profile, binary]) => `<tr><td>${esc(profile)}</td>
      <td>${esc(binary.compiler)}<br><small>${esc(binary.compiler_version)}</small></td>
      <td><code>${esc(binary.sha256)}</code></td><td><code>${esc((binary.cflags || []).join(" "))}</code></td></tr>`).join("");
    details.innerHTML += `<div class="table-scroll"><table><tr><th>Build</th><th>Compiler</th><th>SHA-256</th><th>Flags</th></tr>${rows}</table></div>`;
    builds.appendChild(details);
  }
  container.appendChild(builds);
}

function renderFinding(f, report, dir, project) {
  const fr = el("div", "finding");
  const rel = f.relation || {};
  fr.appendChild(el("div", "fhead", `${tagForStatus(f.status)}
    <code>${esc(f.signature)}</code>
    <span class="chip">${esc(f.error_type)}</span><span class="chip">via ${esc(f.mechanism)}</span>
    <span class="chip">relation: ${esc(rel.relation || "?")}</span>`));
  const fb = el("div", "fbody");
  // signature frame (crash location) with changed-function highlight
  const sig = (f.signature || "").split("@"); const func = sig[1] || "?", file = sig[2] || "?";
  const hot = (rel.changed_functions || []).includes(func) || (rel.evidence || []).some(e => e.includes(func));
  fb.innerHTML = `<div class="block"><h4>Crash location</h4>
    <div class="sigframe">${esc(sig[0] || "")} in <span class="${hot ? "hot" : ""}">${esc(func)}</span> (${esc(file)})${hot ? "  ← changed function" : ""}</div>
    <div class="small muted" style="margin-top:6px">termination: ${esc(f.termination)}</div></div>
    <div class="block"><h4>Relation to the patch — ${esc(rel.relation || "?")}</h4>
    <ul class="small">${(rel.evidence || []).map(e => `<li>${esc(e)}</li>`).join("") || "<li>no evidence</li>"}</ul></div>`;
  // replays
  const rp = f.replays || {}; const rpB = el("div", "block");
  rpB.innerHTML = `<h4>Replays (${(rp.replays || []).length})</h4><div class="small">${rp.flaky ? '<span class="flag-on">FLAKY</span>' : "stable across replays"}${rp.stable_signature ? " · " + esc(rp.stable_signature) : ""}</div>`;
  fb.appendChild(rpB);
  if (f.bundle) {
    const inB = el("div", "block"); inB.innerHTML = `<h4>Input: original ${f.original_len} → minimized ${f.minimized_len} bytes</h4>`;
    const btn = el("button", "btn ghost", "show original vs minimized");
    const pre = el("pre", "code"); pre.style.display = "none";
    btn.onclick = async () => {
      pre.style.display = "block"; pre.textContent = "loading…";
      try {
        const q = `dir=${encodeURIComponent(dir)}&target=${encodeURIComponent(report.target)}&input_id=${encodeURIComponent(f.input_id)}`;
        const [o, m] = await Promise.all([api("/api/finding-input?" + q + "&which=orig"), api("/api/finding-input?" + q + "&which=min")]);
        pre.textContent = `original (${o.len} bytes):\n${o.text}\n\nminimized (${m.len} bytes):\n${m.text}`;
      } catch (e) { pre.textContent = "(bundle input unavailable: " + e.message + ")"; }
    };
    inB.append(btn, pre); fb.appendChild(inB);
  }
  fr.appendChild(fb);
  fr.querySelector(".fhead").onclick = () => fr.classList.toggle("open");
  return fr;
}

// ---------- add patch ----------
async function addPatch(project) {
  const path = prompt(`Add a patch to "${project.name}".\nEnter a path to a .diff/.patch file (relative to the repo):`, "targets/" + project.name + "/patches/");
  if (!path) return;
  try { await api("/api/add-patch", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ target_dir: project.dir, name: path.split("/").pop(), patch_path: path }) }); toast("patch added"); loadProjects(); }
  catch (e) { toast("error: " + e.message); }
}

// ---------- add project ----------
$("#apSave").onclick = async () => {
  const msg = $("#apMsg"); msg.textContent = "validating…"; msg.className = "small muted";
  try { const r = await api("/api/add-project", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name: $("#apName").value, yaml_text: $("#apYaml").value }) });
    msg.textContent = r.note || "saved"; msg.className = "small"; loadProjects();
  } catch (e) { msg.textContent = e.message; msg.className = "small flag-on"; }
};

// ---------- compare ----------
function refreshCmp() { const opts = RUNS.map((r, i) => `<option value="${esc(r.dir)}">${esc(r.label)} (${r.dir.split("/")[1]})</option>`).join(""); $("#cmpA").innerHTML = opts; $("#cmpB").innerHTML = opts; }
$("#cmpGo").onclick = async () => {
  const out = $("#cmpOut"); out.innerHTML = "loading…";
  try {
    const [a, b] = await Promise.all([api("/api/report?dir=" + encodeURIComponent($("#cmpA").value)), api("/api/report?dir=" + encodeURIComponent($("#cmpB").value))]);
    const row = (k, x, y) => `<tr><td>${esc(k)}</td><td>${x}</td><td>${y}</td></tr>`;
    const stn = r => (r.findings || []).map(f => tagForStatus(f.status)).join(" ") || "—";
    out.innerHTML = `<table><tr><th></th><th>A</th><th>B</th></tr>
      ${row("exit", tagHTML(a.exit_code), tagHTML(b.exit_code))}
      ${row("statuses", stn(a), stn(b))}
      ${row("security flag", a.flags.security_failure, b.flags.security_failure)}
      ${row("regression flag", a.flags.functional_regression, b.flags.functional_regression)}
      ${row("inconclusive flag", a.flags.inconclusive, b.flags.inconclusive)}
      ${row("hardening warnings", (a.hardening.warnings || []).length, (b.hardening.warnings || []).length)}</table>`;
  } catch (e) { out.innerHTML = `<p class="flag-on">${esc(e.message)}</p>`; }
};

// ---------- notes ----------
let NOTES = [];
async function loadNotes() { NOTES = (await api("/api/notes")).notes; drawNotes(); }
function drawNotes() { const q = ($("#noteSearch").value || "").toLowerCase(); const l = $("#noteList"); l.innerHTML = "";
  NOTES.slice().reverse().filter(n => !q || (n.text + " " + (n.ref || "")).toLowerCase().includes(q)).forEach(n => {
    l.appendChild(el("div", "note", `<div class="small muted">${esc(n.ref || n.scope)} · ${new Date((n.ts || 0) * 1000).toLocaleString()}</div><div>${esc(n.text)}</div>`)); }); }
$("#noteSearch").oninput = drawNotes;
$("#noteSave").onclick = async () => { if (!$("#noteText").value.trim()) return; await api("/api/notes", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ref: $("#noteRef").value, text: $("#noteText").value }) }); $("#noteText").value = ""; loadNotes(); toast("note saved"); };
$("#noteExport").onclick = () => { const md = "# pvt notes\n\n" + NOTES.map(n => `- **${n.ref || n.scope}** (${new Date((n.ts || 0) * 1000).toLocaleString()}): ${n.text}`).join("\n"); const b = new Blob([md], { type: "text/markdown" }); const a = el("a"); a.href = URL.createObjectURL(b); a.download = "pvt-notes.md"; a.click(); };

loadProjects();
