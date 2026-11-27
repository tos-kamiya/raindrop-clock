// SPDX-FileCopyrightText: 2026-present Toshihiro Kamiya <kamiya@mbj.nifty.com>
//
// SPDX-License-Identifier: MIT
//
// Cell-based water simulation: a JavaScript port of src/raindrop_clock/simulation.py
// and config.py. Pure JS (no gi imports) so it can be benchmarked with plain gjs.
//
// Grids are row-major typed arrays: index = y * gw + x.

const BASE_CELL = 4;
const BASE_HZ = 30.0;
const MONITOR_COLS = 4;
const MONITOR_ROWS = 6;

export const DEFAULTS = Object.freeze({
    W: 960, H: 540, CELL: BASE_CELL, tick_hz: BASE_HZ, unit_r: 2.4,
    cap: 7.0, fric_var: 0.35, fric_scale: 6.0, hold: 1.5, restart_frac: 0.7,
    rest_mean: 6.0, p_move: 0.6, pin: 1.0, capture: 6.0, min_move: 1.5, trail_frac: 0.04,
    cohesion_reach: 3, attract: 2.0, spread: 0.12,
    rain_rate: 6.0, rain_vol: 2.0, boost_rate: 40.0, boost_above: 12, target_cov: 0.65,
    evap: 0.01, wet_tau: 25.0,
    height_frac: 1.0, width_frac: 0.85, edge_noise: 0.45,
    theme: 'scene', opacity: 0.4, fog: 0.5, refraction: 2.0, kernel_k: 3.0,
});

/** Config.create(): scale the base parameters (4px cell, 30 Hz) to the given cell and rate. */
export function createConfig(cell = 8, hz = 15, size = [960, 540], overrides = {}) {
    const base = {...DEFAULTS, ...overrides};
    const s = cell / BASE_CELL;
    const f = BASE_HZ / hz;
    return {
        ...base,
        W: size[0], H: size[1], CELL: cell, tick_hz: hz,
        unit_r: base.unit_r * s,
        p_move: Math.min(1.0, base.p_move * f / s),
        spread: Math.min(0.24, base.spread * f),
        boost_above: Math.max(1, Math.round(base.boost_above / s)),
        fric_scale: base.fric_scale / s,
        rain_rate: base.rain_rate / (s * s),
    };
}

/** Small seedable PRNG (mulberry32) with the distributions the simulation needs. */
export class Rng {
    constructor(seed = (Math.random() * 2 ** 32) >>> 0) {
        this._s = seed >>> 0;
        this._spare = null;
    }

    random() {
        let t = (this._s = (this._s + 0x6D2B79F5) >>> 0);
        t = Math.imul(t ^ (t >>> 15), t | 1);
        t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
        return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    }

    uniform(a, b) {
        return a + (b - a) * this.random();
    }

    /** Integer in [lo, hi). */
    integer(lo, hi) {
        return lo + Math.floor(this.random() * (hi - lo));
    }

    normal() {
        if (this._spare !== null) {
            const v = this._spare;
            this._spare = null;
            return v;
        }
        let u, v, s;
        do {
            u = 2 * this.random() - 1;
            v = 2 * this.random() - 1;
            s = u * u + v * v;
        } while (s >= 1 || s === 0);
        const m = Math.sqrt(-2 * Math.log(s) / s);
        this._spare = v * m;
        return u * m;
    }

    lognormal(mean, sigma) {
        return Math.exp(mean + sigma * this.normal());
    }

    exponential(scale) {
        return -scale * Math.log(1 - this.random());
    }

    poisson(lam) {
        if (lam <= 0)
            return 0;
        if (lam > 30)
            return Math.max(0, Math.round(lam + Math.sqrt(lam) * this.normal()));
        const L = Math.exp(-lam);
        let k = 0, p = 1;
        do {
            k++;
            p *= this.random();
        } while (p > L);
        return k - 1;
    }
}

