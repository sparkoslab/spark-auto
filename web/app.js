"use strict";
const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
const URG = {safe: "Safe to drive", soon: "Fix soon", stop: "Fix before driving"};
const MAINT_URG = {ok: ["safe", "OK"], due_soon: ["soon", "Due soon"], overdue: ["stop", "Overdue"]};
const miles = n => n == null ? "" : Number(n).toLocaleString("en-US") + " mi";
const money = n => n == null || n === "" ? "" : "$" + Number(n).toLocaleString("en-US", {minimumFractionDigits: 2, maximumFractionDigits: 2});
const day = d => { if (!d || !d.includes("-")) return d || ""; const [y, m, x] = d.slice(0, 10).split("-"); return `${+m}/${+x}/${y}`; };
const today = () => { const d = new Date(); return new Date(d - d.getTimezoneOffset() * 6e4).toISOString().slice(0, 10); };
const BUSY = ["connecting", "live"], EYEBROW = `<p class="eyebrow">Spark OS Lab · Auto</p>`;
let CAR, CODES = [], CMDS, SERIAL = false, LOG = [], AI = null, scan = {state: "idle"}, timer = null, web = null, pressing = false;
window.GARAGE_LIST = [];
let MAINT = null, LOG_FILTER = {vid: "current", type: "all", q: ""}, PENDING_RECEIPT = null;
let COPILOT = {tab: "audio", audioProfile: "rod_knock", audioRes: null, listening: false, micStream: null, audioCtx: null, analyser: null, fftRaf: 0, micPoll: 0, camStream: null, wrench: {orientation: "upside_down", left_hand: false, goal: "loosen", handle_clock: 12}, wrenchRes: null, meter: {mode: "dc_v", reading: "12.64 V", target: "battery", red_jack_actual: "V/Ω/mA", black_jack_actual: "COM"}, meterRes: null};

async function api(path, body, signal) {
  let r;
  try { r = await fetch(path, body ? {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body), signal} : {}); }
  catch { throw new Error("Can't reach Spark Auto. Check that it's still running on your computer."); }
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.error || "That didn't work.");
  return j;
}
let tt;
function toast(m) { const t = $("#toast"); t.textContent = m; t.classList.add("on"); clearTimeout(tt); tt = setTimeout(() => t.classList.remove("on"), 4500); }
const keep = {
  get(k) { try { return localStorage.getItem(CAR.id + ":" + k); } catch { return null; } },
  set(k, v) { try { v ? localStorage.setItem(CAR.id + ":" + k, v) : localStorage.removeItem(CAR.id + ":" + k); } catch { /* private mode */ } }
};

/* ---- pieces every page uses ---- */
const STAR = '<svg viewBox="0 0 24 24" class="star" aria-hidden="true"><path d="M12 2c.9 6 4 9.100 10 10-6 .9-9.100 4-10 10-.9-6-4-9.100-10-10 6-.9 9.100-4 10-10z"/></svg>';
const badge = u => URG[u] ? `<span class="badge ${esc(u)}">${URG[u]}</span>` : "";
const block = (t, h) => h ? `<div class="block"><h3>${t}</h3>${h}</div>` : "";
const askButton = (kind, id, name, text) => `<div class="btns askrow"><button class="btn spark" data-sparkask="${kind}" data-id="${esc(id)}" data-name="${esc(name)}">${STAR}${esc(text)}</button></div>`;
const tick = (k, text) => `<label class="do"><input type="checkbox" data-step="${esc(k)}" ${keep.get(k) ? "checked" : ""}><span>${esc(text)}</span></label>`;
const tight = s => `<div class="part"><div class="top"><span>${esc(s.what)}</span><b class="num">${esc(s.value)}</b></div><div class="faint">${CAR.demo ? "Demo number. Not for a real car." : esc(s.source)}</div></div>`;
const manualPages = l => (l || []).map(p => `<details><summary>${esc(p.where)}</summary><div class="steps"><p class="manual">${esc(p.text)}</p></div></details>`).join("");
const partOf = id => CAR.parts.find(p => p.id === id), jobOf = id => CAR.jobs.find(j => j.id === id), codeOf = id => CODES.find(c => c.id === id);
const partChip = id => partOf(id) ? `<button class="chip" data-show3d="part" data-id="${esc(id)}">${esc(partOf(id).name)}</button>` : "";
const jobRow = id => jobOf(id) ? `<button class="row" data-show3d="job" data-id="${esc(id)}"><span class="g"><b>${esc(jobOf(id).title)}</b></span></button>` : "";
const codeRow = (id, small) => { const e = codeOf(id); return `<button class="row" data-code="${esc(id)}"><span class="g"><span class="code">${esc(id)}</span> <b>${esc(e ? e.title : "Not in the built-in list")}</b>${small ? `<br><span class="faint">${esc(small)}</span>` : ""}</span>${e ? badge(e.urgency) : ""}</button>`; };

/* ---- moving around ---- */
let arriving = true;                                     /* each page has its own address, so Back and a refresh work */
const here = () => {
  const h = location.hash.slice(1);
  if (h === "garage") return "vehicles";
  return $$(".page").map(p => p.id).find(p => p === h) || "home";
};
function show(page) {
  if (page === "garage") page = "vehicles";
  if (page !== "copilot") stopCopilotMedia();
  $$(".page").forEach(p => p.classList.toggle("on", p.id === page));
  const navTarget = page === "car" ? "vehicles" : page;
  $$(".nav button").forEach(b => { b.classList.toggle("on", b.dataset.page === navTarget); b.toggleAttribute("aria-current", b.dataset.page === navTarget); });
  if (!arriving && page !== here()) history.pushState(null, "", "#" + page);
  scrollTo(0, 0);
}
function route() { arriving = true; go(here()); arriving = false; }
addEventListener("popstate", () => { if (CAR) route(); });
function go(page) {
  if (page === "garage") page = "vehicles";
  show(page);
  const open = {home, log, vehicles: drawVehicles, copilot: drawCopilot, scan: async () => drawScan(), lookup: () => look(""), spark: async () => { drawSpark(); drawAi(); }, car: openCar}[page];
  open().catch(e => { page === "car" ? $("#car").innerHTML = `<h1>Vehicles · 3D</h1><div class="banner warn gap">${esc(e.message)}</div><div class="btns"><button class="btn primary" data-page="vehicles">Back to Garage</button></div>` : toast(e.message); });
}
const script = src => new Promise((ok, no) => { const s = document.createElement("script"); s.src = src; s.onload = ok; s.onerror = () => { s.remove(); no(new Error("Part of the 3D page didn't load. Tap Vehicles to try again.")); }; document.head.append(s); });
async function syncGarageList() { try { const r = await api("/api/vehicles"); window.GARAGE_LIST = r.vehicles || []; return r; } catch { return {vehicles: [], current: CAR && CAR.id, folder: "vehicles/"}; } }
async function openCar() {
  if (!window.GARAGE_LIST.length) await syncGarageList();
  if (!window.Viewer) await script("/static/viewer.js");
  await Viewer.open();
  if (Viewer.refreshHeader) Viewer.refreshHeader();
}
async function in3d(kind, id) { show("car"); try { await openCar(); await Viewer[kind](id); } catch (e) { toast(e.message); } }
async function selectVehicleAndOpen3D(vid) {
  const prevUrl = CAR && CAR.url;
  const r = await api("/api/vehicles/select", {id: vid});
  if (r.start && r.start.car) {
    CAR = r.start.car;
    try { CHAT = JSON.parse(keep.get("chat") || "[]"); } catch { CHAT = []; }
    document.title = CAR.name + " · Spark Auto";
  }
  await syncGarageList();
  if (window.Viewer && prevUrl !== CAR.url) Viewer.resetCar();
  show("car");
  await openCar();
  if (window.Viewer && Viewer.refreshHeader) Viewer.refreshHeader();
}

/* ---- home ---- */
async function home() {
  const [l, mine, maint, g] = await Promise.all([api("/api/log"), api("/api/my-codes"), api("/api/maintenance").catch(() => null), syncGarageList()]);
  LOG = l.entries; MAINT = maint;
  const odo = (CAR.profile && CAR.profile.mileage) || (LOG.filter(e => e.miles).sort((a, b) => b.miles - a.miles)[0] || {}).miles, last = LOG[0];
  const dueNow = maint ? (maint.counts.overdue + maint.counts.due_soon) : 0;
  const topMaint = maint ? maint.items.filter(x => x.status !== "ok").slice(0, 3) : [];
  $("#home").innerHTML = `${EYEBROW}<h1>${esc(CAR.name)}</h1><p class="sub">${esc([CAR.about, odo && miles(odo), g.vehicles.length > 1 ? `${g.vehicles.length} vehicles in garage` : ""].filter(Boolean).join(" · "))}</p>
  ${CAR.demo ? `<div class="banner demo"><b>This is the demo garage.</b> Sample vehicles and simulated numbers — switch vehicles or add your own in <button class="link" data-page="vehicles">Vehicles</button>.</div>` : ""}
  <div class="btns hero"><button class="btn primary" data-page="vehicles">Vehicles &amp; 3D (${g.vehicles.length || 1})</button><button class="btn spark" data-page="spark">${STAR}Ask Spark</button><button class="btn" data-page="copilot">Mic &amp; Cam Co-Pilot</button><button class="btn" data-page="scan">Scan OBD-II</button><button class="btn" data-page="log">Maintenance &amp; Vault${dueNow ? ` (${dueNow})` : ""}</button></div>
  <div class="card"><h2>What's it doing?</h2><form class="search" data-form="look"><input name="q" aria-label="Code or problem" placeholder="P0441, or brake pads" autocomplete="off"><button class="btn primary">Find</button></form>
  <div class="chips">${["Check engine light is on", "Shaking at idle", "Squealing brakes", "Won't start", "Gas smell"].map(c => `<button class="chip" data-say="${c}">${c}</button>`).join("")}</div></div>
  ${maint ? `<div class="card"><div class="head"><h2>Maintenance &amp; Oil Alerts</h2>${maint.counts.overdue ? `<span class="badge stop">${maint.counts.overdue} overdue</span>` : ""}${maint.counts.due_soon ? `<span class="badge soon">${maint.counts.due_soon} due soon</span>` : (!maint.counts.overdue ? `<span class="badge safe">All up to date</span>` : "")}</div>
  <p class="dim">Active oil spec: <b>${esc(maint.oil_spec.label)}</b>${maint.oil_spec.severe_multiplier < 0.99 ? ` · Severe-duty ${maint.oil_spec.severe_multiplier}x` : ""} · Odometer: <b class="num">${miles(maint.mileage)}</b></p>
  ${topMaint.length ? topMaint.map(it => `<div class="row"><span class="g"><b>${esc(it.name)}</b><br><span class="faint">${it.miles_remaining <= 0 ? `Overdue by ${miles(Math.abs(it.miles_remaining))}` : `Due in ${miles(it.miles_remaining)}`} (target ${miles(it.next_due_miles)} · est. ${day(it.next_due_date)})</span></span><span class="badge ${MAINT_URG[it.status][0]}">${MAINT_URG[it.status][1]}</span></div>`).join("") : `<p class="good gap">No overdue services right now.</p>`}
  <div class="btns gap"><button class="btn" data-page="log">Adjust oil interval &amp; receipts</button></div></div>` : ""}
  <div class="cols"><div class="card"><h2>Last scan</h2>${mine.scanned ? (mine.demo ? `<p class="faint">Demo scan</p>` : mine.when ? `<p class="faint">${day(mine.when.slice(0, 10))}</p>` : "") + (mine.codes.map(c => codeRow(c.code, c.kinds.join(", "))).join("") || `<p class="good">No codes.</p>`) : `<p class="dim">No scans yet.</p><div class="btns gap"><button class="btn" data-scan="demo">Try the demo scan</button></div>`}</div>
  <div class="card"><h2>Latest in the log</h2>${last ? `<p class="dim">${day(last.date)}${last.miles ? " · " + miles(last.miles) : ""}</p><p><b>${esc(last.title)}</b></p><p class="dim">${esc(last.notes)}</p>` : `<p class="dim">Nothing logged yet.</p>`}</div></div>`;
}

