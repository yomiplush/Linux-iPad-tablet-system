#!/usr/bin/env python3
"""FoxPen USB 0.13 — PC side.

On Wayland (niri / Hyprland / sway), outputs are captured as JPEG with grim;
on X11 with maim, then sent to the iPad over USB (inetcat / usbmuxd). P events
from the iPad drive a uinput virtual pen, and K undo / K redo use the virtual
keyboard. See DESIGN.md for the specification.
"""
import argparse
import json
import math
import os
import re
import select
import shutil
import signal
import struct
import subprocess as sp
import sys
import threading
import time
from contextlib import ExitStack

MAX_FRAME = 16_000_000
LINE_LIMIT = 160
MAX_TOUCH_POINTS = 5
FRAME_FLAG_TOUCH = 0x01
FRAME_FLAG_KRITA = 0x02
FRAME_FLAG_KRITA_EXTENDED = 0x04
PORT = 49321
HELLO_TIMEOUT = 8.0
SCAN_PORTS = 10
SCAN_WAIT = 1.0
SCAN_INTERVAL = 1.0
PROBE_WAIT = 0.5
RETRY_WAIT = 1.0
CAPTURE_RETRIES = 2
CAPTURE_RETRY_WAIT = 0.15
POINTER_NUDGE_DELAY = 0.02
POINTER_RESTORE_DELAY = 0.005
KRITA_SEQUENCE_DELAY = 0.03
KRITA_PALETTE_HOLD = 0.07
KRITA_ACTIONS = frozenset({b'brush', b'eraser', b'palette', b'smudge',
                           b'liquify', b'transform', b'shift_down', b'shift_up'})
# B selects the Freehand Brush tool but leaves eraser mode active. Swapping the
# foreground and background colors twice restores both colors and makes Krita
# leave eraser mode, so every paint-side action starts from paint mode.
# Ten Brushes slots 7, 8, and 9 select the user's eraser, brush, and Smudge
# presets, which also gives the Brush button a known preset after Smudge.
KRITA_TOOL_STEPS = (('KEY_B',), ('KEY_X',), ('KEY_X',))
KRITA_ERASER_STEPS = KRITA_TOOL_STEPS + (
    ('KEY_LEFTCTRL', 'KEY_LEFTALT', 'KEY_7'),)
KRITA_BRUSH_STEPS = KRITA_TOOL_STEPS + (
    ('KEY_LEFTCTRL', 'KEY_LEFTALT', 'KEY_8'),)
KRITA_SMUDGE_STEPS = KRITA_TOOL_STEPS + (
    ('KEY_LEFTCTRL', 'KEY_LEFTALT', 'KEY_9'),)
KRITA_LIQUIFY_STEPS = (
    ('KEY_LEFTCTRL', 'KEY_LEFTALT', 'KEY_LEFTSHIFT', 'KEY_L'),)
KRITA_TRANSFORM_STEPS = (('KEY_LEFTCTRL', 'KEY_T'),)
KRITA_STEPS = {
    b'brush': KRITA_BRUSH_STEPS,
    b'eraser': KRITA_ERASER_STEPS,
    b'smudge': KRITA_SMUDGE_STEPS,
    b'liquify': KRITA_LIQUIFY_STEPS,
    b'transform': KRITA_TRANSFORM_STEPS,
}
RETRY_REASONS = frozenset({'eof', 'peer', 'ack', 'write'})
EXIT_ENV = 1
EXIT_LINK = 2

# Stop reasons. Used in exit messages and exit codes so device symptoms can be isolated.
REASONS = {
    'user': 'Stopped by user',
    'eof': 'Connection to the iPad was lost',
    'packet': 'Received data that violates the protocol',
    'ack': 'Timed out waiting for the screen acknowledgement',
    'write': 'Send timed out (the iPad is not reading)',
    'capture': 'Screen capture failed',
    'peer': 'inetcat exited',
}


def event(name, **fields):
    """One-line JSON for the GUI. Printed to stderr only when FOXPEN_EVENTS is set."""
    if os.environ.get('FOXPEN_EVENTS'):
        print(json.dumps({'event': name, **fields}, ensure_ascii=False),
              file=sys.stderr, flush=True)


def niri_entries(data):
    """Normalize the result of niri msg --json outputs.

    Rotation is detected by comparing the logical width/height with the
    current mode dimensions. niri's transform spelling may change, so do not
    depend on its exact value.
    """
    entries = []
    for entry in data.values():
        logical = entry.get('logical')
        if not logical:
            continue  # Inactive output
        width, height = int(logical['width']), int(logical['height'])
        scale = float(logical.get('scale') or 1)
        rotated = False
        modes = entry.get('modes') or []
        index = entry.get('current_mode')
        if isinstance(index, int) and 0 <= index < len(modes):
            mode = modes[index]
            rotated = (round(mode['width'] / scale), round(mode['height'] / scale)) != (width, height)
        entries.append({'name': entry['name'], 'width': width, 'height': height,
                        'x': int(logical.get('x') or 0), 'y': int(logical.get('y') or 0),
                        'scale': scale, 'rotated': rotated})
    return entries


def hyprland_entries(monitors):
    """Normalize the result of hyprctl -j monitors."""
    return [{'name': m['name'], 'width': int(m['width']), 'height': int(m['height']),
             'x': int(m.get('x') or 0), 'y': int(m.get('y') or 0),
             'scale': float(m.get('scale', 1)), 'rotated': m.get('transform', 0) != 0}
            for m in monitors]


def niri_outputs():
    """Valid niri outputs, or None when not running on niri."""
    if not shutil.which('niri'):
        return None
    try:
        data = json.loads(sp.check_output(
            ['niri', 'msg', '--json', 'outputs'], timeout=3, stderr=sp.DEVNULL))
    except (OSError, sp.SubprocessError, json.JSONDecodeError, ValueError):
        return None
    return niri_entries(data)


def hyprland_outputs():
    """Hyprland outputs, or None when not running on Hyprland."""
    if not shutil.which('hyprctl'):
        return None
    try:
        monitors = json.loads(sp.check_output(
            ['hyprctl', '-j', 'monitors'], timeout=3, stderr=sp.DEVNULL))
    except (OSError, sp.SubprocessError, json.JSONDecodeError, ValueError):
        return None
    return hyprland_entries(monitors)


