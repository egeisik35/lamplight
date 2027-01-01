"""Background service: applies the settings to the devices."""
import math
import signal
import sys
import time
from dataclasses import replace

from gi.repository import Gio, GLib

import hid
from effects import ANIMATED, frame_interval, led_colors
from settings import SERVICE_NAME, AccentColor, current_effect, open_settings


def hardware_level(brightness, max_level):
    """Keyboard backlight level needed to reach a 0..1 brightness."""
    return math.ceil(round(brightness * max_level, 6))


def color_scale(brightness, level, max_level):
    """Color brightness so that level / max_level * scale == brightness."""
    return min(1.0, brightness * max_level / level) if level else brightness


class Backlight:
    """The laptop's keyboard backlight level, which the Fn keys change."""

    def __init__(self, on_change):
        self.level = self.max = 0
        self.on_change = on_change
        try:
            self.proxy = Gio.DBusProxy.new_for_bus_sync(
                Gio.BusType.SYSTEM, Gio.DBusProxyFlags.NONE, None, 'org.freedesktop.UPower',
                '/org/freedesktop/UPower/KbdBacklight', 'org.freedesktop.UPower.KbdBacklight', None)
            self.level = self._call('GetBrightness')
            self.max = self._call('GetMaxBrightness')
            self.proxy.connect('g-signal', self._on_signal)
        except GLib.Error:
            self.max = 0  # no UPower or no backlight

    def _call(self, method):
        return self.proxy.call_sync(method, None, Gio.DBusCallFlags.NONE, -1, None).unpack()[0]

    def _on_signal(self, _proxy, _sender, name, params):
        if name == 'BrightnessChanged':
            self.level = params.unpack()[0]
            self.on_change()

    def set(self, level):
        if level != self.level:
            self.level = level
            self.proxy.call('SetBrightness', GLib.Variant('(i)', (level,)),
                            Gio.DBusCallFlags.NONE, -1, None)


class Service:
    def __init__(self):
        self.devices, self.present = [], None
        self.screen_off = False
        self.timer = self.pending = 0
        self.settings = open_settings()
        self.accent = AccentColor(self.update)
        self.backlight = Backlight(self.on_backlight)

        session = Gio.bus_get_sync(Gio.BusType.SESSION)
        for name in ('org.gnome.ScreenSaver', 'org.freedesktop.ScreenSaver'):
            session.signal_subscribe(None, name, 'ActiveChanged', None, None,
                                     Gio.DBusSignalFlags.NONE, self.on_screensaver)
        try:
            Gio.bus_get_sync(Gio.BusType.SYSTEM).signal_subscribe(
                'org.freedesktop.login1', 'org.freedesktop.login1.Manager', 'PrepareForSleep',
                '/org/freedesktop/login1', None, Gio.DBusSignalFlags.NONE, self.on_sleep)
        except GLib.Error:
            pass

        # Reports hotplugged devices, and udev granting access to them.
        self.dev_monitor = Gio.File.new_for_path('/dev').monitor_directory(
            Gio.FileMonitorFlags.NONE, None)
        self.dev_monitor.connect('changed', self.on_dev_changed)

        self.settings.connect('changed', self.on_setting)
        self.rescan()
        if self.follows_backlight():
            self.on_backlight()

    def follows_backlight(self):
        return self.backlight.max > 0 and any(d.builtin for d in self.devices)

    # Events

    def on_setting(self, settings, key):
        if key == 'status':
            return
        if key == 'brightness' and self.follows_backlight():
            self.backlight.set(hardware_level(settings.get_double(key), self.backlight.max))
        self.update()

    def on_backlight(self):
        if not self.follows_backlight():
            return
        level, top = self.backlight.level, self.backlight.max
        if hardware_level(self.settings.get_double('brightness'), top) != level:
            self.settings.set_double('brightness', level / top)
        else:
            self.update()

    def on_screensaver(self, _bus, _sender, _path, _iface, _signal, params):
        self.screen_off = params.unpack()[0]
        self.update()

    def on_sleep(self, _bus, _sender, _path, _iface, _signal, params):
        if not params.unpack()[0]:  # resumed: the devices may have been reset
            self.schedule_rescan(1500, force=True)

    def on_dev_changed(self, _monitor, file, _other, _event):
        if file.get_basename().startswith('hidraw'):
            self.schedule_rescan(300)

    # Devices

    def schedule_rescan(self, delay_ms, force=False):
        if force:
            self.present = None
        if self.pending:
            GLib.source_remove(self.pending)
        self.pending = GLib.timeout_add(delay_ms, self.rescan)

    def rescan(self):
        self.pending = 0
        present = hid.present()
        if present != self.present:
            self.present = present
            for device in self.devices:
                device.close()
            self.devices, denied = hid.find_devices()
            status = '' if self.devices else 'no-access' if denied else 'no-device'
            if self.settings.get_string('status') != status:
                self.settings.set_string('status', status)
            self.update()
            if not self.devices and any(accessible for _path, accessible in present):
                self.schedule_rescan(10_000, force=True)  # not ready yet
        return GLib.SOURCE_REMOVE

    # Drawing

    def update(self):
        try:
            self.effect = current_effect(self.settings, self.accent.rgb, self.screen_off)
        except ValueError as e:
            print(f'lamplight: {e}', file=sys.stderr)
            return
        self.builtin_effect = self.effect
        if self.backlight.max:
            self.builtin_effect = replace(self.effect, brightness=color_scale(
                self.effect.brightness, self.backlight.level, self.backlight.max))
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0
        if self.devices and self.draw(take_control=True) and self.effect.mode in ANIMATED:
            self.timer = GLib.timeout_add(round(frame_interval(self.devices) * 1000), self.tick)

    def tick(self):
        if self.draw():
            return GLib.SOURCE_CONTINUE
        self.timer = 0
        return GLib.SOURCE_REMOVE

    def draw(self, take_control=False):
        firmware = self.effect.mode == 'firmware'
        now = time.time()  # wall clock, so that the preview in the window matches
        try:
            for device in self.devices:
                if take_control:
                    device.autonomous(firmware)
                if not firmware:
                    effect = self.builtin_effect if device.builtin else self.effect
                    device.show(led_colors(effect, now, device.positions))
            return True
        except OSError as e:
            print(f'lamplight: writing to the device failed: {e.strerror}', file=sys.stderr)
            self.schedule_rescan(2000, force=True)
            return False


def run():
    loop = GLib.MainLoop()
    running = []

    def on_acquired(*_):
        running.append(Service())

    def on_lost(*_):
        print('lamplight: already running, or the session bus is gone', file=sys.stderr)
        loop.quit()

    Gio.bus_own_name(Gio.BusType.SESSION, SERVICE_NAME, Gio.BusNameOwnerFlags.DO_NOT_QUEUE,
                     None, on_acquired, on_lost)
    signal.signal(signal.SIGTERM, lambda *_: loop.quit())
    try:
        loop.run()
    except KeyboardInterrupt:
        pass
    return 0
