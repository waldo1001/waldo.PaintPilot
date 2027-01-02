import * as THREE from 'three';
import { OrbitControls } from '/static/three/OrbitControls.js';
import { colorTable, unpack } from '/static/scene.js';

const $ = (id) => document.getElementById(id);
const stage = $('stage');
const TOOLS = {
  smart_fill: ['Smart fill', 'Click a surface to fill it up to sharp edges'],
  bucket_fill: ['Bucket', 'Click an area to recolour it'],
  brush: ['Brush', 'Click for a spot, hold Shift and drag for a line'],
  lasso: ['Lasso', 'Hold Shift and draw around an area'],
};
let tool = 'smart_fill', color = 1, version = null, meshKey = null, palette = [], follow = false, busy = false;
let old = null, comparing = false, cut = 0.5, talked = [], wanted = 'last';  // before / after
let choices = [], shownChoices = '', review = null, pictures = [], names = [];
let page = 'hand', spots = [], chatVersion = null, toldModel = '', pace = 'normal', canChat = false, stats = [];
// The example: its three sentences while it is open, whether Claude Code can take them, and a click that is on its way.
let changes = [];  // colour changes during the print: toolhead, z, from, to, trouble
let changeNotes = [];  // what was found about those of the file on opening
let sentences = null, exampleKey = null, claudeReady = null, clicking = false, said = [], working = false;

const renderer = new THREE.WebGLRenderer({ antialias: true });
renderer.setPixelRatio(devicePixelRatio);
stage.append(renderer.domElement);
const scene = new THREE.Scene();
scene.background = new THREE.Color('#eceef1');
const camera = new THREE.OrthographicCamera(-1, 1, 1, -1, -5000, 5000);
camera.up.set(0, 0, 1);
const controls = new OrbitControls(camera, renderer.domElement);
controls.addEventListener('change', draw);
const light = new THREE.DirectionalLight('#ffffff', 2.4);
scene.add(new THREE.HemisphereLight('#ffffff', '#8890a0', 1.3), light, light.target);
const material = new THREE.MeshStandardMaterial({ vertexColors: true, flatShading: true, roughness: 0.6, alphaTest: 0.5, side: THREE.DoubleSide });
let body = null, pieces = null, drawn = false;
const outline = new THREE.Line(new THREE.BufferGeometry(), new THREE.LineBasicMaterial({ color: '#ff00ff', depthTest: false }));
outline.renderOrder = 9; outline.frustumCulled = false; scene.add(outline);

const nowColors = () => colorTable(palette.map((p) => [p.id, p.color]));

function draw() {
  if (drawn) return;
  drawn = true;
  requestAnimationFrame(() => {
    drawn = false;
    const back = new THREE.Vector3().subVectors(camera.position, controls.target).normalize();
    const up = new THREE.Vector3(0, 1, 0).applyQuaternion(camera.quaternion);
    const right = new THREE.Vector3(1, 0, 0).applyQuaternion(camera.quaternion);
    light.target.position.copy(controls.target);
    light.position.copy(controls.target).addScaledVector(back, 80).addScaledVector(up, 50).addScaledVector(right, -35);
    if (choices.length) drawChoices();
    else if (old && comparing) {
      const w = stage.clientWidth, h = stage.clientHeight, x = Math.round(w * cut);
      renderer.setScissorTest(true);
      showLayer(true); renderer.setScissor(0, 0, x, h); renderer.render(scene, camera);
      showLayer(false); renderer.setScissor(x, 0, w - x, h); renderer.render(scene, camera);
      renderer.setScissorTest(false);
    } else { showLayer(false); renderer.render(scene, camera); }
    if (!choices.length) placePins(back);
  });
}

function resize() {
  const w = stage.clientWidth, h = stage.clientHeight, half = (camera.top - camera.bottom) / 2;
  camera.left = -half * w / h; camera.right = half * w / h;
  camera.updateProjectionMatrix();
  renderer.setSize(w, h);
  draw();
}
new ResizeObserver(resize).observe(stage);

function look(azimuth, elevation, target, scale) {
  const a = azimuth * Math.PI / 180, e = Math.max(-89.9, Math.min(89.9, elevation)) * Math.PI / 180;
  controls.target.set(...target);
  camera.position.set(Math.sin(a) * Math.cos(e), -Math.cos(a) * Math.cos(e), Math.sin(e)).multiplyScalar(500).add(controls.target);
  const half = stage.clientHeight / scale / 2;
  camera.top = half; camera.bottom = -half; camera.zoom = 1;
  controls.update();
  resize();
}

// The server paints through the same camera, so a click means the same pixel there.
function cameraData() {
  const d = new THREE.Vector3().subVectors(camera.position, controls.target).normalize();
  return {
    azimuth: Math.atan2(d.x, -d.y) * 180 / Math.PI, elevation: Math.asin(Math.max(-1, Math.min(1, d.z))) * 180 / Math.PI,
    target: controls.target.toArray(), scale: stage.clientHeight * camera.zoom / (camera.top - camera.bottom),
    width: stage.clientWidth, height: stage.clientHeight,
  };
}

async function loadMesh() {
  const data = await (await fetch('/api/mesh')).arrayBuffer();
  const [nv, nt] = new Uint32Array(data, 0, 2);
  const v = new Float32Array(data, 8, nv * 3), t = new Uint32Array(data, 8 + nv * 12, nt * 3);
  const position = new Float32Array(nt * 9);
  for (let i = 0; i < t.length; i++) for (let k = 0; k < 3; k++) position[i * 3 + k] = v[t[i] * 3 + k];
  if (body) { scene.remove(body); body.geometry.dispose(); }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position', new THREE.BufferAttribute(position, 3));
  geometry.setAttribute('color', new THREE.BufferAttribute(new Uint8Array(nt * 12), 4, true));
  geometry.computeBoundingBox();
  body = new THREE.Mesh(geometry, material);
  body.frustumCulled = false;
  scene.add(body);
  const box = geometry.boundingBox, size = box.getSize(new THREE.Vector3());
  look(-30, 20, box.getCenter(new THREE.Vector3()).toArray(), 0.8 * Math.min(stage.clientHeight, stage.clientWidth) / Math.max(size.length() * 0.75, 1));
}

async function loadPaint() {
  const data = await (await fetch('/api/paint')).arrayBuffer();
  const color = body.geometry.attributes.color;
  if (pieces) { scene.remove(pieces); pieces.geometry.dispose(); }
  pieces = unpack(data, nowColors(), color.array, material);
  color.needsUpdate = true;
  if (pieces) scene.add(pieces);
  draw();
}

// ------------------------------------------------------------ before / after

// A layer is the whole model in other paint: the paint of before, or a variation.
function show(layer) {
  for (const l of [{ body, pieces }, old, ...choices]) if (l?.body) { l.body.visible = l === layer; if (l.pieces) l.pieces.visible = l === layer; }
  if (!layer) { if (body) body.visible = true; if (pieces) pieces.visible = true; }
}
const showLayer = (before) => show(before ? old : null);

function makeLayer(data, colors) {
  const rgba = new Uint8Array(body.geometry.attributes.color.array.length);
  const parts = unpack(data, colorTable(Object.entries(colors)), rgba, material);
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position', body.geometry.attributes.position);
  geometry.setAttribute('color', new THREE.BufferAttribute(rgba, 4, true));
  const layer = { body: new THREE.Mesh(geometry, material), pieces: parts };
  layer.body.frustumCulled = false; layer.body.visible = false;
  scene.add(layer.body);
  if (parts) { parts.visible = false; scene.add(parts); }
  return layer;
}

function dropLayer(layer) {
  layer.body.geometry.deleteAttribute('position');  // shared with the paint of now, dispose would free it there too
  for (const m of [layer.body, layer.pieces]) if (m) { scene.remove(m); m.geometry.dispose(); }
}

function dropOld() { if (old) dropLayer(old); old = null; }

// ------------------------------------------------------------ variations side by side

const cells = () => { const n = choices.length + 1, wide = n === 4 ? 2 : Math.min(n, 3); return { n, wide, high: Math.ceil(n / wide) }; };

function drawChoices() {
  const { n, wide, high } = cells(), W = stage.clientWidth, H = stage.clientHeight, w = W / wide, h = H / high;
  const { left, right, top, bottom } = camera, half = (top - bottom) / 2 * Math.max(1, (W / H) / (w / h));
  camera.top = half; camera.bottom = -half; camera.left = -half * w / h; camera.right = half * w / h;
  camera.updateProjectionMatrix();
  renderer.setScissorTest(true);
  for (let i = 0; i < n; i++) {
    const x = (i % wide) * w, y = H - (Math.floor(i / wide) + 1) * h;
    show(i ? choices[i - 1] : null);
    renderer.setViewport(x, y, w, h); renderer.setScissor(x, y, w, h); renderer.render(scene, camera);
  }
  renderer.setScissorTest(false); renderer.setViewport(0, 0, W, H);
  Object.assign(camera, { left, right, top, bottom }); camera.updateProjectionMatrix();
}