def sway_entries(outputs):
    """Normalize the result of swaymsg -t get_outputs -r."""
    entries = []
    for output in outputs:
        if not output.get('active', True):
            continue
        rect = output.get('rect') or {}
        width = int(rect.get('width') or 0)
        height = int(rect.get('height') or 0)
        if width <= 0 or height <= 0:
            continue
        transform = output.get('transform', 'normal')
        entries.append({
            'name': output['name'], 'width': width, 'height': height,
            'x': int(rect.get('x') or 0), 'y': int(rect.get('y') or 0),
            'scale': float(output.get('scale') or 1),
            'rotated': transform not in (None, 'normal', 0, '0')})
    return entries


def sway_outputs():
    """sway outputs, or None when not running on sway."""
    if not shutil.which('swaymsg'):
        return None
    try:
        outputs = json.loads(sp.check_output(
            ['swaymsg', '-t', 'get_outputs', '-r'], timeout=3, stderr=sp.DEVNULL))
    except (OSError, sp.SubprocessError, json.JSONDecodeError, ValueError):
        return None
    return sway_entries(outputs)


X11_OUTPUT = re.compile(
    r'^(\S+) connected(?: primary)? (\d+)x(\d+)\+(-?\d+)\+(-?\d+)(.*)$')


def x11_entries(text):
    """Normalize the result of xrandr --query."""
    entries = []
    for line in text.splitlines():
        match = X11_OUTPUT.match(line)
        if match is None:
            continue
        name, width, height, x, y, rest = match.groups()
        before_paren = rest.split('(', 1)[0]
        rotated = any(token in ('left', 'right', 'inverted')
                      for token in before_paren.split())
        entries.append({
            'name': name, 'width': int(width), 'height': int(height),
            'x': int(x), 'y': int(y), 'scale': 1.0, 'rotated': rotated})
    return entries


def x11_outputs():
    """X11 outputs, or None when xrandr is unavailable."""
    if not os.environ.get('DISPLAY') or not shutil.which('xrandr'):
        return None
    try:
        text = sp.check_output(
            ['xrandr', '--query'], timeout=3, stderr=sp.DEVNULL).decode('utf-8', 'replace')
    except (OSError, sp.SubprocessError):
        return None
    return x11_entries(text)


def wayland_session():
    """Whether the process is running in a Wayland session."""
    return bool(os.environ.get('WAYLAND_DISPLAY')
                or os.environ.get('XDG_SESSION_TYPE') == 'wayland')


def layout_of(entries):
    """Bounding box of the combined logical layout. Absolute devices map to this whole area."""
    left = min(entry['x'] for entry in entries)
    top = min(entry['y'] for entry in entries)
    right = max(entry['x'] + entry['width'] for entry in entries)
    bottom = max(entry['y'] + entry['height'] for entry in entries)
    return {'x': left, 'y': top, 'width': right - left, 'height': bottom - top}


def choose_output(found, name, capture):
    if not found:
        raise SystemExit('No valid outputs')
    layout = layout_of(found)
    if name is not None:
        chosen = next((entry for entry in found if entry['name'] == name), None)
        if chosen is None:
            raise SystemExit(f'Output {name} not found ('
                             + ', '.join(entry['name'] for entry in found) + ')')
    else:
        if len(found) != 1:
            names = ', '.join(entry['name'] for entry in found)
            raise SystemExit(f'Mirroring requires exactly one output (currently {names}). '
                             'With two outputs, use --output to choose one for the iPad')
        chosen = found[0]
    if chosen['rotated']:
        raise SystemExit(f'Output {chosen["name"]} is rotated. Use it without rotation')
    return dict(chosen, layout=layout, capture=capture)


def monitor(name=None):
    """Choose the single output to send to the iPad. Extended display was removed in 0.6."""
    for find in (niri_outputs, hyprland_outputs, sway_outputs):
        found = find()
        if found is None:
            continue
        return choose_output(found, name, 'grim')
    if wayland_session():
        raise SystemExit('This Wayland session is not supported (niri / Hyprland / sway are supported). '
                         'Run an X11 session or use a supported compositor')
    found = x11_outputs()
    if found is not None:
        return choose_output(found, name, 'maim')
    raise SystemExit('Cannot capture a screen output. Run an X11, niri, Hyprland, '
                     'or sway session')


def tablet():
    """Create the virtual pen device."""
    from evdev import AbsInfo, UInput, ecodes as e

    def axis(code, top, resolution):
        return code, AbsInfo(0, 0, top, 0, 0, resolution)

    return UInput(
        {e.EV_KEY: [e.BTN_TOOL_PEN, e.BTN_TOUCH, e.BTN_STYLUS],
         e.EV_ABS: [axis(e.ABS_X, 32767, 128),
                    axis(e.ABS_Y, 32767, 160),
                    axis(e.ABS_PRESSURE, 4095, 0)]},
        name='FoxPen USB Tablet', bustype=e.BUS_USB,
        input_props=[e.INPUT_PROP_DIRECT])


def keyboard():
    """Create the virtual keyboard for undo, redo, and Krita shortcuts."""
    from evdev import UInput, ecodes as e

    return UInput(
        {e.EV_KEY: [e.KEY_LEFTCTRL, e.KEY_LEFTSHIFT, e.KEY_LEFTALT, e.KEY_Z,
                    e.KEY_B, e.KEY_X, e.KEY_7, e.KEY_8, e.KEY_9, e.KEY_L,
                    e.KEY_T]},
        name='FoxPen USB Keyboard', bustype=e.BUS_USB)


def mouse():
    """Create the virtual mouse used to restore pointer focus for PC gestures."""
    from evdev import UInput, ecodes as e

    return UInput(
        {e.EV_KEY: [e.BTN_LEFT],
         e.EV_REL: [e.REL_X, e.REL_Y]},
        name='FoxPen USB Mouse', bustype=e.BUS_USB)


def touchscreen():
    """Create the virtual touchscreen used for PC-side gesture passthrough."""
    from evdev import AbsInfo, UInput, ecodes as e

    def axis(code, top):
        return code, AbsInfo(0, 0, top, 0, 0, 0)

    ui = UInput(
        {e.EV_KEY: [e.BTN_TOUCH],
         e.EV_ABS: [axis(e.ABS_X, 32767),
                    axis(e.ABS_Y, 32767),
                    axis(e.ABS_MT_SLOT, MAX_TOUCH_POINTS - 1),
                    axis(e.ABS_MT_TRACKING_ID, 65535),
                    axis(e.ABS_MT_POSITION_X, 32767),
                    axis(e.ABS_MT_POSITION_Y, 32767),
                    axis(e.ABS_MT_TOUCH_MAJOR, 255)]},
        name='FoxPen USB Touchscreen', bustype=e.BUS_USB,
        input_props=[e.INPUT_PROP_DIRECT])
    return VirtualTouchscreen(ui)


