// SPDX-FileCopyrightText: 2026-present Toshihiro Kamiya <kamiya@mbj.nifty.com>
//
// SPDX-License-Identifier: MIT
//
// Rendering (port of src/raindrop_clock/render.py and the scene part of imaging.py).
// Produces two non-premultiplied RGBA8 buffers:
//   base:  fogged glass at cell resolution (gw x gh)
//   water: metaball drops at the 2px shading grid (gw*up x gh*up)
// The metaball field is built by splatting precomputed kernels per drop
// instead of the FFT convolution used in Python (same result, no FFT needed).

import {boxBlur, valueNoise} from './sim.js';

export const RENDER_PX = 2;
const LEVELS = [0.35, 0.5, 0.65, 0.8, 1.0, 1.2, 1.45, 1.75, 2.1, 2.5, 3.0, 3.6, 4.3, 5.0];
const MIDS = LEVELS.slice(1).map((v, i) => (v + LEVELS[i]) / 2);
const MIST = [238, 242, 246];
const RIM = [55, 70, 85];

// Transparent theme: light from the upper left and the front, so that drops
// look raised; with a dark rim and only a bright lower inside they look like
// dents (light is assumed to come from above). Same values as render.py.
const LIGHT = (() => {
    const l = [-0.35, -0.75, 0.55];
    const n = Math.hypot(...l);
    return l.map(v => v / n);
})();
const HALF = (() => {
    const h = [LIGHT[0], LIGHT[1], LIGHT[2] + 1];
    const n = Math.hypot(...h);
    return h.map(v => v / n);
})();
const LIGHT_XY = (() => {
    const n = Math.hypot(LIGHT[0], LIGHT[1]);
    return [LIGHT[0] / n, LIGHT[1] / n];
})();
const HIGHLIGHT_SHINE = 12.0;
const HIGHLIGHT_GAIN = 230.0;
const RIM_ASYM = 0.4;
const RIM_GAIN = 150.0;
const CAUSTIC_GAIN = 60.0;
const SHADOW_DY = 2, SHADOW_DX = 1; // shading-grid pixels, down and right
const SHADOW_ALPHA = 30.0;
const SHEEN_GAIN = 0.0;
let SPEC_LUT = null; // d^HIGHLIGHT_SHINE over d in [0, 1], built after LUT_N is defined

const LUT_N = 4096;
// rim = (1 - nz)^0.8 and rim^1.5, tabulated over 1 - nz in [0, 1]
const RIM_LUT = new Float32Array(LUT_N + 1);
const RIM15_LUT = new Float32Array(LUT_N + 1);
SPEC_LUT = new Float32Array(LUT_N + 1);
for (let i = 0; i <= LUT_N; i++) {
    SPEC_LUT[i] = (i / LUT_N) ** HIGHLIGHT_SHINE;
    RIM_LUT[i] = (i / LUT_N) ** 0.8;
    RIM15_LUT[i] = RIM_LUT[i] ** 1.5;
}

const clamp01 = v => (v < 0 ? 0 : v > 1 ? 1 : v);
const smoothstep = (a, b, x) => {
    const t = clamp01((x - a) / (b - a));
    return t * t * (3 - 2 * t);
};

function blur3(img, w, h, r) {
    // img: Float32Array (w*h*3) interleaved
    const out = new Float32Array(w * h * 3);
    const ch = new Float32Array(w * h);
    for (let c = 0; c < 3; c++) {
        for (let i = 0; i < w * h; i++)
            ch[i] = img[i * 3 + c];
        const b = boxBlur(ch, w, h, r);
        for (let i = 0; i < w * h; i++)
            out[i * 3 + c] = b[i];
    }
    return out;
}