async function loadChoices(list) {
  const key = list.length ? `${meshKey}|${list.map((v) => v.name + v.colors).join('|')}|${lastLog.length}` : '';
  if (key === shownChoices) return;
  shownChoices = key;
  const ready = [];
  for (let i = 0; i < list.length; i++) {
    const answer = await fetch(`/api/paint?variation=${i}`);
    if (!answer.ok) { ready.forEach(dropLayer); shownChoices = ''; return; }
    ready.push(makeLayer(await answer.arrayBuffer(), JSON.parse(answer.headers.get('x-colors'))));
  }
  choices.forEach(dropLayer);
  choices = ready;
  if (choices.length) { compare(false); review = null; showReview(); }
  stage.querySelectorAll('.pin').forEach((p) => { p.hidden = Boolean(choices.length); });
  const { wide, high } = cells();
  $('choices').hidden = !choices.length;
  $('choices').style.gridTemplate = `repeat(${high}, 1fr) / repeat(${wide}, 1fr)`;
  $('choices').replaceChildren(...[{ name: 'As it is now' }, ...list].map((v, i) => element('div', {}, element('div', { className: 'pick' }, element('b', {}, v.name), ...(v.colors || []).slice(0, 4).map((c) => swatch(c, 'code', c)),
    element('button', { onclick: () => operate(i ? 'pick_variation' : 'drop_variations', i ? { number: i - 1 } : {}) }, i ? 'Pick this' : 'Keep this')))));
  draw();
}

// ------------------------------------------------------------ doubtful places, one at a time

function startReview(list, source) { endReview(); review = { from: { ...cameraData(), height: stage.clientHeight }, list: [...list], all: list.map((_, i) => i), at: 0, source }; compare(false); showReview(true); }

// Back to where he was looking from.
function endReview() {
  const from = review?.from;
  review = null; showReview();
  if (from) look(from.azimuth, from.elevation, from.target, from.scale);
}

function showReview(move = false) {
  $('review').hidden = !review;
  stage.querySelector('.pin.doubt')?.remove();
  if (!review) return draw();
  if (!review.list.length) { endReview(); return say('That was the last one'); }
  review.at = (review.at + review.list.length) % review.list.length;
  const d = review.list[review.at], colors = { 0: '#969aa0', ...Object.fromEntries(palette.map((p) => [p.id, p.color])) };
  const word = { missed: 'Missed?', stray: 'Loose bit?', thin: 'Too narrow to print?' }[d.kind];
  $('reviewText').replaceChildren(element('b', {}, `${word} `), swatch(colors[d.color], 'code'), ' in ', swatch(colors[d.beside], 'code'), ` ${review.at + 1} of ${review.list.length}`);
  review.pin = element('div', { className: 'pin doubt' }); stage.append(review.pin);
  if (move) look(d.azimuth, d.elevation, d.point, d.scale * Math.min(stage.clientWidth, stage.clientHeight) / 2200);
  draw();
}

async function decide(fix, all = false) {
  if (!review) return;
  const which = all ? review.list.map((_, i) => i) : [review.at];
  const chosen = which.map((i) => review.list[i]);
  if (review.source === 'thin') { if (fix && !(await operate('fix_doubts', { doubts: chosen }))) return; }
  else if (!(await chat({ do: 'doubts', message: review.source, which, fix }))) return;
  if (!review) return;
  review.list = review.list.filter((_, i) => !which.includes(i));
  showReview(true);
}
$('reviewFix').onclick = () => decide(true);
$('reviewFine').onclick = () => decide(false);
$('reviewAll').onclick = () => decide(true, true);
$('reviewNext').onclick = () => { review.at++; showReview(true); };
$('reviewClose').onclick = endReview;

// The moment to compare with: a message, or 'open' for the file as it was opened.
function moment() {
  const mine = talked.filter((m) => m.who === 'you' && !m.back);
  if (wanted === 'open' || !mine.length) return 'open';
  return mine.some((m) => String(m.id) === wanted) ? wanted : String(mine.at(-1).id);
}

function showMoments() {
  const short = (t) => (t.length > 34 ? t.slice(0, 33) + '...' : t);
  const mine = talked.filter((m) => m.who === 'you' && !m.back);
  const rows = [...(mine.length ? [['last', 'my last message']] : []), ['open', 'opening the file'], ...mine.slice(0, -1).reverse().map((m) => [String(m.id), `"${short(m.text)}"`])];
  $('since').replaceChildren(...rows.map(([value, name]) => element('option', { value }, name)));
  $('since').value = rows.some(([v]) => v === wanted) ? wanted : rows[0][0];
}

let loadingOld = false;
async function loadOld(log) {
  if (!comparing || !body || loadingOld) return;
  const since = moment();
  // Only an undo that goes back beyond that moment changes the paint of then.
  const key = (o) => `${meshKey}|${since}|${log.filter((r) => r.active && r.operation <= o).length}`;
  if (old && old.since === since && old.key === key(old.operation)) return;
  loadingOld = true;
  try {
    const answer = await fetch(`/api/paint?before=${since}`);
    if (!answer.ok) return say((await answer.json()).error);
    const operation = +answer.headers.get('x-operation');
    const layer = makeLayer(await answer.arrayBuffer(), JSON.parse(answer.headers.get('x-colors')));
    dropOld();
    old = Object.assign(layer, { since, operation, key: key(operation) });
    draw();
  } finally { loadingOld = false; }
}

let lastLog = [];
function compare(on) {
  comparing = on;
  $('compare').setAttribute('aria-pressed', on);
  $('sides').hidden = $('sinceRow').hidden = !on;
  if (on) { showMoments(); moveCut(cut); loadOld(lastLog); } else dropOld();
  draw();
}

function moveCut(x) {
  cut = Math.max(0.02, Math.min(0.98, x));
  $('cut').style.left = `${cut * 100}%`;
  $('cut').setAttribute('aria-valuenow', Math.round(cut * 100));
  $('sideBefore').style.right = `${100 - cut * 100}%`; $('sideAfter').style.left = `${cut * 100}%`;
  draw();
}
$('compare').onclick = () => { if (!choices.length) compare(!comparing); };
$('since').onchange = () => { wanted = $('since').value; loadOld(lastLog); };
$('cut').onpointerdown = (e) => { $('cut').setPointerCapture(e.pointerId); e.preventDefault(); $('cut').focus(); };
$('cut').onpointermove = (e) => { if ($('cut').hasPointerCapture(e.pointerId)) { const r = stage.getBoundingClientRect(); moveCut((e.clientX - r.left) / r.width); } };
$('cut').onkeydown = (e) => { const step = { ArrowLeft: -0.02, ArrowRight: 0.02 }[e.key]; if (step) { e.preventDefault(); moveCut(cut + step); } };

function element(tag, props = {}, ...children) {
  const e = Object.assign(document.createElement(tag), props);
  e.append(...children);
  return e;
}

const nameOf = (path) => path.split(/[\\/]/).pop();  // Windows paths have backslashes
const recipe = (parts) => parts.map((c) => `T${c.extruder ?? c.toolhead}${c.ratio ? ' ' + Math.round(c.ratio * 100) + '%' : ''}`).join(' + ');
const swatch = (c, name = 'chip', title = '') => { const e = element('span', { className: name, title }); e.style.background = c; return e; };
const mm = (z) => `${Number(z.toFixed(2))} mm`;

// A toolhead with a colour change has two rows: up to the height, and from it.
function paintName(p) {
  if (p.id === 0) return 'Unpainted (erase)';
  if (p.kind === 'later') return `Toolhead ${p.toolhead}, ${p.z === null ? 'second colour' : `from ${mm(p.z)}`}`;
  if (p.kind !== 'toolhead') return `Mix ${p.id}: ${recipe(p.components)}`;
  const change = changes.find((c) => c.toolhead === p.id && c.z !== null);
  return change ? `Toolhead ${p.id}, up to ${mm(change.z)}` : `Toolhead ${p.id}`;
}

function showPalette() {
  const share = Object.fromEntries(stats.map((s) => [s.color, s.percent]));
  const rows = [...palette, { id: 0, color: '#969aa0', kind: 'erase' }];
  $('strip').replaceChildren(...palette.map((p) => swatch(p.color, p.components ? 'chip mix' : 'chip', `${paintName(p)}, ${p.color}`)));
  $('palette').replaceChildren(...rows.map((p) => {
    const name = paintName(p);
    const b = element('button', { onclick: () => { color = p.id; showPalette(); }, title: p.filament || '' }, swatch(p.color), name, element('small', {}, share[p.id] ? share[p.id].toFixed(1) + '%' : ''));
    b.setAttribute('aria-pressed', color === p.id);
    const line = element('div', { className: 'line' }, b);
    if (p.kind === 'toolhead') {
      line.append(element('input', { type: 'color', value: p.color, title: `Colour of the filament in toolhead ${p.id}`, onchange: (e) => operate('set_toolhead_color', { toolhead: p.id, color: e.target.value }) }));
    }
    return line;
  }));
}

