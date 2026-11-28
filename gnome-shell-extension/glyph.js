// SPDX-FileCopyrightText: 2026-present Toshihiro Kamiya <kamiya@mbj.nifty.com>
//
// SPDX-License-Identifier: MIT
//
// Digit masks (port of src/raindrop_clock/glyph.py) using Pango + Cairo.
// GJS cannot read Cairo image pixels, so the glyph outline is turned into a
// Cairo path and sampled with cr.inFill() (4 x 4 supersampling per cell).

import Cairo from 'cairo';
import Pango from 'gi://Pango';
import PangoCairo from 'gi://PangoCairo';

import {boxBlur, valueNoise} from './sim.js';

const FONT_FAMILIES = 'Inter, DejaVu Sans, Liberation Sans, Arial, Helvetica, Sans';
const SS = 4; // supersampling per axis
const FONT_WEIGHT = Pango.Weight.MEDIUM;
// Inter's open six and open nine, so that 6 and 9 stand apart from 5 and 8
// (the Python package and the web version bundle a font with them built in)
const FONT_FEATURES = 'cv03 1, cv04 1';

let _surface = null;
let _cr = null;

function context() {
    if (!_cr) {
        _surface = new Cairo.ImageSurface(Cairo.Format.A8, 1, 1);
        _cr = new Cairo.Context(_surface);
    }
    return _cr;
}

function makeLayout(cr, px) {
    const layout = PangoCairo.create_layout(cr);
    const desc = Pango.FontDescription.from_string(FONT_FAMILIES);
    desc.set_weight(FONT_WEIGHT);
    desc.set_absolute_size(px * Pango.SCALE);
    layout.set_font_description(desc);
    const attrs = new Pango.AttrList();
    attrs.insert(Pango.attr_font_features_new(FONT_FEATURES));
    layout.set_attributes(attrs);
    return layout;
}

function metrics(layout, text) {
    layout.set_text(text, -1);
    const [, logical] = layout.get_pixel_extents();
    return logical.width;
}

function capHeight(layout) {
    layout.set_text('0', -1);
    const [ink] = layout.get_extents();
    return ink.height / Pango.SCALE;
}

/** Rasterize one character as coverage 0..1 into `out` (max-combined). Returns ink bbox or null. */
function renderChar(cr, layout, ch, gw, gh, cx, cy, angle, scale, capH, out) {
    layout.set_text(ch, -1);
    const [, logical] = layout.get_extents();
    const adv = logical.width / Pango.SCALE;
    const baseline = layout.get_baseline() / Pango.SCALE;
    cr.newPath();
    cr.save();
    cr.translate(cx, cy);
    cr.rotate(angle * Math.PI / 180);
    cr.scale(scale, scale);
    // centre of the advance horizontally, centre of the digit height vertically
    cr.moveTo(-adv / 2, capH / 2 - baseline);
    PangoCairo.layout_path(cr, layout);
    cr.restore();
    const [x1, y1, x2, y2] = cr.fillExtents();
    if (!(x2 > x1 && y2 > y1)) {
        cr.newPath();
        return null;
    }
    const gx0 = Math.max(0, Math.floor(x1)), gx1 = Math.min(gw, Math.ceil(x2));
    const gy0 = Math.max(0, Math.floor(y1)), gy1 = Math.min(gh, Math.ceil(y2));
    let bx0 = gw, by0 = gh, bx1 = -1, by1 = -1;
    const inv = 1 / (SS * SS);
    for (let y = gy0; y < gy1; y++) {
        for (let x = gx0; x < gx1; x++) {
            let c = 0;
            for (let sy = 0; sy < SS; sy++)
                for (let sx = 0; sx < SS; sx++)
                    if (cr.inFill(x + (sx + 0.5) / SS, y + (sy + 0.5) / SS))
                        c++;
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
    cr.newPath();
    return bx1 >= 0 ? [bx0, by0, bx1 - bx0 + 1, by1 - by0 + 1] : null;
}

/**
 * Hold-map h (gh x gw, 0..1) and per-character bboxes (excluding ':') for `text`.
 * Every call jitters each character's position, angle and edge noise.
 */
export function glyphMap(text, gw, gh, rng, {heightFrac = 1.0, widthFrac = 0.85, charJitter = 1.0, edgeNoise = 0.45, interiorVar = 0.4} = {}) {
    const cr = context();
    cr.identityMatrix();
    let layout = makeLayout(cr, 100);
    const chars = [...text];
    const byHeight = gh * heightFrac * 0.72 / capHeight(layout);
    const byWidth = gw * widthFrac / Math.max(1, chars.reduce((s, ch) => s + metrics(layout, ch), 0));
    layout = makeLayout(cr, Math.max(6, Math.floor(100 * Math.min(byHeight, byWidth))));
    const capH = capHeight(layout);
    const advances = chars.map(ch => metrics(layout, ch));
    let x = (gw - advances.reduce((a, b) => a + b, 0)) / 2;
    const m = new Float32Array(gw * gh);
    const bboxes = [];
    chars.forEach((ch, k) => {
        const adv = advances[k];
        const angle = rng.uniform(-2.0, 2.0) * charJitter;
        const scale = 1.0 + rng.uniform(-0.04, 0.04) * charJitter;
        const dx = rng.uniform(-1, 1) * gw * 0.006 * charJitter;
        const dy = rng.uniform(-1, 1) * gh * 0.02 * charJitter;
        const bb = renderChar(cr, layout, ch, gw, gh, x + adv / 2 + dx, gh / 2 + dy, angle, scale, capH, m);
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