class VirtualTouchscreen:
    """Translate contact snapshots into a virtual multitouch touchscreen.

    Contacts are (id, x, y) with normalized coordinates. Each update is one
    input frame; contacts missing from the snapshot are lifted.
    """

    def __init__(self, ui, events=None):
        self.ui = ui
        self.events = events
        self.active = {}
        self.next_tracking = 1

    def _codes(self):
        if self.events is None:
            from evdev import ecodes
            self.events = ecodes
        return self.events

    def update(self, contacts):
        contacts = sorted(contacts)
        if not contacts and not self.active:
            return
        e = self._codes()
        before = bool(self.active)
        ids = {ident for ident, _, _ in contacts}
        if contacts and not before:
            self.ui.write(e.EV_KEY, e.BTN_TOUCH, 1)
        for ident in sorted(self.active):
            if ident not in ids:
                self.ui.write(e.EV_ABS, e.ABS_MT_SLOT, ident)
                self.ui.write(e.EV_ABS, e.ABS_MT_TRACKING_ID, -1)
                del self.active[ident]
        for ident, x, y in contacts:
            self.ui.write(e.EV_ABS, e.ABS_MT_SLOT, ident)
            if ident not in self.active:
                tracking = self.next_tracking
                self.next_tracking = self.next_tracking % 65535 + 1
                self.active[ident] = tracking
                self.ui.write(e.EV_ABS, e.ABS_MT_TRACKING_ID, tracking)
                self.ui.write(e.EV_ABS, e.ABS_MT_TOUCH_MAJOR, 10)
            self.ui.write(e.EV_ABS, e.ABS_MT_POSITION_X, round(32767 * x))
            self.ui.write(e.EV_ABS, e.ABS_MT_POSITION_Y, round(32767 * y))
        if contacts:
            _, first_x, first_y = min(contacts, key=lambda contact: contact[0])
            self.ui.write(e.EV_ABS, e.ABS_X, round(32767 * first_x))
            self.ui.write(e.EV_ABS, e.ABS_Y, round(32767 * first_y))
        else:
            self.ui.write(e.EV_KEY, e.BTN_TOUCH, 0)
        self.ui.syn()

    def clear(self):
        self.update([])

    def close(self):
        try:
            self.clear()
        finally:
            self.ui.close()


class PointerNudger:
    """Restore pointer focus when a forwarded touch gesture begins.

    Krita 6.0.5 suppresses all canvas actions while the mouse pointer is
    outside the canvas. The compositor can drop pointer focus when touch input
    begins, which leaves pinch and pan gestures inactive after using a pen.
    A one-pixel pointer move makes the compositor send a new enter event; the
    reverse move restores the cursor position. The delay lets the compositor
    process the touch down before the pointer move.
    """

    def __init__(self, ui, events=None, delay=POINTER_NUDGE_DELAY,
                 restore_delay=POINTER_RESTORE_DELAY):
        self.ui = ui
        self.events = events
        self.delay = delay
        self.restore_delay = restore_delay
        self.lock = threading.Lock()

    def _codes(self):
        if self.events is None:
            from evdev import ecodes
            self.events = ecodes
        return self.events

    def schedule(self):
        timer = threading.Timer(self.delay, self.nudge)
        timer.daemon = True
        timer.start()

    def nudge(self):
        e = self._codes()
        with self.lock:
            try:
                self.ui.write(e.EV_REL, e.REL_X, 1)
                self.ui.write(e.EV_REL, e.REL_Y, 1)
                self.ui.syn()
                time.sleep(self.restore_delay)
                self.ui.write(e.EV_REL, e.REL_X, -1)
                self.ui.write(e.EV_REL, e.REL_Y, -1)
                self.ui.syn()
            except OSError as exc:
                print(f'Virtual mouse input failed: {exc}', file=sys.stderr)


SHORTCUTS = {
    b'undo': ('KEY_LEFTCTRL', 'KEY_Z'),
    b'redo': ('KEY_LEFTCTRL', 'KEY_LEFTSHIFT', 'KEY_Z'),
}


def press_keys(ui, names):
    """Press modifier keys, tap the key, and always release everything."""
    from evdev import ecodes as e

    codes = [getattr(e, name) for name in names]
    try:
        for code in codes:
            ui.write(e.EV_KEY, code, 1)
        ui.syn()
        time.sleep(0.02)
    finally:
        for code in reversed(codes):
            ui.write(e.EV_KEY, code, 0)
        ui.syn()


def press_sequences(ui, sequences):
    """Press independent key combinations in order, with a short gap."""
    for index, keys in enumerate(sequences):
        press_keys(ui, keys)
        if index + 1 < len(sequences):
            time.sleep(KRITA_SEQUENCE_DELAY)


def set_shift_key(ui, held):
    """Hold or release Left Shift on the virtual keyboard."""
    from evdev import ecodes as e

    ui.write(e.EV_KEY, e.KEY_LEFTSHIFT, 1 if held else 0)
    ui.syn()


def krita_palette_tap(touchscreen, on_touch_start, x, y, hold=KRITA_PALETTE_HOLD):
    """Show Krita's pop-up widget with a synthetic one-finger canvas tap.

    Krita's default input profile binds Show Popup Widget to a one-finger tap.
    A pointer nudge after the touch-down restores Krita's canvas pointer focus,
    the same way a forwarded PC gesture does.
    """
    down = False
    try:
        touchscreen.update([(0, x, y)])
        down = True
        if on_touch_start is not None:
            on_touch_start()
        time.sleep(hold)
    except OSError as exc:
        print(f'Virtual touchscreen input failed: {exc}', file=sys.stderr)
    finally:
        if down:
            try:
                touchscreen.update([])
            except OSError as exc:
                print(f'Virtual touchscreen input failed: {exc}', file=sys.stderr)


def sample(line, gamma, screen=None):
    """Convert one P event line into values for the virtual pen.

    When screen is passed, map to the rectangle of the output being mirrored.
    With a single output this is the same full 0-32767 mapping as before.
    """
    name, *values = line.split()
    if name != b'P' or len(values) != 4 or values[3] not in (b'0', b'1'):
        raise ValueError('Invalid sample')
    x, y, p = map(float, values[:3])
    if not all(0 <= v <= 1 for v in (x, y, p)):
        raise ValueError('Out of bounds')
    down = int(values[3])
    if screen is None:
        ax, ay = x, y
    else:
        box = screen['layout']
        ax = (screen['x'] + x * screen['width'] - box['x']) / box['width']
        ay = (screen['y'] + y * screen['height'] - box['y']) / box['height']
    ax = min(1.0, max(0.0, ax))
    ay = min(1.0, max(0.0, ay))
    return (round(32767 * ax), round(32767 * ay),
            max(1, round(4095 * p ** gamma)) if down else 0, down)


