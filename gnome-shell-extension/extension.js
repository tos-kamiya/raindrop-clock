// SPDX-FileCopyrightText: 2026-present Toshihiro Kamiya <kamiya@mbj.nifty.com>
//
// SPDX-License-Identifier: MIT
//
// raindrop-clock as a GNOME Shell desktop widget (experimental).
// The simulation and rendering are JS ports of the Python package; the two
// RGBA layers are uploaded as St.ImageContent and scaled by the compositor.

import Clutter from 'gi://Clutter';
import Cogl from 'gi://Cogl';
import GLib from 'gi://GLib';
import St from 'gi://St';

import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as PanelMenu from 'resource:///org/gnome/shell/ui/panelMenu.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';

import {createConfig, Rng, WaterSim} from './sim.js';
import {makeGlyphMap} from './glyph.js';
import {Renderer} from './render.js';

const LOGICAL_AREA = 960 * 540;
const CELL = 8;
const FPS = 15; // simulation ticks per second
const RENDER_EVERY = 2; // redraw the picture every N ticks (7.5 fps)
const RENDER_BANDS = 4; // split the shading into this many slices
const WARMUP_SECONDS = 40;
const WARMUP_TICKS_PER_SLICE = 20; // keep each main-loop slice short (~10 ms)
const SIZE_PRESETS = {S: [480, 180], M: [720, 270], L: [960, 360]};
const THEMES = [['scene', 'Scene'], ...[20, 40, 60, 80].map(v => [`transparent-${v}`, `Transparent ${v}%`])];

function logicalSize(w, h) {
    const aspect = Math.max(0.2, Math.min(5.0, w / Math.max(1, h)));
    const lw = Math.round(Math.sqrt(LOGICAL_AREA * aspect));
    return [lw, Math.round(LOGICAL_AREA / lw)];
}

function parseTheme(name) {
    if (name.startsWith('transparent-'))
        return {theme: 'transparent', opacity: Number(name.split('-')[1]) / 100};
    return {theme: 'scene'};
}

function nowText() {
    return GLib.DateTime.new_now_local().format('%H:%M');
}

function openPreferences(extension) {
    try {
        extension.openPreferences();
    } catch (e) {
        console.error('[raindrop-clock] failed to open preferences', e);
    }
}

function createIndicator(extension) {
    const settings = extension.getSettings();
    const indicator = new PanelMenu.Button(0.5, extension.metadata.name, false);
    indicator.add_child(new St.Icon({
        icon_name: 'weather-showers-symbolic',
        style_class: 'system-status-icon',
    }));

    const frontItem = new PopupMenu.PopupSwitchMenuItem('In front of windows',
        settings.get_boolean('above-windows'));
    frontItem.connect('toggled', (_item, state) => settings.set_boolean('above-windows', state));
    indicator.menu.addMenuItem(frontItem);

    indicator.menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem('Theme'));
    const themeItems = {};
    for (const [name, label] of THEMES) {
        const item = new PopupMenu.PopupMenuItem(label);
        item.connect('activate', () => settings.set_string('theme', name));
        indicator.menu.addMenuItem(item);
        themeItems[name] = item;
    }

    indicator.menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem('Size'));
    const sizeItems = {};
    for (const [name, [w, h]] of Object.entries(SIZE_PRESETS)) {
        const item = new PopupMenu.PopupMenuItem(name);
        item.connect('activate', () => {
            settings.set_int('width', w);
            settings.set_int('height', h);
        });
        indicator.menu.addMenuItem(item);
        sizeItems[name] = item;
    }

    indicator.menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());
    const prefsItem = new PopupMenu.PopupMenuItem('Settings');
    prefsItem.connect('activate', () => openPreferences(extension));
    indicator.menu.addMenuItem(prefsItem);

    const sync = () => {
        const theme = settings.get_string('theme');
        for (const [name, item] of Object.entries(themeItems))
            item.setOrnament(name === theme ? PopupMenu.Ornament.DOT : PopupMenu.Ornament.NONE);
        const w = settings.get_int('width'), h = settings.get_int('height');
        for (const [name, item] of Object.entries(sizeItems)) {
            const [pw, ph] = SIZE_PRESETS[name];
            item.setOrnament(pw === w && ph === h ? PopupMenu.Ornament.DOT : PopupMenu.Ornament.NONE);
        }
        if (frontItem.state !== settings.get_boolean('above-windows'))
            frontItem.setToggleState(settings.get_boolean('above-windows'));
    };
    settings.connectObject('changed', sync, indicator);
    sync();
    return indicator;
}

