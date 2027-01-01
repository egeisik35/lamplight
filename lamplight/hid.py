"""HID LampArray devices (HID usage page 0x59) through /dev/hidraw*."""
import array
import fcntl
import glob
import os
import struct
import sys

LIGHTING_PAGE = 0x59
REPORTS = {  # usages of the collections inside a LampArray
    0x02: 'attrs',      # LampArrayAttributesReport
    0x20: 'attr_req',   # LampAttributesRequestReport
    0x22: 'attr_resp',  # LampAttributesResponseReport
    0x50: 'multi',      # LampMultiUpdateReport
    0x60: 'range',      # LampRangeUpdateReport
    0x70: 'control',    # LampArrayControlReport
}
KINDS = ['Undefined', 'Keyboard', 'Mouse', 'GameController', 'Peripheral', 'Scene',
         'Notification', 'Chassis', 'Wearable', 'Furniture', 'Art']


def parse_descriptor(desc):
    """Find the LampArrays in a HID report descriptor.

    Returns one dict per LampArray: {report name: (report ID, size)}, where
    size is the feature report length in bytes including the report ID.
    """
    arrays, feature_bits = [], {}
    page = rid = rsize = rcount = depth = 0
    usages, current = [], None
    i = 0
    while i < len(desc):
        b = desc[i]
        if b == 0xFE:  # long item
            i += 3 + desc[i + 1]
            continue
        n = (0, 1, 2, 4)[b & 3]
        tag, val = b & 0xFC, int.from_bytes(desc[i + 1:i + 1 + n], 'little')
        i += 1 + n
        if tag == 0x04:
            page = val
        elif tag == 0x84:
            rid = val
        elif tag == 0x74:
            rsize = val
        elif tag == 0x94:
            rcount = val
        elif tag == 0x08:
            usages.append(val)
        elif tag == 0xA0:  # Collection
            depth += 1
            if page == LIGHTING_PAGE and usages:
                if usages[0] == 0x01:
                    current = {}
                    arrays.append(current)
                elif current is not None and usages[0] in REPORTS:
                    current[REPORTS[usages[0]]] = rid
            usages = []
        elif tag == 0xC0:  # End Collection
            depth -= 1
            if depth == 0:
                current = None
        elif tag in (0x80, 0x90, 0xB0):  # Input, Output, Feature
            if tag == 0xB0:
                feature_bits[rid] = feature_bits.get(rid, 0) + rsize * rcount
            usages = []
    return [{name: (r, 1 + feature_bits.get(r, 0) // 8) for name, r in a.items()}
            for a in arrays if {'attrs', 'control', 'multi'} <= a.keys()]


def lamp_arrays(sys_path):
    """LampArrays of a /sys/class/hidraw/hidrawN entry."""
    try:
        with open(os.path.join(sys_path, 'device', 'report_descriptor'), 'rb') as f:
            return parse_descriptor(f.read())
    except OSError:
        return []


def is_builtin(hid_path):
    """Whether a HID device belongs to the computer rather than being plugged in."""
    if os.path.basename(hid_path).startswith('0018:'):  # I2C
        return True
    while len(hid_path) > 1:
        try:
            with open(os.path.join(hid_path, 'removable')) as f:
                return f.read().strip() == 'fixed'
        except OSError:
            hid_path = os.path.dirname(hid_path)
    return False


def _ioc(nr, size):
    return 0xC0000000 | (size << 16) | (ord('H') << 8) | nr


class LampArray:
    def __init__(self, node, reports, builtin=False):
        self.node, self.reports, self.builtin = node, reports, builtin
        self.last = None
        self.fd = os.open(node, os.O_RDWR)
        try:
            attrs = self._get('attrs')
            self.count, w, h, d, kind, self.min_interval_us = struct.unpack_from('<HIIIII', attrs, 1)
            self.size = (w, h, d)
            self.kind = KINDS[kind] if kind < len(KINDS) else f'Unknown ({kind})'
            self.ids_per_update = max(1, (reports['multi'][1] - 3) // 6)
            self.positions = self._read_positions()
        except OSError:
            self.close()
            raise

    def _get(self, name):
        rid, size = self.reports[name]
        buf = array.array('B', [rid] + [0] * (size - 1))
        fcntl.ioctl(self.fd, _ioc(0x07, size), buf)  # HIDIOCGFEATURE
        return buf

    def _set(self, name, payload):
        rid, size = self.reports[name]
        buf = array.array('B', (bytes([rid]) + payload).ljust(size, b'\0'))
        fcntl.ioctl(self.fd, _ioc(0x06, len(buf)), buf)  # HIDIOCSFEATURE

    def _read_positions(self):
        """Lamp positions, scaled to 0..1 inside the device."""
        if 'attr_req' not in self.reports or 'attr_resp' not in self.reports:
            return [(0.5, 0.5)] * self.count
        w, h = self.size[0] or 1, self.size[1] or 1
        positions = []
        for lamp in range(self.count):
            self._set('attr_req', struct.pack('<H', lamp))
            _, x, y = struct.unpack_from('<HII', self._get('attr_resp'), 1)
            positions.append((min(x / w, 1.0), min(y / h, 1.0)))
        return positions

    def autonomous(self, on):
        """Let the firmware run its own effect, or take over from it."""
        self._set('control', bytes([1 if on else 0]))
        self.last = None

    def show(self, colors):
        """Set the lamps to a list of (r, g, b) tuples of 0..255 ints."""
        if colors == self.last:
            return
        self.last = colors
        if 'range' in self.reports and len(set(colors)) == 1:
            self._set('range', struct.pack('<BHH4B', 1, 0, self.count - 1, *colors[0], 255))
            return
        n = self.ids_per_update
        for start in range(0, self.count, n):
            chunk = colors[start:start + n]
            pad = n - len(chunk)
            ids = list(range(start, start + len(chunk))) + [0] * pad
            rgbi = [v for c in chunk for v in (*c, 255)] + [0] * 4 * pad
            last = start + n >= self.count
            self._set('multi', struct.pack(f'<BB{n}H{4 * n}B', len(chunk), last, *ids, *rgbi))

    def close(self):
        os.close(self.fd)


def present():
    """IDs of the LampArray devices present, as a set of (HID device path, accessible).

    The path changes when a device is plugged in again.
    """
    return {(os.path.realpath(os.path.join(p, 'device')),
             os.access('/dev/' + os.path.basename(p), os.R_OK | os.W_OK))
            for p in glob.glob('/sys/class/hidraw/hidraw*') if lamp_arrays(p)}


def find_devices():
    """Open all LampArrays. Returns (devices, whether access to any was denied)."""
    devices, denied = [], False
    for sys_path in sorted(glob.glob('/sys/class/hidraw/hidraw*')):
        node = '/dev/' + os.path.basename(sys_path)
        for reports in lamp_arrays(sys_path):
            try:
                builtin = is_builtin(os.path.realpath(os.path.join(sys_path, 'device')))
                devices.append(LampArray(node, reports, builtin))
            except OSError as e:
                denied = denied or isinstance(e, PermissionError)
                print(f'lamplight: {node}: {e.strerror}', file=sys.stderr)
    return devices, denied