function showUnused(unused, kept) {
  const mixes = palette.filter((p) => p.components).length;
  const n = unused.length, k = kept.length;
  $('unusedMixes').replaceChildren(
    ...(n ? [element('p', {}, n === 1 ? `1 of ${mixes} mixes is not used on the model. It does not change the print.` : `${n} of ${mixes} mixes are not used on the model. They do not change the print.`)] : []),
    ...(k ? [element('p', {}, k === 1 ? '1 mix is not painted, but a setting in PrusaSlicer uses it as a toolhead, so it stays.' : `${k} mixes are not painted, but settings in PrusaSlicer use them as toolheads, so they stay.`)] : []),
    ...(n ? [element('button', { onclick: async (e) => { e.target.disabled = true; await operate('remove_unused_mixes'); e.target.disabled = false; } }, 'Remove unused mixes')] : []));
}

$('match').onclick = async () => {
  const found = await operate('match_color', { color: $('wanted').value });
  if (!found?.options) return;
  $('recipes').replaceChildren(...found.options.map((o) => element('button', {
    title: o.note || '', onclick: async () => {
      const made = o.palette_number ? { id: o.palette_number } : await operate('define_mix', { parts: o.parts.map((p) => [p.toolhead, p.ratio]) });
      if (made?.id) { color = made.id; showPalette(); say(`Now painting with colour ${made.id}`); }
    },
  }, swatch(o.color), o.parts.length > 1 ? recipe(o.parts) : `Toolhead ${o.parts[0].toolhead}`,
  element('small', {}, [o.fit, ...(o.fit === 'same' ? [] : o.compared_with_wanted)].join(', ')))));
};

function showLog(log) {
  const colors = Object.fromEntries(palette.map((p) => [p.id, p.color]));
  $('log').querySelector('ol').replaceChildren(...log.slice().reverse().map((o) => {
    const dot = element('span', { className: 'dot' });
    dot.style.background = colors[o.color] || '#969aa0';
    return element('li', { className: o.active ? '' : 'off' }, dot, o.what, element('small', {}, `${o.mm2.toFixed(1)} mm²`));
  }));
}

let askedOnce = false;  // the file of the command line: after Cancel its window stays away

async function refresh() {
  const state = await (await fetch(`/api/state?since=${version}`)).json();
  if (state.same) return;
  if (state.chat !== canChat) { canChat = state.chat; $('tabs').querySelector('[data-page=chat]').hidden = !canChat; turnTo(canChat ? 'chat' : 'hand'); }
  $('learn').hidden = !canChat;
  $('start').hidden = Boolean(state.project);
  document.body.classList.toggle('empty', !state.project);  // before the model is loaded: the stage has its size by then
  if (!state.project) {
    version = null;
    exampleKey = sentences = null;
    if (!askedFolder) showFolderTrouble();
    if (!$('recent').childElementCount) $('recent').replaceChildren(...(state.recent || []).slice(0, 4).map((path) => element('button', { title: path, onclick: () => openProject(path) }, nameOf(path))));
    $('recentTitle').hidden = !$('recent').childElementCount;
    if (state.asked && !askedOnce) { askedOnce = true; openProject(state.asked); }
    return;
  }
  palette = state.palette;
  // PrusaSlicer 2.9 cannot mix: there the wanted colour is compared with the loaded filaments only.
  $('mixTitle').textContent = state.colour_mixes === false ? 'Match a colour' : 'Mix a colour';
  $('match').textContent = state.colour_mixes === false ? 'Find the closest filament' : 'Find the best mix';
  $('file').textContent = state.example ? 'Example: treasure chest' : `${nameOf(state.project.path)} | ${state.project.printer} | ${state.project.size_mm.join(' x ')} mm`;
  $('file').title = state.project.path;
  // Another model, perhaps opened in another tab: a message that waits for Claude Code was for the old one.
  // The pace is that of the project: while this one loads none is shown or sent, and the chat fills it in again.
  if (state.mesh !== meshKey) { if (printed?.result) delete printed.result.file, delete printed.result.keep; $('pace').value = ''; chatVersion = null; awaiting = null; if (need?.what === 'claude') dismissNeed(); closeHand(); endSending(sending); spots = []; pictures = []; showSpots(); review = null; showReview(); compare(false); choices.forEach(dropLayer); choices = []; shownChoices = ''; say('Loading the model...'); await loadMesh(); meshKey = state.mesh; say(''); }
  showExample(state);
  await loadPaint();
  lastLog = state.log; await loadOld(lastLog); await loadChoices(state.variations);
  names = state.names; showQuick();
  changes = state.changes;
  changeNotes = state.change_notes;
  stats = state.stats; showPalette(); showUnused(state.unused_mixes, state.toolhead_mixes); showLog(state.log); $('save').classList.toggle('unsaved', state.unsaved); $('save').title = state.unsaved ? 'There is paint that is not saved' : 'Everything is saved';
  if (follow && state.camera) {
    const c = state.camera;
    look(c.azimuth, c.elevation, c.target, c.scale * Math.min(stage.clientWidth / c.width, stage.clientHeight / c.height));
  }
  version = state.version;
  showMixed();  // the model changed
  if (printed) printed.old = true;
  refusal = '';
  showChanges();
}

// ------------------------------------------------------------ the example

const claudeHere = async () => (await check()).find((r) => r.what === 'claude')?.ok === true;

// Called for every change of the model; only another model, or the same one opened again, does something.
function showExample(state) {
  if (state.mesh === exampleKey) return;
  exampleKey = state.mesh;
  sentences = state.example?.sentences ?? null;
  $('slicer').disabled = Boolean(sentences);
  $('slicer').title = sentences ? 'The example has no printer settings' : 'Saves the paint, then opens the model in the PrusaSlicer it was made for';
  $('print').classList.toggle('example', Boolean(sentences));
  claudeReady = sentences && canChat ? claudeHere() : null;  // it can take seconds, so it is asked before he clicks
  chatVersion = null;  // the chat says more in the example
}

// Each sentence is offered until it was used once. One whose answer failed did nothing, so it stays.
function unused() {
  const used = new Set(said.filter((m, i) => m.who === 'you' && said[i + 1]?.state !== 'failed').map((m) => m.text));
  return (sentences || []).map((text, step) => ({ text, step })).filter((s) => !used.has(s.text));
}

async function clickSentence({ text, step }) {
  if (clicking || working || sending) return;
  clicking = true;
  showQuick();
  const model = meshKey;
  try {
    say('Working...');
    const ready = await claudeReady;
    if (model !== meshKey) return;  // another model was opened meanwhile
    say('');
    const play = () => chat({ do: 'play', step });
    // Without Claude Code it is played, also when it turns out to be gone only now: no window for that.
    if (!ready) await play();
    else await chat({ do: 'send', text, spots: [], pictures: [], model: $('model').value, pace: $('pace').value || undefined, camera: cameraData() }, undefined, play);
  } finally {
    clicking = false;
    showQuick();
    $('talk').scrollTop = $('talk').scrollHeight;
  }
}

// Under the answer that used the last of the three, once.
function theEnd(messages) {
  const done = new Set();
  return messages.findIndex((m, i) => {
    if (m.who === 'you' && sentences?.includes(m.text) && ['done', 'stopped'].includes(messages[i + 1]?.state)) done.add(m.text);
    return done.size > 0 && done.size === sentences.length;
  });
}

$('example').onclick = () => operate('example');

// ------------------------------------------------------------ what is needed

const linked = (text) => text.split(/(https:\/\/\S*[^\s.,])/).map((part, i) => i % 2 ? element('a', { href: part, target: '_blank', rel: 'noopener' }, part) : part);
async function check() {
  try {
    return (await (await fetch('/api/check', { method: 'POST', headers: { 'content-type': 'application/json' }, body: '{}' })).json()).rows || [];
  } catch (e) { return []; }  // only a hint
}

// Nothing gets kept when the data folder cannot be written, so that is said at once. Asked once; it can take a moment.
let askedFolder = false;
async function showFolderTrouble() {
  askedFolder = true;
  $('missing').replaceChildren(...(await check()).filter((r) => r.what === 'folder' && !r.ok).map((r) => element('p', {}, r.text)));
}

const PROGRAMS = { prusaslicer: 'PrusaSlicer 3.0', claude: 'Claude Code' };
$('what').onclick = async () => {
  const open = $('needList').hidden;
  $('needList').hidden = !open;
  $('what').setAttribute('aria-expanded', open);
  if (!open) return;
  const rows = (await check()).filter((r) => r.what in PROGRAMS);
  $('needList').replaceChildren(...rows.map((r) => element('p', {}, r.ok ? element('b', { title: 'found' }, '\u2713') : $(r.state === 'signed out' ? 'signedOut' : 'notFound').content.cloneNode(true), ` ${PROGRAMS[r.what]}: `, ...linked(r.text),
    ...(['missing', 'signed out'].includes(r.state) ? [' ', setUpButton(r.text)] : []))));
  $('needList').scrollIntoView({ block: 'nearest' });
};

// For Claude Code the same window has the steps, without a message that waits.
function setUpButton(text) {
  const button = $('setUp').content.firstElementChild.cloneNode(true);
  button.onclick = () => showNeed('claude', text, null);
  return button;
}

