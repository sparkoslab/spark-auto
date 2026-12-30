// The page around the 3D view: parts list, part details, scanner and repair chat.
import { Viewer } from './viewer.js';

const $ = id => document.getElementById(id);
function el(tag, props = {}, ...kids) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k === 'class') node.className = v; else if (k === 'text') node.textContent = v;
    else if (k.startsWith('on')) node.addEventListener(k.slice(2), v); else if (k === 'style') node.style.cssText = v; else node.setAttribute(k, v);
  }
  for (const kid of kids.flat()) if (kid != null) node.append(kid);
  return node;
}
async function api(path, body) {
  const r = await fetch(path, body === undefined ? {} : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof data.detail === 'string' ? data.detail : `The server answered ${r.status}.`);
  return data;
}

const viewer = new Viewer($('view'));
const state = { vehicle: null, parts: new Map(), selected: null, codes: [], history: [], busy: false };
window.sparkAuto = { viewer, state };   // handy in the browser console, and used by the tests

// ---------- parts list ----------

function drawPartsList() {
  const list = $('parts-list'), q = $('search').value.trim().toLowerCase();
  list.replaceChildren();
  const faults = new Set(state.codes.flatMap(c => c.parts));
  for (const group of state.vehicle.groups) {
    const rows = state.vehicle.parts.filter(p => p.group === group.id && (!q || p.name.toLowerCase().includes(q) || group.name.toLowerCase().includes(q)));
    if (!rows.length) continue;
    list.append(el('div', { class: 'group-name' }, el('span', { class: 'dot', style: `background:${group.color || '#8a93a3'}` }), group.name));
    for (const p of rows) {
      list.append(el('button', { class: 'part-row' + (p.id === state.selected ? ' on' : '') + (faults.has(p.id) ? ' fault' : ''), 'data-part': p.id, text: p.name, onclick: () => selectPart(p.id, true) }));
    }
  }
  if (!list.children.length) list.append(el('p', { class: 'hint', text: 'No part matches that search.' }));
}

function selectPart(id, fly) {
  state.selected = id && state.parts.has(id) ? id : null;
  viewer.select(state.selected);
  if (state.selected) {
    if (!state.parts.get(id).xray && !viewer.state.xray) setXray(true);   // most parts sit behind body panels
    if (fly) viewer.focus(id);
    showTab('part');
  }
  drawPartsList(); drawPart(); drawChatContext();
}

function drawPart() {
  const box = $('tab-part'), p = state.parts.get(state.selected);
  if (!p) { box.replaceChildren(el('p', { class: 'hint', text: 'Tap a part on the vehicle or pick one from the list.' })); return; }
  const group = state.vehicle.groups.find(g => g.id === p.group);
  const kids = [el('h2', { text: p.name }), el('p', { class: 'sub', text: group ? group.name : '' })];
  if (p.notes) kids.push(el('p', { text: p.notes }));
  if (p.specs && p.specs.length) {
    kids.push(el('h3', { text: 'Numbers' }));
    for (const s of p.specs) {
      const demo = /demo placeholder/i.test(s.source);
      kids.push(el('div', { class: 'spec' + (demo ? ' demo' : '') }, el('small', { text: s.label }), el('b', { text: s.value }),
        el('small', { text: demo ? 'Demo value. Not for a real vehicle.' : 'Source: ' + s.source })));
    }
  }
  if (p.dtcs && p.dtcs.length) {
    kids.push(el('h3', { text: 'Codes that point here' }), el('div', { class: 'chips' }, p.dtcs.map(c => el('span', { class: 'chip code card', style: 'margin:0;padding:4px 9px', text: c }))));
  }
  kids.push(el('h3', { text: 'Need help with it?' }), el('button', { text: 'Ask the repair chat about this part', onclick: () => { showTab('chat'); $('chat-input').focus(); } }));
  box.replaceChildren(...kids);
}

// ---------- toolbar ----------

