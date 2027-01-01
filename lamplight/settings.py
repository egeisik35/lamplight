"""Settings shared by the service, the settings window and the command line."""
from gi.repository import Gio, GLib

from effects import Effect, hex_rgb

APP_ID = 'io.github.egeisik35.Lamplight'
SERVICE_NAME = APP_ID + '.Service'

PORTAL = 'org.freedesktop.portal.Desktop'
PORTAL_PATH = '/org/freedesktop/portal/desktop'
PORTAL_SETTINGS = 'org.freedesktop.portal.Settings'
APPEARANCE = 'org.freedesktop.appearance'


def open_settings():
    source = Gio.SettingsSchemaSource.get_default()
    if source is None or source.lookup(APP_ID, True) is None:
        raise SystemExit(f'lamplight: settings schema {APP_ID} is not installed')
    return Gio.Settings.new(APP_ID)


def service_running():
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        return bus.call_sync('org.freedesktop.DBus', '/org/freedesktop/DBus', 'org.freedesktop.DBus',
                             'NameHasOwner', GLib.Variant('(s)', (SERVICE_NAME,)), None,
                             Gio.DBusCallFlags.NONE, 1000, None).unpack()[0]
    except GLib.Error:
        return False


def vivid(rgb):
    """Scale a UI color so that its brightest channel is full."""
    top = max(rgb) or 1
    return tuple(v / top for v in rgb)


def current_effect(settings, accent=None, screen_off=False):
    if not settings.get_boolean('enabled') or (screen_off and settings.get_boolean('off-with-screen')):
        return Effect(mode='off')
    mode, color = settings.get_string('mode'), hex_rgb(settings.get_string('color'))
    if mode == 'accent':
        mode, color = 'solid', vivid(accent) if accent else color
    return Effect(mode=mode, color=color,
                  color2=hex_rgb(settings.get_string('color2')),
                  brightness=settings.get_double('brightness'),
                  speed=settings.get_double('speed'),
                  direction=settings.get_string('direction'),
                  balance=settings.get_value('white-balance').unpack(),
                  gamma=settings.get_double('gamma'))


class AccentColor:
    """The desktop's accent color from the XDG portal, or None.

    It waits for the portal instead of starting it: a portal started before
    the desktop has set up its environment does not work properly.
    """

    def __init__(self, on_change):
        self.rgb, self.on_change = None, on_change
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        self.bus.signal_subscribe(PORTAL, PORTAL_SETTINGS, 'SettingChanged', PORTAL_PATH, APPEARANCE,
                                  Gio.DBusSignalFlags.NONE, self._on_signal)
        Gio.bus_watch_name(Gio.BusType.SESSION, PORTAL, Gio.BusNameWatcherFlags.NONE,
                           self._on_portal, None)

    def _on_portal(self, *_):
        self.bus.call(PORTAL, PORTAL_PATH, PORTAL_SETTINGS, 'ReadOne',
                      GLib.Variant('(ss)', (APPEARANCE, 'accent-color')), None,
                      Gio.DBusCallFlags.NO_AUTO_START, -1, None, self._on_read)

    def _on_read(self, bus, result):
        try:
            self._set(bus.call_finish(result).unpack()[0])
        except GLib.Error:
            pass  # the desktop has no accent color

    def _on_signal(self, _bus, _sender, _path, _iface, _signal, params):
        _namespace, key, value = params.unpack()
        if key == 'accent-color':
            self._set(value)

    def _set(self, rgb):
        self.rgb = rgb if all(0 <= v <= 1 for v in rgb) else None  # out of range: not set
        self.on_change()