// A window for a missing program, at the moment it is needed. A <dialog> keeps the page behind it out of reach.
// When he closes it, `round` goes up: what a Try again of an earlier round still brings is not shown any more.
let need = null, round = 0, trying = null;  // trying: the round in which a Try again is running
function showNeed(what, text, retry, file = '', byItself = false) {
  const box = $('needBox'), fresh = !box.open || need.what !== what;
  need = { what, retry, from: box.open ? need.from : document.activeElement };
  box.querySelectorAll('[data-need]').forEach((e) => { e.hidden = e.dataset.need !== what; });
  $('needFile').textContent = file;
  const older = what === 'prusaslicer' && /PrusaSlicer 2\.9|PAINTPILOT_SLICER2/.test(text || '');  // he chose 2.9 and it is not there
  $('needSlicer').textContent = `This model needs PrusaSlicer ${older ? '2.9' : '3.0'}`; $('needWhy').lastChild.textContent = ` into a project that can hold paint. It is free.${older ? '' : ' Your own PrusaSlicer 2 can stay.'}`;
  $('needText').replaceChildren(...(what === 'claude' ? [] : linked(text)));  // for Claude Code the steps say it
  $('needKept').hidden = !retry;
  $('needAgain').textContent = what === 'claude' ? 'Start' : 'Try again';
  $('needNote').textContent = trying === round && box.open ? $('stillMissing').content.textContent : '';
  if (fresh) {
    stopAsking();
    $('needAgain').hidden = false;
    if (what === 'claude') { shownSetup = null; showSetup(null); $('setupCopy').textContent = 'Copy'; watchSetup(); }
  }
  if (box.open) return;
  box.showModal();
  // By itself he may be typing: then the focus goes where no key presses anything. For Claude Code there is no Start yet.
  $(byItself || what === 'claude' ? 'needTitle' : 'needAgain').focus();
}
function closeNeed() {
  stopAsking();
  if (!$('needBox').open) return;
  const from = need.from;
  $('needBox').close();
  from?.focus();
}
function dismissNeed() { round++; closeNeed(); }
$('needAgain').onclick = async () => {
  if (!need.retry) return dismissNeed();  // opened without a message
  const mine = round;
  if (trying === mine) return;
  trying = mine;
  $('needNote').textContent = '';
  try { await need.retry(); } finally { if (trying === mine) trying = null; }
};
$('needCancel').onclick = dismissNeed;
$('needHand').onclick = () => { dismissNeed(); turnTo('hand'); $('tabs').querySelector('[data-page=hand]').focus(); };
$('needBox').oncancel = (e) => { e.preventDefault(); dismissNeed(); };  // Escape

// While the window is open for Claude Code, it is asked how far he is: at once, and again 3 seconds after each answer.
let watching = null, nextAsk = 0, shownSetup = null;
function stopAsking() { watching = null; clearTimeout(nextAsk); }
async function watchSetup() {
  const mine = round, me = watching = {};
  let told = null;
  try { told = await (await fetch('/api/setup')).json(); } catch (e) { told = null; }  // the window stays as it is
  if (me !== watching || mine !== round || !$('needBox').open) return;
  if (told?.state) showSetup(told);
  if (told?.state === 'ready') claudeReady = Promise.resolve(true);  // the example can use the real AI now
  nextAsk = setTimeout(watchSetup, 3000);
}

// The first step that is not done is open. Before the first answer all of them show their title only.
function showSetup(told) {
  const state = told?.state ?? null, open = { missing: 0, 'signed out': 1, unknown: 1, ready: 2 }[state] ?? -1;
  const held = document.activeElement;
  [...$('setup').children].forEach((step, i) => {
    step.querySelector('.done').hidden = i >= open;
    step.querySelector('.how').hidden = i !== open;
  });
  $('setupUnknown').hidden = state !== 'unknown';
  $('needAgain').hidden = state !== 'ready' && state !== 'unknown';
  if (told) {
    $('setupCommand').value = told.command;
    $('setup').querySelectorAll('[data-system]').forEach((e) => { e.hidden = !e.dataset.system.includes(told.system); });
  }
  if (state !== shownSetup) $('needNote').textContent = '';  // what was said about the step before
  shownSetup = state;
  // The focus stays, unless what it was on is gone.
  if ($('needBox').contains(held) && held.closest('[hidden]')) $('needTitle').focus();
}
$('setupCopy').onclick = async () => {
  try {
    await navigator.clipboard.writeText($('setupCommand').value);
    $('setupCopy').textContent = 'Copied';
  } catch (e) {
    $('setupCommand').focus(); $('setupCommand').select();
    $('setupCopy').textContent = `Press ${/^Mac/.test(navigator.platform) ? 'Cmd+C' : 'Ctrl+C'}`;  // PaintPilot and the page are on the same computer
  }
};
$('setupCommand').onfocus = () => $('setupCommand').select();
$('setupSignIn').onclick = async (event) => {
  if (event.detail > 1) return;  // a double click opens one window
  const mine = round;
  $('needNote').textContent = '';
  let trouble;
  try { trouble = (await (await fetch('/api/setup', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ do: 'sign in' }) })).json()).error || ''; }
  catch (e) { trouble = 'No connection with PaintPilot'; }
  if (mine === round) $('needNote').textContent = trouble;
};

// Claude Code that is not signed in is only noticed after a message: ask when an answer to one from this page failed.
let awaiting = null;  // { id of the answer, the message that was sent }
async function askClaude(sent) {
  const model = meshKey;
  const row = (await check()).find((r) => r.what === 'claude');
  if (row && !row.ok && model === meshKey && !$('needBox').open) showNeed('claude', row.text, () => chat(sent), '', true);
}

async function poll() {
  try { await refresh(); if (canChat) await refreshChat(); } catch (e) { say('No connection with PaintPilot'); }
  setTimeout(poll, 400);
}

function say(text) { $('message').textContent = text; }

async function operate(op, extra = {}) {
  if (busy) return;
  busy = true;
  say(op === 'save' ? 'Saving...' : 'Working...');
  try {
    const answer = await fetch('/api/op', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ op, ...extra }) });
    const result = await answer.json();
    say(result.needs ? '' : result.error || (['match_color', 'library', 'thin_details'].includes(op) ? '' : result.note) || (result.saved ? `Saved ${result.saved}. Open it again in PrusaSlicer to see it there.` : ''));
    return result.error && !result.needs ? null : result;
  } catch (e) { say('No connection with PaintPilot'); } finally { busy = false; }
}

const paint = (points) => operate(tool, { camera: cameraData(), points, color, angle: +$('angle').value, max_distance: +$('reach').value, radius: +$('radius').value });

let down = null, stroke = null;
const at = (e) => { const r = renderer.domElement.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; };
function showStroke() {
  const w = stage.clientWidth, h = stage.clientHeight;
  // A new geometry each time: setFromPoints keeps the size of the first stroke otherwise.
  outline.geometry.dispose();
  outline.visible = Boolean(stroke);
  outline.geometry = new THREE.BufferGeometry().setFromPoints((stroke || []).map(([x, y]) => new THREE.Vector3(x / w * 2 - 1, 1 - y / h * 2, 0).unproject(camera)));
  draw();
}
renderer.domElement.addEventListener('pointerdown', (e) => {
  if (e.button !== 0) return;
  down = at(e);
  if (page === 'hand' && e.shiftKey && (tool === 'brush' || tool === 'lasso')) {
    controls.enabled = false; stroke = [down]; renderer.domElement.setPointerCapture(e.pointerId);
  }
}, { capture: true });
renderer.domElement.addEventListener('pointermove', (e) => {
  if (!stroke) return;
  const p = at(e), q = stroke.at(-1);
  if (Math.hypot(p[0] - q[0], p[1] - q[1]) > 4) { stroke.push(p); showStroke(); }
});
renderer.domElement.addEventListener('pointerup', (e) => {
  if (stroke) {
    const points = stroke;
    stroke = null; controls.enabled = true; down = null; showStroke();
    if (tool === 'brush' || points.length > 2) paint(points);
    return;
  }
  if (!down) return;
  const p = at(e), moved = Math.hypot(p[0] - down[0], p[1] - down[1]);
  down = null;
  if (moved >= 4 || choices.length) return;
  if (page === 'chat') markSpot(p); else if (page === 'hand' && tool !== 'lasso') paint([p]);
});

function choose(name) {
  tool = name;
  $('tools').replaceChildren(...Object.entries(TOOLS).map(([key, [title]]) => {
    const b = element('button', { onclick: () => choose(key) }, title);
    b.setAttribute('aria-pressed', key === tool);
    return b;
  }));
  showHelp();
  $('angleRow').style.display = name === 'smart_fill' ? '' : 'none';
  $('reachRow').style.display = name === 'smart_fill' ? '' : 'none';
  $('radiusRow').style.display = name === 'brush' ? '' : 'none';
}
$('angle').oninput = () => { $('angleOut').textContent = `${$('angle').value}°`; };
$('reach').oninput = () => { $('reachOut').textContent = +$('reach').value ? `${$('reach').value} mm` : 'no limit'; };
$('radius').oninput = () => { $('radiusOut').textContent = `${$('radius').value} mm`; };
$('undo').onclick = () => operate('undo');
$('redo').onclick = () => operate('redo');
$('save').onclick = () => operate('save');
$('follow').onclick = () => { follow = !follow; $('follow').setAttribute('aria-pressed', follow); };

