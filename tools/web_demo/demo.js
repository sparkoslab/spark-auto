/* Stands in for the Python server, so the same app runs as a plain web page. build.py puts the data above this file and the app's own
   scripts below it. Everything lives in memory: nothing is stored, nothing is sent, and it's all gone when the page closes.
   tests/test_web_demo.py asks this file and the real server the same questions and compares the answers. */
const DEMO = (() => {
  const D = DEMO_DATA, car = D.start.car, INSTALL = "Runs when you install it", rx = Object.fromEntries(Object.entries(D.intent).map(([k, v]) => [k, new RegExp(v, "i")]));
  const feelings = D.symptoms.map(s => ({...s, rx: new RegExp(s.match, "i")})), stop = new Set(D.stop), by = Object.fromEntries(car.parts.map(p => [p.id, p])), job = Object.fromEntries(car.jobs.map(j => [j.id, j]));
  const fail = m => { throw Object.assign(new Error(m), {plain: true}); };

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
  function codeParts(c) { const exact = car.parts.filter(p => p.codes.includes(c)); return (exact.length ? exact : car.parts.filter(p => p.codes.some(x => x.endsWith("*") && c.startsWith(x.slice(0, -1))))).map(p => p.id); }
  function lookup(q) {
    const codes = /^[0-3]\d{3}$/.test(q) ? ["P" + q] : codesIn(q), want = [...new Set(tokens(q))];
    const hit = text => { const t = tokens(text); return want.filter(w => t.some(x => x.startsWith(w))).length; };
    const rank = (rows, text) => want.length && !codes.length ? rows.map(r => [hit(text(r)), r]).filter(([n]) => n && n >= want.length * .6).sort((a, b) => b[0] - a[0]).map(x => x[1]) : [];
    return {query: q, codes: codes.map(c => known(c) ? {id: c, ...known(c)} : aboutCode(c)), near: codes.length ? all.filter(k => !codes.includes(k) && k.slice(0, 4) === codes[0].slice(0, 4)).slice(0, 6).map(brief) : [],
      found: rank(all, k => D.codes[k].title).slice(0, 8).map(brief), parts: rank(car.parts, p => p.name + " " + p.words.join(" ")).slice(0, 8).map(p => p.id), jobs: rank(car.jobs, j => j.title + " " + j.words.join(" ")).slice(0, 5).map(j => j.id), pages: found(q, 4)};
  }
  function codePage(c) {
    if (!codesIn(c).length) fail("That isn't a trouble code. They look like P0441.");
    const e = known(c), base = e ? {id: c, known: true, title: e.title, meaning: e.meaning, check_first: e.check_first, urgency: e.urgency, drive: D.drive[e.urgency]} : {...aboutCode(c), known: false};
    return {...base, parts: codeParts(c), jobs: car.jobs.filter(j => j.codes.includes(c)).map(j => j.id), pages: found([c, e ? e.title : ""].join(" "), 3)};
  }

  /* ---- the demo scan: numbers the real decoder read from the repo's pretend car, played back once a second ---- */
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

  /* ---- the log, for as long as the page is open ---- */
  let entries = [];
  function logAdd(e) {
    if (!/^\d{4}-\d\d-\d\d$/.test(e.date || "")) fail("Pick a date.");
    if (new Date(e.date) > Date.now() + 864e5) fail("That date hasn't happened yet.");
    const typed = (e.codes || "").trim(), codes = codesIn(typed), miles = (e.miles || "").replace(/,/g, "").trim(); let notes = (e.notes || "").trim(), title = (e.title || "").trim();
    if (typed && !codes.length) notes = (notes + "\nCode as typed: " + typed).trim();
    title ||= e.type === "scan" ? "Scan: " + (codes.join(", ") || "no codes") : "";
    if (!title) fail("Say what you did, in a few words.");
    if (miles && !/^\d{1,7}$/.test(miles)) fail("Miles should be just a number, like 63500.");
    entries.push({date: e.date, miles: miles ? +miles : null, type: e.type, title, notes, codes, added: entries.length});
    entries.sort((a, b) => b.date.localeCompare(a.date) || b.added - a.added);
    return {ok: true};
  }

  /* ---- spark_auto/assistant.py: the built-in guide ---- */
  function find(q, scan, about) {
    const want = new Set(tokens(q)); if (rx.drive.test(q)) want.delete("drive");
    let codes = codesIn(q); if (about.code) codes = [about.code, ...codes.filter(c => c !== about.code)];
    const now = Object.values(scan ? scan.codes : {}).flatMap(v => v || []), fromScan = !codes.length && !about.part && !about.job && rx.scan.test(q);
    if (fromScan) codes = [...new Set(now)];
    const score = (name, words, extra) => { const a = new Set(tokens(name)), b = new Set(tokens(words.join(" "))), c = new Set(tokens(extra)); let s = 0; for (const w of want) s += a.has(w) ? 3 : b.has(w) ? 2 : c.has(w) ? .5 : 0; return s + (a.size && [...a].every(w => want.has(w)) ? 1.5 : 0); };
    const best = (rows, n) => { rows.sort((a, b) => b[0] - a[0]); return rows.filter(r => r[0] >= 2 && r[0] >= rows[0][0] * .6).map(r => r[1]).slice(0, n); };
    let parts = best(car.parts.map(p => [score(p.name, p.words, p.plain), p.id]), 4), jobs = best(car.jobs.map(j => [score(j.title, j.words, j.intro), j.id]), 2);
    const feel = codes.length || about.part || about.job ? null : feelings.find(s => s.rx.test(q)) || null;
    if (feel) {
      parts = [...new Set(feel.parts.flatMap(w => { const t = tokens(w), p = car.parts.find(x => { const n = new Set(tokens(x.name)); return t.every(y => n.has(y)); }); return p ? [p.id] : []; }))];
      jobs = parts.flatMap(p => car.jobs.filter(j => j.main === p).map(j => j.id)).slice(0, 1);
    }
    if (fromScan && codes.length) { parts = []; jobs = []; }
    for (const c of codes.slice(0, 3).reverse()) {
      const spots = codeParts(c).slice(0, 3), fix = car.jobs.filter(j => j.codes.includes(c)).map(j => j.id).slice(0, 1);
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
  function answer(path, body) {
    const u = new URL(path, "http://demo"), q = k => (u.searchParams.get(k) || "").trim();
    switch (u.pathname) {
      case "/api/start": return D.start;
      case "/api/lookup": return lookup(q("q"));
      case "/api/code": return codePage(q("id").toUpperCase());
      case "/api/pages": return {pages: found(q("q"), 3)};
      case "/api/my-codes": return myCodes();
      case "/api/log": return body ? logAdd(body) : {entries: entries.slice()};
      case "/api/scan": return scanState();
      case "/api/scan/start": t0 = performance.now(); state = "live"; last = 0; return scanState();
      case "/api/scan/stop": scanState(); state = "idle"; return scanState();
      case "/api/ai": return {ready: false, off: true, name: "", models: [], model: "", fixed: false};
      case "/api/garage": return D.garage;
    }
    return fail("Not found.");
  }
  async function ask(path, opt = {}) {
    try { const body = opt.body && JSON.parse(opt.body); return new Response(path === "/api/chat" ? chat(body).map(e => `data: ${JSON.stringify(e)}\n\n`).join("") : JSON.stringify(answer(path, body))); }
    catch (e) { if (!e.plain) throw e; return new Response(JSON.stringify({error: e.message}), {status: 400}); }
  }

  /* ---- the 3D truck: nothing of it loads until somebody asks ---- */
  const LOST = "The 3D truck didn't load. Check your connection, then try again.", mb = n => (n / 1e6).toFixed(1);
  let asked = false, go = null;
  const wants = () => { asked = true; if (go) go(); };
  function gate(box) {      /* a refresh or a shared link isn't a request for a download on a phone */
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
  /* build.py stores each number as the step from the one before it, low and high bytes apart. This puts the .glb back together. */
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
  const coming = new Map();      /* each script once, even if Try again is pressed while one is still on its way */
  const lib = f => { if (!coming.has(f)) coming.set(f, new Promise((ok, no) => { const s = document.createElement("script"); s.async = false; s.src = "vendor/three/" + f; s.onload = ok; s.onerror = () => { s.remove(); coming.delete(f); no(new Error(LOST)); }; document.head.append(s); })); return coming.get(f); };
  async function truck(say) {
    const [b] = await Promise.all([download(say), (async () => { await lib("three.min.js"); await Promise.all(["OrbitControls.js", "GLTFLoader.js"].map(lib)); })()]); say("Putting the truck together…"); await new Promise(z => setTimeout(z, 30));
    return new THREE.GLTFLoader().parseAsync(unpack(b), "");
  }

  /* what the app would keep in the browser, kept in memory instead */
  const box = new Map(), store = {getItem: k => box.has(k) ? box.get(k) : null, setItem: (k, v) => { box.set(k, v); }, removeItem: k => { box.delete(k); }};
  const tag = `<span class="installs">${INSTALL}</span>`, get = `<a class="btn" href="${D.repo}#start-it" target="_blank" rel="noopener">How to install it, free</a>`;
  return {ask, store, wants, gate, truck, tag, get, LOST, unpack};
})();