/* ---- Vehicles Garage -> 3D Page ---- */
let gt = null;
async function drawVehicles(fresh) {
  clearTimeout(gt);
  const [g] = await Promise.all([syncGarageList(), drawAi(fresh)]);
  if (!$("#vehicles").classList.contains("on")) return;
  const list = g.vehicles || [];
  const reading = r => `Reading ${esc(r.file || "the manual")}${r.pages ? `, page ${r.page} of ${r.pages}` : ""}…`;
  const manual = m => !m ? "" : (m.reading ? `<p class="watch">${reading(m.reading)}</p>` : "") + ((m.files || []).map(f => `<div class="row"><span class="g">${esc(f.name)}${f.problem ? `<br><span class="watch small">${esc(f.problem)}</span>` : ""}</span><span class="faint">${f.pages ? `${f.pages} pages` : f.pieces ? `${f.pieces} sections` : ""}</span></div>`).join(""));

  const card = v => {
    const active = v.id === g.current;
    const al = v.alerts || {overdue: 0, due_soon: 0, ok: 0};
    const specLine = [v.year, v.make, v.model_name, v.trim, v.engine].filter(Boolean).join(" · ");
    const idLine = [v.vin ? `VIN ${v.vin}` : "", v.plate ? `Plate ${v.plate}` : ""].filter(Boolean).join(" · ");
    const oilTxt = v.oil_spec ? `${v.oil_spec.brand} (${(v.oil_spec.interval_miles || 5000).toLocaleString("en-US")} mi${v.oil_spec.severe_multiplier < 0.99 ? ` × ${v.oil_spec.severe_multiplier}` : ""})` : "Factory 5,000 mi";
    return `<article class="vcard ${active ? "active" : ""}" data-vehicle="${esc(v.id)}">
      <div class="vcard-head"><div><h2>${esc(v.name)}</h2>${specLine ? `<p class="faint">${esc(specLine)}</p>` : ""}</div>${active ? `<span class="badge safe">Active</span>` : ""}</div>
      ${idLine ? `<div class="vspecs"><span class="code">${esc(idLine)}</span></div>` : ""}
      ${v.error ? `<div class="banner warn">${esc(v.error)}</div>` : ""}
      <div class="vstats">
        <div class="vstat"><b>${v.mileage ? Number(v.mileage).toLocaleString("en-US") + " mi" : "—"}</b><span>Odometer</span></div>
        <div class="vstat"><b class="${al.overdue ? "bad" : al.due_soon ? "watch" : "good"}">${al.overdue ? `${al.overdue} overdue` : al.due_soon ? `${al.due_soon} soon` : "Up to date"}</b><span>Maintenance</span></div>
        <div class="vstat"><b>${v.log_count || 0} / ${v.receipt_count || 0}</b><span>Logs / Receipts</span></div>
      </div>
      <p class="small dim">Oil spec: <b>${esc(oilTxt)}</b> · ${v.model ? `${v.parts} parts in 3D` : "No 3D model yet"}</p>
      <div class="btns" style="margin-top:auto">
        <button class="btn primary" data-opencar="${esc(v.id)}">${active ? "Open 3D View →" : "Select & Open 3D →"}</button>
        <button class="btn" data-openlog="${esc(v.id)}">Log &amp; Alerts</button>
      </div>
      ${manual(v.manual) ? `<details><summary>Manual files</summary><div class="steps">${manual(v.manual)}</div></details>` : ""}
    </article>`;
  };

  $("#vehicles").innerHTML = `${EYEBROW}<h1>Vehicles Garage</h1><p class="sub">Tap any vehicle to jump straight into its interactive 3D view, or add another vehicle below.</p>
  <div class="vgrid">${list.map(card).join("")}</div>
  <details id="addVehicleBox"><summary>+ Add a Vehicle to Garage</summary>
    <form class="steps" data-form="vehicle">
      <div class="cols3">
        <label class="field"><span>Year</span><input name="year" inputmode="numeric" placeholder="2022" required></label>
        <label class="field"><span>Make</span><input name="make" placeholder="Ford" required></label>
        <label class="field"><span>Model</span><input name="model" placeholder="F-150" required></label>
      </div>
      <div class="cols3">
        <label class="field"><span>Trim</span><input name="trim" placeholder="XLT 4x4"></label>
        <label class="field"><span>Engine</span><input name="engine" placeholder="3.5L EcoBoost V6"></label>
        <label class="field"><span>Current Mileage</span><input name="mileage" inputmode="numeric" placeholder="45200"></label>
      </div>
      <div class="cols3">
        <label class="field"><span>VIN (optional)</span><input name="vin" autocapitalize="characters" maxlength="17" placeholder="1FTFW1E8..."></label>
        <label class="field"><span>License Plate</span><input name="plate" autocapitalize="characters" placeholder="ABC-1234"></label>
        <label class="field"><span>Aftermarket Oil Spec</span><select name="oil_preset">
          <option value="factory_conv">Factory Conventional (5,000 mi)</option>
          <option value="factory_syn">Factory Full Synthetic (7,500 mi)</option>
          <option value="mobil1_ep">Mobil 1 Extended (10,000 mi)</option>
          <option value="pennzoil_up">Pennzoil Ultra Platinum (10,000 mi)</option>
          <option value="amsoil_xl">Amsoil XL (12,000 mi)</option>
          <option value="amsoil_sig">Amsoil Signature Series (15,000 mi)</option>
        </select></label>
      </div>
      ${(g.folders || []).length ? `<label class="field"><span>3D Model / Manual Folder (optional)</span><select name="folder_id"><option value="">None yet (profile, maintenance &amp; receipts only)</option>${(g.folders || []).map(f => `<option value="${esc(f)}">${esc(f)}</option>`).join("")}</select></label>` : ""}
      <div class="btns"><button class="btn primary">Save &amp; Open in 3D</button></div>
    </form>
  </details>
  <details class="gap"><summary>Local 3D Folders &amp; Local AI Model</summary>
    <div class="steps">
      <p class="dim">Drop a 3D <span class="code">.glb</span> file and repair manual (<span class="code">.pdf</span>, <span class="code">.md</span>, <span class="code">.txt</span>) into <span class="code path">${esc(g.folder)}</span> then tap Check again.</p>
      <div class="btns gap"><button class="btn" data-recheck>Check again</button></div>
      <div class="block" data-ai><h3>AI model</h3>${AI && AI.ready ? `<p>Connected to <b>${esc(AI.name)}</b>.</p>${AI.fixed || AI.models.length < 2 ? `<p class="dim">Model: ${esc(AI.model)}</p>` : `<label class="field gap"><span>Model</span><select id="model">${AI.models.map(m => `<option ${m === AI.model ? "selected" : ""}>${esc(m)}</option>`).join("")}</select></label>`}` : `<p class="dim">${AI && AI.off ? "Turned off." : "None found."} The built-in guide answers from this car's notes and manual.</p><p class="faint gap">Start Ollama, LM Studio, llama.cpp or any OpenAI-compatible server locally, then press Check again. Set SPARK_AUTO_VLM_URL for local camera frame checks.</p>`}</div>
    </div>
  </details>`;
  if (list.some(c => c.manual && c.manual.reading)) gt = setTimeout(() => drawVehicles().catch(() => {}), 1000);
}

/* ---- Co-Pilot: Mic Acoustic Listener + Camera Wrench & Multimeter Coach ---- */
const AUDIO_PROFILES = [
  ["rod_knock", "Rod Knock"],
  ["belt_squeal", "Belt Squeal"],
  ["bearing_hum", "Bearing Hum"],
  ["misfire_cadence", "Misfire Cadence"],
  ["vacuum_hiss", "Vacuum Hiss"],
  ["brake_grind", "Brake Grind"],
  ["healthy_idle", "Healthy Idle"],
];
function stopCopilotMedia() {
  COPILOT.listening = false;
  if (COPILOT.fftRaf) { cancelAnimationFrame(COPILOT.fftRaf); COPILOT.fftRaf = 0; }
  if (COPILOT.micPoll) { clearInterval(COPILOT.micPoll); COPILOT.micPoll = 0; }
  if (COPILOT.micStream) { COPILOT.micStream.getTracks().forEach(t => t.stop()); COPILOT.micStream = null; }
  if (COPILOT.audioCtx) { COPILOT.audioCtx.close().catch(() => {}); COPILOT.audioCtx = null; COPILOT.analyser = null; }
  if (COPILOT.camStream) { COPILOT.camStream.getTracks().forEach(t => t.stop()); COPILOT.camStream = null; }
}
async function drawCopilot() {
  const c = COPILOT;
  if (c.tab === "audio" && !c.audioRes) c.audioRes = await api("/api/audio/analyze", {profile: c.audioProfile, rpm: 750});
  if (c.tab === "wrench" && !c.wrenchRes) c.wrenchRes = await api("/api/copilot/wrench", c.wrench);
  if (c.tab === "meter" && !c.meterRes) c.meterRes = await api("/api/copilot/multimeter", c.meter);
  const sub = `<div class="subtabs" role="tablist">
    <button class="btn ${c.tab === "audio" ? "primary" : ""}" data-cotab="audio">Mic Listen (FFT)</button>
    <button class="btn ${c.tab === "wrench" ? "primary" : ""}" data-cotab="wrench">Wrench Direction</button>
    <button class="btn ${c.tab === "meter" ? "primary" : ""}" data-cotab="meter">Multimeter Coach</button>
  </div>`;
  let body = "";
  if (c.tab === "audio") body = renderAudioPanel();
  else if (c.tab === "wrench") body = renderWrenchPanel();
  else body = renderMeterPanel();
  $("#copilot").innerHTML = `${EYEBROW}<h1>Mechanic Co-Pilot</h1><p class="sub">100% local acoustic FFT listener, bolt-direction HUD, and multimeter probe coach. Zero cloud upload.</p>${sub}${body}`;
  if (c.tab === "audio") startFftCanvasLoop();
  if ((c.tab === "wrench" || c.tab === "meter") && c.camStream) {
    const v = $("#hudVideo");
    if (v) { v.srcObject = c.camStream; v.play().catch(() => {}); $("#hudStage").classList.add("live"); }
  }
}

function renderAudioPanel() {
  const r = COPILOT.audioRes || {}, top = r.top || {};
  const matches = (r.matches || []).slice(0, 7);
  return `<div class="card">
    <div class="head"><h2>Mic Acoustic Issue Listener</h2><span class="badge ${COPILOT.listening ? "safe" : "soon"}">${COPILOT.listening ? "Live Mic Active" : (r.simulated ? "Simulated FFT Profile" : "Ready")}</span></div>
    <p class="dim">Listens locally via browser WebAudio FFT + spectral/cadence classifier for rod knock, belt squeal, bearing hum, misfire cadence, vacuum hiss, and brake grind.</p>
    <div class="btns gap">
      <button class="btn primary" data-mic="${COPILOT.listening ? "stop" : "start"}">${COPILOT.listening ? "Stop Mic" : "Start Live Mic"}</button>
    </div>
    <div class="block"><h3>Test Live Simulated FFT Sound Profiles</h3>
      <div class="chips">${AUDIO_PROFILES.map(([id, label]) => `<button class="chip ${!COPILOT.listening && COPILOT.audioProfile === id ? "lit" : ""}" data-simprof="${id}">${label}</button>`).join("")}</div>
    </div>
    <div class="fftbox">
      <canvas id="fftCanvas" width="760" height="190" aria-label="Live acoustic FFT spectrum"></canvas>
      <div class="fftmeta">
        <span>Peak: <b class="num">${r.dominant_hz ?? "—"} Hz</b></span>
        <span>Cadence: <b class="num">${r.cadence_hz ?? 0} Hz</b></span>
        <span>Crest: <b class="num">${r.crest_factor ?? "—"}x</b></span>
        <span>Jitter: <b class="num">${r.cadence_jitter ?? 0}</b></span>
      </div>
    </div>
    ${top.name ? `<div class="banner ${top.urgency === "stop" ? "warn" : ""}">
      <div class="head"><b>${esc(top.name)}</b><span class="badge ${esc(top.urgency)}">${top.confidence}% match</span></div>
      <p class="dim">${esc(top.summary)}</p>
      <ol class="nums gap">${(top.check_first || []).map(x => `<li>${esc(x)}</li>`).join("")}</ol>
      <div class="btns gap">
        ${top.part_hint && partOf(top.part_hint) ? `<button class="btn primary" data-show3d="part" data-id="${esc(top.part_hint)}">Show ${esc(partOf(top.part_hint).name)} in 3D</button>` : ""}
        <button class="btn spark" data-say="${esc(`I heard a ${top.name.toLowerCase()} around ${r.dominant_hz} Hz. What should I check first?`)}">${STAR}Ask Spark about this noise</button>
      </div>
    </div>` : ""}
    <div class="block"><h3>All Acoustic Signatures</h3>
      ${matches.map(m => `<div class="meterbar"><div class="meterbar-top"><span>${esc(m.name)}</span><b class="num">${m.confidence}%</b></div><div class="meterbar-track"><div class="meterbar-fill ${esc(m.urgency)}" style="width:${Math.max(2, Math.min(100, m.confidence))}%"></div></div></div>`).join("")}
    </div>
    <p class="faint gap">${esc(r.disclaimer || "100% local on your device — zero audio is uploaded anywhere. Acoustic screening is a starting clue, not a certified mechanic inspection.")}</p>
  </div>`;
}

function startFftCanvasLoop() {
  if (COPILOT.fftRaf) cancelAnimationFrame(COPILOT.fftRaf);
  const draw = ts => {
    const cv = $("#fftCanvas");
    if (!cv || !$("#copilot").classList.contains("on") || COPILOT.tab !== "audio") return;
    const ctx = cv.getContext("2d"), W = cv.width, H = cv.height;
    ctx.fillStyle = "#03080d"; ctx.fillRect(0, 0, W, H);
    // Frequency band overlays
    const bands = [[80, 450, "rgba(80,215,255,0.08)", "Knock/Hum", 15], [1200, 4200, "rgba(255,176,46,0.08)", "Grind/Squeal", 29], [4500, 11000, "rgba(255,106,90,0.08)", "Vacuum Hiss", 15]];
    const nyq = 12000;
    ctx.font = "600 11px system-ui, sans-serif";
    for (const [lo, hi, col, lbl, ly] of bands) {
      const x0 = (lo / nyq) * W, x1 = (hi / nyq) * W;
      ctx.fillStyle = col; ctx.fillRect(x0, 0, x1 - x0, H);
      ctx.fillStyle = "rgba(214,224,240,0.65)"; ctx.fillText(lbl, x0 + 6, ly);
    }
    let bins = null;
    if (COPILOT.listening && COPILOT.analyser) {
      const arr = new Float32Array(COPILOT.analyser.frequencyBinCount);
      COPILOT.analyser.getFloatFrequencyData(arr);
      bins = Array.from(arr.slice(0, 256));
    } else if (COPILOT.audioRes && COPILOT.audioRes.spectrum_db) {
      const base = COPILOT.audioRes.spectrum_db, t = (ts || 0) / 1000;
      const pulse = COPILOT.audioProfile === "rod_knock" ? 6 * Math.pow(Math.max(0, Math.sin(t * 22)), 6) : COPILOT.audioProfile === "misfire_cadence" ? 5 * Math.sin(t * 14 + Math.sin(t * 3.7)) : 0;
      bins = base.map((v, i) => v + Math.sin(t * 7 + i * 0.45) * 1.4 + (i < 16 ? pulse : 0));
    }
    if (bins && bins.length) {
      ctx.beginPath();
      for (let i = 0; i < bins.length; i++) {
        const x = (i / (bins.length - 1)) * W;
        const norm = Math.max(0, Math.min(1, (bins[i] + 92) / 86));
        const y = H - 20 - norm * (H - 36);
        i === 0 ? ctx.moveTo(x, y) : ctx.lineTo(x, y);
      }
      ctx.strokeStyle = "#50d7ff"; ctx.lineWidth = 2.2; ctx.stroke();
      ctx.lineTo(W, H - 20); ctx.lineTo(0, H - 20); ctx.closePath();
      ctx.fillStyle = "rgba(80,215,255,0.16)"; ctx.fill();
    }
    ctx.fillStyle = "rgba(214,224,240,0.45)";
    ["0 Hz", "2 kHz", "4 kHz", "6 kHz", "8 kHz", "10 kHz", "12 kHz"].forEach((lbl, i) => ctx.fillText(lbl, Math.min(W - 42, i * (W / 6) + 4), H - 5));
    COPILOT.fftRaf = requestAnimationFrame(draw);
  };
  COPILOT.fftRaf = requestAnimationFrame(draw);
}

async function toggleMic(mode) {
  if (mode === "stop") { stopCopilotMedia(); return drawCopilot(); }
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) return toast("Microphone access requires HTTPS or localhost.");
  try {
    const stream = await navigator.mediaDevices.getUserMedia({audio: {echoCancellation: false, noiseSuppression: false, autoGainControl: false}});
    const Ctx = window.AudioContext || window.webkitAudioContext;
    const ctx = new Ctx(), src = ctx.createMediaStreamSource(stream), analyser = ctx.createAnalyser();
    analyser.fftSize = 2048; analyser.smoothingTimeConstant = 0.55;
    src.connect(analyser);
    COPILOT.micStream = stream; COPILOT.audioCtx = ctx; COPILOT.analyser = analyser; COPILOT.listening = true;
    await drawCopilot();
    const td = new Float32Array(analyser.fftSize), fd = new Float32Array(analyser.frequencyBinCount);
    COPILOT.micPoll = setInterval(async () => {
      if (!COPILOT.listening || !COPILOT.analyser) return;
      analyser.getFloatFrequencyData(fd); analyser.getFloatTimeDomainData(td);
      let sq = 0, pk = 0;
      for (let i = 0; i < td.length; i++) { const a = Math.abs(td[i]); sq += td[i] * td[i]; if (a > pk) pk = a; }
      const rms = Math.sqrt(sq / td.length), crest = rms > 1e-5 ? +(pk / rms).toFixed(2) : 1.5;
      try {
        COPILOT.audioRes = await api("/api/audio/analyze", {spectrum_db: Array.from(fd.slice(0, 512)).map(v => Math.max(-95, +v.toFixed(1))), sample_rate: ctx.sampleRate, crest_factor: crest});
        if ($("#copilot").classList.contains("on") && COPILOT.tab === "audio") await drawCopilot();
      } catch { /* keep listening */ }
    }, 1100);
  } catch (e) { toast("Couldn't open microphone: " + (e.message || e)); }
}

function renderWrenchPanel() {
  const w = COPILOT.wrench, r = COPILOT.wrenchRes || {};
  const cw = r.active_dir === "CW", color = w.goal === "loosen" ? "#50d7ff" : "#ffd27a";
  const handleY = w.handle_clock === 6 ? 198 : 42;
  const pullRight = (w.handle_clock === 12 && cw) || (w.handle_clock === 6 && !cw);
  const arrowPath = cw ? "M 64 78 A 56 56 0 1 1 174 148" : "M 176 78 A 56 56 0 1 0 66 148";
  const arrowTip = cw ? "162,138 176,154 182,132" : "78,138 64,154 58,132";
  const oris = [["facing", "Facing You"], ["upside_down", "Upside-Down"], ["rear_facing", "Rear-Facing"], ["under_rear", "Under + Rear"]];
  return `<div class="card">
    <div class="head"><h2>Nut &amp; Bolt Direction Checker</h2>${w.left_hand ? `<span class="badge stop">LEFT-HAND THREAD</span>` : `<span class="badge safe">Standard RH Thread</span>`}</div>
    <p class="dim">Never accidentally tighten a stuck bolt while working upside-down or reaching behind a bracket.</p>
    <div class="block"><h3>1. Bolt orientation from your eyes</h3>
      <div class="chips">${oris.map(([id, lbl]) => `<button class="chip ${w.orientation === id ? "lit" : ""}" data-wori="${id}">${lbl}</button>`).join("")}</div>
    </div>
    <div class="cols gap">
      <div><h3 class="small dim" style="margin-bottom:6px">2. Goal &amp; Thread</h3>
        <div class="chips">
          <button class="chip ${w.goal === "loosen" ? "lit" : ""}" data-wgoal="loosen">LOOSEN</button>
          <button class="chip ${w.goal === "tighten" ? "lit" : ""}" data-wgoal="tighten">TIGHTEN</button>
          <button class="chip ${w.left_hand ? "lit" : ""}" data-wlh="toggle">${w.left_hand ? "Left-Hand: ON" : "Left-Hand Thread"}</button>
        </div>
      </div>
      <div><h3 class="small dim" style="margin-bottom:6px">3. Wrench handle points</h3>
        <div class="chips">
          <button class="chip ${w.handle_clock === 12 ? "lit" : ""}" data-wclk="12">12 o'clock (Up)</button>
          <button class="chip ${w.handle_clock === 6 ? "lit" : ""}" data-wclk="6">6 o'clock (Down)</button>
        </div>
      </div>
    </div>
    <div class="hudstage ${COPILOT.camStream ? "live" : ""}" id="hudStage">
      <video id="hudVideo" class="hudvideo" autoplay playsinline muted></video>
      <div class="hudoverlay">
        <svg class="wrenchsvg" viewBox="0 0 240 240" aria-label="Bolt rotation direction">
          <circle cx="120" cy="120" r="92" fill="rgba(4,14,24,0.68)" stroke="rgba(150,226,255,0.28)" stroke-width="2"/>
          <line x1="120" y1="120" x2="120" y2="${handleY}" stroke="#d7f5ff" stroke-width="14" stroke-linecap="round"/>
          <polygon points="120,84 151,102 151,138 120,156 89,138 89,102" fill="#172838" stroke="${color}" stroke-width="3.5"/>
          <circle cx="120" cy="120" r="14" fill="none" stroke="rgba(215,245,255,0.45)" stroke-width="2"/>
          <path d="${arrowPath}" fill="none" stroke="${color}" stroke-width="7" stroke-linecap="round"/>
          <polygon points="${arrowTip}" fill="${color}"/>
          <text x="120" y="${w.handle_clock === 6 ? 228 : 26}" text-anchor="middle" fill="${color}" font-size="15" font-weight="700">${pullRight ? "PULL RIGHT →" : "← PULL LEFT"}</text>
        </svg>
        <div class="cuebig">${esc(r.pull_cue || "")}</div>
        <p class="small dim">Loosen: <b>${esc(r.loosen_dir || "CCW")}</b> · Tighten: <b>${esc(r.tighten_dir || "CW")}</b></p>
      </div>
    </div>
    ${(r.warnings || []).map(x => `<div class="banner warn">${esc(x)}</div>`).join("")}
    <div class="btns">
      <button class="btn primary" data-cam="${COPILOT.camStream ? "stop" : "start"}">${COPILOT.camStream ? "Stop Camera HUD" : "Start Live Camera HUD"}</button>
      <button class="btn" data-vlmcheck="wrench">Check Frame (Local VLM Hook)</button>
    </div>
    ${r.vlm && r.vlm.status !== "no_frame" ? `<div class="banner gap"><b>Local VLM Hook:</b> ${esc(r.vlm.message)}</div>` : ""}
    <p class="faint gap">${esc(r.local_note || "")}</p>
  </div>`;
}

function renderMeterPanel() {
  const m = COPILOT.meter, r = COPILOT.meterRes || {};
  const modes = [["dc_v", "DC Volts"], ["ohms", "Ohms (Ω)"], ["continuity", "Continuity"], ["amps", "DC Amps (10A)"]];
  const need10A = r.expected_red_jack === "10A";
  const actual10A = (m.red_jack_actual || r.expected_red_jack) === "10A";
  const redX = actual10A ? 76 : 214, redStroke = r.probes_ok ? "#ff6a5a" : "#ffb02e";
  const lcdTxt = m.reading || "0.00";
  return `<div class="card">
    <div class="head"><h2>Multimeter Reader &amp; Probe Coach</h2><span class="badge ${r.probes_ok ? "safe" : "stop"}">${r.probes_ok ? "Probes Verified" : "Fix Probe Jack!"}</span></div>
    <p class="dim">Verify exact red/black jack placement and test points BEFORE touching leads, then read the LCD verdict.</p>
    <div class="chips gap">${modes.map(([id, lbl]) => `<button class="chip ${m.mode === id ? "lit" : ""}" data-mmode="${id}">${lbl}</button>`).join("")}</div>
    <div class="hudstage ${COPILOT.camStream ? "live" : ""}" id="hudStage">
      <video id="hudVideo" class="hudvideo" autoplay playsinline muted></video>
      <div class="hudoverlay">
        <svg class="metersvg" viewBox="0 0 320 220" aria-label="Multimeter jack diagram">
          <rect x="16" y="8" width="288" height="204" rx="22" fill="#0d1822" stroke="rgba(150,226,255,0.35)" stroke-width="2.5"/>
          <rect x="44" y="24" width="232" height="52" rx="10" fill="#172d22" stroke="#7dffc0" stroke-width="1.5"/>
          <text x="160" y="59" text-anchor="middle" fill="#7dffc0" font-family="monospace" font-size="26" font-weight="700">${esc(lcdTxt)}</text>
          <text x="160" y="102" text-anchor="middle" fill="#8fdcff" font-size="12.5" font-weight="600">DIAL: ${esc(r.dial || "")}</text>
          <!-- 3 Jacks -->
          <circle cx="82" cy="156" r="18" fill="${need10A ? "rgba(255,106,90,0.28)" : "#05090d"}" stroke="${need10A ? "#ff6a5a" : "rgba(214,224,240,0.3)"}" stroke-width="${need10A ? 3.5 : 2}"/>
          <text x="82" y="189" text-anchor="middle" fill="${need10A ? "#ff6a5a" : "#9fb2c7"}" font-size="12" font-weight="700">10A</text>
          <circle cx="160" cy="156" r="18" fill="rgba(214,224,240,0.16)" stroke="#f3f6fb" stroke-width="3.5"/>
          <text x="160" y="189" text-anchor="middle" fill="#f3f6fb" font-size="12" font-weight="700">COM (BLK)</text>
          <circle cx="238" cy="156" r="18" fill="${!need10A ? "rgba(255,106,90,0.28)" : "#05090d"}" stroke="${!need10A ? "#ff6a5a" : "rgba(214,224,240,0.3)"}" stroke-width="${!need10A ? 3.5 : 2}"/>
          <text x="238" y="189" text-anchor="middle" fill="${!need10A ? "#ff6a5a" : "#9fb2c7"}" font-size="12" font-weight="700">V/Ω/mA</text>
          <!-- Active plug markers -->
          <circle cx="160" cy="156" r="8" fill="#f3f6fb"/>
          <circle cx="${actual10A ? 82 : 238}" cy="156" r="8" fill="${redStroke}"/>
        </svg>
        <div class="small dim">Required: <b>BLACK → ${esc(r.expected_black_jack || "COM")}</b> · <b class="bad">RED → ${esc(r.expected_red_jack || "V/Ω/mA")}</b></div>
      </div>
    </div>
    <div class="block"><h3>Verify your Red Probe Jack</h3>
      <div class="chips">
        <button class="chip ${!actual10A ? "lit" : ""}" data-mjack="V/Ω/mA">Red lead in V/Ω/mA</button>
        <button class="chip ${actual10A ? "lit" : ""}" data-mjack="10A">Red lead in 10A</button>
      </div>
    </div>
    ${(r.jack_warnings || []).map(x => `<div class="banner warn gap">${esc(x)}</div>`).join("")}
    <div class="probe-grid">
      <div class="probe-box red"><b class="bad">RED Probe → ${esc(r.expected_red_jack || "V/Ω/mA")}</b><p class="small dim gap">${esc((r.test_points || {}).red || "")}</p></div>
      <div class="probe-box blk"><b>BLACK Probe → ${esc(r.expected_black_jack || "COM")}</b><p class="small dim gap">${esc((r.test_points || {}).black || "")}</p></div>
    </div>
    <div class="banner"><b>Power state:</b> ${esc(r.power_state || "")}<br><span class="dim">${esc(r.connection || "")}</span></div>
    <div class="block"><h3>Reading Interpreter (or Snap LCD with Camera)</h3>
      <form class="search" data-form="meter"><input name="reading" value="${esc(m.reading)}" placeholder="12.64 V, 28.4 Ω, OL, or 0.18 A" autocomplete="off"><button class="btn primary">Interpret</button></form>
      <div class="chips">${(r.presets || []).map(p => `<button class="chip ${m.reading === p.value ? "lit" : ""}" data-mpreset="${esc(p.value)}" data-mtarget="${esc(p.target)}">${esc(p.label)}</button>`).join("")}</div>
    </div>
    <div class="banner ${r.verdict === "stop" ? "warn" : ""} gap">
      <div class="head"><b>${esc(r.headline || "")}</b>${r.verdict && r.verdict !== "info" ? `<span class="badge ${esc(r.verdict)}">${r.verdict === "safe" ? "Good" : r.verdict === "soon" ? "Check" : "Fault"}</span>` : ""}</div>
      <p class="dim">${esc(r.meaning || "")}</p>
      ${r.expected_range ? `<p class="faint gap">Expected normal range: ${esc(r.expected_range)}</p>` : ""}
    </div>
    <details class="gap" open><summary>Pre-Touch Safety Checklist</summary><div class="steps">${(r.pre_touch_checks || []).map((x, i) => tick(`meter:${m.mode}:${i}`, x)).join("")}</div></details>
    <div class="btns gap">
      <button class="btn primary" data-cam="${COPILOT.camStream ? "stop" : "start"}">${COPILOT.camStream ? "Stop Camera HUD" : "Start Live Camera HUD"}</button>
      <button class="btn" data-vlmcheck="meter">Snap LCD (Local VLM/OCR Hook)</button>
    </div>
    ${r.vlm && r.vlm.status !== "no_frame" ? `<div class="banner gap"><b>Local VLM/OCR Hook:</b> ${esc(r.vlm.message)}</div>` : ""}
    <p class="faint gap">${esc(r.local_note || "")}</p>
  </div>`;
}

async function toggleCam(mode) {
  if (mode === "stop") {
    if (COPILOT.camStream) { COPILOT.camStream.getTracks().forEach(t => t.stop()); COPILOT.camStream = null; }
    return drawCopilot();
  }
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) return toast("Camera access requires HTTPS or localhost.");
  try {
    COPILOT.camStream = await navigator.mediaDevices.getUserMedia({video: {facingMode: "environment"}});
    await drawCopilot();
  } catch (e) { toast("Couldn't open camera: " + (e.message || e)); }
}
function captureHudFrame() {
  const v = $("#hudVideo");
  if (!v || !COPILOT.camStream || !v.videoWidth) return "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=";
  const cv = document.createElement("canvas"); cv.width = 480; cv.height = Math.round(480 * v.videoHeight / v.videoWidth);
  cv.getContext("2d").drawImage(v, 0, 0, cv.width, cv.height);
  return cv.toDataURL("image/jpeg", 0.75);
}

/* ---- look up ---- */
const lookShell = q => { $("#lookup").innerHTML = `<h1>Look up</h1><p class="sub">Type a code, a part, a job or a few words from your manual.</p><form class="search" data-form="look"><input name="q" type="search" aria-label="Code, part or job" value="${esc(q)}" placeholder="P0441, or spark plug torque" autocomplete="off"><button class="btn primary">Find</button></form><div id="found"></div>`; };
const FAMILY = {0: "Fuel, air and vapor", 1: "Fuel and air", 2: "Fuel injectors", 3: "Misfire and spark", 4: "Exhaust and fuel vapor", 5: "Speed, idle and electrical", 6: "Engine computer", 7: "Transmission", 8: "Transmission"};
function browse() {
  const by = {}; CODES.forEach(c => { (by[c.id[0] === "P" ? FAMILY[c.id[2]] || "Other" : c.id[0] === "C" ? "Brakes and suspension" : c.id[0] === "B" ? "Body" : "Wiring between computers"] ||= []).push(c.id); });
  return `<h2 class="over">Trouble codes</h2>` + Object.entries(by).map(([n, l]) => `<details><summary>${n} <span class="faint">${l.length}</span></summary><div class="steps">${l.map(c => codeRow(c)).join("")}</div></details>`).join("");
}
async function look(q) {
  show("lookup"); lookShell(q);
  if (!q.trim()) { $("#found").innerHTML = browse(); return; }
  const r = await api("/api/lookup?q=" + encodeURIComponent(q));
  if (r.codes.length === 1) return code(r.codes[0].id, r.near);
  const card = (t, h) => h ? `<div class="card"><h2>${t}</h2>${h}</div>` : "";
  const h = card("Codes", [...r.codes, ...r.found].map(c => codeRow(c.id)).join("")) + card("Jobs", r.jobs.map(jobRow).join("")) + card("Parts", r.parts.length ? `<div class="chips">${r.parts.map(partChip).join("")}</div>` : "") + card(CAR.demo ? "From the demo manual" : "From your manual", manualPages(r.pages));
  $("#found").innerHTML = (h || `<div class="banner">Nothing matches that. Here are the codes Spark Auto knows.</div>${browse()}`) + `<div class="btns gap"><button class="btn spark" data-say="${esc(q)}">${STAR}Ask Spark instead</button></div>`;
}
async function code(id, near) {
  const e = await api("/api/code?id=" + encodeURIComponent(id));
  show("lookup"); lookShell(id);
  const more = near && near.length && !e.known ? block("Codes close to it", near.map(c => codeRow(c.id)).join("")) : "";
  $("#found").innerHTML = `<article class="card" data-card="${esc(e.id)}"><div class="head"><span class="code big">${esc(e.id)}</span>${badge(e.urgency)}</div>
  <h2 class="title">${esc(e.known ? e.title : "Not in the built-in list")}</h2><p class="plain">${esc(e.known ? e.meaning : `What the code itself says: ${e.area}. ${e.maker ? "The car's maker defines this one, so look for it in your own manual." : "It means the same thing on every make."}`)}</p>
  ${askButton("code", e.id, e.id, "Ask Spark about this")}
  ${block("Can I drive it?", e.drive ? `<p>${esc(e.drive)}</p>` : "")}
  ${block("Check first", e.known ? `<ol class="nums">${e.check_first.map(c => `<li>${esc(c)}</li>`).join("")}</ol>` : "")}
  ${block("See it in 3D", e.parts.length ? `<div class="chips">${e.parts.map(partChip).join("")}</div>` : "")}${block("Jobs", e.jobs.map(jobRow).join(""))}${block(CAR.demo ? "From the demo manual" : "From your manual", manualPages(e.pages))}${more}
  <div class="block btns"><button class="btn primary" data-newlog="${esc(e.id)}" data-title="${esc(e.title || "")}">Log this repair</button></div></article>`;
}

/* ---- scan ---- */
const G = [["Engine", [["rpm", "Engine speed", "rpm", 0, 6000], ["coolant_f", "Coolant", "°F", 40, 260], ["battery_v", "Battery", "V", 10, 16], ["load_pct", "Engine load", "%", 0, 100], ["speed_mph", "Speed", "mph", 0, 100], ["throttle_pct", "Throttle", "%", 0, 100]]],
  ["Fuel trim", [["stft1", "Now, bank 1", "%", -25, 25], ["ltft1", "Learned, bank 1", "%", -25, 25], ["stft2", "Now, bank 2", "%", -25, 25], ["ltft2", "Learned, bank 2", "%", -25, 25]]],
  ["Air and spark", [["maf_gs", "Air going in", "g/s", 0, 200], ["intake_f", "Intake air", "°F", 0, 200], ["timing_deg", "Timing advance", "°", -20, 60]]],
  ["Exhaust sensors", [["af1", "Front, bank 1", "λ", .7, 1.3], ["af2", "Front, bank 2", "λ", .7, 1.3], ["o2r1", "Rear, bank 1", "V", 0, 1], ["o2r2", "Rear, bank 2", "V", 0, 1]]],
  ["Gas and vapor", [["purge_pct", "Purge valve", "%", 0, 100], ["fuel_pct", "Gas in the tank", "%", 0, 100]]]];
const allCodes = c => { const all = {}; for (const [k, l] of Object.entries(c.codes)) (l || []).forEach(x => (all[x] ||= []).push(k)); return all; };
function codeList(c) {
  const rows = Object.entries(allCodes(c)).map(([x, k]) => codeRow(x, k.join(", "))).join(""), bad = Object.keys(c.errors || {}).filter(k => k !== "permanent");
  return rows + (!rows && c.codes.stored && c.codes.pending ? `<p class="good"><b>No engine codes.</b></p>` : "") + (bad.length ? `<div class="banner warn">Couldn't read the ${bad.join(" or ")} codes. Scan again before you trust this list.</div>` : "");
}
function gauge([k, label, unit, lo, hi], s) {
  const v = s.live[k], j = (s.verdicts || {})[k], share = Math.max(0, Math.min(1, (v - lo) / (hi - lo)));
  const text = k === "battery_v" ? v.toFixed(1) : /^(af|o2)/.test(k) ? v.toFixed(2) : /[ls]tft/.test(k) && v > 0 ? "+" + v : v.toLocaleString("en-US");
  const mid = lo < 0 && hi === -lo, a = mid ? Math.min(.5, share) : 0, b = mid ? Math.max(.5, share) : share, arc = 75;
  return `<div class="gauge" data-gauge="${k}"><svg class="dial" viewBox="0 0 100 86" aria-hidden="true"><circle cx="50" cy="50" r="42" pathLength="100" stroke-dasharray="${arc} 100"/>${b - a < .004 ? "" : `<circle class="on ${j ? j.level : ""}" cx="50" cy="50" r="42" pathLength="100" stroke-dasharray="${((b - a) * arc).toFixed(2)} 100" stroke-dashoffset="${(-a * arc).toFixed(2)}"/>`}</svg>
  <div class="v">${text}<small>${unit}</small></div><div class="l">${label}</div><div class="t ${j ? j.level : "faint"}">${j ? esc(j.text) : ""}</div></div>`;
}
const SCAN_ASK = "Here's my scan. What's wrong, what do I check first, and can I drive it?";
function drawScan() {
  if (pressing || !$("#scan").classList.contains("on")) return;
  const s = scan, on = BUSY.includes(s.state), m = s.scan && s.scan.monitors, fz = s.scan && s.scan.freeze, ble = !!navigator.bluetooth;
  let h = `<h1>Scan the car</h1><p class="sub">Reads only. It never clears codes or changes anything.</p>`;
  if (s.demo && s.live) h += `<div class="banner demo"><b>Demo.</b> These numbers come from a pretend car.</div>`;
  if (s.state === "error") h += `<div class="banner warn">${esc(s.message)}</div>`;
  h += `<div class="card"><h2>${s.state === "live" ? "Connected" : on ? "Connecting…" : "Scanner"}</h2>`;
  h += on ? `<div class="btns"><button class="btn" data-scan="stop">Stop</button>${s.scan && !s.demo ? `<button class="btn primary" data-savescan>Save to log</button>` : ""}</div>${s.state !== "live" && !s.demo ? `<p class="faint gap">${esc(s.message || "The first read takes about 30 seconds.")}</p>` : ""}`
    : `<p class="dim">Plug a Bluetooth ELM327 scanner in under the dash and turn the key to ON. No scanner? The demo shows what a scan looks like.</p><div class="btns gap"><button class="btn primary" data-scan="demo">Try the demo</button><button class="btn" data-scan="web" ${ble ? "" : "disabled"}>Scan with Bluetooth</button>${ble ? `<button class="btn" data-scan="any">My scanner isn't listed</button>` : ""}${SERIAL ? `<button class="btn" data-scan="cable">Scan with the cable</button>` : ""}</div>
    ${ble ? "" : `<p class="faint gap">${isSecureContext ? "This browser can't use Bluetooth. Use Chrome, Edge or Brave on a computer or Android, or the Bluefy app on an iPhone." : "Browsers only allow Bluetooth on localhost or https. Open this on the computer that runs it, or see \"On your phone\" in the README."}</p>`}`;
  h += `</div>`;
  if (s.scan) h += `<div class="card" data-codes><h2>Engine codes</h2>${codeList(s.scan)}<div class="btns gap"><button class="btn spark" data-sendscan>${STAR}Ask Spark what this means</button><button class="btn" data-mycodes>Show my codes in 3D</button>${s.scan.odometer_mi != null ? `<button class="btn" data-syncodo="${s.scan.odometer_mi}">Sync Odometer (${miles(s.scan.odometer_mi)})</button>` : ""}</div><p class="faint gap">Brake, airbag and other maker-only codes need a scanner made for that car.</p></div>`;
  if (fz) h += `<div class="card" data-freeze><h2>The moment ${esc(fz.code)} set</h2><p class="faint">Freeze frame: what the engine was doing right then.</p><div class="freeze">${fz.values.map(v => `<div class="row"><span class="g">${esc(v.name)}</span><b class="num">${v.value.toLocaleString("en-US")} ${esc(v.unit)}</b></div>`).join("")}</div></div>`;
  if (s.live) h += `<div class="card"><h2>${on ? "Live" : "Last live numbers"}</h2>${G.map(([t, l]) => { const has = l.filter(g => s.live[g[0]] != null); return has.length ? `<h3 class="dialhead">${t}</h3><div class="gauges">${has.map(g => gauge(g, s)).join("")}</div>` : ""; }).join("")}</div>`;
  if (m) h += `<div class="card"><h2>Smog check &amp; OBD-II Mileage</h2>${s.ready ? `<div class="banner" data-ready><b class="${s.ready.level}">${esc(s.ready.title)}</b><br><span class="dim">${esc(s.ready.text)}</span></div>` : ""}${m.tests.map(t => `<div class="row"><span class="g">${esc(t.name)}</span><span class="${t.complete ? "good" : "watch"}">${t.complete ? "Finished" : "Not finished yet"}</span></div>`).join("")}${s.scan.odometer_mi != null ? `<div class="row"><span class="g">Odometer (OBD-II PID 0xA6)</span><span class="num">${miles(s.scan.odometer_mi)}</span></div>` : ""}${s.scan.miles_since_clear != null ? `<div class="row"><span class="g">Miles since codes were cleared (PID 0x31)</span><span class="num">${miles(s.scan.miles_since_clear)}</span></div>` : ""}</div>`;
  $("#scan").innerHTML = h;
}
async function poll() {
  clearTimeout(timer);
  if (web) return;
  try { scan = await api("/api/scan"); } catch (e) { scan = {state: "error", message: e.message}; }
  drawScan();
  if (BUSY.includes(scan.state)) timer = setTimeout(poll, scan.state === "connecting" ? 250 : document.hidden ? 5000 : 1000);
}
async function startScan(kind) {
  if (kind === "web" || kind === "any") return webScan(kind === "any");
  if (kind === "stop" && web) { web.stop = true; return; }
  if (kind !== "stop") show("scan");
  scan = kind === "stop" ? await api("/api/scan/stop", {}) : await api("/api/scan/start", {demo: kind === "demo"});
  drawScan(); poll();
}

/* Web Bluetooth. The browser only carries text to and from the scanner; the server turns it into codes and numbers. */
const U = n => `0000${n}-0000-1000-8000-00805f9b34fb`;
const SERVICES = [U("fff0"), U("ffe0"), U("18f0"), "e7810a71-73ae-499d-8c15-faa9aef0c3f2"];
const NAMES = ["OBD", "ELM", "V-LINK", "vLink", "IOS-Vlink", "Android-Vlink", "VEEPEAK", "Veepeak", "Viecar", "Carista", "LELink", "vgate"];
const wait = (p, ms, why) => new Promise((ok, no) => { const t = setTimeout(() => no(new Error(why)), ms); p.then(v => { clearTimeout(t); ok(v); }, e => { clearTimeout(t); no(e); }); });
async function plug(dev) {
  const gone = "Couldn't connect to that scanner. Unplug it, wait 10 seconds, plug it back in and try again.";
  const gatt = await wait(dev.gatt.connect(), 15000, gone), pairs = [];
  for (const svc of await wait(gatt.getPrimaryServices(), 15000, gone)) {
    const c = await svc.getCharacteristics(), rx = c.filter(x => x.properties.notify || x.properties.indicate), tx = c.filter(x => x.properties.write || x.properties.writeWithoutResponse);
    for (const a of rx) for (const b of tx) pairs.push([a, b]);
  }
  for (const [rx, tx] of pairs) {
    let buf = "", done = null; const text = new TextDecoder();
    const heard = e => { buf += text.decode(e.target.value, {stream: true}); if (buf.includes(">") && done) { const d = done; done = null; d(buf); } };
    const say = (c, ms = 12000) => {
      buf = ""; const answer = new Promise(ok => { done = ok; }), b = new TextEncoder().encode(c + "\r");
      return wait((tx.properties.writeWithoutResponse ? tx.writeValueWithoutResponse(b) : tx.writeValueWithResponse(b)).then(() => answer), ms, "The scanner stopped answering. Move closer and try again.");
    };
    try { rx.addEventListener("characteristicvaluechanged", heard); await rx.startNotifications(); await say("ATI", 3000); return say; }
    catch { rx.removeEventListener("characteristicvaluechanged", heard); }
  }
  throw new Error("That device isn't an OBD-II scanner this page can talk to. It has to be a Bluetooth LE (4.0) ELM327.");
}
async function webScan(any) {
  if (!navigator.bluetooth) return toast("This browser can't use Bluetooth.");
  const job = {stop: false}; let dev;
  try {
    dev = await navigator.bluetooth.requestDevice(any ? {acceptAllDevices: true, optionalServices: SERVICES} : {filters: [...NAMES.map(namePrefix => ({namePrefix})), ...SERVICES.map(s => ({services: [s]}))], optionalServices: SERVICES});
    web = job; clearTimeout(timer); const step = message => { scan = {state: "connecting", message}; drawScan(); }; step("Connecting to the scanner…");
    const say = await plug(dev), batch = async (l, ms) => { const a = {}; for (const c of l) { if (job.stop) break; a[c] = await say(c, ms); } return a; };
    const start = await batch(CMDS.init); step("Waking up the car. This can take 20 seconds…");
    Object.assign(start, await batch([CMDS.wake], 30000)); step("Reading codes and live numbers…");
    const all = await batch(CMDS.full), pids = CMDS.live.filter(c => !/NO DATA/.test(all[c] || ""));
    if (job.stop) { scan = {state: "idle"}; return; }
    let r = await api("/api/decode", {answers: {...start, ...all}});
    while (!job.stop) {
      scan = {state: "live", scan: r.scan || scan.scan, ready: r.ready || scan.ready, live: r.live, verdicts: r.verdicts}; drawScan();
      await new Promise(z => setTimeout(z, 700));
      if (!job.stop) { const a = await batch(pids); if (!job.stop) r = await api("/api/decode", {answers: a}); }
    }
    scan = {...scan, state: "idle"};
  } catch (e) {
    if (e.name === "NotFoundError") toast("No scanner picked."); else scan = {...scan, state: "error", message: e.message};
  } finally {
    if (web === job) web = null;
    if (dev && dev.gatt.connected) dev.gatt.disconnect();
    drawScan();
  }
}

/* ---- Ask Spark ---- */
let CHAT = [], about = null, talking = null;
const keepChat = () => keep.set("chat", CHAT.length ? JSON.stringify(CHAT.slice(-20)) : "");
const tries = () => ["What's wrong with my car?", "Can I drive with P0441?", ...CAR.jobs.slice(0, 2).map(j => `How do I ${j.title[0].toLowerCase() + j.title.slice(1)}?`), CAR.jobs.length ? "How tight are the lug nuts?" : "What is the oil capacity?"];
function rich(t) {
  const bold = x => esc(x).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>"), out = []; let list = null;
  const end = () => { if (list) out.push(`<${list.tag}${list.tag === "ol" ? ` start="${list.n}"` : ""}>${list.items.map(i => `<li>${i}</li>`).join("")}</${list.tag}>`); list = null; };
  for (const line of t.split("\n")) {
    const u = line.match(/^\s*[-*•]\s+(.*)/), o = line.match(/^\s*(\d+)[.)]\s+(.*)/);
    if (u || o) { const tag = u ? "ul" : "ol"; if (!list || list.tag !== tag) { end(); list = {tag, n: o ? +o[1] : 1, items: []}; } list.items.push(bold(u ? u[1] : o[2])); }
    else if (line.trim()) { end(); out.push(`<p>${bold(line.replace(/^#+\s*/, ""))}</p>`); }
  }
  end(); return out.join("");
}
function turn(m, i) {
  if (m.role === "user") return `<div class="say me">${m.about ? `<span class="faint">${esc(m.about)}</span>` : ""}<p>${esc(m.text)}</p></div>`;
  const a = m.att || {}, live = talking && i === CHAT.length - 1, parts = (a.parts || []).filter(p => partOf(p.id)), jobs = (a.jobs || []).filter(j => jobOf(j.id));
  const more = live ? "" : `${parts.length ? `<div class="chips">${parts.map(p => `<button class="chip lit" data-show3d="part" data-id="${esc(p.id)}">Show in 3D: ${esc(p.name)}</button>`).join("")}</div>` : ""}
    <div class="chips">${jobs.map(j => `<button class="chip" data-show3d="job" data-id="${esc(j.id)}">Open the job: ${esc(j.title)}</button>`).join("")}${(a.codes || []).map(c => `<button class="chip" data-code="${esc(c)}"><span class="code">${esc(c)}</span></button>`).join("")}${a.log ? `<button class="chip" data-newlog="${esc(a.log.codes.join(", "))}" data-title="${esc(a.log.title)}">Log this repair</button>` : ""}</div>
    ${(a.pages || []).length ? `<p class="faint">Pages it was given: ${a.pages.map(esc).join("; ")}</p>` : ""}`;
  return `<div class="say it" data-engine="${esc(m.engine || "")}"><div class="who">${STAR}${m.engine === "guide" ? "Built-in guide" : "Spark"}${m.model ? `<span class="faint">${esc(m.model)}</span>` : ""}</div><div class="words">${rich(m.text) || (live ? `<p class="dim thinking">Reading up on your car…</p>` : "")}</div>${m.note ? `<p class="faint note">${esc(m.note)}</p>` : ""}${more}</div>`;
}
function drawSpark(draft) {
  const box = $("#ask"), text = draft ?? (box ? box.value : "");
  $("#spark").innerHTML = `<div class="head"><h1>Ask Spark</h1>${CHAT.length ? `<button class="btn" data-newchat>New chat</button>` : ""}</div><p class="sub" id="ai"></p>
  <div id="chat" aria-live="polite">${CHAT.map(turn).join("") || `<div class="chips">${tries().map(t => `<button class="chip" data-say="${esc(t)}">${esc(t)}</button>`).join("")}</div>`}</div>
  <form class="composer" data-form="spark">${about ? `<button type="button" class="chip about" data-notabout aria-label="Stop asking about ${esc(about.name)}">About: ${esc(about.name)} ×</button>` : ""}
  <div class="search"><input name="q" id="ask" aria-label="Ask Spark" placeholder="Ask about any part, code or noise" autocomplete="off" enterkeyhint="send" maxlength="2000">${talking ? `<button type="button" class="btn" data-hush>Stop</button>` : `<button class="btn primary">Ask</button>`}</div></form>`;
  $("#ask").value = text; aiLine();
}
function aiLine() { const e = $("#ai"); if (e) e.innerHTML = !AI ? "&nbsp;" : AI.ready ? `Answers come from ${esc(AI.model)} in ${esc(AI.name)}, using your manual, last scan and log.` : `Answers come from the built-in guide.${AI.off ? "" : ` <button class="link" data-page="vehicles">Connect a local AI model</button>`}`; }
async function drawAi(fresh) { try { AI = await api("/api/ai" + (fresh ? "?fresh=1" : "")); aiLine(); } catch { /* the page still works */ } }
const lastSaid = () => { const e = $$("#chat .say").pop(); if (e) e.outerHTML = turn(CHAT[CHAT.length - 1], CHAT.length - 1); };
const bottom = () => scrollTo(0, document.documentElement.scrollHeight);
const follow = () => { if ($("#spark").classList.contains("on") && innerHeight + scrollY > document.documentElement.scrollHeight - 260) bottom(); };
function askAbout(kind, id, name) { about = {[kind]: id, name}; show("spark"); drawSpark(""); drawAi(); $("#ask").focus({preventScroll: true}); bottom(); }
async function tell(q) {
  q = q.trim(); if (!q || talking) return;
  const history = CHAT.map(m => ({role: m.role, text: m.text})), stop = talking = new AbortController(), me = {role: "spark", text: ""}, on = about;
  CHAT.push({role: "user", text: q, about: on ? on.name : ""}, me); about = null;
  show("spark"); drawSpark(""); bottom();
  let left = "";
  try {
    const r = await fetch("/api/chat", {method: "POST", signal: stop.signal, headers: {"Content-Type": "application/json"}, body: JSON.stringify({question: q, history, ...(on || {}), name: undefined})});
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error || "That didn't work.");
    const read = r.body.getReader(), text = new TextDecoder();
    for (;;) {
      const {done, value} = await read.read(); if (done) break;
      left += text.decode(value, {stream: true}); const rows = left.split("\n\n"); left = rows.pop();
      for (const row of rows) {
        const ev = JSON.parse(row.replace(/^data: /, ""));
        if (ev.type === "meta") me.att = ev.attachments;
        if (ev.type === "text") { me.text += ev.text; lastSaid(); follow(); }
        if (ev.type === "done") { me.engine = ev.engine; me.note = ev.note; me.model = ev.model || ""; }
      }
    }
    if (!me.engine) me.note = "The answer was cut off. Ask again.";
  } catch (e) { me.note = e.name === "AbortError" ? "Stopped." : e instanceof TypeError ? "Can't reach Spark Auto. Check that it's still running, then ask again." : e.message; }
  talking = null; keepChat();
  if ($("#spark").classList.contains("on")) { drawSpark(); if (me.engine === "guide") $$("#chat .say.me").pop().scrollIntoView({block: "start"}); else follow(); }
}

/* ---- Log, Smart Maintenance Alerts, Aftermarket Oil Adjuster & Receipt Vault ---- */
async function log(prefill) {
  const vidQ = LOG_FILTER.vid === "all" ? "all" : CAR.id;
  const qs = `?vehicle_id=${encodeURIComponent(vidQ)}&type=${encodeURIComponent(LOG_FILTER.type)}&q=${encodeURIComponent(LOG_FILTER.q)}`;
  const [l, maint, g] = await Promise.all([api("/api/log" + qs), api("/api/maintenance?vehicle_id=" + encodeURIComponent(CAR.id)), syncGarageList()]);
  LOG = l.entries; MAINT = maint; PENDING_RECEIPT = null;
  const spec = maint.oil_spec, p = prefill || {}, opt = (v, lbl) => `<option value="${v}" ${(p.type || "repair") === v ? "selected" : ""}>${lbl}</option>`;
  const srcMap = {manual: "Manual entry", obd_0xA6: "OBD-II PID 0xA6", obd_0x31: "OBD-II PID 0x31", log: "Service log"};

  const maintRow = it => {
    const [cls, txt] = MAINT_URG[it.status] || ["safe", "OK"];
    const rem = it.miles_remaining <= 0 ? `Overdue by ${miles(Math.abs(it.miles_remaining))}` : `Due in ${miles(it.miles_remaining)}`;
    return `<div class="maint-row" data-maint="${esc(it.id)}">
      <div class="maint-info">
        <b>${esc(it.name)}</b>${it.adjusted ? `<span class="pill-tag">${esc(it.source_label)}${it.severe_applied ? " · Severe" : ""}</span>` : ""}
        <div class="small dim">Every ${miles(it.effective_miles)} / ${it.effective_months} mo${it.last_miles != null ? ` · Last: ${miles(it.last_miles)} (${day(it.last_date)})` : ""}</div>
        <div class="faint">${rem} · Next at ${miles(it.next_due_miles)} (est. ${day(it.next_due_date)})</div>
      </div>
      <div class="maint-right">
        <span class="badge ${cls}">${txt}</span>
        <button class="btn" data-markdone="${esc(it.id)}">Mark Done</button>
      </div>
    </div>`;
  };

  const item = e => `<li class="${esc(e.type)}">
    <p class="faint">${day(e.date)}${e.miles != null ? " · " + miles(e.miles) : ""}${e.shop ? " · " + esc(e.shop) : ""}${e.cost_usd != null ? " · " + money(e.cost_usd) : ""}${LOG_FILTER.vid === "all" && e.vehicle_name ? ` · <b>${esc(e.vehicle_name)}</b>` : ""}</p>
    <p><b>${esc(e.title)}</b></p>
    ${e.notes ? `<p class="dim">${esc(e.notes)}</p>` : ""}
    ${(e.codes || []).length ? `<div class="chips gap">${e.codes.map(c => `<button class="chip code" data-code="${esc(c)}">${esc(c)}</button>`).join("")}</div>` : ""}
    ${(e.receipts || []).length ? `<div class="rec-list">${e.receipts.map(r => `<button class="rec-chip" data-viewrec="${esc(r.url)}" data-recname="${esc(r.filename)}" data-recmime="${esc(r.mime_type)}">Receipt: ${esc(r.filename)}</button>`).join("")}</div>` : ""}
  </li>`;

  $("#log").innerHTML = `${EYEBROW}<h1>Maintenance, Oil &amp; Receipt Vault</h1>
  <p class="sub">Everything you've done to it, newest first. Kept on this computer.</p>

  <details ${prefill ? "open" : ""}><summary>Log a service, repair or attach a receipt</summary><form class="steps" data-form="log">
  <div class="cols3">
    <label class="field"><span>What kind</span><select name="type">${opt("repair", "Repair")}${opt("maintenance", "Service / Maintenance")}${opt("scan", "Scan")}${opt("event", "Something happened")}</select></label>
    <label class="field"><span>Date</span><input type="date" name="date" value="${today()}" max="${today()}" required></label>
    <label class="field"><span>Miles</span><input name="miles" inputmode="numeric" value="${esc(p.miles || maint.mileage || "")}" placeholder="82500"></label>
  </div>
  <div class="cols3">
    <label class="field"><span>Category</span><select name="category"><option value="general">General</option><option value="oil_change">Oil Change</option><option value="tires">Tires / Rotation</option><option value="brakes">Brakes &amp; Fluid</option><option value="air_filter">Engine Air Filter</option><option value="cabin_filter">Cabin Air Filter</option><option value="spark_plugs">Spark Plugs</option><option value="transmission">Transmission</option><option value="coolant">Coolant</option><option value="diff_fluid">Differential</option><option value="belt">Drive Belt</option></select></label>
    <label class="field"><span>Shop or DIY</span><input name="shop" placeholder="DIY Garage"></label>
    <label class="field"><span>Cost (USD)</span><input name="cost_usd" inputmode="decimal" placeholder="64.50"></label>
  </div>
  <div class="cols">
    <label class="field"><span>What you did</span><input name="title" value="${esc(p.title)}" placeholder="Replaced purge valve or Oil change"></label>
    <label class="field"><span>Codes, if any</span><input name="codes" autocapitalize="characters" value="${esc(p.codes)}" placeholder="P0441"></label>
  </div>
  <label class="field"><span>Notes</span><textarea class="short" name="notes">${esc(p.notes)}</textarea></label>
  <label class="field"><span>Attach Receipt Photo or PDF (kept 100% locally)</span><input type="file" id="recFile" accept="image/jpeg,image/png,image/webp,application/pdf"></label>
  <p id="recStatus" class="faint"></p>
  <div class="btns gap"><button class="btn primary">Save</button></div></form></details>

  <div class="card gap">
    <div class="head"><h2>Smart Mileage &amp; Aftermarket Oil Adjuster</h2><span class="badge safe">${esc(srcMap[(maint.vehicle || {}).mileage_source] || "Manual")}</span></div>
    <div class="maint-summary">
      <div class="maint-kpi"><b class="bad">${maint.counts.overdue}</b><span>Overdue</span></div>
      <div class="maint-kpi"><b class="watch">${maint.counts.due_soon}</b><span>Due Soon</span></div>
      <div class="maint-kpi"><b class="good">${maint.counts.ok}</b><span>OK</span></div>
    </div>
    <form class="search" data-form="mileage"><input name="mileage" inputmode="numeric" aria-label="Current odometer miles" value="${esc(maint.mileage)}" placeholder="82450"><button class="btn primary">Update Mileage</button></form>
    <form class="oilbox gap" data-form="oil">
      <div class="cols">
        <label class="field"><span>Oil / Synthetic Interval Preset</span>
          <select name="preset_id" id="oilPreset">${(maint.presets || []).map(x => `<option value="${esc(x.id)}" ${x.id === spec.preset_id ? "selected" : ""}>${esc(x.label)}</option>`).join("")}</select>
        </label>
        <label class="field"><span>Driving Conditions / Severe-Duty Multiplier</span>
          <select name="severe_mode" id="severeMode">${(maint.severe_modes || []).map(x => `<option value="${esc(x.id)}" ${x.id === spec.severe_mode ? "selected" : ""}>${esc(x.label)}</option>`).join("")}</select>
        </label>
      </div>
      <div class="cols3">
        <label class="field"><span>Custom Oil Miles</span><input name="interval_miles" id="oilMiles" inputmode="numeric" value="${esc(spec.interval_miles)}"></label>
        <label class="field"><span>Custom Oil Months</span><input name="interval_months" id="oilMonths" inputmode="numeric" value="${esc(spec.interval_months)}"></label>
        <label class="field"><span>Oil Brand / Weight</span><input name="brand" id="oilBrand" value="${esc(spec.brand)}"></label>
      </div>
      <div class="btns"><button class="btn primary">Recalculate Schedule</button></div>
    </form>
    <div class="block"><h3>Manufacturer Maintenance Schedule (${esc(CAR.name)})</h3>
      ${(maint.items || []).map(maintRow).join("")}
    </div>
  </div>

  <div class="card gap">
    <div class="head"><h2>Service Records &amp; Receipt Vault</h2>
      <div class="btns">
        <button class="btn" data-export="html">Export Printable Report</button>
        <button class="btn" data-export="json">Export JSON</button>
      </div>
    </div>
    <div class="filterbar">
      <select id="logVehFilter" aria-label="Filter by vehicle">
        <option value="current" ${LOG_FILTER.vid === "current" ? "selected" : ""}>This vehicle (${esc(CAR.name)})</option>
        <option value="all" ${LOG_FILTER.vid === "all" ? "selected" : ""}>All vehicles (${(g.vehicles || []).length || 1})</option>
      </select>
      <select id="logTypeFilter" aria-label="Filter by type">
        <option value="all" ${LOG_FILTER.type === "all" ? "selected" : ""}>All types</option>
        <option value="maintenance" ${LOG_FILTER.type === "maintenance" ? "selected" : ""}>Service</option>
        <option value="repair" ${LOG_FILTER.type === "repair" ? "selected" : ""}>Repair</option>
        <option value="scan" ${LOG_FILTER.type === "scan" ? "selected" : ""}>Scan</option>
      </select>
      <input id="logSearch" type="search" aria-label="Search records" value="${esc(LOG_FILTER.q)}" placeholder="Filter notes, shop, or code…">
    </div>
    ${LOG.length ? `<ul class="tl">${LOG.map(item).join("")}</ul>` : `<p class="dim">Nothing logged yet.</p>`}
  </div>`;
}
function newLog(p) { show("log"); log(p).catch(e => toast(e.message)); }
function openReceiptModal(url, name, mime) {
  const old = $("#recModal"); if (old) old.remove();
  const isPdf = (mime || "").includes("pdf");
  const body = isPdf ? `<p class="dim gap">PDF receipt stored locally on this device.</p><div class="btns gap"><a class="btn primary" href="${esc(url)}" target="_blank" rel="noopener">Open PDF</a></div>`
    : `<img src="${esc(url)}" alt="${esc(name)}">`;
  const m = document.createElement("div"); m.id = "recModal"; m.className = "rec-modal";
  m.innerHTML = `<div class="rec-modal-box"><div class="head"><h2>${esc(name)}</h2><button class="btn" data-closerec>Close</button></div>${body}</div>`;
  document.body.append(m);
}
async function exportHistory(fmt) {
  const vid = LOG_FILTER.vid === "all" ? "all" : CAR.id;
  const r = await fetch(`/api/export?vehicle_id=${encodeURIComponent(vid)}&format=${encodeURIComponent(fmt)}`);
  if (!r.ok) return toast("Could not export service history.");
  const blob = await r.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a"); a.href = url; a.download = `spark-auto-history-${vid}.${fmt}`;
  document.body.append(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 4000);
  toast(`Exported ${fmt.toUpperCase()} service history.`);
}

/* ---- every tap ---- */
document.addEventListener("pointerdown", () => { pressing = true; });
["pointerup", "pointercancel"].forEach(n => document.addEventListener(n, () => setTimeout(() => { pressing = false; }, 60)));
async function tapped(t) {
  const d = t.dataset;
  if (d.page) return go(d.page);
  if (d.code) return code(d.code);
  if (d.scan) return startScan(d.scan);
  if (d.show3d) return in3d(d.show3d, d.id);
  if (d.sparkask) return askAbout(d.sparkask, d.id, d.name);
  if (d.say) return tell(d.say);
  if (d.opencar) return selectVehicleAndOpen3D(d.opencar);
  if (d.openlog) { await api("/api/vehicles/select", {id: d.openlog}).then(r => { if (r.start && r.start.car) CAR = r.start.car; }); return go("log"); }
  if ("recheck" in d) return drawVehicles(true).then(() => toast("Checked."));
  if ("mycodes" in d) return in3d("set", "codes");
  if ("notabout" in d) { about = null; return drawSpark(); }
  if ("newchat" in d) { if (talking) talking.abort(); CHAT = []; about = null; keepChat(); return drawSpark(""); }
  if ("hush" in d) return talking && talking.abort();
  if ("sendscan" in d) return tell(SCAN_ASK);
  if ("newlog" in d) return newLog({type: "repair", codes: d.newlog, title: d.title ? "Fixed: " + d.title : ""});
  if ("savescan" in d) return newLog({type: "scan", codes: Object.keys(allCodes(scan.scan)).join(", "), miles: scan.scan.odometer_mi || "", notes: `Battery ${scan.live.battery_v ?? "?"} V, coolant ${scan.live.coolant_f ?? "?"} °F.`});
  if (d.syncodo) { await api("/api/vehicles/mileage", {vehicle_id: CAR.id, mileage: d.syncodo, source: "obd_0xA6"}); if (CAR.profile) CAR.profile.mileage = +d.syncodo; return toast("Synced OBD-II odometer: " + miles(d.syncodo)); }
  if (d.cotab) { stopCopilotMedia(); COPILOT.tab = d.cotab; return drawCopilot(); }
  if (d.mic) return toggleMic(d.mic);
  if (d.simprof) { stopCopilotMedia(); COPILOT.audioProfile = d.simprof; COPILOT.audioRes = await api("/api/audio/analyze", {profile: d.simprof, rpm: 750}); return drawCopilot(); }
  if (d.wori) { COPILOT.wrench.orientation = d.wori; COPILOT.wrenchRes = await api("/api/copilot/wrench", COPILOT.wrench); return drawCopilot(); }
  if (d.wgoal) { COPILOT.wrench.goal = d.wgoal; COPILOT.wrenchRes = await api("/api/copilot/wrench", COPILOT.wrench); return drawCopilot(); }
  if (d.wlh) { COPILOT.wrench.left_hand = !COPILOT.wrench.left_hand; COPILOT.wrenchRes = await api("/api/copilot/wrench", COPILOT.wrench); return drawCopilot(); }
  if (d.wclk) { COPILOT.wrench.handle_clock = +d.wclk; COPILOT.wrenchRes = await api("/api/copilot/wrench", COPILOT.wrench); return drawCopilot(); }
  if (d.mmode) { COPILOT.meter.mode = d.mmode; COPILOT.meter.red_jack_actual = d.mmode === "amps" ? "10A" : "V/Ω/mA"; const def = {dc_v: ["12.64 V", "battery"], ohms: ["28.4 Ω", "solenoid"], continuity: ["0.2 Ω", "fuse"], amps: ["0.025 A", "parasitic"]}[d.mmode]; COPILOT.meter.reading = def[0]; COPILOT.meter.target = def[1]; COPILOT.meterRes = await api("/api/copilot/multimeter", COPILOT.meter); return drawCopilot(); }
  if (d.mjack) { COPILOT.meter.red_jack_actual = d.mjack; COPILOT.meterRes = await api("/api/copilot/multimeter", COPILOT.meter); return drawCopilot(); }
  if (d.mpreset) { COPILOT.meter.reading = d.mpreset; COPILOT.meter.target = d.mtarget || "battery"; COPILOT.meterRes = await api("/api/copilot/multimeter", COPILOT.meter); return drawCopilot(); }
  if (d.cam) return toggleCam(d.cam);
  if (d.vlmcheck) { const frame_b64 = captureHudFrame(); if (d.vlmcheck === "wrench") COPILOT.wrenchRes = await api("/api/copilot/wrench", {...COPILOT.wrench, frame_b64}); else COPILOT.meterRes = await api("/api/copilot/multimeter", {...COPILOT.meter, frame_b64}); return drawCopilot(); }
  if (d.markdone) { await api("/api/maintenance/complete", {vehicle_id: CAR.id, item_id: d.markdone}); toast("Logged as done & recalculated."); return log(); }
  if (d.viewrec) return openReceiptModal(d.viewrec, d.recname, d.recmime);
  if ("closerec" in d) { const m = $("#recModal"); if (m) m.remove(); return; }
  if (d.export) return exportHistory(d.export);
}
document.addEventListener("click", ev => {
  if (ev.target && ev.target.id === "recModal") { ev.target.remove(); return; }
  const t = ev.target.closest("button"); pressing = false; if (t) tapped(t).catch(e => toast(e.message));
});
document.addEventListener("change", async e => {
  const id = e.target.id;
  if (id === "model") return api("/api/ai", {model: e.target.value}).then(r => { AI = r; toast("Using " + r.model + "."); }).catch(x => toast(x.message));
  if (id === "switch3d") return selectVehicleAndOpen3D(e.target.value).catch(x => toast(x.message));
  if (id === "oilPreset" && MAINT) {
    const p = (MAINT.presets || []).find(x => x.id === e.target.value);
    if (p && p.id !== "custom") { $("#oilMiles").value = p.interval_miles; $("#oilMonths").value = p.interval_months; $("#oilBrand").value = p.brand; }
    await api("/api/maintenance/oil", {vehicle_id: CAR.id, preset_id: e.target.value, severe_mode: $("#severeMode").value, interval_miles: $("#oilMiles").value, interval_months: $("#oilMonths").value, brand: $("#oilBrand").value});
    toast("Oil schedule recalculated."); return log();
  }
  if (id === "severeMode") {
    await api("/api/maintenance/oil", {vehicle_id: CAR.id, preset_id: $("#oilPreset").value, severe_mode: e.target.value, interval_miles: $("#oilMiles").value, interval_months: $("#oilMonths").value, brand: $("#oilBrand").value});
    toast("Severe-duty multiplier applied."); return log();
  }
  if (id === "logVehFilter") { LOG_FILTER.vid = e.target.value; return log(); }
  if (id === "logTypeFilter") { LOG_FILTER.type = e.target.value; return log(); }
  if (id === "recFile") {
    const f = e.target.files && e.target.files[0]; if (!f) { PENDING_RECEIPT = null; return; }
    if (f.size > 4_500_000) { e.target.value = ""; return toast("Receipt file must be under 4.5 MB."); }
    const rd = new FileReader();
    rd.onload = () => { PENDING_RECEIPT = {filename: f.name, mime_type: f.type || "image/jpeg", data_base64: rd.result}; const st = $("#recStatus"); if (st) st.textContent = `Attached locally: ${f.name} (${Math.round(f.size / 1024)} KB)`; };
    rd.readAsDataURL(f); return;
  }
  const k = e.target.dataset && e.target.dataset.step; if (k) keep.set(k, e.target.checked ? "1" : "");
});
let logSearchTimer = 0;
document.addEventListener("input", e => {
  if (e.target.id === "logSearch") { LOG_FILTER.q = e.target.value; clearTimeout(logSearchTimer); logSearchTimer = setTimeout(() => log().catch(() => {}), 220); }
});
document.addEventListener("submit", async e => {
  const f = e.target.dataset.form; if (!f) return;
  e.preventDefault();
  const v = Object.fromEntries(new FormData(e.target));
  try {
    if (f === "look") await look(v.q);
    else if (f === "spark") await tell(v.q);
    else if (f === "vehicle") {
      const r = await api("/api/vehicles", {year: v.year, make: v.make, model: v.model, trim: v.trim, engine: v.engine, vin: v.vin, plate: v.plate, mileage: v.mileage, folder_id: v.folder_id || "", oil_spec: {preset_id: v.oil_preset || "factory_conv"}, select: true});
      toast("Added " + r.vehicle.name + ".");
      await selectVehicleAndOpen3D(r.vehicle.id);
    } else if (f === "mileage") {
      await api("/api/vehicles/mileage", {vehicle_id: CAR.id, mileage: v.mileage, source: "manual"});
      if (CAR.profile) CAR.profile.mileage = +String(v.mileage).replace(/,/g, "");
      await log(); toast("Mileage updated & alerts recalculated.");
    } else if (f === "oil") {
      await api("/api/maintenance/oil", {vehicle_id: CAR.id, preset_id: v.preset_id, severe_mode: v.severe_mode, interval_miles: v.interval_miles, interval_months: v.interval_months, brand: v.brand});
      await log(); toast("Oil interval updated.");
    } else if (f === "meter") {
      COPILOT.meter.reading = v.reading || "";
      COPILOT.meterRes = await api("/api/copilot/multimeter", COPILOT.meter);
      await drawCopilot();
    } else {
      if (PENDING_RECEIPT) v.receipt = PENDING_RECEIPT;
      await api("/api/log", v);
      await log(); toast("Saved.");
    }
  } catch (x) { toast(x.message); }
});
(async () => {
  try {
    const s = await api("/api/start"); CAR = s.car; CODES = s.codes; CMDS = s.cmds; SERIAL = s.serial;
    try { CHAT = JSON.parse(keep.get("chat") || "[]"); } catch { /* start fresh */ }
    document.title = CAR.name + " · Spark Auto";
    await syncGarageList();
    route(); poll();
  } catch (e) {
    $("#home").innerHTML = `<h1>Spark Auto</h1><div class="banner warn gap">${esc(e.message)}</div><div class="btns"><button class="btn primary" data-page="vehicles">Open Vehicles Garage</button></div>`;
  }
})();