// ------------------------------------------------------------ marked spots

function showHelp() {
  $('help').textContent = `${page === 'chat' ? 'Click on the model to mark a spot' : page === 'print' ? 'Checks before you print' : TOOLS[tool][1]}. Drag to turn, right drag to move, wheel to zoom.`;
}

async function markSpot(point) {
  if (spots.length >= 8) return say('Eight spots at a time is the most');
  const found = await operate('mark', { camera: cameraData(), points: [point] });
  if (found) { spots.push(found); showSpots(); $('text').focus(); }
}

function showSpots() {
  stage.querySelectorAll('.pin').forEach((e) => e.remove());
  spots.forEach((s, i) => { s.pin = element('div', { className: 'pin' }, String(i + 1)); stage.append(s.pin); });
  $('spots').replaceChildren(...spots.map((s, i) => element('button', { className: 'spot', title: 'Remove this mark', onclick: () => { spots.splice(i, 1); showSpots(); } }, `Spot ${i + 1}  ×`)), ...pictures.map((p, i) => element('button', { className: 'photo', title: 'Remove this picture', onclick: () => { pictures.splice(i, 1); showSpots(); } }, element('img', { src: p, alt: `Picture ${i + 1}` }))));
  draw();
}

function placePins(back) {
  for (const s of review ? [...spots, { ...review.list[review.at], pin: review.pin }] : spots) {
    const p = new THREE.Vector3(...s.point).project(camera);
    s.pin.style.transform = `translate(${(p.x + 1) / 2 * stage.clientWidth}px, ${(1 - p.y) / 2 * stage.clientHeight}px)`;
    s.pin.classList.toggle('away', back.dot(new THREE.Vector3(...s.normal)) < 0);
  }
}

// ------------------------------------------------------------ chat

function turnTo(name) {
  page = name;
  for (const p of ['chat', 'hand', 'print']) $(p).hidden = name !== p;
  $('tabs').querySelectorAll('button').forEach((b) => b.setAttribute('aria-pressed', b.dataset.page === name));
  showHelp();
  showMixed();
}
$('tabs').onclick = (e) => { if (e.target.dataset.page) turnTo(e.target.dataset.page); };

// A message on its way. PaintPilot first works out what it points at, which can take minutes, and until then it
// answers nothing: so the page shows the message itself.
let sending = null;  // { text, pictures, spots, since }
const PREPARING = 'Preparing your model. The first time this can take a few minutes.';
const toEnd = () => { $('talk').scrollTop = $('talk').scrollHeight; };

// His message and the line under it, until the chat has the message.
function sendingBoxes() {
  const mine = element('div', { className: 'said you sending' });
  if (sending.spots.length) mine.append(element('div', {}, sending.spots.map((_, i) => `Spot ${i + 1}`).join('   ')));
  mine.append(...sending.pictures.map((p) => element('img', { src: p, alt: 'Picture you gave', style: 'max-width:min(240px, 100%); max-height:240px', onload: toEnd })), sending.text);
  const line = element('span', { className: 'working' }, Date.now() - sending.since < 2000 ? 'Sending...' : PREPARING);
  return [mine, element('div', { className: 'said paintpilot sending' }, line)];
}

function startSending(body) {
  // Without a text, the words that the server uses.
  const text = body.text.trim() || (body.whole ? 'Finish this in detail.' : body.look ? `Paint this model in the look ${body.look}.` : body.pictures?.length ? 'Paint it like this picture.' : 'Fix this.');
  const message = sending = { text, pictures: body.pictures || [], spots: body.spots || [], since: Date.now() };
  $('talk').append(...sendingBoxes());
  toEnd();
  showSendButton();
  setTimeout(() => {
    const list = $('talk'), line = list.querySelector('.sending .working');
    if (sending !== message || !line) return;
    const low = list.scrollHeight - list.scrollTop - list.clientHeight < 60;
    line.textContent = PREPARING;  // two lines
    if (low) toEnd();
  }, 2000);
  return message;
}

// Only the message that is named: another request of the chat names none. A message that ends after another model
// appeared leaves the next one alone.
function endSending(message) {
  if (!message || message !== sending) return;
  sending = null;
  $('talk').querySelectorAll('.sending').forEach((e) => e.remove());
  showSendButton();
}

function showSendButton() {
  const off = working || Boolean(sending);
  $('send').disabled = off;
  $('send').style.opacity = off ? 0.5 : 1;
}

// `done` clears what was sent, also when it only goes through at a later Try again. `without` is done instead of
// the window when Claude Code is not there.
async function chat(body, done, without) {
  const mine = round, model = meshKey;
  let message;
  if (body.do === 'send') {
    if (sending) return false;  // one at a time
    message = startSending(body);
  }
  try {
    const result = await (await fetch('/api/chat', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) })).json();
    endSending(message);  // before the chat is drawn again, so that it is never there twice
    if (result.needs) {
      say('');
      if (result.needs === 'claude') claudeReady = Promise.resolve(false);
      if (result.needs === 'claude' && without) return model === meshKey && without();
      if (mine === round && model === meshKey) showNeed(result.needs, result.error, () => chat(body, done));
      return false;
    }
    if (trying === mine) closeNeed();
    say(result.error || '');
    if (result.sent) { awaiting = { id: result.sent + 1, body }; claudeReady = Promise.resolve(true); done?.(); }
    await refreshChat();
    return !result.error;
  } catch (e) { endSending(message); say('No connection with PaintPilot'); return false; }
}

