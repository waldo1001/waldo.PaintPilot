// The demo page: plays a recorded chat on the treasure chest. Fixed files only; nothing is sent anywhere.
import * as THREE from 'three';
import { OrbitControls } from './three/OrbitControls.js';
import { colorTable, unpack } from './scene.js';

const $ = (id) => document.getElementById(id);
const stage = $('stage'), talk = $('talk');
const GET = 'https://github.com/waldo1001/waldo.PaintPilot#install-and-start';
const narrow = matchMedia('(max-width:799px)'), still = matchMedia('(prefers-reduced-motion: reduce)');

const file = async (name) => {
  const answer = await fetch(name);
  if (!answer.ok) throw new Error(`${name}: ${answer.status}`);
  return answer;
};
const [steps, meshData, ...paints] = await Promise.all([
  file('./steps.json').then((a) => a.json()),
  file('./chest.mesh').then((a) => a.arrayBuffer()),
  ...[0, 1, 2, 3].map((n) => file(`./step-${n}.paint`).then((a) => a.arrayBuffer())),
]);

function element(tag, props = {}, ...children) {
  const e = Object.assign(document.createElement(tag), props);
  e.append(...children);
  return e;
}

// ------------------------------------------------------------ the model, looked at as in the app

function model() {
  let renderer;
  try { renderer = new THREE.WebGLRenderer({ antialias: true }); } catch (e) { $('no3d').hidden = false; return () => {}; }
  renderer.setPixelRatio(devicePixelRatio);
  stage.append(renderer.domElement);
  const scene = new THREE.Scene();
  scene.background = new THREE.Color('#eceef1');
  const camera = new THREE.OrthographicCamera(-1, 1, 1, -1, -5000, 5000);
  camera.up.set(0, 0, 1);
  const light = new THREE.DirectionalLight('#ffffff', 2.4);
  scene.add(new THREE.HemisphereLight('#ffffff', '#8890a0', 1.3), light, light.target);
  const material = new THREE.MeshStandardMaterial({ vertexColors: true, flatShading: true, roughness: 0.6, alphaTest: 0.5, side: THREE.DoubleSide });

  const [nv, nt] = new Uint32Array(meshData, 0, 2);
  const v = new Float32Array(meshData, 8, nv * 3), t = new Uint32Array(meshData, 8 + nv * 12, nt * 3);
  const position = new Float32Array(nt * 9);
  for (let i = 0; i < t.length; i++) for (let k = 0; k < 3; k++) position[i * 3 + k] = v[t[i] * 3 + k];
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position', new THREE.BufferAttribute(position, 3));
  geometry.setAttribute('color', new THREE.BufferAttribute(new Uint8Array(nt * 12), 4, true));
  geometry.computeBoundingBox();
  const body = new THREE.Mesh(geometry, material);
  body.frustumCulled = false;
  scene.add(body);
  const box = geometry.boundingBox, size = box.getSize(new THREE.Vector3()).length();

  const controls = new OrbitControls(camera, renderer.domElement);
  controls.enablePan = false;
  controls.target.copy(box.getCenter(new THREE.Vector3()));
  const a = -30 * Math.PI / 180, e = 20 * Math.PI / 180;
  camera.position.set(Math.sin(a) * Math.cos(e), -Math.cos(a) * Math.cos(e), Math.sin(e)).multiplyScalar(500).add(controls.target);

  let drawn = false;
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
      renderer.render(scene, camera);
    });
  }
  // The whole chest fits, also after the window or the phone was turned.
  function resize() {
    const w = stage.clientWidth, h = stage.clientHeight;
    if (!w || !h) return;
    const half = h * size * 0.75 / (0.8 * Math.min(w, h)) / 2;
    Object.assign(camera, { top: half, bottom: -half, left: -half * w / h, right: half * w / h });
    camera.updateProjectionMatrix();
    renderer.setSize(w, h);
    draw();
  }
  controls.addEventListener('change', draw);
  controls.update();
  new ResizeObserver(resize).observe(stage);

  const from = [controls.getAzimuthalAngle(), controls.getPolarAngle()];
  $('turn').hidden = false;
  controls.addEventListener('change', () => {
    if (Math.abs(controls.getAzimuthalAngle() - from[0]) + Math.abs(controls.getPolarAngle() - from[1]) > 0.05) $('turn').hidden = true;
  });

  let pieces = null;
  return (step) => {
    const colors = step ? Object.entries(steps[step - 1].palette) : [];
    if (pieces) { scene.remove(pieces); pieces.geometry.dispose(); }
    const color = geometry.attributes.color;
    pieces = unpack(paints[step], colorTable(colors), color.array, material);
    color.needsUpdate = true;
    if (pieces) scene.add(pieces);
    draw();
  };
}

// ------------------------------------------------------------ the chat

const show = model();
let asked = 0, working = null, run = 0;  // sentences clicked; the text shown while the last one is "busy"

// Colour codes in an answer get a small swatch.
const withSwatches = (text) => text.split(/(#[0-9a-fA-F]{6}\b)/).flatMap((t, i) => {
  if (!(i % 2)) return [t.replace(/\*\*|`/g, '')];
  const swatch = element('span', { className: 'code' });
  swatch.style.background = t;
  return [swatch, t];
});
const said = (...children) => element('div', { className: 'said paintpilot' }, ...children);

function write() {
  const rows = [said('This is a treasure chest without paint. Click the sentence to see what happens.')];
  steps.slice(0, asked).forEach((step, i) => {
    rows.push(element('button', { className: 'said you', title: 'Show the model after this', onclick: () => { if (working === null) show(i + 1); } }, step.say));
    if (i === asked - 1 && working !== null) rows.push(said(element('span', { className: 'working' }, `${working}...`)));
    else rows.push(said(...withSwatches(step.answer), element('small', {}, `Recorded: this took ${step.seconds} s.`)));
  });
  if (working === null && asked < steps.length) {
    rows.push(element('button', { className: 'said you next', onclick: ask }, steps[asked].say));
  } else if (working === null) {
    rows.push(said('That was a recording. With PaintPilot you do this with your own model, in your own words.'),
      element('div', { className: 'row' }, element('a', { className: 'button main', href: GET }, 'Get PaintPilot'), element('button', { onclick: again }, 'Start again')));
  }
  talk.replaceChildren(...rows);
}

// The newest text is in view: in the chat beside the model, or on a phone in the page under it.
function follow() {
  if (narrow.matches) talk.lastElementChild.scrollIntoView({ block: 'nearest' });
  else talk.scrollTop = talk.scrollHeight;
}

const wait = (ms) => new Promise((done) => setTimeout(done, ms));

async function ask() {
  const mine = run, step = steps[asked];
  asked++;
  if (!still.matches) {
    const doing = step.doing.length ? step.doing : ['Thinking'];
    for (const text of doing) {
      working = text;
      write(); follow();
      await wait(3000 / doing.length);
      if (mine !== run) return;
    }
  }
  working = null;
  show(asked);
  write(); follow();
  // The clicked button is gone with the old chat: give the keyboard the next one, unless the visitor went elsewhere.
  if (document.activeElement === document.body) talk.querySelector('.next, a.button').focus({ preventScroll: true });
}

function again() {
  run++;
  asked = 0;
  working = null;
  show(0);
  write();
  talk.scrollTop = 0;
  if (narrow.matches) scrollTo(0, 0);
}

$('made').ontoggle = async () => { if ($('made').open && !$('licence').textContent) $('licence').textContent = await (await file('./three/LICENSE')).text(); };

show(0);
write();