/** Smooth value noise in 0..1 (imaging.value_noise). scale = lattice spacing in pixels. */
export function valueNoise(w, h, scale, rng) {
    const bw = Math.floor(w / scale) + 3, bh = Math.floor(h / scale) + 3;
    const base = new Float32Array(bw * bh);
    for (let i = 0; i < base.length; i++)
        base[i] = rng.random();
    const out = new Float32Array(w * h);
    const x0s = new Int32Array(w), fxs = new Float32Array(w);
    for (let x = 0; x < w; x++) {
        const xs = x / scale;
        x0s[x] = Math.floor(xs);
        const f = xs - x0s[x];
        fxs[x] = f * f * (3 - 2 * f);
    }
    for (let y = 0; y < h; y++) {
        const ys = y / scale, y0 = Math.floor(ys);
        let fy = ys - y0;
        fy = fy * fy * (3 - 2 * fy);
        const r0 = y0 * bw, r1 = (y0 + 1) * bw;
        for (let x = 0; x < w; x++) {
            const x0 = x0s[x], fx = fxs[x];
            const top = base[r0 + x0] * (1 - fx) + base[r0 + x0 + 1] * fx;
            const bot = base[r1 + x0] * (1 - fx) + base[r1 + x0 + 1] * fx;
            out[y * w + x] = top * (1 - fy) + bot * fy;
        }
    }
    return out;
}

/** Box blur of radius r with edge extension (imaging.box_blur). Returns a new array. */
export function boxBlur(a, w, h, r) {
    if (r <= 0)
        return Float32Array.from(a);
    const k = 2 * r + 1;
    const tmp = new Float32Array(w * h);
    const out = new Float32Array(w * h);
    const clampY = y => (y < 0 ? 0 : y >= h ? h - 1 : y);
    const clampX = x => (x < 0 ? 0 : x >= w ? w - 1 : x);
    for (let x = 0; x < w; x++) {
        let s = 0;
        for (let d = -r; d <= r; d++)
            s += a[clampY(d) * w + x];
        for (let y = 0; y < h; y++) {
            tmp[y * w + x] = s / k;
            s += a[clampY(y + r + 1) * w + x] - a[clampY(y - r) * w + x];
        }
    }
    for (let y = 0; y < h; y++) {
        const row = y * w;
        let s = 0;
        for (let d = -r; d <= r; d++)
            s += tmp[row + clampX(d)];
        for (let x = 0; x < w; x++) {
            out[row + x] = s / k;
            s += tmp[row + clampX(x + r + 1)] - tmp[row + clampX(x - r)];
        }
    }
    return out;
}

export class WaterSim {
    /**
     * @param {object} cfg createConfig() result
     * @param {Rng} rng
     * @param {string} text
     * @param {Function} glyphMap (text, gw, gh, rng, opts) -> {h: Float32Array, bboxes}
     */
    constructor(cfg, rng, text, glyphMap) {
        this.cfg = cfg;
        this.rng = rng;
        this.glyphMap = glyphMap;
        this.gw = Math.floor(cfg.W / cfg.CELL);
        this.gh = Math.floor(cfg.H / cfg.CELL);
        const n = this.gw * this.gh;
        this.w = new Float32Array(n);
        this.mv = new Uint8Array(n);
        this.rest = new Float32Array(n);
        this.wet = new Float32Array(n);
        const noise = valueNoise(this.gw, this.gh, Math.max(2.0, cfg.fric_scale), rng);
        this.fric = new Float32Array(n);
        for (let i = 0; i < n; i++)
            this.fric[i] = 1 + cfg.fric_var * (2 * noise[i] - 1);
        const r = cfg.cohesion_reach;
        const offs = [];
        for (let dy = -r; dy <= r; dy++) {
            for (let dx = -r; dx <= r; dx++) {
                if ((dy || dx) && dy * dy + dx * dx <= r * r)
                    offs.push([dy, dx, Math.hypot(dy, dx)]);
            }
        }
        this.offDy = Int32Array.from(offs, o => o[0]);
        this.offDx = Int32Array.from(offs, o => o[1]);
        this.offD = Float32Array.from(offs, o => o[2]);
        // scratch buffers
        this._idx = new Int32Array(n);
        this._f = new Float32Array(n);
        this._best = new Float32Array(n);
        this._bi = new Int32Array(n);
        this.setText(text);
    }

