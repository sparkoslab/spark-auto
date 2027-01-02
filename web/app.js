"use strict";
const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
const URG = {safe: "Safe to drive", soon: "Fix soon", stop: "Fix before driving"};
const miles = n => n == null ? "" : Number(n).toLocaleString("en-US") + " mi";
const day = d => { const [y, m, x] = d.split("-"); return `${+m}/${+x}/${y}`; };
const today = () => { const d = new Date(); return new Date(d - d.getTimezoneOffset() * 6e4).toISOString().slice(0, 10); };
const BUSY = ["connecting", "live"], EYEBROW = `<p class="eyebrow">Spark OS Lab · Auto</p>`;
let CAR, CODES = [], CMDS, SERIAL = false, LOG = [], AI = null, scan = {state: "idle"}, timer = null, web = null, pressing = false;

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
const partChip = id => `<button class="chip" data-show3d="part" data-id="${esc(id)}">${esc(partOf(id).name)}</button>`;
const jobRow = id => `<button class="row" data-show3d="job" data-id="${esc(id)}"><span class="g"><b>${esc(jobOf(id).title)}</b></span></button>`;
const codeRow = (id, small) => { const e = codeOf(id); return `<button class="row" data-code="${esc(id)}"><span class="g"><span class="code">${esc(id)}</span> <b>${esc(e ? e.title : "Not in the built-in list")}</b>${small ? `<br><span class="faint">${esc(small)}</span>` : ""}</span>${e ? badge(e.urgency) : ""}</button>`; };

/* ---- moving around ---- */
let arriving = true;                                     /* each page has its own address, so Back and a refresh work */
const here = () => $$(".page").map(p => p.id).find(p => "#" + p === location.hash) || "home";
function show(page) {
  $$(".page").forEach(p => p.classList.toggle("on", p.id === page));
  $$(".nav button").forEach(b => { b.classList.toggle("on", b.dataset.page === page); b.toggleAttribute("aria-current", b.dataset.page === page); });
  if (!arriving && page !== here()) history.pushState(null, "", "#" + page);
  scrollTo(0, 0);
}
function route() { arriving = true; go(here()); arriving = false; }
addEventListener("popstate", () => { if (CAR) route(); });
function go(page) {
  show(page);
  const open = {home, log, garage, scan: async () => drawScan(), lookup: () => look(""), spark: async () => { drawSpark(); drawAi(); }, car: openCar}[page];
  open().catch(e => { page === "car" ? $("#car").innerHTML = `<h1>3D</h1><div class="banner warn gap">${esc(e.message)}</div>` : toast(e.message); });
}
const script = src => new Promise((ok, no) => { const s = document.createElement("script"); s.src = src; s.onload = ok; s.onerror = () => { s.remove(); no(new Error("Part of the 3D page didn't load. Tap 3D to try again.")); }; document.head.append(s); });
async function openCar() { if (!window.Viewer) await script("/static/viewer.js"); await Viewer.open(); }
async function in3d(kind, id) { show("car"); try { await openCar(); await Viewer[kind](id); } catch (e) { toast(e.message); } }