def touch_snapshot(line):
    """Parse a T snapshot: T count followed by count triples of id x y."""
    parts = line.split()
    if len(parts) < 2 or parts[0] != b'T':
        raise ValueError('Invalid touch snapshot')
    try:
        count = int(parts[1])
    except ValueError:
        raise ValueError('Invalid touch count') from None
    if count < 0 or count > MAX_TOUCH_POINTS:
        raise ValueError('Invalid touch count')
    if len(parts) != 2 + count * 3:
        raise ValueError('Invalid touch snapshot')
    contacts = []
    used = set()
    for offset in range(count):
        try:
            ident = int(parts[2 + offset * 3])
            x = float(parts[3 + offset * 3])
            y = float(parts[4 + offset * 3])
        except ValueError:
            raise ValueError('Invalid touch value') from None
        if ident < 0 or ident >= MAX_TOUCH_POINTS or ident in used:
            raise ValueError('Invalid touch id')
        if not (math.isfinite(x) and math.isfinite(y)
                and 0 <= x <= 1 and 0 <= y <= 1):
            raise ValueError('Out of bounds')
        used.add(ident)
        contacts.append((ident, x, y))
    return contacts


def emit(ui, data):
    """Send one group of events synchronously.

    A pen lift releases the tip while the tool is still in proximity, then
    removes the tool from proximity in a separate frame.
    """
    from evdev import ecodes as e
    x, y, p, down = data
    if down:
        ui.write(e.EV_KEY, e.BTN_TOUCH, 1)
        ui.write(e.EV_KEY, e.BTN_TOOL_PEN, 1)
        ui.write(e.EV_ABS, e.ABS_X, x)
        ui.write(e.EV_ABS, e.ABS_Y, y)
        ui.write(e.EV_ABS, e.ABS_PRESSURE, p)
        ui.syn()
        return

    ui.write(e.EV_KEY, e.BTN_TOUCH, 0)
    ui.write(e.EV_ABS, e.ABS_X, x)
    ui.write(e.EV_ABS, e.ABS_Y, y)
    ui.write(e.EV_ABS, e.ABS_PRESSURE, 0)
    ui.syn()

    ui.write(e.EV_KEY, e.BTN_TOOL_PEN, 0)
    ui.syn()


def frame(data, flags=0):
    """Build a 4-byte length prefix and the JPEG body."""
    if len(data) < 4 or len(data) > MAX_FRAME:
        raise ValueError('Invalid JPEG size')
    if not data.startswith(b'\xff\xd8') or not data.endswith(b'\xff\xd9'):
        raise ValueError('Invalid JPEG')
    header = ((flags & 0xFF) << 24) | len(data)
    return struct.pack('!I', header) + data


def write_frame(fd, payload, timeout):
    """Write every byte before a deadline. Raises TimeoutError when blocked.

    In 0.1, writes to stdin had no deadline, so if the iPad stopped reading,
    the process could hang indefinitely.
    """
    view = memoryview(payload)
    deadline = time.monotonic() + timeout
    while view:
        left = deadline - time.monotonic()
        if left <= 0 or not select.select([], [fd], [], left)[1]:
            raise TimeoutError('write timeout')
        try:
            view = view[os.write(fd, view):]
        except BlockingIOError:
            continue


def percentile(values, q):
    """Nearest-rank percentile. Returns 0 when there are no values."""
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, round(q / 100 * (len(ordered) - 1))))
    return ordered[index]


class Stats:
    """Record capture time and the acknowledgement round trip.

    "capture" is grim's execution time; "ack" is time from sending until OK arrives.
    Troubleshooting in DESIGN.md 7.3 starts by measuring these two separately.
    """
    WINDOW = 5.0

    def __init__(self):
        self.captures = []
        self.acks = []
        self.frames = 0
        self.started = time.monotonic()
        self.window_start = self.started
        self.window_frames = 0

    def frame_sent(self, capture_s):
        self.frames += 1
        self.window_frames += 1
        self.captures.append(capture_s)

    def ack_received(self, ack_s):
        self.acks.append(ack_s)

    def due(self):
        return time.monotonic() - self.window_start >= self.WINDOW

    def report(self):
        elapsed = max(1e-6, time.monotonic() - self.window_start)
        recent_capture = self.captures[-60:]
        recent_ack = self.acks[-60:]
        line = (f'{self.window_frames / elapsed:5.1f} fps  '
                f'capture {percentile(recent_capture, 50) * 1000:4.0f} ms  '
                f'ack {percentile(recent_ack, 50) * 1000:4.0f} ms')
        self.window_start = time.monotonic()
        self.window_frames = 0
        return line

    def summary(self):
        elapsed = max(1e-6, time.monotonic() - self.started)
        return (f'total {self.frames} frames {self.frames / elapsed:.1f} fps  '
                f'capture p50 {percentile(self.captures, 50) * 1000:.0f} ms / '
                f'p95 {percentile(self.captures, 95) * 1000:.0f} ms  '
                f'ack p50 {percentile(self.acks, 50) * 1000:.0f} ms / '
                f'p95 {percentile(self.acks, 95) * 1000:.0f} ms')

    def restart_window(self):
        """Do not include waiting time in fps after a reconnect."""
        self.window_start = time.monotonic()
        self.window_frames = 0


class AdaptiveFrameRate:
    """Automatically tune the target send interval from measured capture and ACK times.

    The target is the reciprocal of the measured time (rounded), capped by the
    constructor's maximum. Frames slower than the target are sent without waiting,
    so the actual frame rate becomes variable as measured. An exponential moving
    average smooths isolated delays.
    """

    SMOOTHING = 0.2

    def __init__(self, maximum):
        self.maximum = max(1, min(60, int(maximum)))
        self.work = None
        self.target = self.maximum

    def observe(self, capture_s, ack_s):
        work = capture_s + ack_s
        if not math.isfinite(work) or work <= 0:
            return self.target
        if self.work is None:
            self.work = work
        else:
            self.work += self.SMOOTHING * (work - self.work)
        self.target = max(1, min(self.maximum, int(1.0 / self.work + 0.5)))
        return self.target