    // --- digits ---------------------------------------------------------
    setText(text) {
        const cfg = this.cfg, gw = this.gw, gh = this.gh, n = gw * gh;
        this.text = text;
        const {h, bboxes} = this.glyphMap(text, gw, gh, this.rng,
            {heightFrac: cfg.height_frac, widthFrac: cfg.width_frac, edgeNoise: cfg.edge_noise});
        this.h = h;
        this.g = new Uint8Array(n);
        this.capmap = new Float32Array(n);
        for (let i = 0; i < n; i++) {
            this.g[i] = h[i] > 0.3 ? 1 : 0;
            this.capmap[i] = cfg.cap * this.fric[i] * (1 + cfg.hold * h[i]);
        }
        this.cid = new Int32Array(n).fill(-1);
        const rects = [];
        for (const [bx, by, bw, bh] of bboxes) {
            for (let i = 0; i < MONITOR_ROWS; i++) {
                for (let j = 0; j < MONITOR_COLS; j++) {
                    const x0 = bx + Math.floor(bw * j / MONITOR_COLS), x1 = bx + Math.floor(bw * (j + 1) / MONITOR_COLS);
                    const y0 = by + Math.floor(bh * i / MONITOR_ROWS), y1 = by + Math.floor(bh * (i + 1) / MONITOR_ROWS);
                    let cnt = 0;
                    for (let y = y0; y < y1; y++)
                        for (let x = x0; x < x1; x++)
                            cnt += this.g[y * gw + x];
                    if (cnt >= 3) {
                        for (let y = y0; y < y1; y++)
                            for (let x = x0; x < x1; x++)
                                if (this.g[y * gw + x])
                                    this.cid[y * gw + x] = rects.length;
                        rects.push([x0, y0, x1, y1]);
                    }
                }
            }
        }
        this.rects = rects;
        this.ncount = new Float32Array(rects.length);
        for (let i = 0; i < n; i++)
            if (this.cid[i] >= 0)
                this.ncount[this.cid[i]]++;
        this.cov = new Float32Array(rects.length);
        this._coverage();
    }

    // --- one tick ---------------------------------------------------------
    tick() {
        const dt = 1.0 / this.cfg.tick_hz;
        this._rain(dt);
        this._start(dt);
        this._move(dt);
        this._cohere();
        this._spread();
        this._evaporate(dt);
        this._coverage();
    }

    run(seconds) {
        const n = Math.floor(seconds * this.cfg.tick_hz);
        for (let i = 0; i < n; i++)
            this.tick();
    }

    _drop(cells) {
        // cells: array of indices. "empty" is judged before any of them land (numpy semantics).
        const cfg = this.cfg, rng = this.rng, w = this.w;
        const empty = cells.map(i => w[i] <= 0);
        for (const i of cells) {
            let vol = rng.lognormal(Math.log(cfg.rain_vol), 0.5);
            vol = Math.min(8, Math.max(0.5, vol));
            w[i] += vol;
        }
        cells.forEach((i, k) => {
            if (empty[k]) {
                this.mv[i] = 0;
                this.rest[i] = rng.exponential(cfg.rest_mean);
            }
        });
    }

    _rain(dt) {
        const cfg = this.cfg, rng = this.rng, gw = this.gw, gh = this.gh;
        const n = rng.poisson(cfg.rain_rate * dt);
        const cells = [];
        for (let i = 0; i < n; i++)
            cells.push(rng.integer(0, gh) * gw + rng.integer(0, gw));
        this._drop(cells);
        const rects = this.rects;
        if (!rects.length)
            return;
        const deficit = new Float64Array(rects.length);
        let sum = 0;
        for (let i = 0; i < rects.length; i++) {
            deficit[i] = Math.max(0, cfg.target_cov - this.cov[i]) / cfg.target_cov;
            sum += deficit[i];
        }
        const k = rng.poisson(cfg.boost_rate * (sum / rects.length) * dt);
        if (!k || sum <= 0)
            return;
        const boost = [];
        for (let t = 0; t < k; t++) {
            let u = rng.random() * sum, idx = 0;
            while (idx < rects.length - 1 && u >= deficit[idx]) {
                u -= deficit[idx];
                idx++;
            }
            const [x0, y0, x1, y1] = rects[idx];
            const x = rng.integer(x0, Math.max(x1, x0 + 1));
            const y = rng.integer(Math.max(0, y0 - cfg.boost_above), Math.max(y1, y0 + 1));
            boost.push(Math.min(gh - 1, Math.max(0, y)) * gw + Math.min(gw - 1, Math.max(0, x)));
        }
        this._drop(boost);
    }