/** Bright, blurry outdoor scene (sky, trees, ground) as Float32Array RGB (w*h*3). */
export function sceneBackground(w, h, rng) {
    const n1 = valueNoise(w, h, h * 0.35, rng);
    const n2 = valueNoise(w, h, h * 0.15, rng);
    const n3 = valueNoise(w, h, h * 0.08, rng);
    const glows = [];
    for (let k = 0; k < 6; k++) {
        const cx = rng.uniform(0, w), cy = rng.uniform(0.35, 0.85) * h;
        glows.push([cx, cy, rng.uniform(0.04, 0.09) * h]);
    }
    const skyTop = [168, 204, 236], horizon = [228, 236, 242];
    const green = [128, 168, 118], warm = [222, 196, 156], treeCol = [82, 120, 88];
    const img = new Float32Array(w * h * 3);
    for (let y = 0; y < h; y++) {
        const t = h > 1 ? y / (h - 1) : 0;
        const st = clamp01(t / 0.6);
        const band = smoothstep(0.25, 0.45, t) * (1 - smoothstep(0.65, 0.8, t));
        for (let x = 0; x < w; x++) {
            const i = y * w + x;
            const mix = smoothstep(0.55, 0.75, t + 0.2 * (n2[i] - 0.5));
            const trees = smoothstep(0.5, 0.7, 0.6 * n3[i] + 0.4 * n2[i]) * band;
            let glow = 0;
            for (const [cx, cy, rad] of glows)
                glow += Math.exp(-((x - cx) ** 2 + (y - cy) ** 2) / (2 * rad * rad));
            for (let c = 0; c < 3; c++) {
                const sky = skyTop[c] + (horizon[c] - skyTop[c]) * st;
                const ground = green[c] + (warm[c] - green[c]) * n1[i];
                let v = sky * (1 - mix) + ground * mix;
                v = v * (1 - 0.75 * trees) + treeCol[c] * 0.75 * trees;
                v += glow * [40, 30, 10][c];
                img[i * 3 + c] = Math.min(255, Math.max(0, v));
            }
        }
    }
    return img;
}

/** Indices of the cells holding water. */
function wetCells(w) {
    const cells = [];
    for (let i = 0; i < w.length; i++)
        if (w[i] > 0)
            cells.push(i);
    return cells;
}

export class Renderer {
    constructor(cfg, gw, gh, rng) {
        this.cfg = cfg;
        this.gw = gw;
        this.gh = gh;
        this.up = Math.max(1, Math.floor(cfg.CELL / (cfg.render_px ?? RENDER_PX)));
        this.T = (1 - 1 / cfg.kernel_k ** 2) ** 2;
        this.mw = gw * this.up;
        this.mh = gh * this.up;
        const mw = this.mw, mh = this.mh, k = this.up;
        if (cfg.theme === 'scene') {
            const img = sceneBackground(mw, mh, rng);
            this.clear = blur3(img, mw, mh, 1);
            const fogged = blur3(blur3(img, mw, mh, 6), mw, mh, 6);
            for (let i = 0; i < fogged.length; i++)
                fogged[i] = fogged[i] * (1 - cfg.fog) + 245 * cfg.fog;
            const cb = blur3(this.clear, mw, mh, k);
            this.clearC = new Float32Array(gw * gh * 3);
            this.foggedC = new Float32Array(gw * gh * 3);
            for (let y = 0; y < gh; y++) {
                for (let x = 0; x < gw; x++) {
                    const s = ((y * k) * mw + x * k) * 3, d = (y * gw + x) * 3;
                    for (let c = 0; c < 3; c++) {
                        this.clearC[d + c] = cb[s + c];
                        this.foggedC[d + c] = fogged[s + c];
                    }
                }
            }
        }
        this.kernels = LEVELS.map(r => this._makeKernel(r));
        this.f = new Float32Array(mw * mh);
        this.fr = new Float32Array(mw * mh);
        this.hgt = new Float32Array(mw * mh);
        this.water = new Uint8Array(mw * mh * 4);
        this.base = new Uint8ClampedArray(gw * gh * 4);
        this._lv = new Int8Array(gw * gh);
    }

    /** Kernel stamp for radius r (cells), relative to the top-left pixel of the cell. */
    _makeKernel(r) {
        const up = this.up, sh = (up - 1) / 2;
        const R = this.cfg.kernel_k * r * up;
        const lo = Math.ceil(sh - R), hi = Math.floor(sh + R);
        const size = hi - lo + 1;
        const data = new Float32Array(size * size);
        for (let j = 0; j < size; j++) {
            const dy = lo + j - sh;
            for (let i = 0; i < size; i++) {
                const dx = lo + i - sh;
                const v = 1 - (dx * dx + dy * dy) / (R * R);
                data[j * size + i] = v > 0 ? v * v : 0;
            }
        }
        return {lo, size, data, weight: r * up};
    }

