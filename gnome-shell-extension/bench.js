// Standalone benchmark / screenshot for the JS port (not part of the extension).
//   gjs -m bench.js [out.png] [theme] [seconds]
import GdkPixbuf from 'gi://GdkPixbuf';
import GLib from 'gi://GLib';
import System from 'system';

import {createConfig, Rng, WaterSim} from './sim.js';
import {makeGlyphMap} from './glyph.js';
import {Renderer} from './render.js';

const [outPath = 'bench.png', theme = 'scene', secs = '40'] = ARGV;
const [benchPath] = GLib.filename_from_uri(import.meta.url);
const digitsPath = GLib.build_filenamev([GLib.path_get_dirname(benchPath), 'digits.json']);
const glyphMap = makeGlyphMap(JSON.parse(new TextDecoder().decode(GLib.file_get_contents(digitsPath)[1])));
const cfg = createConfig(8, 15, [960, 540], {theme});
const rng = new Rng(1);
let t0 = Date.now();
const sim = new WaterSim(cfg, rng, '12:34', glyphMap);
print(`grid ${sim.gw}x${sim.gh}  setup+glyph ${Date.now() - t0} ms`);
t0 = Date.now();
sim.run(Number(secs));
const nt = Math.floor(Number(secs) * cfg.tick_hz);
print(`warmup ${nt} ticks: ${Date.now() - t0} ms (${((Date.now() - t0) / nt).toFixed(2)} ms/tick)`);
t0 = Date.now();
const r = new Renderer(cfg, sim.gw, sim.gh, rng);
print(`renderer init ${Date.now() - t0} ms`);
let tt = 0, tr = 0;
const N = 60;
for (let i = 0; i < N; i++) {
    let a = GLib.get_monotonic_time();
    sim.tick();
    let b = GLib.get_monotonic_time();
    r.baseRGBA(sim);
    r.waterRGBA(sim);
    tr += GLib.get_monotonic_time() - b;
    tt += b - a;
}
let wetN = 0; for (const v of sim.w) if (v > 0) wetN++;
print(`per frame: tick ${(tt / N / 1000).toFixed(2)} ms, render ${(tr / N / 1000).toFixed(2)} ms, wet cells ${wetN}`);
t0 = Date.now(); sim.setText('12:35'); print(`setText ${Date.now() - t0} ms`);

// composite: upscale base (nearest-ish bilinear) and water to 960x540, alpha over
const W = 960, H = 540;
const out = new Uint8Array(W * H * 4);
const base = r.base, water = r.water;
for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
    const bi = (Math.min(sim.gh - 1, (y * sim.gh / H) | 0) * sim.gw + Math.min(sim.gw - 1, (x * sim.gw / W) | 0)) * 4;
    const wi = (Math.min(r.mh - 1, (y * r.mh / H) | 0) * r.mw + Math.min(r.mw - 1, (x * r.mw / W) | 0)) * 4;
    const o = (y * W + x) * 4;
    const bg = theme === 'scene' ? [0, 0, 0] : [60, 90, 130]; // stand-in desktop colour
    const ba = base[bi + 3] / 255, wa = water[wi + 3] / 255;
    for (let c = 0; c < 3; c++) {
        let v = bg[c] * (1 - ba) + base[bi + c] * ba;
        v = v * (1 - wa) + water[wi + c] * wa;
        out[o + c] = v;
    }
    out[o + 3] = 255;
}
const pb = GdkPixbuf.Pixbuf.new_from_bytes(new GLib.Bytes(out), GdkPixbuf.Colorspace.RGB, true, 8, W, H, W * 4);
pb.savev(outPath, 'png', [], []);
print(outPath);