    _start(dt) {
        const cfg = this.cfg, w = this.w, cap = this.capmap, mv = this.mv, rest = this.rest, g = this.g;
        const n = w.length, gw = this.gw;
        const shed = this._idx;
        let ns = 0;
        for (let i = 0; i < n; i++) {
            if (!(w[i] > 0) || mv[i])
                continue;
            rest[i] -= dt;
            const resting = rest[i] > 0;
            const over = w[i] > cap[i];
            if (g[i]) {
                if (over)
                    shed[ns++] = i;
            } else if ((over && (!resting || w[i] > 1.8 * cap[i])) ||
                       (!resting && w[i] > cfg.restart_frac * cap[i] && w[i] >= cfg.min_move)) {
                mv[i] = 1;
            }
        }
        // shed: first set all sources to keep, then add the excess below (numpy semantics)
        const excess = this._f;
        for (let k = 0; k < ns; k++) {
            const i = shed[k];
            const keep = 0.75 * cap[i];
            excess[k] = w[i] - keep;
            w[i] = keep;
        }
        for (let k = 0; k < ns; k++) {
            const t = shed[k] + gw;
            if (t < n) {
                w[t] += excess[k];
                mv[t] = 1;
            }
        }
    }

    _move(dt) {
        const cfg = this.cfg, rng = this.rng, w = this.w, mv = this.mv, rest = this.rest;
        const gw = this.gw, gh = this.gh, n = w.length;
        const cand = this._idx;
        let nc = 0;
        for (let i = 0; i < n; i++)
            if (mv[i] && w[i] > 0)
                cand[nc++] = i;
        if (!nc)
            return;
        // decide stop / go for every candidate from the state before this step
        const goers = [];
        for (let k = 0; k < nc; k++) {
            const i = cand[k];
            const wv = w[i], cap = this.capmap[i], h = this.h[i];
            const starve = wv < cfg.min_move;
            const pinned = rng.random() < cfg.pin * dt;
            const caught = rng.random() < cfg.capture * h * dt * Math.min(1, Math.max(0, 1 - wv / cap));
            if (starve || pinned || caught) {
                mv[i] = 0;
                rest[i] = rng.exponential(cfg.rest_mean) * Math.min(3, Math.max(0.5, cap / wv));
            } else {
                goers.push(i);
            }
        }
        const moves = [];
        for (const i of goers) {
            const wv = w[i], cap = this.capmap[i];
            if (rng.random() < cfg.p_move * Math.min(1, Math.max(0, 0.6 + 0.4 * wv / cap)))
                moves.push(i);
        }
        if (!moves.length)
            return;
        // pick targets and collisions from the pre-move state
        const m = moves.length;
        const tgt = new Int32Array(m), amt = new Float32Array(m), hit = new Uint8Array(m), inb = new Uint8Array(m);
        for (let k = 0; k < m; k++) {
            const i = moves[k], y = (i / gw) | 0, x = i - y * gw;
            const ty = y + 1, tyc = Math.min(ty, gh - 1);
            const wl = this.wet[tyc * gw + Math.max(x - 1, 0)];
            const wr = this.wet[tyc * gw + Math.min(x + 1, gw - 1)];
            const pl = 0.13 + 0.25 * Math.min(1, Math.max(0, wl - wr));
            const pr = 0.13 + 0.25 * Math.min(1, Math.max(0, wr - wl));
            const u = rng.random();
            const dx = u < pl ? -1 : u > 1 - pr ? 1 : 0;
            const tx = Math.min(gw - 1, Math.max(0, x + dx));
            inb[k] = ty < gh ? 1 : 0;
            const t = tyc * gw + tx;
            tgt[k] = t;
            hit[k] = inb[k] && w[t] > 0 && !mv[t] ? 1 : 0;
            const residue = w[i] * cfg.trail_frac;
            amt[k] = w[i] - residue;
        }
        for (let k = 0; k < m; k++) {
            const i = moves[k];
            w[i] = w[i] * cfg.trail_frac;
            mv[i] = 0;
            rest[i] = cfg.rest_mean * 3;
            this.wet[i] = 1.0;
        }
        for (let k = 0; k < m; k++) {
            if (!inb[k])
                continue;
            w[tgt[k]] += amt[k];
        }
        for (let k = 0; k < m; k++) {
            if (!inb[k])
                continue;
            mv[tgt[k]] = hit[k] ? 0 : 1;
            if (hit[k])
                rest[tgt[k]] = 0;
        }
    }

