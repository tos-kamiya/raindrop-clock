// SPDX-FileCopyrightText: 2026-present Toshihiro Kamiya <kamiya@mbj.nifty.com>
//
// SPDX-License-Identifier: MIT
//
// Digit masks (port of src/raindrop_clock/glyph.py), shared by the GNOME Shell
// extension and the web version. The digits and the colon are drawn from the
// coverage grids in digits.json (made by tools/make_digit_grid.py from the
// old-style figures of Alegreya Sans SC Medium), so no font is needed.
// The caller reads digits.json and passes it to makeGlyphMap().

import {boxBlur, valueNoise} from './sim.js';

const SS = 3; // samples per cell per axis

const B64 = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/';

function decodeBase64(s) {
    const lut = new Uint8Array(128);
    for (let i = 0; i < B64.length; i++)
        lut[B64.charCodeAt(i)] = i;
    const clean = s.replace(/=+$/, '');
    const out = new Uint8Array(Math.floor(clean.length * 3 / 4));
    let bits = 0, n = 0, o = 0;
    for (let i = 0; i < clean.length; i++) {
        bits = (bits << 6) | lut[clean.charCodeAt(i)];
        n += 6;
        if (n >= 8) {
            n -= 8;
            out[o++] = (bits >> n) & 0xff;
        }
    }
    return out;
}

function parseDigits(data) {
    const glyphs = {};
    for (const [ch, g] of Object.entries(data.glyphs)) {
        const bytes = decodeBase64(g.data);
        const cov = new Float32Array(g.w * g.h);
        for (let i = 0; i < cov.length; i++)
            cov[i] = bytes[i] / 255;
        glyphs[ch] = {advance: g.advance, x: g.x, y: g.y, w: g.w, h: g.h, cov};
    }
    return {ref: data.ref_height, glyphs};
}

/** Coverage at grid coordinates (u, v), pixel centres on integers; 0 outside. */
function bilinear(g, u, v) {
    const u0 = Math.floor(u), v0 = Math.floor(v);
    const fu = u - u0, fv = v - v0;
    const at = (x, y) => (x < 0 || y < 0 || x >= g.w || y >= g.h ? 0 : g.cov[y * g.w + x]);
    const top = at(u0, v0) * (1 - fu) + at(u0 + 1, v0) * fu;
    const bottom = at(u0, v0 + 1) * (1 - fu) + at(u0 + 1, v0 + 1) * fu;
    return top * (1 - fv) + bottom * fv;
}

/**
 * Draw one character as coverage 0..1 into `out` (max-combined): the centre of
 * its advance and of the digit height `ref` at (cx, cy), rotated by `angle`
 * degrees and scaled by `k` cells per grid pixel. Returns the ink bbox or null.
 */
function renderChar(g, k, ref, gw, gh, cx, cy, angle, out) {
    const t = angle * Math.PI / 180;
    const c = Math.cos(t), s = Math.sin(t);
    let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity;
    for (const [lx, ly] of [[g.x, g.y], [g.x + g.w, g.y], [g.x, g.y + g.h], [g.x + g.w, g.y + g.h]]) {
        const ax = lx - g.advance / 2, ay = ly + ref / 2;
        const px = cx + k * (ax * c - ay * s), py = cy + k * (ax * s + ay * c);
        x0 = Math.min(x0, px);
        x1 = Math.max(x1, px);
        y0 = Math.min(y0, py);
        y1 = Math.max(y1, py);
    }
    x0 = Math.max(0, Math.floor(x0));
    x1 = Math.min(gw, Math.ceil(x1));
    y0 = Math.max(0, Math.floor(y0));
    y1 = Math.min(gh, Math.ceil(y1));
    let bx0 = gw, by0 = gh, bx1 = -1, by1 = -1;
    const inv = 1 / (SS * SS);
    for (let y = y0; y < y1; y++) {
        for (let x = x0; x < x1; x++) {
            let sum = 0;
            for (let sy = 0; sy < SS; sy++) {
                const dy = y + (sy + 0.5) / SS - cy;
                for (let sx = 0; sx < SS; sx++) {
                    const dx = x + (sx + 0.5) / SS - cx;
                    const u = (dx * c + dy * s) / k + g.advance / 2 - g.x - 0.5;
                    const v = (-dx * s + dy * c) / k - ref / 2 - g.y - 0.5;
                    sum += bilinear(g, u, v);
                }
            }
            const a = sum * inv;
            if (a <= 0)
                continue;
            const i = y * gw + x;
            if (a > out[i])
                out[i] = a;
            if (a > 0.5) {
                bx0 = Math.min(bx0, x);
                bx1 = Math.max(bx1, x);
                by0 = Math.min(by0, y);
                by1 = Math.max(by1, y);
            }
        }
    }
    return bx1 >= 0 ? [bx0, by0, bx1 - bx0 + 1, by1 - by0 + 1] : null;
}

/**
 * Make glyphMap(text, gw, gh, rng, opts) from the parsed digits.json.
 * glyphMap returns the hold-map h (gh x gw, 0..1) and per-character bboxes
 * (excluding ':'); every call jitters each character's position, angle and
 * edge noise.
 */
export function makeGlyphMap(digitsJson) {
    const {ref, glyphs} = parseDigits(digitsJson);
    return function glyphMap(text, gw, gh, rng, {heightFrac = 1.0, widthFrac = 0.85, charJitter = 1.0, edgeNoise = 0.45, interiorVar = 0.4} = {}) {
        const chars = [...text];
        const gs = chars.map(ch => glyphs[ch]);
        const byHeight = gh * heightFrac * 0.72 / ref;
        const byWidth = gw * widthFrac / Math.max(1, gs.reduce((a, g) => a + g.advance, 0));
        const k = Math.min(byHeight, byWidth);
        const advances = gs.map(g => g.advance * k);
        let x = (gw - advances.reduce((a, b) => a + b, 0)) / 2;
        const m = new Float32Array(gw * gh);
        const bboxes = [];
        chars.forEach((ch, i) => {
            const adv = advances[i];
            const angle = rng.uniform(-2.0, 2.0) * charJitter;
            const scale = 1.0 + rng.uniform(-0.04, 0.04) * charJitter;
            const dx = rng.uniform(-1, 1) * gw * 0.006 * charJitter;
            const dy = rng.uniform(-1, 1) * gh * 0.02 * charJitter;
            const bb = renderChar(gs[i], k * scale, ref, gw, gh, x + adv / 2 + dx, gh / 2 + dy, angle, m);
            if (ch !== ':' && bb)
                bboxes.push(bb);
            x += adv;
        });
        const mb = boxBlur(m, gw, gh, Math.max(1, Math.floor(gh * 0.01)));
        const n1 = valueNoise(gw, gh, Math.max(2.0, gh * 0.03), rng);
        const n2 = valueNoise(gw, gh, Math.max(2.0, gh * 0.012), rng);
        const n3 = valueNoise(gw, gh, Math.max(2.0, gh * 0.05), rng);
        const h = new Float32Array(gw * gh);
        for (let i = 0; i < h.length; i++) {
            const v = (mb[i] + edgeNoise * (0.6 * n1[i] + 0.4 * n2[i] - 0.5) - 0.35) / 0.3;
            h[i] = Math.min(1, Math.max(0, v)) * ((1 - interiorVar) + interiorVar * n3[i]);
        }
        return {h, bboxes};
    };
}
