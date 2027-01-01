// Quick Settings tile. It only edits the settings; the lamplight service
// applies them to the keyboard.

import Gio from 'gi://Gio';
import GObject from 'gi://GObject';
import St from 'gi://St';

import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';
import {QuickMenuToggle, SystemIndicator} from 'resource:///org/gnome/shell/ui/quickSettings.js';
import {Slider} from 'resource:///org/gnome/shell/ui/slider.js';

const ICON = 'keyboard-brightness-symbolic';
const COLORS = ['ff0000', 'ff5500', 'ffcc00', '00ff00', '00ffff', '0000ff', '8000ff', 'ff2090', 'ffffff'];
const USES_COLOR = ['solid', 'breathe', 'wave', 'gradient'];
const MODES = {
    solid: 'Solid color',
    accent: 'Match accent color',
    breathe: 'Breathing',
    cycle: 'Color cycle',
    rainbow: 'Rainbow',
    wave: 'Wave',
    wheel: 'Wheel',
    gradient: 'Gradient',
    firmware: 'Built-in effect',
};

const LightingToggle = GObject.registerClass(
class LightingToggle extends QuickMenuToggle {
    constructor(settings) {
        super({title: 'Lighting', iconName: ICON, toggleMode: true});
        this._settings = settings;
        settings.bind('enabled', this, 'checked', Gio.SettingsBindFlags.DEFAULT);

        this.menu.setHeader(ICON, 'Lighting');
        this._addColors();
        this._addBrightness();
        this.menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());
        this.menu.addSettingsAction('Lighting Settings', 'io.github.egeisik35.Lamplight.desktop');

        settings.connectObject('changed', () => this._sync(), this);
        this._sync();
    }

    _addColors() {
        const item = new PopupMenu.PopupBaseMenuItem({activate: false, can_focus: false});
        const row = new St.BoxLayout({style_class: 'lamplight-colors'});
        this._colors = COLORS.map(color => {
            const button = new St.Button({
                style_class: 'lamplight-color',
                style: `background-color: #${color};`,
                can_focus: true,
                accessible_name: `#${color}`,
            });
            button.connect('clicked', () => this._pickColor(color));
            row.add_child(button);
            return button;
        });
        item.add_child(row);
        this.menu.addMenuItem(item);
    }

    _addBrightness() {
        this._brightness = new PopupMenu.PopupBaseMenuItem({activate: false});
        this._slider = new Slider(0);
        this._slider.accessible_name = 'Brightness';
        this._slider.connect('notify::value', () => {
            if (!this._syncing)
                this._settings.set_double('brightness', this._slider.value);
        });
        this._brightness.add_child(new St.Icon({
            icon_name: 'display-brightness-symbolic',
            style_class: 'popup-menu-icon',
        }));
        this._brightness.add_child(this._slider);
        this.menu.addMenuItem(this._brightness);
    }

    _pickColor(color) {
        if (!USES_COLOR.includes(this._settings.get_string('mode')))
            this._settings.set_string('mode', 'solid');
        this._settings.set_string('color', color);
        this._settings.set_boolean('enabled', true);
    }

    _sync() {
        const mode = this._settings.get_string('mode');
        const color = this._settings.get_string('color');
        const status = this._settings.get_string('status');
        this.visible = status !== 'no-device';
        this.subtitle = status === 'no-access' ? 'No access' : MODES[mode];
        this._colors.forEach((button, i) => {
            button.checked = USES_COLOR.includes(mode) && COLORS[i] === color;
        });
        this._brightness.visible = mode !== 'firmware';
        this._syncing = true;
        this._slider.value = this._settings.get_double('brightness');
        this._syncing = false;
    }
});

export default class LamplightExtension extends Extension {
    enable() {
        this._indicator = new SystemIndicator();
        this._indicator.quickSettingsItems.push(new LightingToggle(this.getSettings()));
        Main.panel.statusArea.quickSettings.addExternalIndicator(this._indicator);
    }

    disable() {
        this._indicator.quickSettingsItems.forEach(item => item.destroy());
        this._indicator.destroy();
        this._indicator = null;
    }
}