/** Read digits.json (the digit grids) next to this file. */
function loadDigits(dir) {
    const [, bytes] = GLib.file_get_contents(GLib.build_filenamev([dir, 'digits.json']));
    return JSON.parse(new TextDecoder().decode(bytes));
}

class RaindropClock {
    constructor(extension) {
        this._extension = extension;
        this._glyphMap = makeGlyphMap(loadDigits(extension.path));
        this._settings = extension.getSettings();
        this._rng = new Rng();
        this._sim = null;
        this._renderer = null;
        this._warmupLeft = 0;
        this._tickId = 0;
        this._job = null; // generator of the picture being rendered in slices
        this._jobId = 0;
        this._frame = 0;
        this._debug = Boolean(GLib.getenv('RAINDROP_CLOCK_DEBUG'));
        this._stats = {tick: 0, ticks: 0, render: 0, renders: 0, maxSlice: 0, stepSum: [], stepMax: [],
            since: GLib.get_monotonic_time()};
        this._rebuildId = 0;
        this._raiseId = 0;
        this._drag = null;
        this._grab = null;
        this._savingPosition = false;
        this._cogl = global.stage.context.get_backend().get_cogl_context();

        this._container = new St.Widget({reactive: false, layout_manager: new Clutter.FixedLayout()});
        this._actor = new St.Widget({reactive: true, layout_manager: new Clutter.BinLayout()});
        this._baseLayer = new St.Widget({x_expand: true, y_expand: true});
        this._waterLayer = new St.Widget({x_expand: true, y_expand: true});
        for (const layer of [this._baseLayer, this._waterLayer]) {
            layer.set_content_scaling_filters(Clutter.ScalingFilter.LINEAR, Clutter.ScalingFilter.LINEAR);
            this._actor.add_child(layer);
        }
        this._baseContent = null;
        this._waterContent = null;
        this._container.add_child(this._actor);

        this._actor.connect('button-press-event', this._onButtonPress.bind(this));
        this._actor.connect('button-release-event', this._onButtonRelease.bind(this));
        this._actor.connect('motion-event', this._onMotion.bind(this));

        this._settings.connectObject(
            'changed::width', () => this._applySize(),
            'changed::height', () => this._applySize(),
            'changed::x', () => this._applyPosition(),
            'changed::y', () => this._applyPosition(),
            'changed::theme', () => this._applyTheme(),
            'changed::above-windows', () => this._applyLayer(),
            this);
        Main.layoutManager.connectObject('monitors-changed', () => this._relayout(), this);
        global.display.connectObject('restacked', () => this._queueRaise(), this);

        this._applyLayer();
        this._applySize();
        this._tickId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, Math.round(1000 / FPS), () => this._onTick());
    }

    // --- simulation ---------------------------------------------------
    _config(size) {
        return createConfig(CELL, FPS, size, parseTheme(this._settings.get_string('theme')));
    }

    _queueRebuild() {
        if (this._rebuildId)
            GLib.Source.remove(this._rebuildId);
        this._rebuildId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 300, () => {
            this._rebuildId = 0;
            this._rebuild();
            return GLib.SOURCE_REMOVE;
        });
    }

    _rebuild() {
        this._cancelRender();
        const size = logicalSize(this._settings.get_int('width'), this._settings.get_int('height'));
        const cfg = this._config(size);
        this._sim = new WaterSim(cfg, this._rng, nowText(), this._glyphMap);
        this._renderer = null;
        this._warmupLeft = Math.floor(WARMUP_SECONDS * cfg.tick_hz);
    }

    _applyTheme() {
        if (!this._sim)
            return;
        this._cancelRender();
        const cfg = this._config([this._sim.cfg.W, this._sim.cfg.H]);
        this._sim.cfg = cfg;
        this._renderer = new Renderer(cfg, this._sim.gw, this._sim.gh, this._rng);
        this._renderer.waterRGBA(this._sim);
        this._renderer.baseRGBA(this._sim);
        this._publish();
    }

    _onTick() {
        try {
            const sim = this._sim;
            if (!sim)
                return GLib.SOURCE_CONTINUE;
            if (this._warmupLeft > 0) {
                // spread the warm-up over several main-loop iterations
                const n = Math.min(this._warmupLeft, WARMUP_TICKS_PER_SLICE);
                for (let i = 0; i < n; i++)
                    sim.tick();
                this._warmupLeft -= n;
                return GLib.SOURCE_CONTINUE;
            }
            if (!this._renderer)
                this._renderer = new Renderer(sim.cfg, sim.gw, sim.gh, this._rng);
            const t0 = GLib.get_monotonic_time();
            const text = nowText();
            if (text !== sim.text)
                sim.setText(text);
            sim.tick();
            this._note('tick', GLib.get_monotonic_time() - t0);
            if (++this._frame % RENDER_EVERY === 0 && !this._job)
                this._startRender();
            return GLib.SOURCE_CONTINUE;
        } catch (e) {
            console.error('[raindrop-clock] tick failed; stopping', e);
            this._tickId = 0;
            return GLib.SOURCE_REMOVE;
        }
    }

    /**
     * Render the picture one slice per main-loop iteration, at idle priority so
     * that redraws and input are handled in between; upload it when done.
     */
    _startRender() {
        this._job = this._renderer.steps(this._sim, RENDER_BANDS);
        let spent = 0, step = 0;
        this._jobId = GLib.idle_add(GLib.PRIORITY_DEFAULT_IDLE, () => {
            try {
                const t0 = GLib.get_monotonic_time();
                const done = this._job.next().done;
                if (done)
                    this._publish();
                const dt = GLib.get_monotonic_time() - t0;
                spent += dt;
                if (this._debug) {
                    const st = this._stats;
                    st.stepSum[step] = (st.stepSum[step] ?? 0) + dt;
                    st.stepMax[step] = Math.max(st.stepMax[step] ?? 0, dt);
                    st.maxSlice = Math.max(st.maxSlice, dt);
                }
                step++;
                if (!done)
                    return GLib.SOURCE_CONTINUE;
                this._note('render', spent);
            } catch (e) {
                console.error('[raindrop-clock] render failed', e);
            }
            this._job = null;
            this._jobId = 0;
            return GLib.SOURCE_REMOVE;
        });
    }

    _cancelRender() {
        if (this._jobId)
            GLib.Source.remove(this._jobId);
        this._jobId = 0;
        this._job = null;
    }

    _publish() {
        const sim = this._sim, r = this._renderer;
        this._baseContent = this._setImage(this._baseLayer, this._baseContent, r.base, sim.gw, sim.gh);
        this._waterContent = this._setImage(this._waterLayer, this._waterContent, r.water, r.mw, r.mh);
    }

    /** Timing statistics, logged every 10 s when RAINDROP_CLOCK_DEBUG is set. */
    _note(kind, us) {
        if (!this._debug)
            return;
        const s = this._stats;
        s[kind] += us;
        s[kind === 'tick' ? 'ticks' : 'renders']++;
        const now = GLib.get_monotonic_time();
        if (now - s.since < 10e6)
            return;
        const ms = (v, n) => (v / Math.max(n, 1) / 1000).toFixed(2);
        console.log(`[raindrop-clock] tick ${ms(s.tick, s.ticks)} ms x${s.ticks}, ` +
            `render ${ms(s.render, s.renders)} ms x${s.renders}, longest slice ${(s.maxSlice / 1000).toFixed(2)} ms; ` +
            `per step avg/max ${s.stepSum.map((v, i) => `${ms(v, s.renders)}/${(s.stepMax[i] / 1000).toFixed(1)}`).join(' ')}`);
        Object.assign(s, {tick: 0, ticks: 0, render: 0, renders: 0, maxSlice: 0, stepSum: [], stepMax: [], since: now});
    }

    _setImage(layer, content, pixels, w, h) {
        if (!content || content.preferred_width !== w || content.preferred_height !== h) {
            content = St.ImageContent.new_with_preferred_size(w, h);
            layer.set_content(content);
        }
        const bytes = new GLib.Bytes(new Uint8Array(pixels.buffer, pixels.byteOffset, pixels.byteLength));
        content.set_bytes(this._cogl, bytes, Cogl.PixelFormat.RGBA_8888, w, h, w * 4);
        return content;
    }

    // --- layout ---------------------------------------------------------
    _applyLayer() {
        const parent = this._container.get_parent();
        if (parent)
            parent.remove_child(this._container);
        if (this._settings.get_boolean('above-windows')) {
            Main.layoutManager.uiGroup.add_child(this._container);
            Main.layoutManager.uiGroup.set_child_above_sibling(this._container, null);
        } else {
            const bgGroup = Main.layoutManager._backgroundGroup;
            if (bgGroup)
                bgGroup.add_child(this._container);
            else
                Main.layoutManager.uiGroup.insert_child_at_index(this._container, 0);
        }
        this._relayout();
    }

    _queueRaise() {
        if (!this._settings.get_boolean('above-windows') || this._raiseId)
            return;
        this._raiseId = GLib.idle_add(GLib.PRIORITY_DEFAULT_IDLE, () => {
            this._raiseId = 0;
            if (this._container.get_parent() === Main.layoutManager.uiGroup)
                Main.layoutManager.uiGroup.set_child_above_sibling(this._container, null);
            return GLib.SOURCE_REMOVE;
        });
    }

    _relayout() {
        const monitor = Main.layoutManager.primaryMonitor ?? Main.layoutManager.monitors[0];
        if (!monitor)
            return;
        this._container.set_position(monitor.x, monitor.y);
        this._container.set_size(monitor.width, monitor.height);
        this._applyPosition();
    }

    _applySize() {
        this._actor.set_size(this._settings.get_int('width'), this._settings.get_int('height'));
        this._applyPosition();
        this._queueRebuild();
    }

    _applyPosition() {
        if (this._drag || this._savingPosition)
            return;
        let x = this._settings.get_int('x'), y = this._settings.get_int('y');
        if (x < 0 || y < 0) {
            x = (this._container.width - this._actor.width) / 2;
            y = (this._container.height - this._actor.height) / 2;
        }
        this._setPositionClamped(x, y);
    }

    _setPositionClamped(x, y) {
        const maxX = Math.max(0, this._container.width - this._actor.width);
        const maxY = Math.max(0, this._container.height - this._actor.height);
        this._actor.set_position(Math.round(Math.min(Math.max(0, x), maxX)),
            Math.round(Math.min(Math.max(0, y), maxY)));
    }

    // --- input ----------------------------------------------------------
    _onButtonPress(_actor, event) {
        if (event.get_button() === Clutter.BUTTON_SECONDARY) {
            openPreferences(this._extension);
            return Clutter.EVENT_STOP;
        }
        if (event.get_button() !== Clutter.BUTTON_PRIMARY)
            return Clutter.EVENT_PROPAGATE;
        const [x, y] = event.get_coords();
        this._drag = {px: x, py: y, ax: this._actor.x, ay: this._actor.y, moved: false};
        this._grab = global.stage.grab(this._actor);
        return Clutter.EVENT_STOP;
    }

    _onMotion(_actor, event) {
        if (!this._drag)
            return Clutter.EVENT_PROPAGATE;
        const [x, y] = event.get_coords();
        this._setPositionClamped(this._drag.ax + x - this._drag.px, this._drag.ay + y - this._drag.py);
        this._drag.moved = true;
        return Clutter.EVENT_STOP;
    }

    _onButtonRelease() {
        if (!this._drag)
            return Clutter.EVENT_PROPAGATE;
        this._grab?.dismiss();
        this._grab = null;
        const moved = this._drag.moved;
        this._drag = null;
        if (moved) {
            // Read both coordinates first and ignore our own change signals:
            // the 'changed::x' handler would otherwise move the clock back to
            // the old y before y is saved.
            const x = Math.round(this._actor.x), y = Math.round(this._actor.y);
            this._savingPosition = true;
            try {
                this._settings.set_int('x', x);
                this._settings.set_int('y', y);
            } finally {
                this._savingPosition = false;
            }
        }
        return Clutter.EVENT_STOP;
    }

    destroy() {
        this._grab?.dismiss();
        this._grab = null;
        this._cancelRender();
        for (const id of [this._tickId, this._rebuildId, this._raiseId])
            if (id)
                GLib.Source.remove(id);
        this._tickId = this._rebuildId = this._raiseId = 0;
        this._settings.disconnectObject(this);
        Main.layoutManager.disconnectObject(this);
        global.display.disconnectObject(this);
        this._container.destroy();
        this._sim = null;
        this._renderer = null;
    }
}

export default class RaindropClockExtension extends Extension {
    enable() {
        this._clock = new RaindropClock(this);
        this._indicator = createIndicator(this);
        Main.panel.addToStatusArea(this.uuid, this._indicator, 1, 'right');
    }

    disable() {
        this._indicator?.destroy();
        this._indicator = null;
        this._clock?.destroy();
        this._clock = null;
    }
}
