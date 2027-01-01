import json
import os
import re
import struct
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'lamplight'))
import effects  # noqa: E402
import hid  # noqa: E402
from effects import Effect, led_colors, render  # noqa: E402

RED, BLUE, BLACK = (1, 0, 0), (0, 0, 1), (0, 0, 0)


def read(*path, mode='r'):
    with open(os.path.join(ROOT, *path), mode) as f:
        return f.read()


def descriptor(name):
    return hid.parse_descriptor(read('tests', name, mode='rb'))


def test_lamparray_descriptors():
    # The ITE 5570 also has a vendor copy on page 0xFF59, which must be ignored.
    assert descriptor('ite5570.desc') == [
        {'attrs': (0x41, 23), 'attr_req': (0x42, 3), 'attr_resp': (0x43, 29),
         'multi': (0x44, 51), 'range': (0x45, 10), 'control': (0x46, 2)}]
    for name in ('microsoft-sample.desc', 'lenovo-loq-ite-c693.desc'):
        assert descriptor(name) == [
            {'attrs': (1, 23), 'attr_req': (2, 3), 'attr_resp': (3, 29),
             'multi': (4, 51), 'range': (5, 10), 'control': (6, 2)}], name


def test_other_devices_are_ignored():
    for name in ('elan-touchpad.desc', 'logitech-m650.desc'):
        assert descriptor(name) == [], name


def test_builtin():
    assert hid.is_builtin('/sys/devices/x/0018:0B05:5570.0002')
    with tempfile.TemporaryDirectory() as usb:
        device = os.path.join(usb, '1-4:1.0', '0003:048D:C693.0001')
        os.makedirs(device)
        for value, expected in (('fixed', True), ('removable', False), ('unknown', False)):
            with open(os.path.join(usb, 'removable'), 'w') as f:
                f.write(value + '\n')
            assert hid.is_builtin(device) is expected, value


class FakeArray(hid.LampArray):
    """Records the reports instead of sending them."""

    def __init__(self, count):
        self.count, self.ids_per_update, self.sent, self.last = count, 8, [], None
        self.reports = {'multi': (4, 51), 'range': (5, 10), 'control': (6, 2)}

    def _set(self, name, payload):
        self.sent.append((name, payload))


def test_many_colors_are_sent_in_chunks():
    device = FakeArray(20)
    device.show([(i, 0, 0) for i in range(20)])
    assert [name for name, _ in device.sent] == ['multi'] * 3
    # Only the last chunk has the "complete" flag.
    assert [tuple(p[:2]) for _, p in device.sent] == [(8, 0), (8, 0), (4, 1)]
    assert struct.unpack_from('<4H', device.sent[2][1], 2) == (16, 17, 18, 19)


def test_one_color_is_sent_as_a_range():
    device = FakeArray(20)
    device.show([(255, 101, 0)] * 20)
    assert device.sent == [('range', struct.pack('<BHH4B', 1, 0, 19, 255, 101, 0, 255))]


def test_repeated_frames_are_skipped():
    device = FakeArray(1)
    device.show([(1, 2, 3)])
    device.show([(1, 2, 3)])
    assert len(device.sent) == 1
    device.autonomous(False)
    device.show([(1, 2, 3)])
    assert [name for name, _ in device.sent] == ['range', 'control', 'range']


def test_every_effect_stays_in_range():
    positions = [(x / 9, y / 3) for y in range(4) for x in range(10)]
    for mode in [*effects.MODES, 'off']:
        for direction in [*effects.SPATIAL, 'cw', 'ccw']:
            effect = Effect(mode, RED, BLUE, speed=2, direction=direction)
            for t in (0, 0.3, 1.7):
                frame = render(effect, t, positions)
                assert len(frame) == len(positions), (mode, direction)
                assert all(0 <= v <= 1 for c in frame for v in c), (mode, direction)