class Link:
    """Receive thread for pen input, touch gestures, and tap shortcuts.

    Keeps the stop reason and last coordinates, and always lifts the pen on exit.
    A stuck button would leave a line drawing in Krita, so release is in finally.
    """

    def __init__(self, stream, ui, gamma, on_ack=None, screen=None, keyboard=None,
                 touchscreen=None, on_touch_start=None):
        self.stream = stream
        self.ui = ui
        self.gamma = gamma
        self.screen = screen
        self.on_ack = on_ack
        self.keyboard = keyboard
        self.touchscreen = touchscreen
        self.on_touch_start = on_touch_start
        self.touch_active = False
        self.shift_held = False
        self.krita_available = (keyboard is not None and touchscreen is not None
                                and on_touch_start is not None)
        self.frame_flags = FRAME_FLAG_TOUCH if touchscreen is not None else 0
        if self.krita_available:
            self.frame_flags |= FRAME_FLAG_KRITA | FRAME_FLAG_KRITA_EXTENDED
        self.ready = threading.Event()
        self.stop = threading.Event()
        self.reason = None
        self.last = (0, 0)
        self.has_pen = False
        self.thread = None

    def set_krita_shift(self, held):
        if held == self.shift_held or self.keyboard is None:
            return
        try:
            set_shift_key(self.keyboard, held)
        except OSError as exc:
            print(f'Virtual keyboard input failed: {exc}', file=sys.stderr)
            return
        self.shift_held = held

    def without_krita_shift(self, function):
        restore = self.shift_held
        if restore:
            self.set_krita_shift(False)
        try:
            return function()
        finally:
            if restore:
                self.set_krita_shift(True)

    def handle_krita(self, action):
        """Run one of the fixed Krita toolbar actions."""
        if action == b'shift_down':
            self.set_krita_shift(True)
            return
        if action == b'shift_up':
            self.set_krita_shift(False)
            return
        self.without_krita_shift(lambda: self.run_krita_action(action))

    def run_krita_action(self, action):
        if action == b'palette':
            if self.touch_active:
                return
            x, y = (0.5, 0.5)
            if self.has_pen:
                x, y = self.last[0] / 32767, self.last[1] / 32767
            krita_palette_tap(self.touchscreen, self.on_touch_start, x, y)
            return

        sequences = KRITA_STEPS.get(action)
        if sequences is None:
            return

        try:
            press_sequences(self.keyboard, sequences)
        except OSError as exc:
            print(f'Virtual keyboard input failed: {exc}', file=sys.stderr)

    def start(self):
        self.thread = threading.Thread(target=self.serve, daemon=True)
        self.thread.start()
        return self

    def fail(self, reason):
        if self.reason is None:
            self.reason = reason
        self.stop.set()
        self.ready.set()

    def join(self, timeout=2.0):
        if self.thread is not None and self.thread is not threading.current_thread():
            self.thread.join(timeout)

    def serve(self):
        try:
            while not self.stop.is_set():
                line = self.stream.readline(LINE_LIMIT)
                if not line:
                    self.fail('eof')
                    break
                if line == b'OK\n':
                    self.ready.set()
                    if self.on_ack is not None:
                        self.on_ack()
                    continue
                if not line.endswith(b'\n'):
                    raise ValueError('Packet too long')
                if line.startswith(b'K '):
                    action = line[2:-1]
                    if action not in SHORTCUTS:
                        raise ValueError('Unknown action')
                    if self.keyboard is not None:
                        try:
                            self.without_krita_shift(
                                lambda: press_keys(self.keyboard, SHORTCUTS[action]))
                        except OSError as exc:
                            print(f'Virtual keyboard input failed: {exc}', file=sys.stderr)
                    continue
                if line.startswith(b'T '):
                    contacts = touch_snapshot(line)
                    if self.touchscreen is not None:
                        try:
                            self.touchscreen.update(contacts)
                        except OSError as exc:
                            print(f'Virtual touchscreen input failed: {exc}', file=sys.stderr)
                        else:
                            if (contacts and not self.touch_active
                                    and self.on_touch_start is not None):
                                self.on_touch_start()
                    self.touch_active = bool(contacts)
                    continue
                if line.startswith(b'A '):
                    action = line[2:-1]
                    if action not in KRITA_ACTIONS:
                        raise ValueError('Unknown action')
                    if self.krita_available:
                        self.handle_krita(action)
                    continue
                point = sample(line, self.gamma, self.screen)
                self.last = point[:2]
                self.has_pen = True
                if self.ui is None:
                    print(*point, flush=True)
                else:
                    emit(self.ui, point)
        except ValueError:
            self.fail('packet')
        finally:
            self.stop.set()
            self.ready.set()
            if self.ui is not None:
                emit(self.ui, (*self.last, 0, 0))
            if self.touchscreen is not None:
                try:
                    self.touchscreen.clear()
                except OSError:
                    pass
            self.set_krita_shift(False)


def capture_command(output, args=None, probe=False):
    """Return the command for the selected capture backend."""
    if isinstance(output, dict) and output.get('capture') == 'maim':
        quality = 8 if probe else max(1, min(10, round(args.quality / 10)))
        geometry = f"{output['width']}x{output['height']}+{output['x']}+{output['y']}"
        return ['maim', '-q', '-f', 'jpg', '-m', str(quality), '-g', geometry]
    name = output['name'] if isinstance(output, dict) else output
    command = ['grim', '-c', '-o', name]
    if probe:
        return command + ['-s', '1', '-t', 'jpeg', '-q', '80', '-']
    return command + ['-s', f'{args.scale:g}', '-t', 'jpeg', '-q', str(args.quality), '-']


def capture_probe(output, timeout=3.0):
    """Check whether the capture backend can actually produce one frame."""
    backend = output.get('capture', 'grim') if isinstance(output, dict) else 'grim'
    try:
        data = sp.check_output(capture_command(output, probe=True), timeout=timeout)
    except sp.TimeoutExpired:
        return False, f'no reply in {timeout:g} seconds (check whether the screen is asleep or {backend} is available)'
    except (sp.CalledProcessError, OSError) as exc:
        return False, str(exc)
    if not data.startswith(b'\xff\xd8'):
        return False, 'JPEG was not returned'
    return True, f'{len(data) // 1024} KB'


