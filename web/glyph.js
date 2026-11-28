// SPDX-FileCopyrightText: 2026-present Toshihiro Kamiya <kamiya@mbj.nifty.com>
//
// SPDX-License-Identifier: MIT
//
// Digit masks for the web version: a Canvas 2D port of
// gnome-shell-extension/glyph.js (itself a port of src/raindrop_clock/glyph.py).
// Each character is drawn on a 4 x 4 supersampled canvas and its alpha is
// averaged back to cell resolution.

import {boxBlur, valueNoise} from './sim.js';

export const FONT_FAMILIES = '"Raindrop Alegreya", Inter, "DejaVu Sans", "Liberation Sans", Arial, Helvetica, sans-serif';
const FONT_WEIGHT = 500;
const SS = 4; // supersampling per axis

let _canvas = null;
let _ctx = null;

function context(w, h) {
    if (!_canvas)
        _canvas = document.createElement('canvas');
    if (_canvas.width !== w || _canvas.height !== h) {
        _canvas.width = w;
        _canvas.height = h;
        _ctx = null;
    }
    _ctx ??= _canvas.getContext('2d', {willReadFrequently: true});
    return _ctx;
}

function setFont(ctx, px) {
    ctx.font = `${FONT_WEIGHT} ${px}px ${FONT_FAMILIES}`;
}

function capHeight(ctx) {
    const m = ctx.measureText('0');
    return m.actualBoundingBoxAscent + m.actualBoundingBoxDescent;
}

/** Rasterize one character as coverage 0..1 into `out` (max-combined). Returns ink bbox or null. */
function renderChar(ctx, ch, gw, gh, cx, cy, angle, scale, capH, out) {
    const adv = ctx.measureText(ch).width;
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.clearRect(0, 0, gw * SS, gh * SS);
    ctx.setTransform(SS, 0, 0, SS, 0, 0);
    ctx.translate(cx, cy);
    ctx.rotate(angle * Math.PI / 180);
    ctx.scale(scale, scale);
    // centre of the advance horizontally, centre of the digit height vertically
    ctx.fillText(ch, -adv / 2, capH / 2);
    const img = ctx.getImageData(0, 0, gw * SS, gh * SS).data;
    const rowStride = gw * SS * 4;
    const inv = 1 / (SS * SS * 255);
    let bx0 = gw, by0 = gh, bx1 = -1, by1 = -1;
    for (let y = 0; y < gh; y++) {
        for (let x = 0; x < gw; x++) {
            let c = 0;
            for (let sy = 0; sy < SS; sy++) {
                let p = (y * SS + sy) * rowStride + x * SS * 4 + 3;
                for (let sx = 0; sx < SS; sx++, p += 4)
                    c += img[p];
            }
            if (!c)
                continue;
            const v = c * inv;
            const i = y * gw + x;
            if (v > out[i])
                out[i] = v;
            if (v > 0.5) {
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
 * Hold-map h (gh x gw, 0..1) and per-character bboxes (excluding ':') for `text`.
 * Every call jitters each character's position, angle and edge noise.
 */
export function glyphMap(text, gw, gh, rng, {heightFrac = 1.0, widthFrac = 0.85, charJitter = 1.0, edgeNoise = 0.45, interiorVar = 0.4} = {}) {
    const ctx = context(gw * SS, gh * SS);
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.fillStyle = '#000';
    ctx.textBaseline = 'alphabetic';
    ctx.textAlign = 'left';
    setFont(ctx, 100);
    const chars = [...text];
    const byHeight = gh * heightFrac * 0.72 / capHeight(ctx);
    const byWidth = gw * widthFrac / Math.max(1, chars.reduce((s, ch) => s + ctx.measureText(ch).width, 0));
    setFont(ctx, Math.max(6, Math.floor(100 * Math.min(byHeight, byWidth))));
    const capH = capHeight(ctx);
    const advances = chars.map(ch => ctx.measureText(ch).width);
    let x = (gw - advances.reduce((a, b) => a + b, 0)) / 2;
    const m = new Float32Array(gw * gh);
    const bboxes = [];
    chars.forEach((ch, k) => {
        const adv = advances[k];
        const angle = rng.uniform(-2.0, 2.0) * charJitter;
        const scale = 1.0 + rng.uniform(-0.04, 0.04) * charJitter;
        const dx = rng.uniform(-1, 1) * gw * 0.006 * charJitter;
        const dy = rng.uniform(-1, 1) * gh * 0.02 * charJitter;
        const bb = renderChar(ctx, ch, gw, gh, x + adv / 2 + dx, gh / 2 + dy, angle, scale, capH, m);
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
}