    /** Metaball field f and radius-weighted field fr, by splatting kernels. */
    fields(sim) {
        this.f.fill(0);
        this.fr.fill(0);
        const cells = wetCells(sim.w);
        this.splat(sim.w, cells, 0, cells.length);
    }

    /** Add the kernels of cells[from..to) (water amounts `w`) to f and fr. */
    splat(w, cells, from, to) {
        const cfg = this.cfg, f = this.f, fr = this.fr, mw = this.mw, mh = this.mh, up = this.up, gw = this.gw;
        for (let k = from; k < to; k++) {
            const i = cells[k];
            const rc = cfg.unit_r * Math.sqrt(w[i]) / cfg.CELL;
            let li = 0;
            while (li < MIDS.length && MIDS[li] < rc)
                li++;
            const K = this.kernels[li];
            const cy = ((i / gw) | 0), cx = i - cy * gw;
            const oy = cy * up + K.lo, ox = cx * up + K.lo;
            const j0 = Math.max(0, -oy), j1 = Math.min(K.size, mh - oy);
            const i0 = Math.max(0, -ox), i1 = Math.min(K.size, mw - ox);
            const wt = K.weight, data = K.data, size = K.size;
            for (let j = j0; j < j1; j++) {
                let p = (oy + j) * mw + ox + i0;
                let q = j * size + i0;
                for (let ii = i0; ii < i1; ii++, p++, q++) {
                    const v = data[q];
                    if (v) {
                        f[p] += v;
                        fr[p] += v * wt;
                    }
                }
            }
        }
    }

    waterRGBA(sim) {
        this.prepareWater(sim);
        this.shadeRows(0, this.mh);
        return this.water;
    }

    /**
     * Render in steps: yields after each step so the caller can spread the work
     * over several main-loop iterations. The water amounts are copied from `sim`
     * at the start, so ticks in between do not mix states; when done, this.water
     * and this.base hold the new images.
     */
    *steps(sim, bands = 4) {
        const w = Float32Array.from(sim.w);
        const cells = wetCells(w);
        this.f.fill(0);
        this.fr.fill(0);
        // the cost of a kernel grows with its area, i.e. with the water amount:
        // cut the cell list where the running sum of water crosses equal shares
        let total = 0;
        for (const i of cells)
            total += w[i];
        let k = 0, acc = 0;
        for (let b = 0; b < bands; b++) {
            const from = k, target = total * (b + 1) / bands;
            while (k < cells.length && (b === bands - 1 || acc < target))
                acc += w[cells[k++]];
            this.splat(w, cells, from, k);
            yield;
        }
        this.heightMap();
        yield;
        for (let b = 0; b < bands; b++) {
            this.shadeRows(Math.floor(this.mh * b / bands), Math.floor(this.mh * (b + 1) / bands));
            yield;
        }
        this.baseRGBA(sim);
    }

    /** Metaball fields and the height map for the current state; clears the water image. */
    prepareWater(sim) {
        this.fields(sim);
        this.heightMap();
    }

    /** Height map from f and fr; clears the water image. */
    heightMap() {
        const T = this.T, f = this.f, fr = this.fr, hgt = this.hgt;
        const invT = 1 / (1 - T);
        for (let p = 0; p < f.length; p++) {
            const fv = f[p];
            if (fv > T) {
                const u = (fv - T) * invT;
                hgt[p] = (fr[p] / fv) * (u < 1 ? Math.sqrt(u) : 1);
            } else {
                hgt[p] = 0;
            }
        }
        this.water.fill(0);
    }