def test_gradient_directions():
    def ends(direction, *positions):
        return render(Effect('gradient', RED, BLUE, direction=direction), 0, positions)
    assert ends('right', (0, 0), (1, 0)) == [RED, BLUE]
    assert ends('up', (0.5, 1), (0.5, 0)) == [RED, BLUE]
    assert ends('out', (0.5, 0.5), (0, 0)) == [RED, BLUE]


def test_breathing_starts_at_the_second_color():
    effect = Effect('breathe', RED, speed=2)
    assert render(effect, 0, [(0, 0)]) == [BLACK]
    assert render(effect, 1, [(0, 0)]) == [RED]


def test_led_colors():
    white = Effect('solid', (1, 1, 1), balance=(1, 1, 0.5))
    assert led_colors(white, 0, [(0, 0)]) == [(255, 255, 128)]
    (r, g, b), = led_colors(Effect('solid', effects.hex_rgb('ff8000')), 0, [(0, 0)])
    assert (r, b) == (255, 0) and 50 < g < 60  # gamma: 0x80 is about 22 % light


def test_invalid_colors():
    for text in ('fff', 'gggggg', ''):
        try:
            effects.hex_rgb(text)
        except ValueError:
            continue
        raise AssertionError(text)


def test_same_modes_everywhere():
    schema = read('data', 'io.github.egeisik35.Lamplight.gschema.xml')
    modes = re.search(r'name="mode".*?</key>', schema, re.S).group()
    assert re.findall(r'choice value="(\w+)"', modes) == list(effects.MODES)
    tile = read('gnome-extension', 'extension.js')
    labels = re.search(r'const MODES = \{(.*?)\};', tile, re.S).group(1)
    assert dict(re.findall(r"(\w+): '(.*?)'", labels)) == effects.MODES
    assert json.loads(read('gnome-extension', 'metadata.json'))['settings-schema'] in schema


# The rest needs PyGObject.

class FakeSettings:
    def __init__(self, **values):
        self.values = {'enabled': True, 'off-with-screen': True, 'mode': 'solid', 'color': 'ff0000',
                       'color2': '000000', 'brightness': 1.0, 'speed': 4.0, 'direction': 'right',
                       'gamma': 2.2, **values}

    def get_boolean(self, key):
        return self.values[key]

    get_string = get_double = get_boolean

    def get_value(self, _key):
        class Balance:
            def unpack(self):
                return (1.0, 1.0, 0.6)
        return Balance()


def test_current_effect():
    from settings import current_effect
    assert current_effect(FakeSettings()).color == RED
    assert current_effect(FakeSettings()).balance == (1.0, 1.0, 0.6)
    assert current_effect(FakeSettings(enabled=False)).mode == 'off'
    assert current_effect(FakeSettings(), screen_off=True).mode == 'off'
    assert current_effect(FakeSettings(**{'off-with-screen': False}), screen_off=True).mode == 'solid'
    accent = current_effect(FakeSettings(mode='accent'), accent=(0.1, 0.25, 0.5))
    assert accent.mode == 'solid' and accent.color == (0.2, 0.5, 1.0)
    assert current_effect(FakeSettings(mode='accent')).color == RED  # desktop without accent


def test_brightness_is_split_between_backlight_and_color():
    from service import color_scale, hardware_level
    for brightness in (0.0, 0.2, 1 / 3, 0.5, 0.8, 1.0):
        level = hardware_level(brightness, 3)
        assert 0 <= level <= 3
        assert abs(level / 3 * color_scale(brightness, level, 3) - brightness) < 1e-9, brightness
    assert hardware_level(1 / 3, 3) == 1
    assert color_scale(0.5, 3, 3) == 0.5


if __name__ == '__main__':
    try:
        import gi  # noqa: F401
        skip = set()
    except ImportError:
        skip = {'test_current_effect', 'test_brightness_is_split_between_backlight_and_color'}
    tests = [name for name in globals() if name.startswith('test_')]
    for name in tests:
        if name not in skip:
            globals()[name]()
    print(f'{len(tests) - len(skip)} passed' + (f', {len(skip)} skipped (no PyGObject)' if skip else ''))