// Colour codes in an answer get a small swatch.
const withSwatches = (text) => text.split(/(#[0-9a-fA-F]{6}\b)/).flatMap((t, i) => (i % 2 ? [swatch(t, 'code'), t] : [t.replace(/\*\*|`/g, '')]));

// Why a detailed answer stopped with something still open.
const LIMITS = {
  rounds: 'Stopped after 5 rounds.',
  time: 'Stopped after 20 minutes.',
  stuck: 'Stopped with close-ups left.',
  trouble: 'Claude Code stopped in the last round. What was painted is there.',
};

// Under a quick draft, under an answer that stopped at a limit, and under one that went on and failed at once: the same conversation goes on until the whole model was looked at. What he typed stays.
async function finishInDetail() {
  const body = { do: 'send', text: '', whole: true, spots: [], pictures: [], model: $('model').value, camera: cameraData() };
  await chat(body, () => { $('talk').scrollTop = $('talk').scrollHeight; });
}

async function refreshChat() {
  const state = await (await fetch('/api/chat')).json();
  if (state.version === chatVersion) return;
  chatVersion = state.version;
  const answer = awaiting && state.messages.find((m) => m.id === awaiting.id);
  if (answer && answer.state !== 'working') {
    if (answer.state === 'failed') { askClaude(awaiting.body); if (sentences) claudeReady = claudeHere(); }
    awaiting = null;
  }
  const told = (ms) => ms.map((m) => `${m.id}${m.back}`).join();
  if (told(talked) !== told(state.messages)) { talked = state.messages; if (comparing) { showMoments(); loadOld(lastLog); } }
  said = state.messages;
  working = state.busy;
  showQuick();
  const list = $('talk'), low = list.scrollHeight - list.scrollTop - list.clientHeight < 60;
  if (!state.messages.length) {
    list.replaceChildren(element('div', { className: 'said paintpilot' }, 'Tell me what to paint, in your own words. Click on the model to show me a place.\n\nFor example: "make the belt dark brown", "this should be the same green", "a bit lighter", "what would you do with the straps?"'));
  } else {
    const boxes = state.messages.map((m) => {
      const box = element('div', { className: `said ${m.who}${m.back ? ' gone' : ''}${m.state === 'failed' ? ' failed' : ''}` });
      if (m.who === 'you') {
        box.append(...m.spots.map((s, i) => element('button', { className: 'spot', title: 'Show this spot', onclick: () => look(s.azimuth, s.elevation, s.point, s.scale) }, `Spot ${i + 1}`)), ...(m.pictures || []).map((p) => element('img', { src: p, alt: 'Picture you gave' })), m.text);
        if (m.back) box.append(element('small', {}, 'Taken back'));
      } else if (m.state === 'working') {
        box.append(element('span', { className: 'working' }, `${m.step}...`));
      } else {
        box.append(...withSwatches(m.text), element('small', {}, m.recorded ? `Recorded: with Claude this took ${m.seconds} s.` : `${m.seconds ?? 0} s, ${m.steps} steps${m.rounds ? `, ${m.rounds} ${m.rounds === 1 ? 'round' : 'rounds'}` : ''}${m.pace === 'quick' ? ', quick draft' : ''}`));
        if (m.looked !== undefined) box.append(element('small', {}, `Looked at ${Math.round(m.looked)}% up close, ${m.bare.toFixed(1)}% has no paint`));
        if (m.limit) box.append(element('small', {}, LIMITS[m.limit]));
        if (m.repaired) box.append(element('small', {}, `Checked afterwards: ${m.repaired} missed ${m.repaired === 1 ? 'bit' : 'bits'} repaired`));
        if (m.mixed && !m.back) box.append(element('small', {}, `${m.mixed.percent}% of the model is in large areas of mixed colour. They print as visible stripes. Ask for plain filaments there.`));
        if (m.doubts?.length && !m.back && !state.busy) box.append(element('button', { className: 'doubts', onclick: () => startReview(m.doubts, m.id) }, `Look at ${m.doubts.length} doubtful ${m.doubts.length === 1 ? 'place' : 'places'}`), ' ');
        if (!m.back && !state.busy && state.messages.find((y) => y.id === m.id - 1)?.can_go_back !== false) box.append(element('button', { title: 'Put the model back as it was before this message, later changes included', onclick: () => chat({ do: 'back', message: m.id - 1 }) }, 'Take this back'));
        const draft = m.pace === 'quick' && m.painted, more = m.limit && m.looked !== undefined;
        const again = ((draft || more) && m.state === 'done') || (m.state === 'failed' && m.goes_on);
        if (m === state.messages.at(-1) && again && !m.back && !state.busy) {
          box.append(' ', element('button', { title: 'Looks at the whole model up close and repairs, up to 5 rounds. Keeps the colours. Can take 20 minutes or longer.', onclick: (e) => { if (e.detail < 2) finishInDetail(); } }, 'Finish in detail'));
        }
      }
      return box;
    });
    const end = theEnd(state.messages);
    if (end >= 0) {
      boxes.splice(end + 2, 0, element('div', { className: 'said paintpilot' }, 'That is how it works. Open your own model, or go on with this one.\n',
        element('button', { onclick: pickProject }, 'Open your own model...')));
    }
    list.replaceChildren(...boxes);
  }
  if (sending && !state.busy) list.append(...sendingBoxes());  // a busy chat has the message already
  if (low) list.scrollTop = list.scrollHeight;
  if (!$('model').options.length) $('model').append(...Object.entries(state.models).map(([value, name]) => element('option', { value }, name)));
  // Only when the chat says another one: drawing it again keeps what he picked and did not send yet.
  if (state.model !== toldModel) $('model').value = toldModel = state.model;
  if (!$('pace').options.length) $('pace').append(...Object.entries(state.paces).map(([value, name]) => element('option', { value }, name)));
  $('pace').value = pace = state.pace;
  $('stop').hidden = !state.busy;
  showSendButton();
}

const READY = {
  'Colour plan': 'Look at the whole model and propose a colour plan: which thing gets which colour, and which filament goes in which toolhead. Do not paint yet.',
  'Show 3 variations': 'Show me three clearly different colour variations that would suit this model, side by side.',
  'Check the model': 'Check the whole model for mistakes in the paint: missed spots, ragged edges, things that are half painted. Repair what is clearly wrong and tell me the rest.',
};
let quickShown = '';
function showQuick() {
  const left = unused(), waiting = clicking || working;
  const key = JSON.stringify([left, names, waiting]);
  if (key === quickShown) return;
  quickShown = key;
  // The keyboard stays here, also when the button it was on is gone.
  const held = $('quick').contains(document.activeElement) ? document.activeElement.textContent : null;
  const write = (t) => { $('text').value = `${$('text').value}${$('text').value && !$('text').value.endsWith(' ') ? ' ' : ''}${t}`; $('text').focus(); };
  // A second click of a double click, or a key that is held down, must not take the next sentence with it.
  const offered = left.length
    ? left.map((s) => element('button', { className: 'sentence', ariaDisabled: String(waiting), onclick: (e) => { if (e.detail < 2) clickSentence(s); }, onkeydown: (e) => { if (e.repeat) e.preventDefault(); } }, s.text))
    : Object.entries(READY).map(([name, text]) => element('button', { title: text, onclick: () => { $('text').value = text; $('text').focus(); } }, name));
  $('quick').replaceChildren(...offered,
    ...names.map((n) => element('button', { className: 'name', title: 'A thing with a name: click to use it in your message', onclick: () => write(n) }, n)));
  if (held !== null) ([...$('quick').children].find((b) => b.textContent === held) || $('quick').firstElementChild || $('text')).focus();
}

// Pictures: dropped, pasted or chosen. Made smaller here, the agent needs no more.
async function addPictures(files) {
  for (const file of files) {
    if (!file.type.startsWith('image/')) { say('Only pictures can go into the chat. Use Open... for a model.'); continue; }
    if (pictures.length >= 4) return say('Four pictures at a time is the most');
    try {
      const bitmap = await createImageBitmap(file), k = Math.min(1, 1200 / Math.max(bitmap.width, bitmap.height));
      const canvas = element('canvas', { width: Math.round(bitmap.width * k), height: Math.round(bitmap.height * k) });
      const pen = canvas.getContext('2d'); pen.fillStyle = '#fff'; pen.fillRect(0, 0, canvas.width, canvas.height); pen.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
      pictures.push(canvas.toDataURL('image/jpeg', 0.88));
      turnTo('chat');
    } catch (e) { say('That picture cannot be read. Use a PNG or JPEG.'); }
  }
  showSpots(); $('text').focus();
}
// Files while no model is open: none is read, the page says what to do. While a window is open or something loads, nothing.
function answerOnStart(files) {
  if ($('needBox').open || !$('browseBox').hidden || !$('printerBox').hidden || busy) return;
  const model = !canChat || [...files].some((file) => !file.type.startsWith('image/'));
  say(model ? 'To open a model, press "Open your own model...". PaintPilot cannot see in which folder a dropped file is.'
    : 'Open a model first. Then you can drop a picture here to paint from.');
}
// While the window is open files are ignored, and still kept from the browser, which would open them.
document.addEventListener('dragover', (e) => { if (e.dataTransfer?.types.includes('Files')) { e.preventDefault(); if (!$('needBox').open) document.body.classList.add('drop'); } });
document.addEventListener('dragleave', (e) => { if (!e.relatedTarget) document.body.classList.remove('drop'); });
document.addEventListener('drop', (e) => { if (e.dataTransfer?.files.length) { e.preventDefault(); document.body.classList.remove('drop'); if (document.body.classList.contains('empty')) answerOnStart(e.dataTransfer.files); else if (canChat && !$('needBox').open) addPictures(e.dataTransfer.files); } });
document.addEventListener('paste', (e) => {
  if (!e.clipboardData?.files.length) return;  // a path pasted as text lands in its field
  if (document.body.classList.contains('empty')) { e.preventDefault(); answerOnStart(e.clipboardData.files); }
  else if (canChat) { e.preventDefault(); if (!$('needBox').open) addPictures(e.clipboardData.files); }
});
$('attach').onclick = () => $('files').click();
$('files').onchange = () => { addPictures([...$('files').files]); $('files').value = ''; };

async function send() {
  const sent = { spots: [...spots], pictures: [...pictures] };
  const body = { do: 'send', text: $('text').value, pictures: sent.pictures, model: $('model').value, pace: $('pace').value || undefined, camera: cameraData(), spots: spots.map(({ pin, ...s }) => s) };
  await chat(body, () => {
    // Only what was sent: he can have gone on meanwhile, after closing the window.
    if ($('text').value === body.text) $('text').value = '';
    spots = spots.filter((s) => !sent.spots.includes(s));
    for (const p of sent.pictures) if (pictures.includes(p)) pictures.splice(pictures.indexOf(p), 1);
    showSpots(); $('talk').scrollTop = $('talk').scrollHeight;
  });
}
$('send').onclick = send;
// Sent at once, so that drawing the chat again does not undo the choice. When that fails, it goes back.
$('pace').onchange = async () => { await chat({ do: 'pace', pace: $('pace').value }); $('pace').value = pace; };
$('stop').onclick = () => chat({ do: 'stop' });
$('text').onkeydown = (e) => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); if (!$('send').disabled) send(); } };

// ------------------------------------------------------------ opening