/* ---- home ---- */
async function home() {
  const [l, mine] = await Promise.all([api("/api/log"), api("/api/my-codes")]); LOG = l.entries;
  const odo = LOG.filter(e => e.miles).sort((a, b) => b.miles - a.miles)[0], last = LOG[0];
  $("#home").innerHTML = `${EYEBROW}<h1>${esc(CAR.name)}</h1><p class="sub">${esc([CAR.about, odo && miles(odo.miles)].filter(Boolean).join(". "))}</p>
  ${CAR.demo ? `<div class="banner demo"><b>This is the demo truck.</b> It's made up, and so are its numbers. <button class="link" data-page="garage">Add your own car</button></div>` : ""}
  <div class="btns hero"><button class="btn spark" data-page="spark">${STAR}Ask Spark</button><button class="btn primary" data-page="car">Open in 3D</button><button class="btn" data-page="scan">Scan the car</button><button class="btn" data-newlog="">Log a repair</button></div>
  <div class="card"><h2>What's it doing?</h2><form class="search" data-form="look"><input name="q" aria-label="Code or problem" placeholder="P0441, or brake pads" autocomplete="off"><button class="btn primary">Find</button></form>
  <div class="chips">${["Check engine light is on", "Shaking at idle", "Squealing brakes", "Won't start", "Gas smell"].map(c => `<button class="chip" data-say="${c}">${c}</button>`).join("")}</div></div>
  <div class="cols"><div class="card"><h2>Last scan</h2>${mine.scanned ? (mine.demo ? `<p class="faint">Demo scan</p>` : mine.when ? `<p class="faint">${day(mine.when.slice(0, 10))}</p>` : "") + (mine.codes.map(c => codeRow(c.code, c.kinds.join(", "))).join("") || `<p class="good">No codes.</p>`) : `<p class="dim">No scans yet.</p><div class="btns gap"><button class="btn" data-scan="demo">Try the demo scan</button></div>`}</div>
  <div class="card"><h2>Latest in the log</h2>${last ? `<p class="dim">${day(last.date)}</p><p><b>${esc(last.title)}</b></p><p class="dim">${esc(last.notes)}</p>` : `<p class="dim">Nothing logged yet.</p>`}</div></div>`;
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
/* every dial: key, label, unit, low end, high end */
const G = [["Engine", [["rpm", "Engine speed", "rpm", 0, 6000], ["coolant_f", "Coolant", "°F", 40, 260], ["battery_v", "Battery", "V", 10, 16], ["load_pct", "Engine load", "%", 0, 100], ["speed_mph", "Speed", "mph", 0, 100], ["throttle_pct", "Throttle", "%", 0, 100]]],
  ["Fuel trim", [["stft1", "Now, bank 1", "%", -25, 25], ["ltft1", "Learned, bank 1", "%", -25, 25], ["stft2", "Now, bank 2", "%", -25, 25], ["ltft2", "Learned, bank 2", "%", -25, 25]]],
  ["Air and spark", [["maf_gs", "Air going in", "g/s", 0, 200], ["intake_f", "Intake air", "°F", 0, 200], ["timing_deg", "Timing advance", "°", -20, 60]]],
  ["Exhaust sensors", [["af1", "Front, bank 1", "λ", .7, 1.3], ["af2", "Front, bank 2", "λ", .7, 1.3], ["o2r1", "Rear, bank 1", "V", 0, 1], ["o2r2", "Rear, bank 2", "V", 0, 1]]],
  ["Gas and vapor", [["purge_pct", "Purge valve", "%", 0, 100], ["fuel_pct", "Gas in the tank", "%", 0, 100]]]];
const allCodes = c => { const all = {}; for (const [k, l] of Object.entries(c.codes)) (l || []).forEach(x => (all[x] ||= []).push(k)); return all; };
function codeList(c) {
  const rows = Object.entries(allCodes(c)).map(([x, k]) => codeRow(x, k.join(", "))).join(""), bad = Object.keys(c.errors || {}).filter(k => k !== "permanent");      /* cars before about 2010 never answer for permanent codes */
  return rows + (!rows && c.codes.stored && c.codes.pending ? `<p class="good"><b>No engine codes.</b></p>` : "") + (bad.length ? `<div class="banner warn">Couldn't read the ${bad.join(" or ")} codes. Scan again before you trust this list.</div>` : "");
}
function gauge([k, label, unit, lo, hi], s) {
  const v = s.live[k], j = (s.verdicts || {})[k], share = Math.max(0, Math.min(1, (v - lo) / (hi - lo)));
  const text = k === "battery_v" ? v.toFixed(1) : /^(af|o2)/.test(k) ? v.toFixed(2) : /[ls]tft/.test(k) && v > 0 ? "+" + v : v.toLocaleString("en-US");
  /* three quarters of a circle; trims grow from the middle, everything else from the left */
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
  if (s.scan) h += `<div class="card" data-codes><h2>Engine codes</h2>${codeList(s.scan)}<div class="btns gap"><button class="btn spark" data-sendscan>${STAR}Ask Spark what this means</button><button class="btn" data-mycodes>Show my codes in 3D</button></div><p class="faint gap">Brake, airbag and other maker-only codes need a scanner made for that car.</p></div>`;
  if (fz) h += `<div class="card" data-freeze><h2>The moment ${esc(fz.code)} set</h2><p class="faint">Freeze frame: what the engine was doing right then.</p><div class="freeze">${fz.values.map(v => `<div class="row"><span class="g">${esc(v.name)}</span><b class="num">${v.value.toLocaleString("en-US")} ${esc(v.unit)}</b></div>`).join("")}</div></div>`;
  if (s.live) h += `<div class="card"><h2>${on ? "Live" : "Last live numbers"}</h2>${G.map(([t, l]) => { const has = l.filter(g => s.live[g[0]] != null); return has.length ? `<h3 class="dialhead">${t}</h3><div class="gauges">${has.map(g => gauge(g, s)).join("")}</div>` : ""; }).join("")}</div>`;
  if (m) h += `<div class="card"><h2>Smog check</h2>${s.ready ? `<div class="banner" data-ready><b class="${s.ready.level}">${esc(s.ready.title)}</b><br><span class="dim">${esc(s.ready.text)}</span></div>` : ""}${m.tests.map(t => `<div class="row"><span class="g">${esc(t.name)}</span><span class="${t.complete ? "good" : "watch"}">${t.complete ? "Finished" : "Not finished yet"}</span></div>`).join("")}${s.scan.miles_since_clear != null ? `<div class="row"><span class="g">Miles since codes were cleared</span><span class="num">${miles(s.scan.miles_since_clear)}</span></div>` : ""}</div>`;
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
const SERVICES = [U("fff0"), U("ffe0"), U("18f0"), "e7810a71-73ae-499d-8c15-faa9aef0c3f2"];      /* the serial-over-Bluetooth services ELM327 clones use */
const NAMES = ["OBD", "ELM", "V-LINK", "vLink", "IOS-Vlink", "Android-Vlink", "VEEPEAK", "Veepeak", "Viecar", "Carista", "LELink", "vgate"];
const wait = (p, ms, why) => new Promise((ok, no) => { const t = setTimeout(() => no(new Error(why)), ms); p.then(v => { clearTimeout(t); ok(v); }, e => { clearTimeout(t); no(e); }); });
async function plug(dev) {
  const gone = "Couldn't connect to that scanner. Unplug it, wait 10 seconds, plug it back in and try again.";
  const gatt = await wait(dev.gatt.connect(), 15000, gone), pairs = [];
  for (const svc of await wait(gatt.getPrimaryServices(), 15000, gone)) {
    const c = await svc.getCharacteristics(), rx = c.filter(x => x.properties.notify || x.properties.indicate), tx = c.filter(x => x.properties.write || x.properties.writeWithoutResponse);
    for (const a of rx) for (const b of tx) pairs.push([a, b]);
  }
  for (const [rx, tx] of pairs) {      /* some scanners have more than one talking channel. The one that answers is the right one */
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
    const all = await batch(CMDS.full), pids = CMDS.live.filter(c => !/NO DATA/.test(all[c] || ""));      /* what this car doesn't report isn't asked again */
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
/* the few marks Spark may use: bold, dashes and numbers. Everything else is shown as typed. */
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
function aiLine() { const e = $("#ai"); if (e) e.innerHTML = !AI ? "&nbsp;" : AI.ready ? `Answers come from ${esc(AI.model)} in ${esc(AI.name)}, using your manual, last scan and log.` : `Answers come from the built-in guide.${AI.off ? "" : ` <button class="link" data-page="garage">Connect a local AI model</button>`}`; }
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

/* ---- log ---- */
async function log(prefill) {
  LOG = (await api("/api/log")).entries;
  const p = prefill || {}, opt = (v, l) => `<option value="${v}" ${(p.type || "repair") === v ? "selected" : ""}>${l}</option>`;
  const item = e => `<li class="${esc(e.type)}"><p class="faint">${day(e.date)}${e.miles ? ", " + miles(e.miles) : ""}</p><p><b>${esc(e.title)}</b></p>${e.notes ? `<p class="dim">${esc(e.notes)}</p>` : ""}${e.codes.length ? `<div class="chips gap">${e.codes.map(c => `<button class="chip code" data-code="${esc(c)}">${esc(c)}</button>`).join("")}</div>` : ""}</li>`;
  $("#log").innerHTML = `<h1>Log</h1><p class="sub">Everything you've done to it, newest first. Kept on this computer.</p>
  <details ${prefill ? "open" : ""}><summary>Log a scan or repair</summary><form class="steps" data-form="log">
  <div class="cols"><label class="field"><span>What kind</span><select name="type">${opt("repair", "Repair")}${opt("scan", "Scan")}${opt("maintenance", "Service")}${opt("event", "Something happened")}</select></label><label class="field"><span>Date</span><input type="date" name="date" value="${today()}" max="${today()}" required></label>
  <label class="field"><span>Miles</span><input name="miles" inputmode="numeric" placeholder="82500"></label><label class="field"><span>Codes, if any</span><input name="codes" autocapitalize="characters" value="${esc(p.codes)}" placeholder="P0441"></label></div>
  <label class="field"><span>What you did</span><input name="title" value="${esc(p.title)}" placeholder="Replaced purge valve"></label>
  <label class="field"><span>Notes</span><textarea class="short" name="notes">${esc(p.notes)}</textarea></label><button class="btn primary">Save</button></form></details>
  <div class="card gap">${LOG.length ? `<ul class="tl">${LOG.map(item).join("")}</ul>` : `<p class="dim">Nothing logged yet.</p>`}</div>`;
}
function newLog(p) { show("log"); log(p).catch(e => toast(e.message)); }

/* ---- garage: the cars, their manuals and the AI model ---- */
let gt = null;
async function garage(fresh) {
  clearTimeout(gt);
  const [g] = await Promise.all([api("/api/garage"), drawAi(fresh)]);
  if (!$("#garage").classList.contains("on")) return;
  const reading = r => `Reading ${esc(r.file || "the manual")}${r.pages ? `, page ${r.page} of ${r.pages}` : ""}…`;
  const manual = m => (m.reading ? `<p class="watch">${reading(m.reading)}</p>` : "") + (m.files.map(f => `<div class="row"><span class="g">${esc(f.name)}${f.problem ? `<br><span class="watch small">${esc(f.problem)}</span>` : ""}</span><span class="faint">${f.pages ? `${f.pages} pages` : f.pieces ? `${f.pieces} sections` : ""}</span></div>`).join("") || (m.reading ? "" : `<p class="dim">No manual yet. Put a .pdf, .md or .txt file in this folder.</p>`));
  $("#garage").innerHTML = `${EYEBROW}<h1>Garage</h1><p class="sub">Every folder in vehicles/ is a car.</p>
  ${g.cars.map(c => `<div class="card" data-vehicle="${esc(c.id)}"><div class="head"><h2>${esc(c.name)}</h2>${c.id === g.current ? `<span class="badge safe">Open now</span>` : ""}</div>
    ${c.error ? `<div class="banner warn">${esc(c.error)}</div>` : `<p class="dim">${c.model ? `${c.parts} part${c.parts === 1 ? "" : "s"} in 3D` : "No 3D model yet"}. ${c.jobs} job${c.jobs === 1 ? "" : "s"}.</p>`}${c.notes.map(n => `<div class="banner gap">${esc(n)}</div>`).join("")}
    ${block(c.demo ? "Demo manual" : "Manual", manual(c.manual))}${c.id === g.current || c.error ? "" : `<div class="btns gap"><button class="btn primary" data-opencar="${esc(c.id)}">Open this car</button></div>`}</div>`).join("")}
  <div class="card"><h2>Add your car</h2><ol class="nums"><li>Make a folder with your car's name in <span class="code path">${esc(g.folder)}</span></li><li>Drop a 3D model in it: any .glb file.</li><li>Drop your repair manual in too: .pdf, .md or .txt.</li><li>Press Check again.</li></ol><p class="faint">Any one of the three is enough to start. Your files stay on this computer. vehicles/README.md shows how to add your own part names and jobs.</p><div class="btns gap"><button class="btn primary" data-recheck>Check again</button></div></div>
  <div class="card" data-ai><h2>AI model</h2>${AI && AI.ready ? `<p>Connected to <b>${esc(AI.name)}</b>.</p>${AI.fixed || AI.models.length < 2 ? `<p class="dim">Model: ${esc(AI.model)}</p>` : `<label class="field gap"><span>Model</span><select id="model">${AI.models.map(m => `<option ${m === AI.model ? "selected" : ""}>${esc(m)}</option>`).join("")}</select></label>`}` : `<p class="dim">${AI && AI.off ? "Turned off." : "None found."} The built-in guide answers from this car's notes and manual.</p><p class="faint gap">Start Ollama, LM Studio, llama.cpp or any other server with an OpenAI-style address on this computer, then press Check again. For one somewhere else, set SPARK_AUTO_LLM_URL.</p>`}</div>`;
  if (g.cars.some(c => c.manual.reading)) gt = setTimeout(() => garage().catch(() => {}), 1000);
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
  if (d.opencar) { await api("/api/car", {id: d.opencar}); location.hash = "#car"; return location.reload(); }
  if ("recheck" in d) return garage(true).then(() => toast("Checked."));
  if ("mycodes" in d) return in3d("set", "codes");
  if ("notabout" in d) { about = null; return drawSpark(); }
  if ("newchat" in d) { if (talking) talking.abort(); CHAT = []; about = null; keepChat(); return drawSpark(""); }
  if ("hush" in d) return talking && talking.abort();
  if ("sendscan" in d) return tell(SCAN_ASK);
  if ("newlog" in d) return newLog({type: "repair", codes: d.newlog, title: d.title ? "Fixed: " + d.title : ""});
  if ("savescan" in d) return newLog({type: "scan", codes: Object.keys(allCodes(scan.scan)).join(", "), notes: `Battery ${scan.live.battery_v ?? "?"} V, coolant ${scan.live.coolant_f ?? "?"} °F.`});
}
document.addEventListener("click", ev => { const t = ev.target.closest("button"); pressing = false; if (t) tapped(t).catch(e => toast(e.message)); });
document.addEventListener("change", e => {
  if (e.target.id === "model") return api("/api/ai", {model: e.target.value}).then(r => { AI = r; toast("Using " + r.model + "."); }).catch(x => toast(x.message));
  const k = e.target.dataset && e.target.dataset.step; if (k) keep.set(k, e.target.checked ? "1" : "");
});
document.addEventListener("submit", async e => {
  const f = e.target.dataset.form; if (!f) return;
  e.preventDefault();
  const v = Object.fromEntries(new FormData(e.target));
  try { if (f === "look") await look(v.q); else if (f === "spark") await tell(v.q); else { await api("/api/log", v); await log(); toast("Saved."); } } catch (x) { toast(x.message); }
});
(async () => {
  try {
    const s = await api("/api/start"); CAR = s.car; CODES = s.codes; CMDS = s.cmds; SERIAL = s.serial;
    try { CHAT = JSON.parse(keep.get("chat") || "[]"); } catch { /* start fresh */ }
    document.title = CAR.name + " · Spark Auto";
    route(); poll();
  } catch (e) {      /* a mistake in one car's folder: say what it is, and let them pick another */
    $("#home").innerHTML = `<h1>Spark Auto</h1><div class="banner warn gap">${esc(e.message)}</div><div class="btns"><button class="btn primary" data-page="garage">Open the garage</button></div>`;
  }
})();