def check(args=None):
    """Check dependencies and environment without modifying anything."""
    rows = []
    notes = []

    def add(ok, label, hint=''):
        rows.append((ok, label, hint))

    add(sys.version_info >= (3, 9), f'Python {sys.version.split()[0]}', 'Python 3.9 or later is required')
    add(bool(shutil.which('systemd-inhibit')), 'systemd-inhibit (prevent screen sleep)',
        'Install the standard systemd command')
    for command, hint in (('idevice_id', 'install libusbmuxd'),
                          ('inetcat', 'install libimobiledevice')):
        add(bool(shutil.which(command)), command, hint)
    try:
        import evdev  # noqa: F401
        add(True, 'python-evdev')
    except ImportError:
        add(False, 'python-evdev', 'install python3-evdev / python-evdev')

    try:
        chosen = monitor()
        add(True, f'Screen {chosen["name"]} {chosen["width"]}x{chosen["height"]}'
                  f' ({chosen["capture"]})',
            'Use exactly one unrotated output')
        ok, detail = capture_probe(chosen)
        add(ok, f'Capture {chosen["capture"]} {detail}',
            'Check that the display is awake, the capture tool, and the session')
    except SystemExit as exc:
        add(False, f'Screen: {exc}', 'Run in an X11, niri, Hyprland, or sway session')
    except (OSError, sp.SubprocessError, json.JSONDecodeError, KeyError) as exc:
        add(False, f'Screen: {exc}', 'Run in a desktop session')

    if shutil.which('idevice_id'):
        try:
            ids = sp.check_output(['idevice_id', '-l']).decode().split()
            add(len(ids) == 1, f'USB-connected iOS devices: {len(ids)}',
                'Connect exactly one device and unlock it')
        except (OSError, sp.SubprocessError) as exc:
            add(False, f'idevice_id: {exc}', 'Check the state of usbmuxd')

    add(os.geteuid() != 0, 'Run as a regular user', 'Do not run as root')
    writable = os.access('/dev/uinput', os.W_OK)
    notes.append(('OK ' if writable else 'NG ') + '/dev/uinput is writable'
                 + ('' if writable else '  -> start from run.sh to add a temporary ACL (not needed for --probe)'))
    notes.append('Run the iPad Swift Playgrounds app full screen with ▶ (do not use App Preview)')

    for ok, label, hint in rows:
        print(f'{"OK " if ok else "NG "} {label}' + (f'  -> {hint}' if not ok else ''))
    for line in notes:
        print(line)
    return 0 if all(ok for ok, _, _ in rows) else EXIT_ENV


def list_outputs():
    """Print output names and positions (for the GUI and troubleshooting)."""
    for find, capture in ((niri_outputs, 'grim'), (hyprland_outputs, 'grim'),
                          (sway_outputs, 'grim'), (x11_outputs, 'maim')):
        found = find()
        if found is None:
            continue
        for entry in found:
            mark = ' (rotated)' if entry['rotated'] else ''
            print(f"{entry['name']}  {entry['width']}x{entry['height']}  "
                  f"at {entry['x']},{entry['y']}  [{capture}]{mark}")
        return 0
    raise SystemExit('Cannot capture a screen output. Run an X11, niri, Hyprland, '
                     'or sway session')


def options(argv=None):
    parser = argparse.ArgumentParser(
        description='FoxPen USB: mirror a Linux (Wayland/X11) screen to an iPad and send Apple Pencil input to a virtual pen')
    parser.add_argument('--probe', action='store_true', help='print values without creating a virtual pen')
    parser.add_argument('--check', action='store_true', help='check the environment and exit')
    parser.add_argument('--auto', action='store_true',
                        help='wait for a listener and reconnect automatically after disconnects (used by the GUI)')
    parser.add_argument('--fps', type=int, default=60,
                        help='upper limit for adaptive frame rate (1-60, default 60)')
    parser.add_argument('--gamma', type=float, default=1.0, help='pressure curve (0.2-4.0, default 1.0)')
    parser.add_argument('--quality', type=int, default=80, help='JPEG quality (1-100, default 80)')
    parser.add_argument('--scale', type=float, default=1.0,
                        help='capture scale factor (0.25-1.0, default 1.0). 0.75 reduces bandwidth and latency (X11 sends native size)')
    parser.add_argument('--output', help='output name to capture (default chooses one automatically)')
    parser.add_argument('--port', type=int, default=PORT, help='TCP port (default 49321)')
    parser.add_argument('--ack-timeout', type=float, default=4.0, help='acknowledgement timeout in seconds')
    parser.add_argument('--write-timeout', type=float, default=2.0, help='deadline to write one frame (seconds)')
    parser.add_argument('--capture-timeout', type=float, default=3.0, help='screen capture deadline (seconds)')
    parser.add_argument('--stats', action='store_true', help='show capture and acknowledgement times')
    parser.add_argument('--list-outputs', action='store_true', help='list outputs and exit')
    args = parser.parse_args(argv)
    if not 0.2 <= args.gamma <= 4:
        parser.error('gamma 0.2 to 4')
    if not 1 <= args.fps <= 60:
        parser.error('fps 1 to 60')
    if not 1 <= args.quality <= 100:
        parser.error('quality 1 to 100')
    if not 0.25 <= args.scale <= 1:
        parser.error('scale 0.25 to 1')
    for name in ('ack_timeout', 'write_timeout', 'capture_timeout'):
        if getattr(args, name) <= 0:
            parser.error(f'{name.replace("_", "-")} must be positive')
    if not 1 <= args.port <= 65535:
        parser.error('port 1 to 65535')
    return args


class UsbChannel:
    """One USB channel through usbmuxd's inetcat."""

    def __init__(self, proc):
        self.proc = proc
        self.reader = proc.stdout
        self.fd = proc.stdin.fileno()
        os.set_blocking(self.fd, False)

    def alive(self):
        return self.proc.poll() is None

    def send(self, payload, timeout):
        write_frame(self.fd, payload, timeout)

    def stop(self):
        """End reading (stop inetcat)."""
        if self.proc.poll() is None:
            self.proc.terminate()

    def close(self):
        stop_stream(self.proc)


def usb_udid():
    """Return the single USB-connected iPad."""
    try:
        ids = sp.check_output(['idevice_id', '-l']).decode().split()
    except (OSError, sp.SubprocessError) as exc:
        raise SystemExit(f'idevice_id: {exc} (check libusbmuxd and usbmuxd)')
    if len(ids) != 1:
        raise SystemExit('Connect exactly one USB iPad and unlock it')
    return ids[0]


def open_usb(udid, port):
    """Open one connection to the device's loopback listener through usbmuxd."""
    try:
        proc = sp.Popen(['inetcat', '-u', udid, str(port)],
                        stdin=sp.PIPE, stdout=sp.PIPE)
    except OSError as exc:
        raise SystemExit(f'inetcat: {exc} (check libimobiledevice)')
    return UsbChannel(proc)


