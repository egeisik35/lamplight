"""Effects: pure functions of time and lamp position."""
import colorsys
import math
from dataclasses import dataclass

MODES = {
    'solid': 'Solid color',
    'accent': 'Match accent color',
    'breathe': 'Breathing',
    'cycle': 'Color cycle',
    'rainbow': 'Rainbow',
    'wave': 'Wave',
    'wheel': 'Wheel',
    'gradient': 'Gradient',
    'firmware': 'Built-in effect',
}
USES_COLOR = {'solid', 'breathe', 'wave', 'gradient'}
USES_COLOR2 = {'breathe', 'wave', 'gradient'}
ANIMATED = {'breathe', 'cycle', 'rainbow', 'wave', 'wheel'}

SPATIAL = {'right': 'Right', 'left': 'Left', 'down': 'Down', 'up': 'Up',
           'out': 'Outward', 'in': 'Inward'}
DIRECTIONS = {
    'cycle': {'right': 'Forward', 'left': 'Reverse'},
    'rainbow': SPATIAL,
    'wave': SPATIAL,
    'gradient': SPATIAL,
    'wheel': {'cw': 'Clockwise', 'ccw': 'Counterclockwise'},
}
FRAME_S = 1 / 30


@dataclass
class Effect:
    mode: str = 'solid'  # a key of MODES except 'accent', or 'off'
    color: tuple = (1.0, 1.0, 1.0)
    color2: tuple = (0.0, 0.0, 0.0)
    brightness: float = 1.0
    speed: float = 4.0  # seconds per cycle
    direction: str = 'right'
    balance: tuple = (1.0, 1.0, 1.0)
    gamma: float = 2.2


def hex_rgb(text):
    digits = text.lstrip('#')
    if len(digits) != 6:
        raise ValueError(f'color must be RRGGBB, got {text!r}')
    return tuple(int(digits[i:i + 2], 16) / 255 for i in (0, 2, 4))


def mix(a, b, k):
    return tuple(x + (y - x) * k for x, y in zip(a, b))


def hue(h):
    return colorsys.hsv_to_rgb(h % 1.0, 1.0, 1.0)


def axis(direction, x, y):
    """Position along the effect direction, 0..1."""
    if direction in ('out', 'in'):
        d = min(1.0, math.hypot(x - 0.5, y - 0.5) / math.hypot(0.5, 0.5))
        return d if direction == 'out' else 1 - d
    return {'left': 1 - x, 'down': y, 'up': 1 - y}.get(direction, x)


def render(effect, t, positions):
    """Colors of the lamps at time t, as (r, g, b) tuples of 0..1."""
    mode, direction, c1, c2 = effect.mode, effect.direction, effect.color, effect.color2
    phase = t / effect.speed
    spin = -phase if direction in ('left', 'up', 'in', 'ccw') else phase
    if mode == 'solid':
        return [c1] * len(positions)
    if mode == 'breathe':
        return [mix(c2, c1, (1 - math.cos(2 * math.pi * phase)) / 2)] * len(positions)
    if mode == 'cycle':
        return [hue(spin)] * len(positions)
    if mode == 'gradient':
        return [mix(c1, c2, axis(direction, x, y)) for x, y in positions]
    if mode == 'rainbow':
        return [hue(phase - axis(direction, x, y)) for x, y in positions]
    if mode == 'wheel':
        return [hue(spin + math.atan2(y - 0.5, x - 0.5) / (2 * math.pi)) for x, y in positions]
    if mode == 'wave':  # a band of color 1 moving over color 2
        def band(s):
            distance = abs((s - phase) % 1.0 - 0.5) * 2
            return mix(c1, c2, min(1.0, distance * 2.5))
        return [band(axis(direction, x, y)) for x, y in positions]
    return [(0.0, 0.0, 0.0)] * len(positions)  # off


def led_colors(effect, t, positions):
    """Like render(), as the 0..255 values to send.

    Screen colors are gamma-encoded and LEDs are linear, so colors are
    decoded first. The white balance evens out the LED channels.
    """
    gains = [effect.brightness * g * 255 for g in effect.balance]
    return [tuple(round(v ** effect.gamma * g) for v, g in zip(c, gains))
            for c in render(effect, t, positions)]


def frame_interval(devices):
    return max([FRAME_S] + [d.min_interval_us / 1e6 for d in devices])
