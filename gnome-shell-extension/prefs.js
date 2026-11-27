// SPDX-FileCopyrightText: 2026-present Toshihiro Kamiya <kamiya@mbj.nifty.com>
//
// SPDX-License-Identifier: MIT

import Adw from 'gi://Adw';
import Gio from 'gi://Gio';
import Gtk from 'gi://Gtk';

import {ExtensionPreferences} from 'resource:///org/gnome/Shell/Extensions/js/extensions/prefs.js';

const OPACITY_DEFAULT = 40;

/** 'scene' / 'transparent-N' -> {transparent, opacity}. */
function parseTheme(name) {
    const m = /^transparent(?:-(\d+))?$/.exec(name);
    if (!m)
        return {transparent: false, opacity: OPACITY_DEFAULT};
    return {transparent: true, opacity: m[1] ? Number(m[1]) : OPACITY_DEFAULT};
}

export default class RaindropClockPreferences extends ExtensionPreferences {
    fillPreferencesWindow(window) {
        const settings = this.getSettings();
        window._settings = settings;
        window.title = 'Raindrop Clock';
        window.default_width = 540;
        window.default_height = 560;

        const page = new Adw.PreferencesPage({
            title: 'Clock',
            icon_name: 'weather-showers-symbolic',
        });

        // --- appearance -------------------------------------------------
        const appearance = new Adw.PreferencesGroup({title: 'Appearance'});

        const themeRow = new Adw.ComboRow({
            title: 'Theme',
            subtitle: 'Scene: a bright scene behind fogged glass. Transparent: fogged glass over the wallpaper',
            model: Gtk.StringList.new(['Scene', 'Transparent']),
        });
        appearance.add(themeRow);

        const opacityRow = new Adw.SpinRow({
            title: 'Fog opacity',
            subtitle: 'Percent, for the transparent theme',
            adjustment: new Gtk.Adjustment({lower: 10, upper: 90, step_increment: 10, page_increment: 10}),
        });
        appearance.add(opacityRow);

        // The theme is one string key ('scene' or 'transparent-N'), shown as two rows.
        let syncing = false;
        const syncThemeRows = () => {
            const {transparent, opacity} = parseTheme(settings.get_string('theme'));
            syncing = true;
            themeRow.selected = transparent ? 1 : 0;
            opacityRow.value = opacity;
            opacityRow.sensitive = transparent;
            syncing = false;
        };
        const writeTheme = () => {
            if (syncing)
                return;
            const opacity = Math.round(opacityRow.value / 10) * 10;
            settings.set_string('theme', themeRow.selected === 1 ? `transparent-${opacity}` : 'scene');
        };
        themeRow.connect('notify::selected', writeTheme);
        opacityRow.connect('notify::value', writeTheme);
        settings.connect('changed::theme', syncThemeRows);
        syncThemeRows();

        page.add(appearance);

        // --- size -------------------------------------------------------
        const size = new Adw.PreferencesGroup({
            title: 'Size',
            description: 'In pixels. Presets in the panel menu: S 480 × 180, M 720 × 270, L 960 × 360. ' +
                'The amount of computation does not depend on the size.',
        });
        const widthRow = new Adw.SpinRow({
            title: 'Width',
            adjustment: new Gtk.Adjustment({lower: 240, upper: 3840, step_increment: 10, page_increment: 100}),
        });
        settings.bind('width', widthRow, 'value', Gio.SettingsBindFlags.DEFAULT);
        size.add(widthRow);
        const heightRow = new Adw.SpinRow({
            title: 'Height',
            adjustment: new Gtk.Adjustment({lower: 90, upper: 2160, step_increment: 10, page_increment: 100}),
        });
        settings.bind('height', heightRow, 'value', Gio.SettingsBindFlags.DEFAULT);
        size.add(heightRow);
        page.add(size);

        // --- position -----------------------------------------------------
        const position = new Adw.PreferencesGroup({
            title: 'Position',
            description: 'Drag the clock to move it. Right-click it to open these settings.',
        });

        const frontRow = new Adw.SwitchRow({
            title: 'In front of windows',
            subtitle: 'When off, the clock stays just above the wallpaper. When on, it stays in front of windows.',
        });
        settings.bind('above-windows', frontRow, 'active', Gio.SettingsBindFlags.DEFAULT);
        position.add(frontRow);

        const resetRow = new Adw.ActionRow({
            title: 'Reset position',
            subtitle: 'Move the clock back to the center of the primary monitor',
        });
        const resetButton = new Gtk.Button({label: 'Reset', valign: Gtk.Align.CENTER});
        resetButton.connect('clicked', () => {
            settings.set_int('x', -1);
            settings.set_int('y', -1);
        });
        resetRow.add_suffix(resetButton);
        resetRow.activatable_widget = resetButton;
        position.add(resetRow);

        page.add(position);
        window.add(page);
    }
}