def start_inhibitor():
    """When the screen sleeps, niri stops drawing and grim returns nothing. Inhibit sleep only while streaming."""
    if not shutil.which('systemd-inhibit'):
        return None
    try:
        return sp.Popen(
            ['systemd-inhibit', '--what=idle', '--who=FoxPen',
             '--why=do not sleep while sending the screen to the iPad', 'sleep', 'infinity'],
            stdout=sp.DEVNULL, stderr=sp.DEVNULL)
    except OSError:
        return None


def stop_inhibitor(proc):
    if proc is None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=2)
    except sp.TimeoutExpired:
        proc.kill()


def read_hello(channel, wait):
    """Wait for one FOX1/FOX2 code line. Return None if it is not a listener.

    FOX2 supports the "Connect" button tap authentication. FOX1 uses the
    legacy six-digit input and is kept for compatibility.
    """
    try:
        if not select.select([channel.reader], [], [], wait)[0]:
            return None
        line = channel.reader.readline(64)
    except OSError:
        return None
    if len(line) != 12 or not line[5:11].isdigit():
        return None
    if line.startswith(b'FOX1 '):
        return line[5:11].decode('ascii'), False
    if line.startswith(b'FOX2 '):
        return line[5:11].decode('ascii'), True
    return None


def scan_ports(udid, ports, wait=SCAN_WAIT):
    """Scan all given ports and return listeners that reported FOX1/FOX2 as port -> connection.

    Because every listener is asked for its code, a listener is not missed when
    both App Preview and full-screen are listening on the same iPad. A later AUTH
    tap (or the six digits entered for an older app) selects the visible one.
    """
    found = {}
    for port in ports:
        channel = open_usb(udid, port)
        hello = read_hello(channel, wait)
        if hello is None:
            channel.close()
            continue
        code, tap = hello
        found[port] = {'port': port, 'channel': channel, 'code': code, 'tap': tap}
    return found


def emit_code(candidates, retry=False):
    """Notify the GUI that authentication is pending. The code itself is not exposed in the event."""
    need_code = any(not candidate['tap'] for candidate in candidates.values())
    tap_ready = any(candidate['tap'] for candidate in candidates.values())
    event('code', value='', count=len(candidates),
          ports=sorted(candidates), retry=bool(retry),
          need_code=need_code, tap_ready=tap_ready)


def await_code(args, candidates):
    """Wait for the iPad screen's "Connect" tap (or six-digit input from an older app).

    While waiting, keep looking for new listeners on ports not opened yet. If App
    Preview starts a listener first and the full-screen port appears later, that
    port is added to the candidates.
    """
    emit_code(candidates)
    if sys.stdout.isatty():
        sys.stdout.write('Tap "Connect" on the iPad screen (or enter the six digits for an older app) > ')
        sys.stdout.flush()
    stdin_open = True
    while True:
        removed = False
        for port, candidate in list(candidates.items()):
            if not candidate['channel'].alive():
                candidate['channel'].close()
                del candidates[port]
                removed = True
        if not candidates:
            return None
        if removed:
            emit_code(candidates)

        readers = [candidates[port]['channel'].reader for port in sorted(candidates)]
        if stdin_open:
            readers.append(sys.stdin)
        try:
            ready = select.select(readers, [], [], SCAN_INTERVAL)[0]
        except (OSError, ValueError):
            return None
        if stdin_open and sys.stdin in ready:
            line = sys.stdin.readline()
            if not line:
                if any(candidate['tap'] for candidate in candidates.values()):
                    stdin_open = False
                else:
                    raise SystemExit('No code was entered')
            else:
                code = line.strip()
                if code:
                    # Six-digit input is only for the legacy app (FOX1).
                    # The new app (FOX2) always requires the AUTH tap.
                    match = next((candidate for candidate in candidates.values()
                                  if not candidate['tap'] and candidate['code'] == code), None)
                    if match is not None:
                        return match
                    if not args.auto:
                        raise SystemExit('The code does not match')
                    emit_code(candidates, retry=True)
                    if sys.stdout.isatty():
                        sys.stdout.write('Incorrect code. Enter the code shown on the iPad screen > ')
                        sys.stdout.flush()
        for candidate in list(candidates.values()):
            reader = candidate['channel'].reader
            if reader not in ready:
                continue
            try:
                line = reader.readline(64)
            except OSError:
                line = b''
            if candidate['tap'] and line.startswith(b'AUTH ') \
                    and line[5:].strip() == candidate['code'].encode():
                return candidate
            if not line or not line.startswith(b'AUTH '):
                candidate['channel'].close()
                del candidates[candidate['port']]
                removed = True
            else:
                # AUTH with a mismatched code. Do not use this connection.
                candidate['channel'].close()
                del candidates[candidate['port']]
                removed = True
        if not candidates:
            return None
        if removed:
            emit_code(candidates)

        # While waiting, another FoxPen (for example, full-screen) may start a
        # listener with a new code. Only check ports not opened yet.
        try:
            current = usb_udid()
        except SystemExit:
            for candidate in candidates.values():
                candidate['channel'].close()
            return None
        open_ports = [args.port + offset for offset in range(SCAN_PORTS)
                      if args.port + offset not in candidates]
        if open_ports:
            added = scan_ports(current, open_ports, PROBE_WAIT)
            if added:
                candidates.update(added)
                emit_code(candidates)


def refresh_capture_output(output, args):
    """On capture failure, re-read the output and resolution. If that fails, use the original setting."""
    try:
        return monitor(args.output)
    except SystemExit:
        return output


