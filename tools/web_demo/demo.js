/* Stands in for the Python server, so the same app runs as a plain web page. build.py puts the data above this file and the app's own
   scripts below it. Everything lives in memory: nothing is stored, nothing is sent, and it's all gone when the page closes.
   tests/test_web_demo.py asks this file and the real server the same questions and compares the answers. */
const DEMO = (() => {
  const D = DEMO_DATA, baseCar = D.start.car, INSTALL = "Runs when you install it", rx = Object.fromEntries(Object.entries(D.intent).map(([k, v]) => [k, new RegExp(v, "i")]));
  const feelings = D.symptoms.map(s => ({...s, rx: new RegExp(s.match, "i")})), stop = new Set(D.stop), by = Object.fromEntries(baseCar.parts.map(p => [p.id, p])), job = Object.fromEntries(baseCar.jobs.map(j => [j.id, j]));
  const fail = m => { throw Object.assign(new Error(m), {plain: true}); };
  const escHtml = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));

  /* ---- sample local receipt images (SVG data URLs, 100% inline, zero network) ---- */
  const makeReceiptImg = (shop, item, amt, date) => "data:image/svg+xml;charset=utf-8," + encodeURIComponent(
    `<svg xmlns="http://www.w3.org/2000/svg" width="520" height="300" viewBox="0 0 520 300"><rect width="520" height="300" rx="14" fill="#f8fafc"/><rect x="16" y="16" width="488" height="268" rx="8" fill="#fff" stroke="#cbd5e1" stroke-width="2"/><text x="36" y="54" font-family="monospace" font-size="20" font-weight="700" fill="#0f172a">${shop}</text><text x="36" y="80" font-family="monospace" font-size="13" fill="#475569">LOCAL RECEIPT VAULT SAMPLE · ${date}</text><line x1="36" y1="98" x2="484" y2="98" stroke="#e2e8f0" stroke-width="2"/><text x="36" y="138" font-family="monospace" font-size="15" fill="#0f172a">${item}</text><text x="36" y="176" font-family="monospace" font-size="14" fill="#334155">Status: PAID (Demo Sample Receipt)</text><line x1="36" y1="204" x2="484" y2="204" stroke="#e2e8f0" stroke-width="2"/><text x="36" y="246" font-family="monospace" font-size="22" font-weight="700" fill="#0f172a">TOTAL: $${amt}</text></svg>`
  );

  /* ---- 3 realistic demo vehicles in memory ---- */
  const presetById = id => D.maint.presets.find(p => p.id === id) || D.maint.presets[0];
  const severeById = id => D.maint.severe_modes.find(m => m.id === id) || D.maint.severe_modes[0];
  const mkOil = (preset_id, severe_mode = "normal", extra = {}) => {
    const p = presetById(preset_id), sv = severeById(severe_mode);
    return {preset_id: p.id, label: extra.label || p.label, brand: extra.brand || p.brand, interval_miles: +(extra.interval_miles || p.interval_miles), interval_months: +(extra.interval_months || p.interval_months), viscosity: extra.viscosity || p.viscosity, filter_note: p.filter_note, severe_mode: sv.id, severe_multiplier: sv.multiplier, fluid_overrides: {}};
  };

  const VEHICLES = [
    {id: "demo-pickup", name: baseCar.name, year: 2021, make: "Demo", model_name: "Pickup", trim: "XLT Crew Cab", engine: "3.5L V6", vin: "1FTFW1E50MFAKE101", plate: "LAB-441", mileage: 82450, mileage_source: "obd_0xA6", mileage_updated: "2026-12-20", oil_spec: mkOil("factory_conv", "normal"), demo: true, parts: baseCar.parts.length, jobs: baseCar.jobs.length, model: baseCar.model, notes: [], error: "", manual: D.garage.cars[0].manual},
    {id: "demo-camry", name: "2019 Camry SE 2.5L", year: 2019, make: "Toyota", model_name: "Camry", trim: "SE Sedan", engine: "2.5L I4", vin: "4T1B11HK7KUFAKE202", plate: "DRY-892", mileage: 64120, mileage_source: "manual", mileage_updated: "2026-12-18", oil_spec: mkOil("mobil1_ep", "normal"), demo: true, parts: baseCar.parts.length, jobs: baseCar.jobs.length, model: baseCar.model, notes: ["Uses the shared interactive 3D shell in this browser demo."], error: "", manual: D.garage.cars[0].manual},
    {id: "demo-wrangler", name: "2017 Wrangler Rubicon 3.6L", year: 2017, make: "Jeep", model_name: "Wrangler", trim: "Rubicon 4x4", engine: "3.6L V6", vin: "1C4BJWCG4HLFAKE303", plate: "TRL-704", mileage: 98600, mileage_source: "manual", mileage_updated: "2026-12-15", oil_spec: mkOil("amsoil_sig", "severe"), demo: true, parts: baseCar.parts.length, jobs: baseCar.jobs.length, model: baseCar.model, notes: ["Running Amsoil Signature 15k + Severe Duty 0.75x (11,250 mi effective)."], error: "", manual: D.garage.cars[0].manual},
  ];
  let currentVid = "demo-pickup";
  const curVehicle = () => VEHICLES.find(v => v.id === currentVid) || VEHICLES[0];
  const carFor = v => ({...baseCar, id: v.id, name: v.name, about: [v.engine, v.trim].filter(Boolean).join(" · ") || baseCar.about, profile: v});

  /* ---- pre-loaded demo service records + receipts ---- */
  let entries = [
    {id: "rec-p1", vehicle_id: "demo-pickup", date: "2026-10-12", miles: 77800, type: "maintenance", category: "oil_change", title: "Engine Oil & Filter (5W-30)", shop: "DIY Garage", cost_usd: 42.85, notes: "5W-30 conventional blend + OEM filter, torqued drain plug.", codes: [], added: 3, receipts: [{id: "r1", filename: "oil-filter-receipt.svg", mime_type: "image/svg+xml", url: makeReceiptImg("AUTO PARTS SUPPLY", "5W-30 Oil 6qt + OEM Filter", "42.85", "2026-10-12")}]},
    {id: "rec-p2", vehicle_id: "demo-pickup", date: "2026-08-04", miles: 74200, type: "maintenance", category: "tires", title: "Tire Rotation & Brake Pad Check", shop: "Main St Tire", cost_usd: 35.00, notes: "Front pads 6mm, rear 7mm. Torque lug nuts checked.", codes: [], added: 2, receipts: [{id: "r2", filename: "tire-rotation-invoice.svg", mime_type: "image/svg+xml", url: makeReceiptImg("MAIN ST TIRE & ALIGN", "4-Wheel Rotation + Inspect", "35.00", "2026-08-04")}]},
    {id: "rec-p3", vehicle_id: "demo-pickup", date: "2026-05-19", miles: 69500, type: "maintenance", category: "air_filter", title: "Engine Air Filter & Cabin Filter", shop: "DIY Garage", cost_usd: 38.40, notes: "Swapped both filters after spring pollen.", codes: [], added: 1, receipts: []},
    {id: "rec-c1", vehicle_id: "demo-camry", date: "2026-09-22", miles: 56200, type: "maintenance", category: "oil_change", title: "Mobil 1 Extended Performance 0W-20", shop: "DIY Garage", cost_usd: 54.20, notes: "Extended 10,000 mi full synthetic + cartridge filter.", codes: [], added: 2, receipts: [{id: "r3", filename: "mobil1-ep-receipt.svg", mime_type: "image/svg+xml", url: makeReceiptImg("PARTS WAREHOUSE", "Mobil 1 EP 0W-20 + Filter", "54.20", "2026-09-22")}]},
    {id: "rec-c2", vehicle_id: "demo-camry", date: "2026-03-11", miles: 52100, type: "maintenance", category: "tires", title: "Tire Rotation & Balance", shop: "City Tire", cost_usd: 45.00, notes: "Even wear across all four corners.", codes: [], added: 1, receipts: []},
    {id: "rec-w1", vehicle_id: "demo-wrangler", date: "2026-10-01", miles: 88900, type: "maintenance", category: "oil_change", title: "Amsoil Signature Series 5W-30", shop: "DIY Garage", cost_usd: 78.90, notes: "Amsoil Signature + EaO filter for off-road severe duty.", codes: [], added: 2, receipts: [{id: "r4", filename: "amsoil-signature-receipt.svg", mime_type: "image/svg+xml", url: makeReceiptImg("AMSOIL DEALER", "Signature 5W-30 + EaO Filter", "78.90", "2026-10-01")}]},
    {id: "rec-w2", vehicle_id: "demo-wrangler", date: "2026-04-15", miles: 81000, type: "maintenance", category: "brakes", title: "Front & Rear Brake Pads + Fluid Bleed", shop: "Trail 4x4 Shop", cost_usd: 310.00, notes: "DOT 4 flush + ceramic pads.", codes: [], added: 1, receipts: []},
  ];

  /* ---- spark_auto/maintenance.py in JS ---- */
  function addMonths(iso, mo) {
    const [y, m, d] = iso.split("-").map(Number);
    const dt = new Date(Date.UTC(y, m - 1 + mo, Math.min(d, 28)));
    return dt.toISOString().slice(0, 10);
  }
  function computeSchedule(v) {
    const spec = v.oil_spec, odo = Math.max(0, +v.mileage || 0), mult = +spec.severe_multiplier || 1.0;
    const vEntries = entries.filter(e => e.vehicle_id === v.id);
    const nowMs = Date.now(), counts = {overdue: 0, due_soon: 0, ok: 0}, items = [];
    for (const item of D.maint.schedule) {
      let baseMi = item.factory_miles, baseMo = item.factory_months, adjusted = false, sourceLabel = "Factory schedule";
      if (item.adjustable_by_oil) {
        baseMi = spec.interval_miles; baseMo = spec.interval_months;
        adjusted = spec.preset_id !== "factory_conv" || baseMi !== item.factory_miles;
        sourceLabel = spec.brand;
      }
      const sevApplied = item.severe_sensitive && mult < 0.999;
      const effMi = sevApplied ? Math.round((baseMi * mult) / 250) * 250 : baseMi;
      const effMo = sevApplied ? Math.max(3, Math.round(baseMo * mult)) : baseMo;
      if (sevApplied) adjusted = true;
      const matches = vEntries.filter(e => (e.type === "maintenance" || e.type === "repair") && (e.category === item.category || item.keywords.some(kw => (e.title + " " + e.notes).toLowerCase().includes(kw))));
      matches.sort((a, b) => b.date.localeCompare(a.date) || (b.miles || 0) - (a.miles || 0));
      const last = matches[0] || null;
      let nextDueMi;
      if (last && last.miles != null) nextDueMi = last.miles + effMi;
      else {
        const cyc = Math.floor(odo / effMi), prev = cyc * effMi;
        nextDueMi = (prev > 0 && (odo - prev) <= Math.max(1500, Math.round(effMi * 0.15))) ? prev : (cyc + 1) * effMi;
      }
      const remMi = nextDueMi - odo;
      let nextDate, daysRem;
      if (last && last.date) { nextDate = addMonths(last.date, effMo); daysRem = Math.round((Date.parse(nextDate) - nowMs) / 864e5); }
      else { daysRem = Math.round((remMi / 1000) * 30); nextDate = new Date(nowMs + daysRem * 864e5).toISOString().slice(0, 10); }
      let status = "ok", urgency = "safe";
      if (remMi <= 0 || (last && daysRem <= 0)) { status = "overdue"; urgency = "stop"; }
      else if (remMi <= 1000 || (last && daysRem <= 30)) { status = "due_soon"; urgency = "soon"; }
      counts[status]++;
      items.push({id: item.id, name: item.name, category: item.category, factory_miles: item.factory_miles, effective_miles: effMi, effective_months: effMo, adjusted, source_label: sourceLabel, severe_applied: sevApplied, last_miles: last ? last.miles : null, last_date: last ? last.date : null, next_due_miles: nextDueMi, miles_remaining: remMi, next_due_date: nextDate, days_remaining: daysRem, status, urgency});
    }
    const ord = {overdue: 0, due_soon: 1, ok: 2};
    items.sort((a, b) => ord[a.status] - ord[b.status] || a.miles_remaining - b.miles_remaining);
    return {vehicle: v, mileage: odo, oil_spec: spec, counts, items, presets: D.maint.presets, severe_modes: D.maint.severe_modes};
  }

  /* ---- spark_auto/audio_diag.py in JS ---- */
  function analyzeAudio(body) {
    if (body.profile && D.audio.sim[body.profile]) return D.audio.sim[body.profile];
    const spec = body.spectrum_db || [], sr = body.sample_rate || 24000, nyq = sr / 2, crest = +(body.crest_factor || 1.8), cad = +(body.cadence_hz || 0), jit = +(body.cadence_jitter || 0.1);
    if (!spec.length) fail("No audio spectrum provided.");
    const sorted = [...spec].sort((a, b) => a - b), floor = sorted[Math.floor(sorted.length / 3)] ?? -75;
    const band = (lo, hi) => {
      const i0 = Math.max(1, Math.floor(lo / nyq * spec.length)), i1 = Math.min(spec.length, Math.max(i0 + 1, Math.floor(hi / nyq * spec.length)));
      const sl = spec.slice(i0, i1), mean = sl.reduce((a, b) => a + b, 0) / sl.length, peak = Math.max(...sl);
      return {mean, peak, peakHz: Math.round((i0 + sl.indexOf(peak)) / spec.length * nyq)};
    };
    const low = band(40, 180), knock = band(80, 450), hum = band(120, 380), grind = band(1200, 4200), squeal = band(2200, 5800), hiss = band(4500, 11000);
    const maxV = Math.max(...spec.slice(1)), domHz = Math.round(spec.indexOf(maxV) / spec.length * nyq);
    const sc = {
      rod_knock: Math.min(98, (knock.peak - floor > 14 ? Math.min(40, (knock.peak - floor - 10) * 1.4) : 0) + (crest >= 3.2 ? Math.min(35, (crest - 2.6) * 14) : 0) + (cad >= 5.5 && cad <= 40 ? 25 : 0)),
      belt_squeal: Math.min(98, (squeal.peak - floor > 18 && squeal.peak - squeal.mean > 7 ? Math.min(55, (squeal.peak - floor - 12) * 1.5) + Math.min(35, (squeal.peak - squeal.mean) * 2.2) : 0)),
      bearing_hum: Math.min(98, hum.peak - floor > 25 ? Math.min(45, (hum.peak - floor - 12) * 1.6) + (crest < 2.6 && cad < 4.5 ? 32 : 0) + ((hum.peak - hiss.mean) > 15 ? 18 : 0) : 0),
      misfire_cadence: Math.min(98, (low.peak - floor > 12 ? Math.min(36, (low.peak - floor - 8) * 1.4) : 0) + (cad >= 3.5 && cad <= 18 ? 24 : 0) + (jit >= 0.32 ? Math.min(36, jit * 60) : 0)),
      vacuum_hiss: Math.min(98, (hiss.mean - floor > 12 ? Math.min(55, (hiss.mean - floor - 8) * 2.2) + ((hiss.peak - hiss.mean) < 9 ? 35 : 0) : 0)),
      brake_grind: Math.min(98, (grind.mean - floor > 14 ? Math.min(52, (grind.mean - floor - 10) * 2.0) + ((grind.peak - grind.mean) < 12 ? 34 : 0) : 0)),
    };
    sc.healthy_idle = Math.max(5, Math.min(95, 92 - Math.max(...Object.values(sc))));
    const matches = D.audio.profiles.map(p => ({...p, confidence: +sc[p.id].toFixed(1)})).sort((a, b) => b.confidence - a.confidence);
    return {top: matches[0], matches, dominant_hz: domHz, cadence_hz: cad, crest_factor: crest, cadence_jitter: jit, simulated: false, spectrum_db: spec.slice(0, 256), disclaimer: D.audio.disclaimer, local_only: true};
  }

  /* ---- spark_auto/cam_copilot.py in JS ---- */
  function wrenchCoach(body) {
    const ori = D.copilot.orientations.find(o => o.id === (body.orientation || "facing")) || D.copilot.orientations[0];
    const lh = !!body.left_hand, goal = body.goal === "tighten" ? "tighten" : "loosen", clk = +body.handle_clock === 6 ? 6 : 12;
    const flip = Boolean(ori.mirror) !== lh, loosen = flip ? "CW" : "CCW", tighten = flip ? "CCW" : "CW", active = goal === "loosen" ? loosen : tighten;
    const pull12 = active === "CW" ? "RIGHT" : "LEFT", pull6 = active === "CW" ? "LEFT" : "RIGHT", pullNow = clk === 12 ? pull12 : pull6;
    const warnings = [];
    if (lh) warnings.push("LEFT-HAND (REVERSE) THREAD ACTIVE: direction is opposite of normal bolts!");
    if (ori.mirror) warnings.push("REAR-FACING BOLT: Because the bolt faces AWAY from you, your view is mirrored — follow the arrow below, not instinct!");
    if (ori.upside_down) warnings.push("UPSIDE-DOWN CHECK: Confirm you are looking at the bolt head itself; picture a clock face glued onto the bolt head.");
    const vlm = body.frame_b64 ? {used: false, status: "hook_ready", message: "Frame captured locally in browser. In the installed app, point SPARK_AUTO_VLM_URL at a local vision model for automatic bolt recognition."} : {used: false, status: "no_frame", message: "HUD mode active."};
    return {orientation: ori.id, orientation_label: ori.label, left_hand: lh, goal, handle_clock: clk, loosen_dir: loosen, tighten_dir: tighten, active_dir: active, active_arrow: active === "CW" ? "↻" : "↺", pull_cue: `Handle at ${clk} o'clock → pull ${pullNow} (${active === "CW" ? "Clockwise ↻" : "Counter-Clockwise ↺"}) to ${goal.toUpperCase()}`, warnings, vlm, local_note: D.copilot.local_note};
  }
  function meterCoach(body) {
    const m = D.copilot.modes.find(x => x.id === (body.mode || "dc_v")) || D.copilot.modes[0];
    const actRed = body.red_jack_actual || m.red_jack, actBlk = body.black_jack_actual || m.black_jack;
    const warns = []; let ok = true;
    if (actBlk !== m.black_jack) { ok = false; warns.push(`Move BLACK probe to ${m.black_jack}.`); }
    if (actRed !== m.red_jack) {
      ok = false;
      warns.push(actRed === "10A" && m.id !== "amps" ? "STOP! RED probe is in the 10A jack — touching voltage now creates a DEAD SHORT and blows the meter fuse! Move RED to V/Ω/mA." : `Move RED probe from ${actRed} to ${m.red_jack} before measuring ${m.label}.`);
    }
    const raw = String(body.reading || "").trim(), up = raw.toUpperCase(), ol = /\bO\.?L\b/.test(up) || up === "OPEN";
    const numM = up.match(/([+-]?\d+(?:\.\d+)?)\s*(MV|V|KΩ|MΩ|Ω|MA|A)?/);
    let val = numM ? parseFloat(numM[1]) : null;
    if (val != null && numM[2] === "MV") val /= 1000;
    if (val != null && numM[2] === "MA") val /= 1000;
    if (val != null && numM[2] === "KΩ") val *= 1000;
    let verdict = "info", headline = "Enter a meter reading or tap a preset below", meaning = `Verify BLACK in ${m.black_jack} and RED in ${m.red_jack}.`, range = "";
    const tgt = body.target || "battery";
    if (!ok) { verdict = "stop"; headline = "Fix probe jack placement BEFORE touching leads"; meaning = warns.join(" "); }
    else if (ol) { verdict = m.id === "dc_v" ? "soon" : "stop"; headline = "OL — Open Circuit / Broken Path"; meaning = "No electrical path between probes (blown fuse or open winding)."; range = "< 1 Ω (fuse) or 10–100 Ω (solenoid)"; }
    else if (val != null) {
      if (m.id === "dc_v") {
        if (tgt === "sensor_5v") { range = "4.85 – 5.15 V"; verdict = val >= 4.85 && val <= 5.15 ? "safe" : val < 0.5 ? "stop" : "soon"; headline = `${val.toFixed(2)} V — ${verdict === "safe" ? "5V Reference Good" : "Out of 5V Spec"}`; meaning = verdict === "safe" ? "Clean 5V ECU sensor reference." : "Check ECU fuse or shorted 5V sensor."; }
        else if (tgt === "alternator" || val >= 13.3) { range = "13.7 – 14.7 V (running)"; verdict = val >= 13.7 && val <= 14.8 ? "safe" : val > 14.8 ? "stop" : "soon"; headline = `${val.toFixed(2)} V — ${verdict === "safe" ? "Charging System Healthy" : val > 14.8 ? "Overcharging!" : "Weak Charging"}`; meaning = verdict === "safe" ? "Alternator charging normally." : val > 14.8 ? "Voltage regulator fault (>14.8 V)." : "Check belt and alternator."; }
        else { range = "12.4 – 12.7 V (key off)"; verdict = val >= 12.4 ? "safe" : val >= 12.0 ? "soon" : "stop"; headline = `${val.toFixed(2)} V — ${verdict === "safe" ? "Battery Fully Charged" : verdict === "soon" ? "Battery Low" : "Discharged / Dead Battery"}`; meaning = verdict === "safe" ? "Healthy resting 12V battery." : "Charge and load-test the battery."; }
      } else if (m.id === "ohms") {
        range = "0.5–2 Ω (coil) · 20–40 Ω (solenoid)";
        verdict = val < 0.05 ? "stop" : (tgt === "coil" ? (val >= 0.3 && val <= 3 ? "safe" : "soon") : (val >= 10 && val <= 80 ? "safe" : "soon"));
        headline = `${val.toFixed(1)} Ω — ${verdict === "safe" ? "Resistance In Range" : verdict === "stop" ? "Dead Short" : "Check Manual Spec"}`;
        meaning = verdict === "safe" ? "Component winding measures healthy." : "Compare against your factory manual.";
      } else if (m.id === "continuity") {
        range = "< 1.0 Ω with beep"; verdict = val <= 1 ? "safe" : val <= 5 ? "soon" : "stop";
        headline = `${val.toFixed(1)} Ω — ${verdict === "safe" ? "Good Continuity" : "High Resistance / Corroded Path"}`;
        meaning = verdict === "safe" ? "Solid fuse/wire path." : "Clean corroded terminals or inspect wiring.";
      } else if (m.id === "amps") {
        range = "< 0.050 A (50 mA) asleep"; const ma = Math.round(val * 1000);
        verdict = val <= 0.05 ? "safe" : val <= 0.1 ? "soon" : "stop";
        headline = `${val.toFixed(3)} A (${ma} mA) — ${verdict === "safe" ? "Normal Sleep Draw" : verdict === "soon" ? "Borderline Draw" : "Active Parasitic Draw!"}`;
        meaning = verdict === "safe" ? "Normal asleep battery draw." : "Pull or voltage-drop test fuses to isolate the draining circuit.";
      }
    }
    const vlm = body.frame_b64 ? {used: false, status: "hook_ready", message: "Frame captured locally in browser. In the installed app, point SPARK_AUTO_VLM_URL at a local VLM/OCR model for automatic LCD readout."} : {used: false, status: "no_frame", message: "HUD mode active."};
    return {mode: m.id, label: m.label, dial: m.dial, expected_red_jack: m.red_jack, expected_black_jack: m.black_jack, actual_red_jack: actRed, actual_black_jack: actBlk, probes_ok: ok, jack_warnings: warns, power_state: m.power_state, connection: m.connection, test_points: m.test_points, pre_touch_checks: m.pre_touch_checks, presets: m.presets, reading: raw, verdict, headline, meaning, expected_range: range, vlm, local_note: D.copilot.local_note};
  }

  /* ---- spark_auto/manual.py: words, and the pages that fit them ---- */
  function tokens(text) {
    const out = [];
    for (const w of text.toLowerCase().match(/[a-z0-9]+(?:[.\-/][a-z0-9]+)*/g) || [])
      for (const x of [w, ...(/[a-z].*[\-/]|[\-/].*[a-z]/.test(w) ? w.split(/[.\-/]/) : [])]) if (x && !stop.has(x)) out.push(Object.hasOwn(D.same, x) ? D.same[x] : x);
    return out;
  }
  const count = l => { const m = new Map(); l.forEach(w => m.set(w, (m.get(w) || 0) + 1)); return m; };
  const pages = D.pages.map(([file, page, text]) => { const c = count(tokens(text)); return {where: file.split("/").pop() + (page ? `, page ${page}` : ""), text, c, size: [...c.values()].reduce((a, b) => a + b, 0), head: new Set(tokens(text.split("\n")[0]))}; });
  const df = count(pages.flatMap(p => [...p.c.keys()])), avg = pages.reduce((s, p) => s + p.size, 0) / pages.length, TIGHT = new RegExp(D.tight, "i");
  function search(q, n, torque) {
    const N = pages.length, idf = new Map(); for (const w of new Set(tokens(q))) if (df.has(w)) idf.set(w, Math.log(1 + (N - df.get(w) + .5) / (df.get(w) + .5)));
    const out = [];
    for (const p of pages) {
      let s = 0, h = 0;
      for (const [w, v] of idf) { const c = p.c.get(w); if (c) s += v * c * 2.4 / (c + 1.4 * (.3 + .7 * p.size / avg)); if (p.head.has(w)) h += v; }
      if (s) out.push([(s + .6 * h) * (torque && TIGHT.test(p.text) ? 1.5 : 1), p]);
    }
    out.sort((a, b) => b[0] - a[0]);
    return out.slice(0, n).filter(x => x[0] >= out[0][0] * .35).map(x => x[1]);
  }
  const found = (q, n) => q.trim() ? search(q, n).map(p => ({where: p.where, text: p.text})) : [];

  /* ---- spark_auto/server.py: codes and lookup ---- */
  function codesIn(text) {
    const r = /([PCBU])[ \-]?([0-3O])([0-9A-FO]{3})(?![A-Z0-9])/gi, out = []; let m;
    while ((m = r.exec(text))) {
      if (m.index && /[A-Z0-9]/i.test(text[m.index - 1])) { r.lastIndex = m.index + 1; continue; }
      if (/\d/.test(m[2] + m[3])) out.push((m[1] + (m[2] + m[3]).replace(/o/gi, "0")).toUpperCase());
    }
    return [...new Set(out)];
  }
  const aboutCode = c => ({id: c, area: c[0] === "P" && "02".includes(c[1]) ? D.areas[c[2]] || D.systems.P : D.systems[c[0]], maker: "13".includes(c[1]) && !(c[0] === "P" && c[1] === "3" && "456789ABCDEF".includes(c[2]))});
  const known = c => Object.hasOwn(D.codes, c) ? D.codes[c] : null, all = Object.keys(D.codes), brief = id => ({id, title: D.codes[id].title, urgency: D.codes[id].urgency});
  function codeParts(c) { const exact = baseCar.parts.filter(p => p.codes.includes(c)); return (exact.length ? exact : baseCar.parts.filter(p => p.codes.some(x => x.endsWith("*") && c.startsWith(x.slice(0, -1))))).map(p => p.id); }
  function lookup(q) {
    const codes = /^[0-3]\d{3}$/.test(q) ? ["P" + q] : codesIn(q), want = [...new Set(tokens(q))];
    const hit = text => { const t = tokens(text); return want.filter(w => t.some(x => x.startsWith(w))).length; };
    const rank = (rows, text) => want.length && !codes.length ? rows.map(r => [hit(text(r)), r]).filter(([n]) => n && n >= want.length * .6).sort((a, b) => b[0] - a[0]).map(x => x[1]) : [];
    return {query: q, codes: codes.map(c => known(c) ? {id: c, ...known(c)} : aboutCode(c)), near: codes.length ? all.filter(k => !codes.includes(k) && k.slice(0, 4) === codes[0].slice(0, 4)).slice(0, 6).map(brief) : [],
      found: rank(all, k => D.codes[k].title).slice(0, 8).map(brief), parts: rank(baseCar.parts, p => p.name + " " + p.words.join(" ")).slice(0, 8).map(p => p.id), jobs: rank(baseCar.jobs, j => j.title + " " + j.words.join(" ")).slice(0, 5).map(j => j.id), pages: found(q, 4)};
  }
  function codePage(c) {
    if (!codesIn(c).length) fail("That isn't a trouble code. They look like P0441.");
    const e = known(c), base = e ? {id: c, known: true, title: e.title, meaning: e.meaning, check_first: e.check_first, urgency: e.urgency, drive: D.drive[e.urgency]} : {...aboutCode(c), known: false};
    return {...base, parts: codeParts(c), jobs: baseCar.jobs.filter(j => j.codes.includes(c)).map(j => j.id), pages: found([c, e ? e.title : ""].join(" "), 3)};
  }

  /* ---- the demo scan ---- */
  let t0 = 0, state = "idle", last = 0;
  const LOOP = 8, frame = () => { const n = Math.floor((performance.now() - t0) / 1000); return n < D.frames.length ? n : D.frames.length - LOOP + (n - D.frames.length) % LOOP; };
  function scanState() {
    if (!t0) return {state: "idle"};
    if (state === "live" && performance.now() - t0 < 900) return {state: "connecting", demo: true, scan: null, live: null, verdicts: {}, message: ""};
    if (state === "live") last = frame();
    return {state, demo: true, message: "", scan: D.scan, ready: D.ready, ...D.frames[last]};
  }
  const scanNow = () => t0 && (state !== "live" || performance.now() - t0 >= 900) ? D.scan : null;
  function myCodes() {
    const scan = scanNow(), out = [];
    for (const [kind, l] of Object.entries(scan ? scan.codes : {})) for (const c of l || []) {
      const old = out.find(r => r.code === c), e = known(c);
      if (old) old.kinds.push(kind); else out.push({code: c, title: e ? e.title : "Not in the built-in list", urgency: e ? e.urgency : "", level: kind === "stored" ? "now" : "past", kinds: [kind], parts: codeParts(c).slice(0, 3)});
    }
    return {codes: out, scanned: !!scan, demo: !!scan, when: null};
  }

  /* ---- log & receipt vault in memory ---- */
  function logList(vid, kind, q) {
    const vmap = Object.fromEntries(VEHICLES.map(v => [v.id, v.name]));
    const ql = (q || "").trim().toLowerCase();
    return entries.filter(e => {
      if (vid && vid !== "all" && e.vehicle_id !== vid) return false;
      if (kind && kind !== "all" && e.type !== kind) return false;
      if (ql && !`${e.title} ${e.notes} ${e.shop} ${vmap[e.vehicle_id] || ""} ${(e.codes || []).join(" ")}`.toLowerCase().includes(ql)) return false;
      return true;
    }).map(e => ({...e, vehicle_name: vmap[e.vehicle_id] || e.vehicle_id}));
  }
  function logAdd(e) {
    const vid = e.vehicle_id || currentVid;
    if (!/^\d{4}-\d\d-\d\d$/.test(e.date || "")) fail("Pick a date.");
    if (new Date(e.date) > Date.now() + 864e5) fail("That date hasn't happened yet.");
    const typed = (e.codes || "").trim(), codes = codesIn(typed), miles = String(e.miles ?? "").replace(/,/g, "").trim(); let notes = (e.notes || "").trim(), title = (e.title || "").trim();
    if (typed && !codes.length) notes = (notes + "\nCode as typed: " + typed).trim();
    title ||= e.type === "scan" ? "Scan: " + (codes.join(", ") || "no codes") : "";
    if (!title) fail("Say what you did, in a few words.");
    if (miles && !/^\d{1,7}$/.test(miles)) fail("Miles should be just a number, like 63500.");
    const costRaw = String(e.cost_usd ?? "").replace(/[$,]/g, "").trim();
    const cost = costRaw ? +parseFloat(costRaw).toFixed(2) : null;
    const recs = [];
    if (e.receipt && e.receipt.data_base64) recs.push({id: "rec-" + Date.now(), filename: e.receipt.filename || "receipt.jpg", mime_type: e.receipt.mime_type || "image/jpeg", url: e.receipt.data_base64});
    const row = {id: "e-" + Date.now(), vehicle_id: vid, date: e.date, miles: miles ? +miles : null, type: e.type || "repair", category: e.category || "general", title, shop: (e.shop || "").trim(), cost_usd: isNaN(cost) ? null : cost, notes, codes, added: entries.length + 1, receipts: recs};
    entries.push(row);
    entries.sort((a, b) => b.date.localeCompare(a.date) || b.added - a.added);
    const v = VEHICLES.find(x => x.id === vid);
    if (v && row.miles != null && row.miles > v.mileage) v.mileage = row.miles;
    return {ok: true, entry: row};
  }
  function exportReport(vid, fmt) {
    const vlist = vid === "all" ? VEHICLES : [VEHICLES.find(x => x.id === vid) || curVehicle()];
    const list = logList(vid, "all", "");
    const total = list.reduce((s, e) => s + (e.cost_usd || 0), 0);
    if (fmt === "html") {
      const doc = `<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Service History · Spark Auto</title><style>body{font-family:system-ui,sans-serif;max-width:920px;margin:24px auto;padding:0 16px;color:#111}table{width:100%;border-collapse:collapse;margin-top:14px}th,td{border-bottom:1px solid #ddd;padding:8px;text-align:left}</style></head><body><h1>Vehicle Service History &amp; Receipt Log</h1><p>Exported locally by Spark Auto (Spark OS Lab) · ${list.length} records · Total $${total.toFixed(2)}</p>${vlist.map(v => `<h3>${escHtml(v.name)} — ${v.mileage.toLocaleString("en-US")} mi (${escHtml(v.oil_spec.label)})</h3>`).join("")}<table><thead><tr><th>Date</th><th>Vehicle</th><th>Miles</th><th>Service</th><th>Shop</th><th>Cost</th><th>Receipts</th></tr></thead><tbody>${list.map(e => `<tr><td>${escHtml(e.date)}</td><td>${escHtml(e.vehicle_name)}</td><td>${e.miles ?? "—"}</td><td><b>${escHtml(e.title)}</b></td><td>${escHtml(e.shop || "DIY")}</td><td>${e.cost_usd != null ? "$" + e.cost_usd.toFixed(2) : "—"}</td><td>${e.receipts.length}</td></tr>`).join("")}</tbody></table></body></html>`;
      return new Response(doc, {headers: {"Content-Type": "text/html; charset=utf-8"}});
    }
    return new Response(JSON.stringify({exported_by: "Spark Auto Demo", vehicles: vlist, total_cost_usd: +total.toFixed(2), entries: list}, null, 2), {headers: {"Content-Type": "application/json"}});
  }

  /* ---- spark_auto/assistant.py: the built-in guide ---- */
  function find(q, scan, about) {
    const want = new Set(tokens(q)); if (rx.drive.test(q)) want.delete("drive");
    let codes = codesIn(q); if (about.code) codes = [about.code, ...codes.filter(c => c !== about.code)];
    const now = Object.values(scan ? scan.codes : {}).flatMap(v => v || []), fromScan = !codes.length && !about.part && !about.job && rx.scan.test(q);
    if (fromScan) codes = [...new Set(now)];
    const score = (name, words, extra) => { const a = new Set(tokens(name)), b = new Set(tokens(words.join(" "))), c = new Set(tokens(extra)); let s = 0; for (const w of want) s += a.has(w) ? 3 : b.has(w) ? 2 : c.has(w) ? .5 : 0; return s + (a.size && [...a].every(w => want.has(w)) ? 1.5 : 0); };
    const best = (rows, n) => { rows.sort((a, b) => b[0] - a[0]); return rows.filter(r => r[0] >= 2 && r[0] >= rows[0][0] * .6).map(r => r[1]).slice(0, n); };
    let parts = best(baseCar.parts.map(p => [score(p.name, p.words, p.plain), p.id]), 4), jobs = best(baseCar.jobs.map(j => [score(j.title, j.words, j.intro), j.id]), 2);
    const feel = codes.length || about.part || about.job ? null : feelings.find(s => s.rx.test(q)) || null;
    if (feel) {
      parts = [...new Set(feel.parts.flatMap(w => { const t = tokens(w), p = baseCar.parts.find(x => { const n = new Set(tokens(x.name)); return t.every(y => n.has(y)); }); return p ? [p.id] : []; }))];
      jobs = parts.flatMap(p => baseCar.jobs.filter(j => j.main === p).map(j => j.id)).slice(0, 1);
    }
    if (fromScan && codes.length) { parts = []; jobs = []; }
    for (const c of codes.slice(0, 3).reverse()) {
      const spots = codeParts(c).slice(0, 3), fix = baseCar.jobs.filter(j => j.codes.includes(c)).map(j => j.id).slice(0, 1);
      parts = [...spots, ...parts.filter(p => !spots.includes(p))]; jobs = [...fix, ...jobs.filter(j => !fix.includes(j))];
    }
    if (about.job) jobs = [about.job, ...jobs.filter(j => j !== about.job)];
    if (by[about.part]) { const own = by[about.part].jobs; parts = [about.part, ...parts.filter(p => p !== about.part)]; jobs = jobs.filter(j => own.includes(j)); if (!jobs.length) jobs = own.slice(0, 1); }
    if (jobs.length && !parts.length) parts = job[jobs[0]].parts.slice(0, 2);
    const hint = [q, ...codes.slice(0, 2).filter(known).map(c => D.codes[c].title), ...codes.slice(0, 2), ...parts.slice(0, 1).map(p => by[p].name)].join(" ");
    return {codes: codes.slice(0, 3), parts: parts.slice(0, 4), jobs: jobs.slice(0, 2), pages: search(hint, 4, rx.torque.test(q)), feel};
  }
  function guide(q, pick, scan) {
    const on = k => rx[k].test(q), out = [], dots = l => l.map(r => "- " + r).join("\n"), tools = j => j.tools.map(t => t.name + (t.size ? ` (${t.size})` : "")).join(", "), f = pick.feel;
    if (on("scan") && !codesIn(q).length) out.push(!scan ? "**No scan yet.** Open Scan and tap Try the demo, then ask again." : `**The demo scan found ${[...new Set(Object.values(scan.codes).flatMap(v => v || []))].join(", ") || "no codes"}.**`);
    if (f) out.push(`**${f.title}.**`, "**Can you drive it?** " + f.drive, "**Check first:**\n" + dots(f.check_first));
    for (const c of pick.codes.slice(0, 2)) {
      const e = known(c); if (!e) { out.push(`**${c}** isn't in the built-in list. ${"13".includes(c[1]) ? "Maker-specific codes are in your car's own manual." : "Look it up in your manual."}`); continue; }
      const said = [`**${c}: ${e.title}.** ${e.meaning}`, "**Can you drive it?** " + D.drive[e.urgency]];
      out.push(...(on("drive") ? said.reverse() : said), "**Check first:**\n" + dots(e.check_first));
    }
    const jobs = pick.jobs.map(i => job[i]), parts = pick.parts.map(i => by[i]), tightFirst = on("torque") && !on("steps"), fix = !!jobs.length && !f && (on("steps") || !!pick.codes.length && !on("drive"));
    const rows = fix ? jobs[0].specs : ([...parts.slice(0, 1), ...jobs.slice(0, 1)].find(x => x.specs.length) || {specs: []}).specs, how = "**How tight, how much:**\n" + dots(rows.map(s => `${s.what}: **${s.value}** (demo number, not for a real car)`));
    if (tightFirst && rows.length) out.push(how);
    else if (parts.length && !pick.codes.length && !fix && !f) {
      const p = parts[0];
      out.push(p.plain || p.held ? `**${p.name}.** ${p.plain}` + (p.place ? "\n\n**Where:** " + p.place : "") + (p.held ? "\n\n**How it's held:** " + p.held : "") : `**${p.name}.** Tap the button below to see it on the 3D model.`);
    }
    if (fix || jobs.length && !out.length) {
      const j = jobs[0]; out.push(`**The fix: ${j.title}.** ${j.intro}`); if (j.tools.length) out.push("**Tools:** " + tools(j));
      out.push(j.steps.map((s, i) => `${i + 1}. **${s.title}:** ${s.items.join(" ")}`).join("\n")); if (j.watch.length) out.push("**Watch out:**\n" + dots(j.watch));
    }
    if (rows.length && !tightFirst && !f && (fix || !on("drive"))) out.push(how);
    if (pick.pages.length && !jobs.length) for (const p of pick.pages.slice(0, out.length ? 2 : 3)) {
      const text = p.text.replace(/^#+\s*/gm, "").trim(); out.push(`**From your manual, ${p.where}:**\n${text.length < 700 ? text : text.slice(0, 700).replace(/ [^ ]*$/, "") + "…"}`);
    }
    if (!out.length) out.push("I couldn't match that to a part, job, code or manual page for this car. Try the part's name (\"purge valve\") or a code (\"P0441\").");
    return out.join("\n\n");
  }
  function chat(body) {
    const q = (body.question || "").trim(); if (!q) fail("Type a question first.");
    const before = (body.history || []).slice(-10).filter(h => h.role === "user" && h.text).pop(), about = {code: codesIn(body.code || "").length ? body.code.toUpperCase() : "", part: body.part || "", job: job[body.job] ? body.job : ""}, scan = scanNow();
    const pick = find(tokens(q).length > 2 || !before ? q : q + " " + before.text.slice(0, 4000), scan, about), title = pick.jobs.length ? job[pick.jobs[0]].title : pick.parts.length ? by[pick.parts[0]].name : "";
    return [{type: "meta", attachments: {parts: pick.parts.map(id => ({id, name: by[id].name})), jobs: pick.jobs.map(id => ({id, title: job[id].title})), codes: pick.codes.filter(known), pages: [...new Set(pick.pages.map(p => p.where))].slice(0, 4), log: title ? {codes: pick.codes, title} : null}},
      {type: "text", text: guide(q, pick, scan)}, {type: "done", engine: "guide", note: "From the built-in guide. Answers from your own AI model and your own manual: " + INSTALL.toLowerCase() + "."}];
  }

  /* ---- the same addresses the server has ---- */
  function vehiclesPayload() {
    return {
      vehicles: VEHICLES.map(v => {
        const sc = computeSchedule(v), vLogs = entries.filter(e => e.vehicle_id === v.id);
        return {...v, alerts: sc.counts, log_count: vLogs.length, receipt_count: vLogs.reduce((n, e) => n + e.receipts.length, 0)};
      }),
      current: currentVid,
      folder: "vehicles/",
      folders: ["demo-pickup"],
    };
  }
  function addVehicle(body) {
    const yr = String(body.year || "").trim(), make = String(body.make || "").trim(), model = String(body.model || "").trim(), trim = String(body.trim || "").trim();
    const name = String(body.name || [yr, make, model, trim].filter(Boolean).join(" ")).trim();
    if (!name) fail("Enter a vehicle name, or year, make and model.");
    const mi = String(body.mileage ?? "0").replace(/,/g, "").trim();
    if (mi && !/^\d{1,7}$/.test(mi)) fail("Mileage should be a whole number.");
    const id = name.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 40) + "-" + (VEHICLES.length + 1);
    const v = {id, name, year: yr ? +yr : null, make, model_name: model, trim, engine: String(body.engine || "").trim(), vin: String(body.vin || "").toUpperCase().slice(0, 17), plate: String(body.plate || "").toUpperCase().slice(0, 16), mileage: mi ? +mi : 0, mileage_source: "manual", mileage_updated: new Date().toISOString().slice(0, 10), oil_spec: mkOil((body.oil_spec || {}).preset_id || "factory_conv", "normal"), demo: true, parts: baseCar.parts.length, jobs: baseCar.jobs.length, model: baseCar.model, notes: [], error: "", manual: D.garage.cars[0].manual};
    VEHICLES.push(v);
    if (body.select) currentVid = v.id;
    return {ok: true, vehicle: v};
  }

  function answer(path, body) {
    const u = new URL(path, "http://demo"), q = k => (u.searchParams.get(k) || "").trim();
    switch (u.pathname) {
      case "/api/start": return {car: carFor(curVehicle()), codes: D.start.codes};
      case "/api/lookup": return lookup(q("q"));
      case "/api/code": return codePage(q("id").toUpperCase());
      case "/api/pages": return {pages: found(q("q"), 3)};
      case "/api/my-codes": return myCodes();
      case "/api/log": return body ? logAdd(body) : {entries: logList(q("vehicle_id") || currentVid, q("type") || "all", q("q") || "")};
      case "/api/scan": return scanState();
      case "/api/scan/start": t0 = performance.now(); state = "live"; last = 0; return scanState();
      case "/api/scan/stop": scanState(); state = "idle"; return scanState();
      case "/api/ai": return {ready: false, off: true, name: "", models: [], model: "", fixed: false};
      case "/api/garage": return D.garage;
      case "/api/vehicles": return body ? addVehicle(body) : vehiclesPayload();
      case "/api/vehicles/select":
      case "/api/car": {
        const v = VEHICLES.find(x => x.id === (body && body.id)); if (!v) fail("Vehicle not found.");
        currentVid = v.id; return {ok: true, start: {car: carFor(v), codes: D.start.codes}};
      }
      case "/api/vehicles/mileage": {
        const v = VEHICLES.find(x => x.id === (body.vehicle_id || currentVid)) || curVehicle();
        const mi = String(body.mileage ?? "").replace(/,/g, "").trim();
        if (!/^\d{1,7}$/.test(mi)) fail("Mileage should be a whole number.");
        v.mileage = +mi; v.mileage_source = body.source || "manual";
        return {ok: true, ...computeSchedule(v)};
      }
      case "/api/maintenance": {
        const v = VEHICLES.find(x => x.id === (q("vehicle_id") || currentVid)) || curVehicle();
        return computeSchedule(v);
      }
      case "/api/maintenance/oil": {
        const v = VEHICLES.find(x => x.id === (body.vehicle_id || currentVid)) || curVehicle();
        v.oil_spec = mkOil(body.preset_id || "factory_conv", body.severe_mode || "normal", {interval_miles: body.interval_miles, interval_months: body.interval_months, brand: body.brand});
        return {ok: true, ...computeSchedule(v)};
      }
      case "/api/maintenance/complete": {
        const v = VEHICLES.find(x => x.id === (body.vehicle_id || currentVid)) || curVehicle();
        const item = D.maint.schedule.find(x => x.id === body.item_id); if (!item) fail("Unknown maintenance item.");
        logAdd({vehicle_id: v.id, date: new Date().toISOString().slice(0, 10), miles: v.mileage, type: "maintenance", category: item.category, title: item.name, shop: "DIY", notes: `Completed ${item.name}.`});
        return {ok: true, ...computeSchedule(v)};
      }
      case "/api/audio/profiles": return {profiles: D.audio.profiles, disclaimer: D.audio.disclaimer};
      case "/api/audio/analyze": return analyzeAudio(body || {});
      case "/api/copilot/wrench": return wrenchCoach(body || {});
      case "/api/copilot/multimeter": return meterCoach(body || {});
    }
    return fail("Not found.");
  }
  async function ask(path, opt = {}) {
    try {
      const u = new URL(path, "http://demo");
      if (u.pathname === "/api/export") return exportReport(u.searchParams.get("vehicle_id") || currentVid, u.searchParams.get("format") || "json");
      const body = opt.body && JSON.parse(opt.body);
      return new Response(path === "/api/chat" ? chat(body).map(e => `data: ${JSON.stringify(e)}\n\n`).join("") : JSON.stringify(answer(path, body)));
    }
    catch (e) { if (!e.plain) throw e; return new Response(JSON.stringify({error: e.message}), {status: 400}); }
  }

  /* ---- the 3D truck: nothing of it loads until somebody asks ---- */
  const LOST = "The 3D truck didn't load. Check your connection, then try again.", mb = n => (n / 1e6).toFixed(1);
  let asked = false, go = null;
  const wants = () => { asked = true; if (go) go(); };
  function gate(box) {
    if (asked || !matchMedia("(max-width:820px)").matches && !(navigator.connection || {}).saveData) { asked = true; return; }
    box.innerHTML = `<div><button class="btn primary" type="button">Load the 3D truck, ${mb(D.truck.load)} MB</button></div>`;
    return new Promise(ok => { go = ok; box.querySelector("button").addEventListener("click", wants); }).then(() => { go = null; box.textContent = "Opening the 3D model…"; });
  }
  async function download(say) {
    if (!window.DecompressionStream) throw new Error("This browser is too old for the 3D truck. The codes, scan and guide still work.");
    let r, n = 0; const bits = [];
    try {
      r = await fetch("truck.bin"); if (!r.ok) throw 0;
      for (const read = r.body.getReader(); ;) { const {done, value} = await read.read(); if (done) break; bits.push(value); n += value.length; say(`Loading the 3D truck: ${Math.min(99, Math.round(n / D.truck.size * 100))}%`); }
    } catch { throw new Error(LOST); }
    return new Uint8Array(await new Response(new Blob(bits).stream().pipeThrough(new DecompressionStream("gzip"))).arrayBuffer());
  }
  function unpack(b) {
    const head = new DataView(b.buffer, b.byteOffset), [nj, np, nn, ni] = [0, 4, 8, 12].map(i => head.getUint32(i, true)), json = b.subarray(16, 16 + nj), doc = JSON.parse(new TextDecoder().decode(json));
    let P = 16 + nj, N = P + np * 6, I = N + nn * 3; const size = doc.buffers[0].byteLength, out = new ArrayBuffer(28 + nj + size), v = new DataView(out), at = 28 + nj;
    [0x46546c67, 2, out.byteLength, nj, 0x4e4f534a].forEach((x, i) => v.setUint32(i * 4, x, true)); new Uint8Array(out, 20, nj).set(json); v.setUint32(20 + nj, size, true); v.setUint32(24 + nj, 0x004e4942, true);
    const step = x => x >>> 1 ^ -(x & 1);
    for (const a of doc.accessors) {
      const o = at + (doc.bufferViews[a.bufferView].byteOffset || 0), n = a.count;
      if (a.componentType === 5126) { for (let k = 0; k < 3; k++) for (let i = 0, x = 0; i < n; i++) { const q = P + i + k * 2 * np; x += step(b[q] | b[q + np] << 8); v.setFloat32(o + i * 12 + k * 4, (x << 16 >> 16) / 1e4, true); } P += n; }
      else if (a.componentType === 5120) { for (let k = 0; k < 3; k++) for (let i = 0, x = 0; i < n; i++) { x += step(b[N + i + k * nn]); v.setInt8(o + i * 4 + k, x); } N += n; }
      else { for (let i = 0, x = 0; i < n; i++) { x += step(b[I + i] | b[I + i + ni] << 8); v.setUint16(o + i * 2, x, true); } I += n; }
    }
    return out;
  }
  const coming = new Map();
  const lib = f => { if (!coming.has(f)) coming.set(f, new Promise((ok, no) => { const s = document.createElement("script"); s.async = false; s.src = "vendor/three/" + f; s.onload = ok; s.onerror = () => { s.remove(); coming.delete(f); no(new Error(LOST)); }; document.head.append(s); })); return coming.get(f); };
  async function truck(say) {
    const [b] = await Promise.all([download(say), (async () => { await lib("three.min.js"); await Promise.all(["OrbitControls.js", "GLTFLoader.js"].map(lib)); })()]); say("Putting the truck together…"); await new Promise(z => setTimeout(z, 30));
    return new THREE.GLTFLoader().parseAsync(unpack(b), "");
  }

  const box = new Map(), store = {getItem: k => box.has(k) ? box.get(k) : null, setItem: (k, v) => { box.set(k, v); }, removeItem: k => { box.delete(k); }};
  const tag = `<span class="installs">${INSTALL}</span>`, get = `<a class="btn" href="${D.repo}#start-it" target="_blank" rel="noopener">How to install it, free</a>`;
  return {ask, store, wants, gate, truck, tag, get, LOST, unpack};
})();