let sure = false;
async function openProject(path, setup) {
  const mine = round;
  const asked = operate('open', { path, leave: sure, setup });
  say(setup ? 'Making a project for this model...' : 'Opening...');
  const done = await asked;
  if (mine !== round && (done?.needs || done?.choose_printer)) return say('');  // he closed the window meanwhile
  if (done?.needs) return showNeed(done.needs, done.error, () => openProject(path, setup), nameOf(path));
  if (done === undefined) return;  // another operation was busy, or no connection: the window stays
  if (trying === mine) closeNeed();
  if (done && done.choose_printer) { say(''); return askPrinter(done.choose_printer, done); }
  if (done) { sure = false; say(done.made ? `The paint goes into ${nameOf(done.path)}, beside your model file. The model file itself does not change.` : ''); }
}
// A model file says nothing about the printer, so the user does.
let printerFor = null;
function askPrinter(path, told) {
  printerFor = path;
  closeHand();
  $('printerFile').textContent = nameOf(path);
  const fill = (id, rows, chosen) => $(id).replaceChildren(...rows.map(([value, title]) => element('option', { value, selected: value === chosen }, title)));
  fill('slicerKind', (told.slicers || []).map((s) => [s.name, s.title + (s.installed ? '' : ' (not installed)')]), told.slicer);
  fill('printer', [...(told.printer ? [] : [['', 'Choose your printer']]), ...told.printers.map((p) => [p.name, p.title])], told.printer || '');
  fill('layer', (told.layers || []).map((n) => [n, n]), told.layer);
  fill('spool', (told.filaments || []).map((n) => [n, n]), told.filament);
  $('layer').disabled = $('spool').disabled = $('printerGo').disabled = !told.printer;
  $('printerBox').hidden = false; $('printer').focus();
}
$('printer').onchange = async () => { const path = printerFor, told = $('printer').value && await operate('printer_options', { printer: $('printer').value, slicer: $('slicerKind').value }); if (told) askPrinter(path, told); };
// The printers have other names in the other PrusaSlicer, so the list is asked again.
$('slicerKind').onchange = async () => { const path = printerFor, told = await operate('printer_options', { printer: '', slicer: $('slicerKind').value }); if (told) askPrinter(path, told); };
$('printerCancel').onclick = () => { $('printerBox').hidden = true; };
$('printerGo').onclick = () => { $('printerBox').hidden = true; openProject(printerFor, { printer: $('printer').value, layer: $('layer').value, filament: $('spool').value, slicer: $('slicerKind').value }); };
// The file window of the page, where the system has none that tells a web page where a file is.
let opener = null, upTo = null, asking = 0;
function closeBrowse() { if ($('browseBox').hidden) return; asking++; $('browseBox').hidden = true; opener?.focus(); }
async function showFolder(path) {
  const mine = ++asking;
  const slow = setTimeout(() => { if (mine === asking) $('browseNote').textContent = 'Looking...'; }, 300);  // a sleeping disk or a network drive
  let found;
  try {
    found = await (await fetch('/api/folder', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ path }) })).json();
  } catch (e) { found = { error: 'No connection with PaintPilot' }; }
  clearTimeout(slow);
  if (mine !== asking) return;  // closed, or another folder was asked for since
  if (found.error) { $('browseNote').textContent = found.error; return; }
  if (found.file) { closeBrowse(); return openProject(found.file); }
  upTo = found.up;
  $('browsePath').value = found.folder;
  $('browseUp').disabled = !found.up;
  $('places').replaceChildren(...found.places.map((p) => element('button', { title: p.path, onclick: () => showFolder(p.path) }, p.name)));
  const row = (icon, name, more, onclick) => element('li', {}, element('button', { onclick }, ...(icon ? [element('span', { ariaHidden: 'true' }, icon)] : []), element('span', { className: 'name' }, name), ...(more ? [element('small', {}, more)] : [])));
  $('entries').replaceChildren(...found.folders.map((f) => row('📁', f.name, '', () => showFolder(f.path))),
    ...found.files.map((f) => row('', f.name, `${(f.size / 1e6).toFixed(1)} MB`, () => { closeBrowse(); openProject(f.path); })));
  $('entries').scrollTop = 0;
  $('browseNote').textContent = found.more ? 'There is more here than fits. Type the path above.' : found.folders.length || found.files.length ? '' : 'No STL, OBJ or 3MF files here.';
  // The button that was pressed is gone: keep the keyboard in the window.
  if (!$('browseBox').contains(document.activeElement)) ($('entries').querySelector('button') || $('browsePath')).focus();
}
function browse(from) {
  opener = from;
  closeHand();
  $('printerBox').hidden = true;
  $('browsePath').value = ''; $('browseNote').textContent = ''; $('entries').replaceChildren(); $('places').replaceChildren(); $('browseUp').disabled = true;
  $('browseBox').hidden = false; $('browsePath').focus();
  showFolder(null);
}
$('browsePath').onkeydown = (e) => { if (e.key === 'Enter' && !e.isComposing) { e.preventDefault(); showFolder($('browsePath').value); } };
$('browseUp').onclick = () => showFolder(upTo);
$('browseCancel').onclick = closeBrowse;
// Where PrusaSlicer cannot be driven, the page says how to open the saved project there.
let handKeys = '';
function closeHand() { if ($('handBox').hidden) return; $('handBox').hidden = true; $('slicer').focus(); }
function byHand({ path, saved, trouble, system, slicer = '3.0' }) {
  $('handTitle').textContent = `Open it in PrusaSlicer ${slicer}`;
  $('handWhere').textContent = `In PrusaSlicer ${slicer}, choose File, Open project.`;
  closeBrowse();
  $('printerBox').hidden = true;
  handKeys = system === 'mac' ? 'Cmd+C' : 'Ctrl+C';
  $('handSaved').hidden = !saved;
  $('handLook').hidden = !hasChanges();
  $('handTrouble').textContent = trouble;
  $('handLast').textContent = { mac: 'Press Cmd+Shift+G, paste the path and press Enter twice.', linux: 'Press Ctrl+L, paste the path and press Enter.' }[system] || 'Paste the path as the file name and press Enter.';
  $('handPath').value = path;
  $('handCopy').textContent = 'Copy the path';
  $('handNote').textContent = '';
  $('handBox').hidden = false;
  $('handCopy').focus();
}
$('handPath').onfocus = () => $('handPath').select();
$('handCopy').onclick = async () => {
  try {
    await navigator.clipboard.writeText($('handPath').value);
    $('handCopy').textContent = 'Copied';
  } catch (e) {
    $('handPath').focus(); $('handPath').select();
    $('handCopy').textContent = `Press ${handKeys}`;
  }
};
$('handShow').onclick = async () => {
  $('handNote').textContent = '';
  try {
    const done = await (await fetch('/api/reveal', { method: 'POST', headers: { 'content-type': 'application/json' }, body: '{}' })).json();
    $('handNote').textContent = done.error || '';
  } catch (e) { $('handNote').textContent = 'No connection with PaintPilot'; }
};
$('handClose').onclick = closeHand;

// ------------------------------------------------------------ learning cases

async function showCase() {
  const note = element('span');
  try {
    const done = await (await fetch('/api/reveal', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ what: 'case' }) })).json();
    note.textContent = done.error ? ` ${done.error}` : '';
  } catch (e) { note.textContent = ' No connection with PaintPilot'; }
  $('caseSaved').querySelector('span')?.remove();
  $('caseSaved').append(note);
}

$('saveCase').onclick = async () => {
  $('saveCase').disabled = true;
  $('caseSaved').textContent = 'Saving...';
  try {
    const done = await (await fetch('/api/case', { method: 'POST', headers: { 'content-type': 'application/json' }, body: '{}' })).json();
    if (done.case) $('caseSaved').replaceChildren(`Saved ${done.case} (${done.mb} MB).`, element('button', { onclick: showCase }, 'Show in folder'));
    else $('caseSaved').textContent = done.error || '';
  } catch (e) { $('caseSaved').textContent = 'No connection with PaintPilot'; } finally { $('saveCase').disabled = false; }
};
document.addEventListener('keydown', (e) => { if (e.key === 'Escape') { closeBrowse(); closeHand(); } });
async function pickProject(event) {
  const from = event.currentTarget;
  if ($('save').classList.contains('unsaved') && !sure) { sure = true; return say('There is paint that is not saved. Save first, or press Open again to leave it.'); }
  say('Choose a file in the window that opens');
  try {
    const picked = await (await fetch('/api/choose', { method: 'POST', headers: { 'content-type': 'application/json' }, body: '{}' })).json();
    say(picked.error || '');
    if (picked.browse) browse(from);
    else if (picked.path) await openProject(picked.path);
  } catch (e) { say('No connection with PaintPilot'); }
}
$('slicer').onclick = async () => {
  const button = $('slicer');
  closeHand();  // what it says is about the last try
  button.disabled = true;
  say(`${$('save').classList.contains('unsaved') ? 'Saving, then opening' : 'Opening'} in PrusaSlicer...`);
  try {
    const done = await (await fetch('/api/slicer', { method: 'POST', headers: { 'content-type': 'application/json' }, body: '{}' })).json();
    if (done.by_hand) { say(''); button.disabled = Boolean(sentences); return byHand(done); }
    say(done.error || `${done.saved ? 'Saved. ' : ''}${done.loading ? 'PrusaSlicer is loading the model. A large one takes about half a minute.' : 'PrusaSlicer has the model. If it does not appear, use File, Open project there.'}${done.started ? '' : ' It is in a new tab there: close the older copy of this model.'}${hasChanges() ? ` ${$('handLook').textContent}` : ''}`);
  } catch (e) { say('No connection with PaintPilot'); } finally { button.disabled = Boolean(sentences); }
};
$('open').onclick = $('openFirst').onclick = pickProject;

// ------------------------------------------------------------ filaments and looks

