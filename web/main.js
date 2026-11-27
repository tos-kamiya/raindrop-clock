// SPDX-FileCopyrightText: 2026-present Toshihiro Kamiya <kamiya@mbj.nifty.com>
//
// SPDX-License-Identifier: MIT
//
// raindrop-clock in the browser (scene theme only). The simulation and the
// shading are shared with the GNOME Shell extension (sim.js, render.js); this
// file drives them and draws the two RGBA layers on a canvas.

import {createConfig, Rng, WaterSim} from './sim.js';
import {FONT_FAMILIES, glyphMap} from './glyph.js';
import {Renderer} from './render.js';

const LOGICAL_AREA = 960 * 540;
const CELL = 8;
const FPS = 15; // simulation ticks per second
const RENDER_EVERY = 1; // redraw the picture every N ticks
const WARMUP_SECONDS = 40;
const WARMUP_TICKS_PER_SLICE = 20; // keep each slice short so the page stays responsive

const params = new URLSearchParams(location.search);
const seed = params.has('seed') ? Number(params.get('seed')) >>> 0 : undefined;

const canvas = document.getElementById('clock');
const ctx = canvas.getContext('2d');
const baseCanvas = document.createElement('canvas');
const waterCanvas = document.createElement('canvas');
const baseCtx = baseCanvas.getContext('2d');
const waterCtx = waterCanvas.getContext('2d');

let rng = new Rng(seed);
let sim = null;
let renderer = null;
let warmupLeft = 0;
let warmupId = 0;
let frame = 0;
let paused = false;
let rebuildId = 0;

function logicalSize(w, h) {
    const aspect = Math.max(0.2, Math.min(5.0, w / Math.max(1, h)));
    const lw = Math.round(Math.sqrt(LOGICAL_AREA * aspect));
    return [lw, Math.round(LOGICAL_AREA / lw)];
}

function nowText() {
    const d = new Date();
    return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`;
}

function putLayer(layerCanvas, layerCtx, pixels, w, h) {
    if (layerCanvas.width !== w || layerCanvas.height !== h) {
        layerCanvas.width = w;
        layerCanvas.height = h;
    }
    const data = new Uint8ClampedArray(pixels.buffer, pixels.byteOffset, pixels.byteLength);
    layerCtx.putImageData(new ImageData(data, w, h), 0, 0);
}

function draw() {
    if (!renderer)
        return;
    ctx.imageSmoothingEnabled = true;
    ctx.imageSmoothingQuality = 'high';
    ctx.drawImage(baseCanvas, 0, 0, canvas.width, canvas.height);
    ctx.drawImage(waterCanvas, 0, 0, canvas.width, canvas.height);
}

function publish() {
    putLayer(baseCanvas, baseCtx, renderer.base, sim.gw, sim.gh);
    putLayer(waterCanvas, waterCtx, renderer.water, renderer.mw, renderer.mh);
    draw();
}

function render() {
    for (const _ of renderer.steps(sim));
    publish();
}

function resizeCanvas() {
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = Math.max(1, Math.round(window.innerWidth * dpr));
    canvas.height = Math.max(1, Math.round(window.innerHeight * dpr));
    draw();
}

function rebuild() {
    clearTimeout(warmupId);
    const size = logicalSize(window.innerWidth, window.innerHeight);
    const cfg = createConfig(CELL, FPS, size, {theme: 'scene'});
    sim = new WaterSim(cfg, rng, nowText(), glyphMap);
    renderer = new Renderer(cfg, sim.gw, sim.gh, rng);
    // show the fogged glass while the water is being simulated in advance
    renderer.baseRGBA(sim);
    renderer.water.fill(0);
    publish();
    document.body.classList.add('warming');
    warmupLeft = Math.floor(WARMUP_SECONDS * cfg.tick_hz);
    warmup();
}

function warmup() {
    const n = Math.min(warmupLeft, WARMUP_TICKS_PER_SLICE);
    for (let i = 0; i < n; i++)
        sim.tick();
    warmupLeft -= n;
    if (warmupLeft > 0) {
        warmupId = setTimeout(warmup, 0);
        return;
    }
    warmupId = 0;
    document.body.classList.remove('warming');
    render();
}

function onTick() {
    if (!sim || warmupLeft > 0 || paused)
        return;
    const text = nowText();
    if (text !== sim.text)
        sim.setText(text);
    sim.tick();
    if (++frame % RENDER_EVERY === 0)
        render();
}

function queueRebuild() {
    resizeCanvas();
    clearTimeout(rebuildId);
    rebuildId = setTimeout(rebuild, 300);
}

function toggleFullscreen() {
    if (document.fullscreenElement)
        document.exitFullscreen();
    else
        document.documentElement.requestFullscreen?.().catch(() => {});
}

window.addEventListener('resize', queueRebuild);
canvas.addEventListener('dblclick', toggleFullscreen);
window.addEventListener('keydown', e => {
    if (e.key === ' ') {
        paused = !paused;
        document.body.classList.toggle('paused', paused);
        e.preventDefault();
    } else if (e.key === 'f' || e.key === 'F') {
        toggleFullscreen();
    }
});
document.addEventListener('fullscreenchange', () =>
    document.body.classList.toggle('fullscreen', Boolean(document.fullscreenElement)));

async function start() {
    try {
        await document.fonts.load(`500 100px ${FONT_FAMILIES}`, '0123456789:');
    } catch {
        // fall back to the other fonts in the list
    }
    resizeCanvas();
    rebuild();
    setInterval(onTick, Math.round(1000 / FPS));
}

start();