function setXray(on) { viewer.setXray(on); $('xray').setAttribute('aria-pressed', String(on)); }
$('xray').addEventListener('click', () => setXray(!viewer.state.xray));
$('hood').addEventListener('click', () => {
  const open = $('hood').getAttribute('aria-pressed') !== 'true';
  viewer.setHood(open); $('hood').setAttribute('aria-pressed', String(open));
});
$('explode').addEventListener('input', e => viewer.setExplode(e.target.value / 100));
$('reset').addEventListener('click', () => { $('explode').value = 0; viewer.setExplode(0); viewer.resetView(); });
$('search').addEventListener('input', drawPartsList);
viewer.onPick = id => selectPart(id, false);

// ---------- tabs ----------

function showTab(name) {
  for (const b of document.querySelectorAll('.tabs button')) b.setAttribute('aria-selected', String(b.dataset.tab === name));
  for (const t of ['parts', 'part', 'scan', 'chat']) $('tab-' + t).hidden = t !== name;
}
for (const b of document.querySelectorAll('.tabs button')) b.addEventListener('click', () => showTab(b.dataset.tab));
const small = window.matchMedia('(max-width: 900px)');
function placeParts() {   // on a phone the parts list lives in its own tab
  const home = small.matches ? $('tab-parts') : $('parts-panel');
  home.append($('search'), $('parts-list'));
  if (!small.matches && !$('tab-parts').hidden) showTab('part');
}
small.addEventListener('change', placeParts);

// ---------- scanner ----------

function partChips(ids) {
  return el('div', { class: 'chips' }, ids.map(id => el('button', { class: 'chip', 'data-part': id, text: state.parts.get(id)?.name || id, onclick: () => selectPart(id, true) })));
}
function codeCard(c, kind) {
  return el('div', { class: 'card', 'data-code': c.code },
    el('div', {}, el('span', { class: 'code', text: c.code }), el('span', { class: 'badge ' + c.severity, text: c.severity === 'unknown' ? kind : `${c.severity} · ${kind}` })),
    el('div', { text: c.title, style: 'font-weight:650;margin-top:4px' }),
    el('p', { class: 'sub', text: c.meaning, style: 'margin-top:4px' }),
    c.check_first.length ? el('div', {}, el('small', { class: 'hint', text: 'Check first, easiest first:' }), el('ol', {}, c.check_first.map(x => el('li', { text: x })))) : null,
    c.parts.length ? partChips(c.parts) : null,
    el('button', { style: 'margin-top:10px', text: `Ask the repair chat about ${c.code}`, onclick: () => { showTab('chat'); ask(`What does ${c.code} mean, how urgent is it, and what should I check first?`); } }));
}

async function scan() {
  const out = $('scan-out'), go = $('scan-go');
  go.disabled = true; go.textContent = 'Scanning…';
  try {
    const r = await api('/api/obd/scan', {});
    state.codes = [...r.stored, ...r.pending, ...r.permanent].filter((c, i, all) => all.findIndex(x => x.code === c.code) === i);
    viewer.setFaults(state.codes.flatMap(c => c.parts));
    if (state.codes.some(c => c.parts.length) && !viewer.state.xray) setXray(true);
    const kids = [];
    if (r.demo) kids.push(el('div', { class: 'banner', text: 'Demo mode: these codes come from a simulated adapter, not from a vehicle.' }));
    kids.push(el('div', { class: 'status' },
      el('div', {}, el('small', { text: 'Check engine light' }), r.mil_on == null ? 'Unknown' : r.mil_on ? 'On' : 'Off'),
      el('div', {}, el('small', { text: 'Codes found' }), String(state.codes.length)),
      el('div', {}, el('small', { text: 'Adapter' }), { mock: 'Simulated', serial: 'Serial port', ble: 'Bluetooth LE' }[r.adapter] || r.adapter), el('div', {}, el('small', { text: 'Vehicle protocol' }), r.protocol)));
    for (const [kind, label] of [['stored', 'stored'], ['pending', 'pending'], ['permanent', 'permanent']]) for (const c of r[kind]) kids.push(codeCard(c, label));
    if (!state.codes.length) kids.push(el('p', { class: 'hint', text: 'No trouble codes reported.' }));
    const live = Object.entries(r.live || {});
    if (live.length) kids.push(el('h3', { text: 'Live readings' }), el('div', { class: 'status' }, live.map(([k, v]) => el('div', {}, el('small', { text: k.replaceAll('_', ' ') }), `${v.value} ${v.unit}`))));
    out.replaceChildren(...kids);
  } catch (e) {
    out.replaceChildren(el('div', { class: 'banner bad', text: e.message }));
  }
  go.disabled = false; go.textContent = 'Scan again';
  drawPartsList(); drawChatContext();
}
$('scan-go').addEventListener('click', scan);

