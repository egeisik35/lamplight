"""Keyboard lighting for HID LampArray (Windows Dynamic Lighting) devices."""
import argparse
import sys
import time

import hid
from effects import ANIMATED, DIRECTIONS, MODES, Effect, frame_interval, hex_rgb, led_colors

VERSION = '0.5.0'

COMMANDS = {
    'gui': 'open the settings window',
    'info': 'list the devices',
    'on': 'turn the lights on',
    'off': 'turn the lights off',
    'toggle': 'switch between on and off',
    **{mode: f'effect: {label.lower()}' for mode, label in MODES.items()},
    'service': 'apply the settings in the background',
}


def color(text):
    try:
        hex_rgb(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f'{text!r} is not RRGGBB') from None
    return text.lstrip('#').lower()


def number(low, high):
    def parse(text):
        value = float(text)
        if not low <= value <= high:
            raise argparse.ArgumentTypeError(f'must be between {low} and {high}')
        return value
    return parse


def parse_args(argv):
    parser = argparse.ArgumentParser(
        prog='lamplight', description=__doc__, usage='lamplight COMMAND [options]',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog='commands:\n' + '\n'.join(f'  {c:<10}{text}' for c, text in COMMANDS.items()))
    parser.add_argument('command', choices=COMMANDS, metavar='COMMAND', help='see below')
    parser.add_argument('-c', '--color', type=color, action='append', metavar='RRGGBB',
                        help='color; give it twice to set the second color too')
    parser.add_argument('-b', '--brightness', type=number(0, 100), metavar='0-100')
    parser.add_argument('-s', '--speed', type=number(0.5, 20), metavar='SECONDS',
                        help='length of one cycle, 0.5-20')
    parser.add_argument('-d', '--direction', choices=sorted({d for ds in DIRECTIONS.values() for d in ds}))
    parser.add_argument('--version', action='version', version=f'%(prog)s {VERSION}')
    return parser.parse_args(argv)


def change_settings(args):
    """Hand the change to the running service. Returns False if there is none."""
    try:
        from settings import Gio, open_settings, service_running
    except ImportError:
        return False
    if not service_running():
        return False
    settings = open_settings()
    settings.delay()
    for key, text in zip(('color', 'color2'), args.color or []):
        settings.set_string(key, text)
    if args.brightness is not None:
        settings.set_double('brightness', args.brightness / 100)
    if args.speed is not None:
        settings.set_double('speed', args.speed)
    if args.direction:
        settings.set_string('direction', args.direction)
    if args.command in MODES:
        settings.set_string('mode', args.command)
    enabled = not settings.get_boolean('enabled') if args.command == 'toggle' else args.command != 'off'
    settings.set_boolean('enabled', enabled)
    settings.apply()
    Gio.Settings.sync()
    return True


def light_directly(args, devices):
    """Without the service: set the devices once, or animate until Ctrl+C."""
    colors = [hex_rgb(c) for c in args.color or []] + [None, None]
    effect = Effect(mode=args.command,
                    color=colors[0] or Effect.color, color2=colors[1] or Effect.color2,
                    brightness=1.0 if args.brightness is None else args.brightness / 100,
                    speed=args.speed or Effect.speed, direction=args.direction or Effect.direction)
    firmware = effect.mode == 'firmware'
    for device in devices:
        device.autonomous(firmware)
    while not firmware:
        now = time.time()
        for device in devices:
            device.show(led_colors(effect, now, device.positions))
        if effect.mode not in ANIMATED:
            break
        time.sleep(frame_interval(devices))


def main(argv):
    if argv[:1] == ['probe']:  # used by the udev rule
        return 0 if len(argv) == 2 and hid.lamp_arrays(argv[1]) else 1
    args = parse_args(argv)
    if args.command in ('gui', 'service'):
        try:
            if args.command == 'gui':
                from app import run
            else:
                from service import run
        except (ImportError, ValueError) as e:
            print(f'lamplight: missing dependency: {e}', file=sys.stderr)
            return 1
        return run()
    if args.command != 'info' and change_settings(args):
        return 0
    if args.command in ('on', 'toggle', 'accent'):
        print(f'lamplight: "{args.command}" needs the service to be running', file=sys.stderr)
        return 1

    devices, denied = hid.find_devices()
    if not devices:
        if not denied:
            print('lamplight: no LampArray device found', file=sys.stderr)
        return 1
    try:
        if args.command == 'info':
            for d in devices:
                w, h, _ = d.size
                print(f'{d.node}: {d.kind}, {d.count} lamp(s), {w / 1000:.0f}x{h / 1000:.0f} mm, '
                      f'{"built in" if d.builtin else "external"}')
        else:
            light_directly(args, devices)
    except KeyboardInterrupt:
        pass
    except OSError as e:
        print(f'lamplight: writing to the device failed: {e.strerror}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