    /** Shade rows y0 <= y < y1 of the water image (after prepareWater). */
    shadeRows(y0, y1) {
        const cfg = this.cfg, T = this.T, mw = this.mw, mh = this.mh;
        const f = this.f, fr = this.fr, hgt = this.hgt, out = this.water;
        const thr = T - 0.04;
        const scene = cfg.theme === 'scene', clear = this.clear;
        const refr = cfg.refraction;
        for (let y = y0; y < y1; y++) {
            for (let x = 0; x < mw; x++) {
                const p = y * mw + x;
                const fv = f[p];
                if (!(fv > thr)) {
                    // faint shadow of the drops, offset to the lower right
                    if (!scene && y >= SHADOW_DY && x >= SHADOW_DX) {
                        const sv = clamp01((f[p - SHADOW_DY * mw - SHADOW_DX] - T) / 0.08 + 0.5);
                        if (sv > 0) {
                            const o = p * 4;
                            out[o] = RIM[0];
                            out[o + 1] = RIM[1];
                            out[o + 2] = RIM[2];
                            out[o + 3] = SHADOW_ALPHA * sv;
                        }
                    }
                    continue;
                }
                const gy = y > 0 && y < mh - 1 ? (hgt[p + mw] - hgt[p - mw]) * 0.5 : 0;
                const gx = x > 0 && x < mw - 1 ? (hgt[p + 1] - hgt[p - 1]) * 0.5 : 0;
                const inside = clamp01((fv - T) / 0.08 + 0.5);
                const nz = 1 / Math.sqrt(gx * gx + gy * gy + 1);
                const nx = -gx * nz, ny = -gy * nz;
                const li = ((1 - nz) * LUT_N) | 0;
                const rim = RIM_LUT[li];
                const caustic = clamp01(ny * 2) * (1 - rim);
                const o = p * 4;
                if (scene) {
                    const k = refr * (fr[p] / Math.max(fv, 1e-6));
                    let sy = (y - ny * k) | 0, sx = (x - nx * k) | 0;
                    sy = sy < 0 ? 0 : sy >= mh ? mh - 1 : sy;
                    sx = sx < 0 ? 0 : sx >= mw ? mw - 1 : sx;
                    const s = (sy * mw + sx) * 3;
                    const shade = 1 - 0.45 * RIM15_LUT[li], add = 35 * caustic;
                    const r = clear[s] * shade + add, g = clear[s + 1] * shade + add, b = clear[s + 2] * shade + add;
                    out[o] = r > 255 ? 255 : r;
                    out[o + 1] = g > 255 ? 255 : g;
                    out[o + 2] = b > 255 ? 255 : b;
                    out[o + 3] = 255 * inside;
                } else {
                    const d = nx * HALF[0] + ny * HALF[1] + nz * HALF[2];
                    const inset = 1 - rim; // pull the highlight in from the rim: (1 - rim)^2
                    const spec = d > 0 ? SPEC_LUT[((d > 1 ? 1 : d) * LUT_N) | 0] * inset * inset : 0;
                    const nxy = Math.sqrt(nx * nx + ny * ny);
                    const facing = (nx * LIGHT_XY[0] + ny * LIGHT_XY[1]) / (nxy > 1e-6 ? nxy : 1e-6);
                    const asym = 1 - RIM_ASYM * facing;
                    const aRim = RIM_GAIN * rim * (asym < 0 ? 0 : asym > 2 ? 2 : asym);
                    const aLight = Math.max(CAUSTIC_GAIN * caustic, HIGHLIGHT_GAIN * spec,
                        SHEEN_GAIN * clamp01(facing) * rim);
                    const wr = aRim / Math.max(aRim + aLight, 1e-6);
                    out[o] = RIM[0] * wr + 255 * (1 - wr);
                    out[o + 1] = RIM[1] * wr + 255 * (1 - wr);
                    out[o + 2] = RIM[2] * wr + 255 * (1 - wr);
                    out[o + 3] = Math.min(255, (12 + Math.max(aRim, aLight)) * inside);
                }
            }
        }
    }

    baseRGBA(sim) {
        const cfg = this.cfg, gw = sim.gw, gh = sim.gh, out = this.base;
        const wet = new Float32Array(gw * gh);
        for (let i = 0; i < wet.length; i++)
            wet[i] = clamp01(sim.wet[i]);
        const b = boxBlur(wet, gw, gh, 1);
        const scene = cfg.theme === 'scene';
        for (let i = 0; i < wet.length; i++) {
            const c = clamp01(b[i] * 1.3) * 0.9;
            const o = i * 4;
            if (scene) {
                const s = i * 3;
                for (let ch = 0; ch < 3; ch++)
                    out[o + ch] = this.foggedC[s + ch] + (this.clearC[s + ch] - this.foggedC[s + ch]) * c;
                out[o + 3] = 255;
            } else {
                out[o] = MIST[0];
                out[o + 1] = MIST[1];
                out[o + 2] = MIST[2];
                out[o + 3] = 255 * cfg.opacity * (1 - c);
            }
        }
        return out;
    }
}
