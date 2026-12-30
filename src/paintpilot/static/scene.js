// How paint is drawn on the model, for the app and for the demo page. The bytes come from packing.py.
import * as THREE from 'three';

// colors: [palette number, '#RRGGBB'] pairs. Number 0 is unpainted.
export function colorTable(colors) {
  const table = new Uint8Array(256 * 3);
  const put = (i, c) => table.set([c.r, c.g, c.b].map((v) => Math.round(v * 255)), i * 3);
  put(0, new THREE.Color('#969aa0'));
  for (const [id, c] of colors) put(+id, new THREE.Color(c));
  return table;
}

// Colours of the whole triangles go into rgba; split triangles come back as a mesh of their own.
export function unpack(data, table, rgba, material) {
  const [, nt, nl] = new Uint32Array(data, 0, 4);
  const states = new Int16Array(data, 16, nt);
  const at = 16 + Math.ceil(nt * 2 / 4) * 4;
  const write = (out, i, s) => {
    for (let k = 0; k < 3; k++) {
      const o = i * 12 + k * 4;
      if (s < 0) { out[o + 3] = 0; continue; }
      out[o] = table[s * 3]; out[o + 1] = table[s * 3 + 1]; out[o + 2] = table[s * 3 + 2]; out[o + 3] = 255;
    }
  };
  for (let i = 0; i < nt; i++) write(rgba, i, states[i]);
  if (!nl) return null;
  const geometry = new THREE.BufferGeometry(), colors = new Uint8Array(nl * 12);
  const ls = new Int16Array(data.slice(at + nl * 36));
  for (let i = 0; i < nl; i++) write(colors, i, ls[i]);
  geometry.setAttribute('position', new THREE.BufferAttribute(new Float32Array(data.slice(at, at + nl * 36)), 3));
  geometry.setAttribute('color', new THREE.BufferAttribute(colors, 4, true));
  const mesh = new THREE.Mesh(geometry, material);
  mesh.frustumCulled = false;
  return mesh;
}