function showLibrary({ filaments, looks }) {
  if (filaments) $('spools').replaceChildren(...(filaments.length ? filaments.map((f) => element('div', { className: 'line spool' }, swatch(f.color), element('span', {}, f.name),
    element('select', { title: 'Load this filament in a toolhead', onchange: async (e) => { if (e.target.value) await operate('set_toolhead_color', { toolhead: +e.target.value, color: f.color }); e.target.value = ''; } },
      element('option', { value: '' }, 'Load in'), ...palette.filter((p) => p.kind === 'toolhead').map((p) => element('option', { value: p.id }, `Toolhead ${p.id}`))),
    element('button', { title: `Remove ${f.name}`, onclick: async () => showLibrary(await operate('remove_filament', { name: f.name }) || {}) }, '×'))) : [element('small', {}, 'Enter the spools you own. The chat then proposes only those.')]));
  if (looks) $('looks').replaceChildren(...(looks.length ? looks.map((name) => element('div', { className: 'line spool' }, element('span', {}, name),
    element('button', { title: 'Paint the open model with these colours, in the chat', onclick: async () => { turnTo('chat'); if (await chat({ do: 'send', text: '', look: name, model: $('model').value, pace: $('pace').value || undefined, camera: cameraData() })) $('talk').scrollTop = $('talk').scrollHeight; } }, 'Paint this model like it'),
    element('button', { title: `Remove ${name}`, onclick: async () => showLibrary(await operate('remove_look', { name }) || {}) }, '×'))) : [element('small', {}, 'Save the colours of a finished part, then give another part of the same kit the same look.')]));
}
$('addSpool').onclick = async () => { const done = await operate('add_filament', { name: $('spoolName').value, color: $('spoolColor').value }); if (done) { $('spoolName').value = ''; showLibrary(done); } };
$('saveLook').onclick = async () => { const done = await operate('save_look', { name: $('lookName').value }); if (done) { $('lookName').value = ''; showLibrary(done); say('Look saved'); } };

// ------------------------------------------------------------ before printing

let printed = null;  // the last answer of Check the print and of Make the G-code
let refusal = '';  // why Make the G-code did not start

// PrusaSlicer's window deletes the colour changes, so PaintPilot makes the G-code of a model that has them.
const hasChanges = () => changes.some((c) => c.z !== null);

function showMade() {
  $('make').hidden = !hasChanges();
  const made = printed?.result;
  const older = () => element('p', { className: 'bad' }, 'This G-code is older than your paint. Make it again.');
  $('made').replaceChildren(
    ...(refusal ? [element('p', { className: 'bad' }, refusal)] : []),
    ...(made?.file ? [printed.old ? older() : element('p', { className: 'good' }, `Checked and ready: ${nameOf(made.file)}. Copy it to the printer as it is.`),
      element('button', { title: made.file, onclick: showGcode }, 'Show in folder')]
      : made?.keep && printed.old ? [older()] : []));
}

async function showGcode() {
  try {
    const done = await (await fetch('/api/reveal', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ what: 'gcode' }) })).json();
    say(done.error || '');
  } catch (e) { say('No connection with PaintPilot'); }
}

// Above the time and filament, only when there is something to do during the print.
function showChanges() {
  showMade();
  const shown = changes.filter((c) => c.z !== null || c.trouble);
  const found = printed?.result && !printed.old && !printed.busy ? printed.result : {};
  const right = found.changes_right;
  // A wrong G-code is told also when the page has no change of its own to show.
  const wrong = right === false ? [element('p', { className: 'bad' }, 'Do not print this. PrusaSlicer puts the colour change in the wrong place. Please report it.')] : [];
  $('changes').hidden = !shown.length && !changeNotes.length && !wrong.length;
  const notes = changeNotes.map((note) => element('p', { className: 'bad' }, note));
  if (!shown.length) return $('changesFound').replaceChildren(...notes, ...wrong);
  const first = palette.filter((p) => p.kind === 'toolhead');
  $('changesFound').replaceChildren(
    ...notes,
    element('p', {}, 'Load at the start:'),
    ...first.map((p) => element('div', { className: 'line' }, swatch(p.color), `Toolhead ${p.id}`)),
    ...shown.map((c) => c.trouble ? element('p', { className: 'bad' }, c.trouble)
      : element('p', {}, `At ${mm(c.z)}: toolhead ${c.toolhead} from `, swatch(c.from, 'code', c.from), ' to ', swatch(c.to, 'code', c.to), '. The printer stops and waits for you.')),
    ...(right === true && found.changes_saved ? [element('p', { className: 'good' }, 'Checked: the colour changes work when PaintPilot makes the G-code.')] : []),
    // The slicer got a copy with what is on the screen. That says nothing about a file that still has something else.
    ...(right === true && !found.changes_saved ? [element('p', { className: 'bad' }, 'Save first: your file does not have this yet. Then check the print again.')] : []),
    ...wrong);
}

async function showPrint(state) {
  printed = state;
  showChanges();
  $('slice').disabled = $('makeGcode').disabled = state.busy;
  if (state.busy) { $('report').textContent = 'Slicing in the background. A large model takes a minute or two; you can go on painting.'; setTimeout(async () => showPrint(await (await fetch('/api/print')).json()), 2000); return; }
  if (state.error) { $('report').textContent = state.error; return; }
  const r = state.result;
  if (!r) { $('report').textContent = ''; return; }
  const colors = Object.fromEntries(palette.map((p) => [p.id, p.color]));
  $('report').replaceChildren(
    element('p', { className: 'big' }, r.time), element('p', {}, `${r.grams} g of filament, of which ${r.tower_grams} g goes into the wipe tower. ${r.changes.toLocaleString()} tool changes.`),
    element('table', {}, element('tr', {}, ...['Toolhead', 'Model', 'Tower', 'Changes'].map((h) => element('th', {}, h))),
      ...r.toolheads.map((t) => element('tr', {}, element('td', {}, swatch(colors[t.toolhead], 'code'), `${t.toolhead}`), element('td', {}, `${(t.grams - t.tower_grams).toFixed(1)} g`), element('td', {}, `${t.tower_grams.toFixed(1)} g`), element('td', {}, String(t.changes))))),
    ...(state.old ? [element('small', {}, 'The paint or the colours changed since. Check again for new numbers.')] : []));
}
$('slice').onclick = async () => showPrint(await (await fetch('/api/print', { method: 'POST', headers: { 'content-type': 'application/json' }, body: '{}' })).json());
$('makeGcode').onclick = async () => {
  refusal = '';
  $('makeGcode').disabled = true;  // one press, one file
  try {
    const answer = await (await fetch('/api/print', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ keep: true }) })).json();
    if (answer.busy !== undefined) return showPrint(answer);
    refusal = answer.error;
  } catch (e) { refusal = 'No connection with PaintPilot'; }
  $('makeGcode').disabled = false;
  showMade();
};
// Large areas in a mix: looked up while the Print tab is open, and again after every change of the model.
let mixedAsked = 0;
async function showMixed() {
  if (page !== 'print' || sentences) return;
  const mine = ++mixedAsked;
  const found = await (await fetch('/api/op', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ op: 'large_mixes' }) })).json();
  if (mine !== mixedAsked || found.error) return;  // a later question is on its way, or no model is open
  const colors = Object.fromEntries(palette.map((p) => [p.id, p.color]));
  $('mixedFound').replaceChildren(...(found.found ? [
    element('p', {}, `${found.found} ${found.found === 1 ? 'area' : 'areas'}, ${found.percent}% of the model. They print as visible stripes.`),
    ...found.colors.map((c) => element('div', { className: 'line' }, swatch(colors[c.color]), `${c.mm2} mm²`)),
    element('p', {}, 'Ask in the chat to give them a plain filament.'),
  ] : [element('p', {}, 'None. Mixes are only used for small details.')]));
}
async function findThin() {
  const found = await operate('thin_details');
  if (!found) return;
  $('thinFound').replaceChildren(element('p', {}, found.found ? `${found.found} loose bits of paint are narrower than 0.45 mm (${found.mm2} mm² together). A 0.4 mm nozzle skips them or leaves a smear.` : 'Nothing is too narrow to print.'),
    ...(found.found ? [element('div', { className: 'row' }, ...(found.doubts.length ? [element('button', { onclick: () => startReview(found.doubts, 'thin') }, 'Show the largest')] : []),
      element('button', { title: 'They get the colour around them', onclick: async () => { if (await operate('change_thin_details')) findThin(); } }, 'Remove all'),
      element('button', { title: 'They grow a little into the colour around them', onclick: async () => { if (await operate('change_thin_details', { widen: true })) findThin(); } }, 'Make all wider'))] : []));
}
$('thin').onclick = findThin;
$('colourTest').onclick = async () => {
  const made = await operate('colour_test');
  if (!made) return;
  $('blocks').replaceChildren(element('p', {}, `${made.opened ? 'Opened in PrusaSlicer' : 'Saved'}: ${nameOf(made.file)}. ${made.trouble || ''} Count from the higher block:`),
    ...made.blocks.map((b) => element('div', { className: 'line' }, swatch(b.color), `${b.block}. ${b.mix.map(([t, p]) => `T${t} ${p}%`).join(' + ')}`)));
};
(async () => { for (;;) { if (palette.length) { showLibrary(await operate('library') || {}); return showPrint(await (await fetch('/api/print')).json()); } await new Promise((r) => setTimeout(r, 500)); } })();
choose(tool);
poll();
