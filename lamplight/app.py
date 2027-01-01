"""Settings window (GTK 4, libadwaita)."""
import math
import time

import gi

gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
from gi.repository import Adw, Gdk, Gio, GLib, Graphene, Gsk, Gtk  # noqa: E402

import hid  # noqa: E402
from effects import ANIMATED, DIRECTIONS, MODES, USES_COLOR, USES_COLOR2, hue, render  # noqa: E402
from settings import APP_ID, SERVICE_NAME, AccentColor, current_effect, open_settings  # noqa: E402

REPORT_URL = 'https://github.com/egeisik35/lamplight/issues/new?template=device-report.yml'

# The speed slider goes from 1 to 10, logarithmic in the cycle length.
SLOWEST, FASTEST = 20.0, 0.5


def speed_to_period(speed):
    return SLOWEST * (FASTEST / SLOWEST) ** ((speed - 1) / 9)


def period_to_speed(period):
    return 1 + 9 * math.log(period / SLOWEST) / math.log(FASTEST / SLOWEST)


def rgba(r, g, b, a=1.0):
    color = Gdk.RGBA()
    color.red, color.green, color.blue, color.alpha = r, g, b, a
    return color


class Preview(Gtk.Widget):
    """A keyboard showing the current effect, in step with the service."""

    KEYS_PER_ROW = [14, 14, 14, 13, 12, 8]
    PAD, GAP, RADIUS = 12, 4, 4

    def __init__(self):
        super().__init__(hexpand=True, height_request=150, accessible_role=Gtk.AccessibleRole.IMG)
        rows = len(self.KEYS_PER_ROW)
        self.keys = [(i / n, row / rows, 1 / n, 1 / rows)
                     for row, n in enumerate(self.KEYS_PER_ROW) for i in range(n)]
        self.centers = [(x + w / 2, y + h / 2) for x, y, w, h in self.keys]
        self.per_key = False
        self.effect = None
        self.timer = 0
        self.connect('map', lambda _: self._animate())
        self.connect('unmap', lambda _: self._animate())

    def show_effect(self, effect, per_key):
        self.effect, self.per_key = effect, per_key
        self.queue_draw()
        self._animate()

    def _animate(self):
        wanted = self.get_mapped() and self.effect and self.effect.mode in ANIMATED
        if wanted and not self.timer:
            self.timer = GLib.timeout_add(33, self._tick)
        elif not wanted and self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0

    def _tick(self):
        self.queue_draw()
        return GLib.SOURCE_CONTINUE

    def _colors(self):
        if self.effect.mode == 'firmware':
            return [hue(x) for x, _y in self.centers]
        if self.per_key:
            return render(self.effect, time.time(), self.centers)
        return render(self.effect, time.time(), [(0.5, 0.5)]) * len(self.keys)

    def do_snapshot(self, snapshot):
        width = self.get_width() - 2 * self.PAD + self.GAP
        height = self.get_height() - 2 * self.PAD + self.GAP
        if self.effect is None or width <= 0 or height <= 0:
            return
        light = 0.15 + 0.85 * self.effect.brightness
        unlit = rgba(0.16, 0.16, 0.18)
        for (x, y, w, h), color in zip(self.keys, self._colors()):
            rect = Graphene.Rect().init(self.PAD + x * width, self.PAD + y * height,
                                        w * width - self.GAP, h * height - self.GAP)
            shape = Gsk.RoundedRect()
            shape.init_from_rect(rect, self.RADIUS)
            snapshot.push_rounded_clip(shape)
            snapshot.append_color(unlit, rect)
            if any(color):
                snapshot.append_color(rgba(*color, light), rect)
            snapshot.pop()


