#!/usr/bin/env node
// Draws the paper-plane mark and writes web/icons/icon-192.png, icon-512.png and icon.svg. No dependencies.
// Only needed to change the icon: node tools/make-icons.mjs
import { writeFileSync, mkdirSync } from 'node:fs';
import { deflateSync } from 'node:zlib';
import { fileURLToPath } from 'node:url';
import path from 'node:path';

const OUT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../web/icons');
const BG = [0x13, 0x29, 0x4b], WING = [0xf3, 0xf6, 0xfb], FOLD = [0xff, 0xb3, 0x47];
// Shapes sit inside the middle 60% so the icon survives being cropped to a circle (maskable)
const SHAPES = [
  { pts: [[0.22, 0.50], [0.78, 0.26], [0.42, 0.60]], col: WING },
  { pts: [[0.42, 0.60], [0.78, 0.26], [0.50, 0.77]], col: FOLD }
];

function inside(pts, u, v) {
  let hit = false;
  for (let i = 0, j = pts.length - 1; i < pts.length; j = i++) {
    const [xi, yi] = pts[i], [xj, yj] = pts[j];
    if ((yi > v) !== (yj > v) && u < (xj - xi) * (v - yi) / (yj - yi) + xi) hit = !hit;
  }
  return hit;
}

function pixel(u, v) {
  for (const s of SHAPES) if (inside(s.pts, u, v)) return s.col;
  return BG;
}

function png(size) {
  const ss = 4, raw = Buffer.alloc((size * 3 + 1) * size);
  for (let y = 0; y < size; y++) {
    raw[y * (size * 3 + 1)] = 0;
    for (let x = 0; x < size; x++) {
      const acc = [0, 0, 0];
      for (let sy = 0; sy < ss; sy++) for (let sx = 0; sx < ss; sx++) {
        const c = pixel((x + (sx + 0.5) / ss) / size, (y + (sy + 0.5) / ss) / size);
        acc[0] += c[0]; acc[1] += c[1]; acc[2] += c[2];
      }
      const o = y * (size * 3 + 1) + 1 + x * 3;
      for (let i = 0; i < 3; i++) raw[o + i] = Math.round(acc[i] / (ss * ss));
    }
  }
  const chunk = (type, data) => {
    const len = Buffer.alloc(4); len.writeUInt32BE(data.length);
    const td = Buffer.concat([Buffer.from(type), data]);
    const crc = Buffer.alloc(4); crc.writeUInt32BE(crc32(td));
    return Buffer.concat([len, td, crc]);
  };
  const ihdr = Buffer.alloc(13);
  ihdr.writeUInt32BE(size, 0); ihdr.writeUInt32BE(size, 4);
  ihdr[8] = 8; ihdr[9] = 2; // 8-bit RGB
  return Buffer.concat([Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]), chunk('IHDR', ihdr),
    chunk('IDAT', deflateSync(raw, { level: 9 })), chunk('IEND', Buffer.alloc(0))]);
}

const CRC = Array.from({ length: 256 }, (_, n) => { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1; return c >>> 0; });
function crc32(buf) { let c = 0xffffffff; for (const b of buf) c = CRC[(c ^ b) & 0xff] ^ (c >>> 8); return (c ^ 0xffffffff) >>> 0; }

function svg() {
  const hex = c => '#' + c.map(v => v.toString(16).padStart(2, '0')).join('');
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><rect width="100" height="100" rx="22" fill="${hex(BG)}"/>` +
    SHAPES.map(s => `<polygon points="${s.pts.map(([x, y]) => `${x * 100},${y * 100}`).join(' ')}" fill="${hex(s.col)}"/>`).join('') + '</svg>\n';
}

mkdirSync(OUT, { recursive: true });
for (const s of [192, 512]) writeFileSync(path.join(OUT, `icon-${s}.png`), png(s));
writeFileSync(path.join(OUT, 'icon.svg'), svg());
console.log('Wrote web/icons/icon-192.png, icon-512.png, icon.svg');