    _cohere() {
        const cfg = this.cfg, rng = this.rng, w = this.w, gw = this.gw, gh = this.gh, n = w.length;
        const mv = this.mv, g = this.g;
        const src = this._idx, best = this._best, bi = this._bi;
        let ns = 0;
        const thr = cfg.CELL * 0.95;
        const offDy = this.offDy, offDx = this.offDx, offD = this.offD, no = offD.length;
        for (let i = 0; i < n; i++) {
            if (!(w[i] > 0) || mv[i] || g[i])
                continue;
            const y = (i / gw) | 0, x = i - y * gw;
            const ws = w[i];
            const rs = cfg.unit_r * Math.sqrt(ws);
            let b = ws, bj = i;
            for (let o = 0; o < no; o++) {
                const ty = y + offDy[o], tx = x + offDx[o], d = offD[o];
                const jitter = rng.random() * 1e-3;
                if (ty < 0 || ty >= gh || tx < 0 || tx >= gw)
                    continue;
                const j = ty * gw + tx;
                const wt = w[j];
                const gt = g[j];
                const touch = (wt > 0 && rs + cfg.unit_r * Math.sqrt(wt) >= d * thr) || (gt && d < 1.5);
                if (!touch)
                    continue;
                const score = wt + cfg.attract * gt + jitter;
                if (score > b) {
                    b = score;
                    bj = j;
                }
            }
            if (bj !== i) {
                src[ns] = i;
                bi[ns] = bj;
                best[ns] = ws;
                ns++;
            }
        }
        for (let k = 0; k < ns; k++)
            w[src[k]] = 0;
        for (let k = 0; k < ns; k++)
            w[bi[k]] += best[k];
    }

    _spread() {
        const w = this.w, gw = this.gw, gh = this.gh, k = this.cfg.spread, f = this._f;
        const gs = i => this.g[i] && !this.mv[i];
        // vertical neighbours (a = y, b = y + 1), then horizontal (a = x, b = x + 1)
        for (const [step, count] of [[gw, (gh - 1) * gw], [1, gw * gh]]) {
            for (let a = 0; a < count; a++) {
                f[a] = 0;
                if (step === 1 && a % gw === gw - 1)
                    continue;
                const b = a + step;
                if (!gs(a) || !gs(b))
                    continue;
                const wa = w[a], wb = w[b], d = wa - wb;
                const fab = Math.min(k * Math.max(d, 0), Math.max(wa - 1, 0));
                const fba = Math.min(k * Math.max(-d, 0), Math.max(wb - 1, 0));
                f[a] = fab - fba;
            }
            for (let a = 0; a < count; a++) {
                if (f[a] !== 0) {
                    w[a] -= f[a];
                    w[a + step] += f[a];
                }
            }
        }
    }

    _evaporate(dt) {
        const cfg = this.cfg, w = this.w, h = this.h, wet = this.wet, mv = this.mv, n = w.length;
        const decay = Math.exp(-dt / cfg.wet_tau);
        for (let i = 0; i < n; i++) {
            if (w[i] > 0)
                w[i] -= cfg.evap * dt * (1 - 0.9 * h[i]);
            if (w[i] < 0.05) {
                w[i] = 0;
                mv[i] = 0;
            }
            const v = wet[i] * decay, m = Math.min(1, Math.max(0, w[i])) * 0.6;
            wet[i] = v > m ? v : m;
        }
    }

    _coverage() {
        const rects = this.rects;
        if (!rects.length)
            return;
        const s = new Float32Array(rects.length);
        const cid = this.cid, w = this.w;
        for (let i = 0; i < w.length; i++)
            if (cid[i] >= 0 && w[i] > 0.6)
                s[cid[i]]++;
        for (let i = 0; i < rects.length; i++)
            this.cov[i] = s[i] / Math.max(this.ncount[i], 1);
    }
}