// ---------- repair chat ----------

function drawChatContext() {
  const kids = [];
  if (state.selected) kids.push(el('span', { class: 'chip card', style: 'margin:0;padding:4px 9px', text: 'Part: ' + state.parts.get(state.selected).name }));
  for (const c of state.codes) kids.push(el('span', { class: 'chip code card', style: 'margin:0;padding:4px 9px', text: c.code }));
  $('chat-context').replaceChildren(...kids);
}
function addMessage(who, text) {
  const node = el('div', { class: 'msg ' + who, text });
  $('chat-log').append(node); node.scrollIntoView({ block: 'end' });
  return node;
}
async function ask(text) {
  text = text.trim();
  if (!text || state.busy) return;
  state.busy = true;
  addMessage('you', text);
  const wait = addMessage('bot', 'Thinking…');
  try {
    const r = await api('/api/chat', { message: text, part_id: state.selected, dtcs: state.codes.map(c => c.code), history: state.history });
    wait.textContent = r.answer;
    wait.dataset.mode = r.mode;
    if (r.mode !== 'model') wait.prepend(el('div', { class: 'banner', style: 'margin:0 0 8px', text: 'No local model server answered. Showing what the vehicle data and your documents say.' }));
    if (r.parts.length) wait.append(el('div', { style: 'margin-top:8px' }, partChips(r.parts)));
    if (r.sources.length) wait.append(el('details', {}, el('summary', { text: `From your documents (${r.sources.length})` }), r.sources.map(s => el('pre', { text: `${s.file}, part ${s.chunk}\n${s.text}` }))));
    state.history.push({ role: 'user', content: text }, { role: 'assistant', content: r.answer });
  } catch (e) {
    wait.replaceChildren(el('div', { class: 'banner bad', style: 'margin:0', text: e.message }));
  }
  state.busy = false;
}
$('chat-form').addEventListener('submit', e => { e.preventDefault(); const t = $('chat-input').value; $('chat-input').value = ''; ask(t); });
$('chat-input').addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); $('chat-form').requestSubmit(); } });

// ---------- start ----------

(async () => {
  try {
    const [vehicle, health] = await Promise.all([api('/api/vehicle'), api('/api/health')]);
    state.vehicle = vehicle;
    state.parts = new Map(vehicle.parts.map(p => [p.id, p]));
    $('vehicle-name').textContent = vehicle.vehicle.name;
    document.title = `${vehicle.vehicle.name} · Spark Auto`;
    $('demo-flag').hidden = !health.obd.demo;
    $('hood').hidden = !vehicle.parts.some(p => p.hinge);
    await viewer.load(vehicle);
    placeParts(); drawPartsList(); drawChatContext();
    const missing = viewer.stats().missing;
    $('load-note').textContent = missing.length ? `Not found in the model file: ${missing.join(', ')}` : 'Drag to turn. Scroll or pinch to zoom. Tap a part.';
    $('load-note').classList.toggle('bad', missing.length > 0);
    window.sparkAuto.ready = true;
  } catch (e) {
    $('load-note').textContent = 'Could not load the vehicle: ' + e.message;
    $('load-note').classList.add('bad');
    window.sparkAuto.error = e.message;
  }
})();