class Window(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title='Lamplight', default_width=460, default_height=640,
                         width_request=340, height_request=240)
        self.settings = open_settings()
        self.accent = AccentColor(self.sync)
        self.syncing = False
        self.per_key = False

        header = Adw.HeaderBar()
        menu = Gio.Menu()
        menu.append('Report Your Device', 'app.report')
        menu.append('About Lamplight', 'app.about')
        header.pack_end(Gtk.MenuButton(icon_name='open-menu-symbolic', menu_model=menu,
                                       tooltip_text='Main Menu'))

        self.no_service = Adw.Banner(title='The lamplight service is not running', button_label='Start')
        self.no_service.connect('button-clicked', self.start_service)
        self.no_access = Adw.Banner(title='No access to the keyboard. Log out and back in once.')

        self.stack = Gtk.Stack()
        self.stack.add_named(self.build_page(), 'settings')
        self.stack.add_named(Adw.StatusPage(
            icon_name='input-keyboard-symbolic', title='No Supported Keyboard',
            description='Lamplight controls devices with Windows Dynamic Lighting (HID LampArray). '
                        'None was found.'), 'no-device')

        view = Adw.ToolbarView(content=self.stack)
        for bar in (header, self.no_service, self.no_access):
            view.add_top_bar(bar)
        self.set_content(view)

        Gio.bus_watch_name(Gio.BusType.SESSION, SERVICE_NAME, Gio.BusNameWatcherFlags.NONE,
                           lambda *_: self.no_service.set_revealed(False),
                           lambda *_: self.no_service.set_revealed(True))
        self.settings.connect('changed::status', lambda *_: self.detect_device())
        self.settings.connect('changed', lambda *_: self.sync())
        self.detect_device()
        self.sync()

    # Layout

    def build_page(self):
        page = Adw.PreferencesPage()

        group = Adw.PreferencesGroup()
        self.preview = Preview()
        self.preview.add_css_class('card')
        group.add(self.preview)
        page.add(group)

        group = Adw.PreferencesGroup()
        group.add(self.switch_row('enabled', title='Lighting'))
        self.effect = Adw.ComboRow(title='Effect', model=Gtk.StringList.new(list(MODES.values())))
        self.effect.connect('notify::selected', self.on_effect)
        group.add(self.effect)
        self.color = self.color_row(group, 'Color', 'color')
        self.color2 = self.color_row(group, 'Second Color', 'color2')
        self.brightness = self.slider_row(group, 'Brightness', 0, 100, lambda value:
                                          self.settings.set_double('brightness', value / 100))
        self.speed = self.slider_row(group, 'Speed', 1, 10, lambda value:
                                     self.settings.set_double('speed', speed_to_period(value)))
        self.direction = Adw.ComboRow(title='Direction')
        self.direction.connect('notify::selected', self.on_direction)
        self.directions = {}
        group.add(self.direction)
        page.add(group)

        group = Adw.PreferencesGroup()
        group.add(self.switch_row('off-with-screen', title='Turn Off With Screen',
                                  subtitle='While the screen is off or locked'))
        calibration = Adw.ExpanderRow(title='Color Calibration',
                                      subtitle='If white looks tinted on the keyboard')
        self.balance = [self.slider_row(calibration, name, 30, 100, self.on_balance)
                        for name in ('Red', 'Green', 'Blue')]
        gamma = Adw.SpinRow.new_with_range(1, 3, 0.1)
        gamma.set_title('Gamma')
        self.settings.bind('gamma', gamma, 'value', Gio.SettingsBindFlags.DEFAULT)
        calibration.add_row(gamma)
        reset = Adw.ButtonRow(title='Reset') if hasattr(Adw, 'ButtonRow') else Adw.ActionRow(
            title='Reset', activatable=True)
        reset.connect('activated', self.on_reset)
        calibration.add_row(reset)
        group.add(calibration)
        page.add(group)
        return page

    def switch_row(self, key, **properties):
        row = Adw.SwitchRow(**properties)
        self.settings.bind(key, row, 'active', Gio.SettingsBindFlags.DEFAULT)
        return row

    def color_row(self, group, title, key):
        button = Gtk.ColorDialogButton(dialog=Gtk.ColorDialog(with_alpha=False),
                                       valign=Gtk.Align.CENTER)
        button.connect('notify::rgba', lambda *_: self.on_color(key, button.get_rgba()))
        row = Adw.ActionRow(title=title, activatable_widget=button)
        row.add_suffix(button)
        row.button = button
        group.add(row)
        return row

    def slider_row(self, parent, title, low, high, on_change):
        scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, low, high, 1)
        scale.set_size_request(180, -1)
        scale.update_property([Gtk.AccessibleProperty.LABEL], [title])
        scale.connect('value-changed', lambda s: self.syncing or on_change(s.get_value()))
        row = Adw.ActionRow(title=title)
        row.add_suffix(scale)
        row.scale = scale
        (parent.add_row if isinstance(parent, Adw.ExpanderRow) else parent.add)(row)
        return row

    # From the widgets to the settings

    def on_effect(self, row, _property):
        if not self.syncing:
            self.settings.set_string('mode', list(MODES)[row.get_selected()])

    def on_direction(self, row, _property):
        if not self.syncing and row.get_selected() < len(self.directions):
            self.settings.set_string('direction', list(self.directions)[row.get_selected()])

    def on_color(self, key, color):
        if not self.syncing:
            self.settings.set_string(key, ''.join(
                f'{round(v * 255):02x}' for v in (color.red, color.green, color.blue)))

    def on_balance(self, _value):
        gains = tuple(row.scale.get_value() / 100 for row in self.balance)
        self.settings.set_value('white-balance', GLib.Variant('(ddd)', gains))

    def on_reset(self, _row):
        self.settings.reset('white-balance')
        self.settings.reset('gamma')

    def start_service(self, _banner):
        Gio.bus_get_sync(Gio.BusType.SESSION).call(
            'org.freedesktop.systemd1', '/org/freedesktop/systemd1', 'org.freedesktop.systemd1.Manager',
            'StartUnit', GLib.Variant('(ss)', ('lamplight.service', 'replace')), None,
            Gio.DBusCallFlags.NONE, -1, None, None)

    # From the settings to the widgets

    def detect_device(self):
        devices, denied = hid.find_devices()
        self.per_key = any(d.count > 1 for d in devices)
        self.no_access.set_revealed(denied and not devices)
        self.stack.set_visible_child_name('settings' if devices or denied else 'no-device')
        for device in devices:
            device.close()

    def sync(self):
        settings = self.settings
        mode = settings.get_string('mode')
        self.syncing = True
        self.effect.set_selected(list(MODES).index(mode))
        self.color.set_visible(mode in USES_COLOR)
        self.color2.set_visible(mode in USES_COLOR2)
        for row, key in ((self.color, 'color'), (self.color2, 'color2')):
            color = Gdk.RGBA()
            color.parse('#' + settings.get_string(key))
            row.button.set_rgba(color)
        self.brightness.set_visible(mode != 'firmware')
        self.brightness.scale.set_value(settings.get_double('brightness') * 100)
        self.speed.set_visible(mode in ANIMATED)
        self.speed.scale.set_value(period_to_speed(settings.get_double('speed')))
        for row, gain in zip(self.balance, settings.get_value('white-balance').unpack()):
            row.scale.set_value(gain * 100)

        directions = DIRECTIONS.get(mode, {})
        self.direction.set_visible(bool(directions))
        if directions != self.directions:
            self.directions = directions
            self.direction.set_model(Gtk.StringList.new(list(directions.values())))
        if directions:
            direction = settings.get_string('direction')
            self.direction.set_selected(
                list(directions).index(direction) if direction in directions else 0)
        self.syncing = False
        try:
            self.preview.show_effect(current_effect(settings, self.accent.rgb), self.per_key)
        except ValueError:
            pass  # a color set by hand that is not RRGGBB


class App(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID)
        for name, callback in (('about', self.on_about), ('report', self.on_report)):
            action = Gio.SimpleAction.new(name, None)
            action.connect('activate', callback)
            self.add_action(action)
        self.set_accels_for_action('window.close', ['<Control>w', '<Control>q'])

    def do_activate(self):
        (self.get_active_window() or Window(self)).present()

    def on_about(self, *_):
        from __main__ import VERSION
        Adw.AboutDialog(
            application_name='Lamplight', application_icon=APP_ID, version=VERSION,
            developer_name='egeisik35', license_type=Gtk.License.MIT_X11,
            website='https://github.com/egeisik35/lamplight').present(self.get_active_window())

    def on_report(self, *_):
        Gtk.UriLauncher.new(REPORT_URL).launch(self.get_active_window(), None, None)


def run():
    return App().run(None)