def stream(channel, link, output, args, stats):
    """Send one frame after each acknowledgement, and return with the stop reason in link.

    The target fps is determined automatically from measured capture and ACK times.
    Frames slower than the target are not delayed, so the actual frame rate is variable.
    """
    pacer = AdaptiveFrameRate(args.fps)
    try:
        while not link.stop.is_set():
            if not channel.alive():
                link.fail('peer')
                return
            link.ready.clear()
            attempts = 0
            while True:
                started = time.monotonic()
                try:
                    data = sp.check_output(
                        capture_command(output, args), timeout=args.capture_timeout)
                    payload = frame(data, getattr(link, 'frame_flags', 0))
                except (sp.TimeoutExpired, sp.CalledProcessError, OSError, ValueError):
                    attempts += 1
                    if attempts > CAPTURE_RETRIES:
                        link.fail('capture')
                        return
                    if attempts == 1:
                        refreshed = refresh_capture_output(output, args)
                        if refreshed is not output:
                            output = refreshed
                            link.screen = output
                    if link.stop.wait(CAPTURE_RETRY_WAIT):
                        return
                    continue
                break
            if link.stop.is_set():
                return
            capture_s = time.monotonic() - started
            stats.frame_sent(capture_s)
            sent_at = time.monotonic()
            try:
                channel.send(payload, args.write_timeout)
            except TimeoutError:
                link.fail('write')
                return
            except OSError:
                link.fail('peer')
                return
            if not link.ready.wait(args.ack_timeout):
                if link.stop.is_set():
                    return
                if not channel.alive():
                    link.fail('peer')
                else:
                    link.fail('ack')
                return
            ack_s = time.monotonic() - sent_at
            stats.ack_received(ack_s)
            if link.stop.is_set():
                return
            target = pacer.observe(capture_s, ack_s)
            if args.stats and stats.due():
                print(stats.report(), flush=True)
            budget = 1 / target - (time.monotonic() - started)
            if budget > 0 and link.stop.wait(budget):
                return
    except KeyboardInterrupt:
        link.fail('user')


def stop_stream(proc):
    """Stop inetcat and close the pipes. Do not fail if it already exited."""
    proc.terminate()
    try:
        proc.wait(timeout=2)
    except sp.TimeoutExpired:
        proc.kill()
        try:
            proc.wait(timeout=2)
        except sp.TimeoutExpired:
            pass
    for pipe in (proc.stdin, proc.stdout):
        try:
            if pipe is not None:
                pipe.close()
        except (OSError, ValueError):
            pass


def run(argv=None):
    args = options(argv)
    if args.check:
        return check(args)
    if args.list_outputs:
        return list_outputs()
    if os.geteuid() == 0:
        raise SystemExit('Run as desktop user')
    chosen = monitor(args.output)
    if chosen['capture'] == 'maim' and args.scale != 1:
        print('X11 (maim) cannot use --scale, so frames are sent at native size', file=sys.stderr)
    stats = Stats()
    ports = [args.port + offset for offset in range(SCAN_PORTS)]
    reason = 'user'
    last_wait = None
    pointer = None

    def note_wait(kind, message):
        nonlocal last_wait
        key = (kind, message)
        if key != last_wait:
            event('waiting', reason=kind, message=message)
            last_wait = key

    with ExitStack() as stack:
        if args.probe:
            ui = None
            keyboard_ui = None
            touch_ui = None
        else:
            try:
                ui = tablet()
            except ImportError:
                raise SystemExit('python-evdev is missing (install python3-evdev for your distribution)')
            stack.callback(ui.close)
            try:
                keyboard_ui = keyboard()
                stack.callback(keyboard_ui.close)
            except (ImportError, OSError) as exc:
                keyboard_ui = None
                print(f'Cannot create the virtual keyboard. Two- and three-finger tap gestures are disabled: {exc}',
                      file=sys.stderr)
            try:
                touch_ui = touchscreen()
                stack.callback(touch_ui.close)
            except (ImportError, OSError) as exc:
                touch_ui = None
                print(f'Cannot create the virtual touchscreen. PC gesture mode is disabled: {exc}',
                      file=sys.stderr)
            if touch_ui is not None:
                try:
                    mouse_ui = mouse()
                    stack.callback(mouse_ui.close)
                    pointer = PointerNudger(mouse_ui)
                except (ImportError, OSError) as exc:
                    print(f'Cannot create the virtual mouse. Canvas gestures may stop after using Apple Pencil in Krita: {exc}',
                          file=sys.stderr)
        while True:
            try:
                udid = usb_udid()
            except SystemExit as exc:
                if not args.auto:
                    raise
                note_wait('device', str(exc))
                time.sleep(RETRY_WAIT)
                continue
            found = scan_ports(udid, ports, SCAN_WAIT)
            if not found:
                message = (f"No listener on ports {ports[0]}-{ports[-1]}. In the iPad's Swift Playgrounds, "
                           'press ▶ to run FoxPen full screen and check that "Waiting for USB" is shown')
                if not args.auto:
                    raise SystemExit(message)
                note_wait('app', message)
                time.sleep(RETRY_WAIT)
                continue
            last_wait = None
            try:
                with ExitStack() as phase:
                    phase.callback(stop_inhibitor, start_inhibitor())
                    candidate = await_code(args, found)
                    if candidate is None:
                        if not args.auto:
                            raise SystemExit('The listener disappeared')
                        continue
                    for port, item in found.items():
                        if item is not candidate:
                            item['channel'].close()
                    channel = candidate['channel']
                    link = Link(channel.reader, ui, args.gamma, screen=chosen,
                                keyboard=keyboard_ui, touchscreen=touch_ui,
                                on_touch_start=pointer.schedule if pointer is not None else None).start()
                    route = 'USB'
                    print(f'Streaming {chosen["name"]} {chosen["width"]}x{chosen["height"]}'
                          f' ({route} / mirror / {chosen["capture"]} / port {candidate["port"]})'
                          '  Press Ctrl+C to stop'
                          + (' (probe: no virtual pen)' if args.probe else ''))
                    event('streaming', output=chosen['name'],
                          width=chosen['width'], height=chosen['height'],
                          route=route, capture=chosen['capture'], port=candidate['port'])
                    stats.restart_window()
                    stream(channel, link, chosen, args, stats)
                    if link.reason is None:
                        link.fail('user')
                    channel.stop()
                    link.join(2)
                    reason = link.reason or 'user'
                    channel.close()
            finally:
                for item in found.values():
                    item['channel'].close()
            if reason == 'user':
                break
            if not args.auto or reason not in RETRY_REASONS:
                break
            note_wait('link', f'{REASONS.get(reason, reason)}. Reconnecting automatically...')
            time.sleep(0.5)
    event('stop', reason=reason, message=REASONS.get(reason, reason))
    if args.stats:
        print(stats.summary())
    if reason != 'user':
        print(f'Stopped: {REASONS.get(reason, reason)}', file=sys.stderr)
        return EXIT_LINK
    print('Stopped')
    return 0


def interrupt(signum, frame):
    """Handle SIGTERM through the same path as Ctrl+C."""
    raise KeyboardInterrupt


def main():
    signal.signal(signal.SIGTERM, interrupt)
    try:
        return run()
    except KeyboardInterrupt:
        return 0
    except BrokenPipeError:
        return 0


if __name__ == '__main__':
    sys.exit(main())
