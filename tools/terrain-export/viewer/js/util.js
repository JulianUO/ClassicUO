// Shared helpers. Owner: camera / integration thread.
import * as THREE from 'three';

export const $ = (id) => document.getElementById(id);

export async function loadImageRGBA(url) {
  const img = new Image();
  img.src = url;
  await img.decode();
  const c = document.createElement('canvas');
  c.width = img.width; c.height = img.height;
  const g = c.getContext('2d', { willReadFrequently: true });
  g.drawImage(img, 0, 0);
  return g.getImageData(0, 0, img.width, img.height);
}

// Re-pack an atlas grid (cols x rows of S px slots) into a texture array.
export function atlasToArray(imgData, slots, cols, S) {
  const out = new Uint8Array(S * S * 4 * slots);
  const W = imgData.width, src = imgData.data;
  for (let i = 0; i < slots; i++) {
    const ox = (i % cols) * S, oy = Math.floor(i / cols) * S;
    for (let y = 0; y < S; y++) {
      const s = ((oy + y) * W + ox) * 4;
      out.set(src.subarray(s, s + S * 4), (i * S * S + y * S) * 4);
    }
  }
  const t = new THREE.DataArrayTexture(out, S, S, slots);
  t.format = THREE.RGBAFormat;
  t.type = THREE.UnsignedByteType;
  // Sample the sRGB bytes as-is and light them directly; the output is written as sRGB.
  t.colorSpace = THREE.NoColorSpace;
  t.generateMipmaps = true;
  t.minFilter = THREE.LinearMipmapLinearFilter;
  t.magFilter = THREE.LinearFilter;
  t.needsUpdate = true;
  return t;
}
