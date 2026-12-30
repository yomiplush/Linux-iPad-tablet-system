"""Unit tests for foxpen.py. All pass without hardware or a USB connection."""
import contextlib
import io
import json
import os
import threading
import time
import sys
import types
import unittest
from unittest.mock import call, patch

import foxpen as f

JPEG = bytes.fromhex('ffd80102ffd9')

TOUCH_CODES = types.SimpleNamespace(
    EV_KEY=1, EV_ABS=3, BTN_TOUCH=330,
    ABS_X=0, ABS_Y=1, ABS_MT_SLOT=47, ABS_MT_TRACKING_ID=57,
    ABS_MT_TOUCH_MAJOR=48, ABS_MT_POSITION_X=53, ABS_MT_POSITION_Y=54,
    BUS_USB=3, INPUT_PROP_DIRECT=1)

PEN_CODES = types.SimpleNamespace(
    EV_KEY=1, EV_ABS=3, BTN_TOUCH=330, BTN_TOOL_PEN=320,
    ABS_X=0, ABS_Y=1, ABS_PRESSURE=24)

MOUSE_CODES = types.SimpleNamespace(
    EV_KEY=1, EV_REL=2, BTN_LEFT=272, REL_X=0, REL_Y=1, BUS_USB=3)

KEYBOARD_CODES = types.SimpleNamespace(
    EV_KEY=1, BUS_USB=3, KEY_LEFTCTRL=29, KEY_LEFTSHIFT=42, KEY_LEFTALT=56,
    KEY_Z=44, KEY_X=45, KEY_B=48, KEY_7=8, KEY_8=9, KEY_9=10, KEY_L=38,
    KEY_T=20)


class FakeTouchUI:
    def __init__(self):
        self.events = []
        self.syns = 0
        self.closed = False

    def write(self, kind, code, value):
        self.events.append((kind, code, value))

    def syn(self):
        self.syns += 1

    def close(self):
        self.closed = True


class FakeFrameUI:
    def __init__(self):
        self.frames = []
        self.current = []

    def write(self, kind, code, value):
        self.current.append((kind, code, value))

    def syn(self):
        self.frames.append(self.current)
        self.current = []


class RecordingFrameUI(FakeFrameUI):
    def __init__(self):
        super().__init__()
        self.done = threading.Event()

    def syn(self):
        super().syn()
        if len(self.frames) >= 2:
            self.done.set()


class FakeGestureDevice:
    def __init__(self):
        self.updates = []
        self.clears = 0

    def update(self, contacts):
        self.updates.append(contacts)

    def clear(self):
        self.clears += 1


class SampleTests(unittest.TestCase):
    def test_pressure(self):
        self.assertEqual(f.sample(b'P 0 1 .5 1', 1), (0, 32767, 2048, 1))
        self.assertEqual(f.sample(b'P .5 .5 1 0', 1), (16384, 16384, 0, 0))
        self.assertEqual(f.sample(b'P 1 1 1 1', 1)[2], 4095)

    def test_gamma(self):
        self.assertGreater(f.sample(b'P 0 0 .5 1', .7)[2], 2048)
        self.assertEqual(f.sample(b'P 0 0 0 1', 1)[2], 1, 'Reports the minimum value 1 while touching')
        self.assertEqual(f.sample(b'P 0 0 0 0', 1)[2], 0, 'Reports 0 after release')

    def test_invalid(self):
        for data in (b'P nan 0 0 1', b'P 1 0 1.1 1', b'P 0 -1 1 0', b'P 0 0 1 2', b'X',
                     b'P 0 0 0 1 9', b'\n'):
            with self.assertRaises(ValueError, msg=data):
                f.sample(data, 1)


class FrameTests(unittest.TestCase):
    def test_header(self):
        self.assertEqual(f.frame(JPEG), bytes.fromhex('00000006') + JPEG)

    def test_feature_flag(self):
        self.assertEqual(f.frame(JPEG, f.FRAME_FLAG_TOUCH),
                         bytes.fromhex('01000006') + JPEG)

    def test_krita_feature_flag(self):
        self.assertEqual(f.frame(JPEG, f.FRAME_FLAG_KRITA),
                         bytes.fromhex('02000006') + JPEG)
        self.assertEqual(f.frame(JPEG, f.FRAME_FLAG_TOUCH | f.FRAME_FLAG_KRITA),
                         bytes.fromhex('03000006') + JPEG)

    def test_rejects(self):
        for data in (b'', b'\xff\xd8', b'\xff\xd8abc', b'\xff\xd8' + b'x' * f.MAX_FRAME + b'\xff\xd9'):
            with self.assertRaises(ValueError):
                f.frame(data)


class TouchSnapshotTests(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(f.touch_snapshot(b'T 0\n'), [])

    def test_contacts(self):
        self.assertEqual(
            f.touch_snapshot(b'T 2 1 0.75 0.5 0 0.25 0.125\n'),
            [(1, 0.75, 0.5), (0, 0.25, 0.125)])

    def test_invalid(self):
        invalid = [
            b'T\n', b'X 0\n', b'T x\n', b'T -1\n', b'T 6 0 0 0 1 0 0 2 0 0 3 0 0 4 0 0 5 0 0\n',
            b'T 2 0 .5\n', b'T 2 0 .5 .5 0 .5 .5\n', b'T 2 0 .5 .5 0 .5 .5 9\n',
            b'T 2 0 .5 .5 5 .5 .5\n',
            b'T 1 0 1.1 .5\n', b'T 1 0 .5 -0.1\n', b'T 1 0 nan .5\n', b'T 1 0 .5 inf\n',
            b'T 1 x .5 .5\n', b'T 1 0 y .5\n',
        ]
        for data in invalid:
            with self.subTest(data=data), self.assertRaises(ValueError):
                f.touch_snapshot(data)


class WriteTests(unittest.TestCase):
    def setUp(self):
        self.read_fd, self.write_fd = os.pipe()
        os.set_blocking(self.write_fd, False)

    def tearDown(self):
        os.close(self.read_fd)
        os.close(self.write_fd)

    def test_success(self):
        payload = b'hello foxpen'
        received = []
        reader = threading.Thread(target=lambda: received.append(os.read(self.read_fd, len(payload))))
        reader.start()
        f.write_frame(self.write_fd, payload, 1.0)
        reader.join(2)
        self.assertEqual(received, [payload])

    def test_timeout(self):
        started = time.monotonic()
        with self.assertRaises(TimeoutError):
            f.write_frame(self.write_fd, b'x' * (4 << 20), 0.2)
        self.assertLess(time.monotonic() - started, 2.0, 'Does not return after the deadline')


class TouchscreenTests(unittest.TestCase):
    def setUp(self):
        self.ui = FakeTouchUI()
        self.screen = f.VirtualTouchscreen(self.ui, TOUCH_CODES)

    def test_contacts_and_moves(self):
        self.screen.update([(1, .75, .5), (0, .25, .5)])
        self.assertEqual(self.ui.events, [
            (TOUCH_CODES.EV_KEY, TOUCH_CODES.BTN_TOUCH, 1),
            (TOUCH_CODES.EV_ABS, TOUCH_CODES.ABS_MT_SLOT, 0),
            (TOUCH_CODES.EV_ABS, TOUCH_CODES.ABS_MT_TRACKING_ID, 1),
            (TOUCH_CODES.EV_ABS, TOUCH_CODES.ABS_MT_TOUCH_MAJOR, 10),
            (TOUCH_CODES.EV_ABS, TOUCH_CODES.ABS_MT_POSITION_X, 8192),
            (TOUCH_CODES.EV_ABS, TOUCH_CODES.ABS_MT_POSITION_Y, 16384),
            (TOUCH_CODES.EV_ABS, TOUCH_CODES.ABS_MT_SLOT, 1),
            (TOUCH_CODES.EV_ABS, TOUCH_CODES.ABS_MT_TRACKING_ID, 2),
            (TOUCH_CODES.EV_ABS, TOUCH_CODES.ABS_MT_TOUCH_MAJOR, 10),
            (TOUCH_CODES.EV_ABS, TOUCH_CODES.ABS_MT_POSITION_X, 24575),
            (TOUCH_CODES.EV_ABS, TOUCH_CODES.ABS_MT_POSITION_Y, 16384),
            (TOUCH_CODES.EV_ABS, TOUCH_CODES.ABS_X, 8192),
            (TOUCH_CODES.EV_ABS, TOUCH_CODES.ABS_Y, 16384),
        ])
        self.ui.events.clear()
        self.screen.update([(0, .3, .4)])
        self.assertEqual(self.ui.events, [
            (TOUCH_CODES.EV_ABS, TOUCH_CODES.ABS_MT_SLOT, 1),
            (TOUCH_CODES.EV_ABS, TOUCH_CODES.ABS_MT_TRACKING_ID, -1),
            (TOUCH_CODES.EV_ABS, TOUCH_CODES.ABS_MT_SLOT, 0),
            (TOUCH_CODES.EV_ABS, TOUCH_CODES.ABS_MT_POSITION_X, 9830),
            (TOUCH_CODES.EV_ABS, TOUCH_CODES.ABS_MT_POSITION_Y, 13107),
            (TOUCH_CODES.EV_ABS, TOUCH_CODES.ABS_X, 9830),
            (TOUCH_CODES.EV_ABS, TOUCH_CODES.ABS_Y, 13107),
        ])
        self.ui.events.clear()
        self.screen.update([])
        self.assertEqual(self.ui.events, [
            (TOUCH_CODES.EV_ABS, TOUCH_CODES.ABS_MT_SLOT, 0),
            (TOUCH_CODES.EV_ABS, TOUCH_CODES.ABS_MT_TRACKING_ID, -1),
            (TOUCH_CODES.EV_KEY, TOUCH_CODES.BTN_TOUCH, 0),
        ])
        self.assertEqual(self.ui.syns, 3)

    def test_empty_snapshot_does_nothing(self):
        self.screen.update([])
        self.assertEqual(self.ui.events, [])
        self.assertEqual(self.ui.syns, 0)

    def test_close_releases_and_closes(self):
        self.screen.update([(0, .5, .5)])
        self.ui.events.clear()
        self.screen.close()
        self.assertEqual(self.ui.events, [
            (TOUCH_CODES.EV_ABS, TOUCH_CODES.ABS_MT_SLOT, 0),
            (TOUCH_CODES.EV_ABS, TOUCH_CODES.ABS_MT_TRACKING_ID, -1),
            (TOUCH_CODES.EV_KEY, TOUCH_CODES.BTN_TOUCH, 0),
        ])
        self.assertTrue(self.ui.closed)

    def test_device_is_direct_multitouch(self):
        calls = []

        class FakeUInput:
            def __init__(self, events, **kwargs):
                calls.append((events, kwargs))
                self.closed = False

            def close(self):
                self.closed = True

        fake = types.ModuleType('evdev')
        fake.UInput = FakeUInput
        fake.AbsInfo = lambda *args: args
        fake.ecodes = TOUCH_CODES
        with patch.dict(sys.modules, {'evdev': fake}):
            device = f.touchscreen()
        self.assertIsInstance(device, f.VirtualTouchscreen)
        events, kwargs = calls[0]
        self.assertEqual(kwargs['name'], 'FoxPen USB Touchscreen')
        self.assertEqual(kwargs['input_props'], [TOUCH_CODES.INPUT_PROP_DIRECT])
        self.assertIn(TOUCH_CODES.BTN_TOUCH, events[TOUCH_CODES.EV_KEY])
        axes = {code for code, _ in events[TOUCH_CODES.EV_ABS]}
        for code in (TOUCH_CODES.ABS_MT_SLOT, TOUCH_CODES.ABS_MT_TRACKING_ID,
                     TOUCH_CODES.ABS_MT_POSITION_X, TOUCH_CODES.ABS_MT_POSITION_Y):
            self.assertIn(code, axes)


class MouseTests(unittest.TestCase):
    def test_device_is_a_virtual_mouse(self):
        calls = []

        class FakeUInput:
            def __init__(self, events, **kwargs):
                calls.append((events, kwargs))

        fake = types.ModuleType('evdev')
        fake.UInput = FakeUInput
        fake.ecodes = MOUSE_CODES
        with patch.dict(sys.modules, {'evdev': fake}):
            f.mouse()

        events, kwargs = calls[0]
        self.assertEqual(kwargs['name'], 'FoxPen USB Mouse')
        self.assertEqual(kwargs['bustype'], MOUSE_CODES.BUS_USB)
        self.assertEqual(events[MOUSE_CODES.EV_KEY], [MOUSE_CODES.BTN_LEFT])
        self.assertEqual(events[MOUSE_CODES.EV_REL],
                         [MOUSE_CODES.REL_X, MOUSE_CODES.REL_Y])

    def test_nudge_moves_and_restores_the_pointer(self):
        ui = FakeFrameUI()
        nudger = f.PointerNudger(ui, events=MOUSE_CODES, restore_delay=0)
        nudger.nudge()

        self.assertEqual(ui.frames, [
            [(MOUSE_CODES.EV_REL, MOUSE_CODES.REL_X, 1),
             (MOUSE_CODES.EV_REL, MOUSE_CODES.REL_Y, 1)],
            [(MOUSE_CODES.EV_REL, MOUSE_CODES.REL_X, -1),
             (MOUSE_CODES.EV_REL, MOUSE_CODES.REL_Y, -1)],
        ])

    def test_schedule_runs_the_nudge(self):
        ui = RecordingFrameUI()
        nudger = f.PointerNudger(ui, events=MOUSE_CODES, delay=0.01,
                                 restore_delay=0)
        nudger.schedule()

        self.assertTrue(ui.done.wait(1.0), 'The scheduled nudge did not run')
        self.assertEqual(ui.frames, [
            [(MOUSE_CODES.EV_REL, MOUSE_CODES.REL_X, 1),
             (MOUSE_CODES.EV_REL, MOUSE_CODES.REL_Y, 1)],
            [(MOUSE_CODES.EV_REL, MOUSE_CODES.REL_X, -1),
             (MOUSE_CODES.EV_REL, MOUSE_CODES.REL_Y, -1)],
        ])


class KeyboardTests(unittest.TestCase):
    def test_device_supports_krita_shortcut_keys(self):
        calls = []

        class FakeUInput:
            def __init__(self, events, **kwargs):
                calls.append((events, kwargs))

        fake = types.ModuleType('evdev')
        fake.UInput = FakeUInput
        fake.ecodes = KEYBOARD_CODES
        with patch.dict(sys.modules, {'evdev': fake}):
            f.keyboard()

        events, kwargs = calls[0]
        self.assertEqual(kwargs['name'], 'FoxPen USB Keyboard')
        self.assertEqual(kwargs['bustype'], KEYBOARD_CODES.BUS_USB)
        keys = events[KEYBOARD_CODES.EV_KEY]
        for name in ('KEY_LEFTCTRL', 'KEY_LEFTSHIFT', 'KEY_LEFTALT',
                     'KEY_Z', 'KEY_B', 'KEY_X', 'KEY_7', 'KEY_8', 'KEY_9',
                     'KEY_L', 'KEY_T'):
            self.assertIn(getattr(KEYBOARD_CODES, name), keys)


class EmitTests(unittest.TestCase):
    def test_pen_lift_releases_tip_before_leaving_proximity(self):
        fake = types.ModuleType('evdev')
        fake.ecodes = PEN_CODES
        ui = FakeFrameUI()

        with patch.dict(sys.modules, {'evdev': fake}):
            f.emit(ui, (100, 200, 2000, 1))
            ui.frames.clear()
            f.emit(ui, (110, 210, 0, 0))

        self.assertEqual(len(ui.frames), 2,
                         'Lift must release the tip and leave proximity in separate frames')
        release, leave = ui.frames
        self.assertIn((PEN_CODES.EV_KEY, PEN_CODES.BTN_TOUCH, 0), release)
        self.assertIn((PEN_CODES.EV_ABS, PEN_CODES.ABS_PRESSURE, 0), release)
        self.assertNotIn((PEN_CODES.EV_KEY, PEN_CODES.BTN_TOOL_PEN, 0), release)
        self.assertEqual(leave, [(PEN_CODES.EV_KEY, PEN_CODES.BTN_TOOL_PEN, 0)])


class LinkTests(unittest.TestCase):
    def test_ack_and_lift(self):
        link = f.Link(io.BytesIO(b'OK\nP 1 0 1 1\nP .5 .5 0 0\n'), 'ui', 1)
        with patch.object(f, 'emit') as emit:
            link.serve()
        self.assertEqual(emit.call_args_list, [
            call('ui', (32767, 0, 4095, 1)),
            call('ui', (16384, 16384, 0, 0)),
            call('ui', (16384, 16384, 0, 0)),
        ], 'The final event pair always releases the pen')
        self.assertEqual(link.reason, 'eof')
        self.assertTrue(link.stop.is_set())

    def test_ack_callback(self):
        acked = []
        f.Link(io.BytesIO(b'OK\n'), None, 1, on_ack=lambda: acked.append(1)).serve()
        self.assertEqual(acked, [1])

    def test_touch_snapshots_forwarded(self):
        device = FakeGestureDevice()
        link = f.Link(io.BytesIO(
            b'T 2 0 .25 .5 1 .75 .5\n'
            b'T 0\n'), None, 1, touchscreen=device)
        link.serve()
        self.assertEqual(device.updates, [
            [(0, 0.25, 0.5), (1, 0.75, 0.5)],
            [],
        ])
        self.assertEqual(device.clears, 1)
        self.assertEqual(link.reason, 'eof')

    def test_touch_start_restores_pointer_focus_once_per_gesture(self):
        starts = []
        device = FakeGestureDevice()
        link = f.Link(io.BytesIO(
            b'T 2 0 .25 .5 1 .75 .5\n'
            b'T 2 0 .26 .5 1 .76 .5\n'
            b'T 0\n'
            b'T 2 0 .25 .5 1 .75 .5\n'
            b'T 0\n'), None, 1, touchscreen=device,
            on_touch_start=lambda: starts.append(1))
        link.serve()
        self.assertEqual(starts, [1, 1])

    def test_invalid_touch_snapshot_rejected(self):
        device = FakeGestureDevice()
        link = f.Link(io.BytesIO(b'T 2 0 .5 .5 0 .5 1.1\n'), None, 1,
                      touchscreen=device)
        link.serve()
        self.assertEqual(link.reason, 'packet')
        self.assertEqual(device.clears, 1)

    def test_touch_ignored_without_device(self):
        link = f.Link(io.BytesIO(b'T 2 0 .5 .5 1 .5 .5\n'), None, 1)
        link.serve()
        self.assertEqual(link.reason, 'eof')

    def test_frame_feature_flag_matches_device(self):
        self.assertEqual(f.Link(io.BytesIO(b''), None, 1).frame_flags, 0)
        self.assertEqual(
            f.Link(io.BytesIO(b''), None, 1, keyboard='keys').frame_flags, 0)
        self.assertEqual(
            f.Link(io.BytesIO(b''), None, 1,
                   touchscreen=FakeGestureDevice()).frame_flags,
            f.FRAME_FLAG_TOUCH)
        self.assertEqual(
            f.Link(io.BytesIO(b''), None, 1, keyboard='keys',
                   touchscreen=FakeGestureDevice()).frame_flags,
            f.FRAME_FLAG_TOUCH)
        self.assertEqual(
            f.Link(io.BytesIO(b''), None, 1, keyboard='keys',
                   touchscreen=FakeGestureDevice(),
                   on_touch_start=lambda: None).frame_flags,
            f.FRAME_FLAG_TOUCH | f.FRAME_FLAG_KRITA | 0x04)

    def test_packet_rejected(self):
        link = f.Link(io.BytesIO(b'P 0 0 0 1\nZ 1 2 3 4\n'), 'ui', 1)
        with patch.object(f, 'emit'):
            link.serve()
        self.assertEqual(link.reason, 'packet')

    def test_long_line_rejected(self):
        link = f.Link(io.BytesIO(b'P 0 0 0 1' + b' ' * 200), 'ui', 1)
        with patch.object(f, 'emit'):
            link.serve()
        self.assertEqual(link.reason, 'packet')

    def test_probe_prints(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            f.Link(io.BytesIO(b'P .5 .5 .5 1\n'), None, 1).serve()
        self.assertEqual(out.getvalue(), '16384 16384 2048 1\n')

    def test_fail_keeps_first_reason(self):
        link = f.Link(io.BytesIO(b''), None, 1)
        link.fail('ack')
        link.fail('user')
        self.assertEqual(link.reason, 'ack')

    def test_shortcut_actions(self):
        link = f.Link(io.BytesIO(b'K undo\nK redo\n'), 'ui', 1, keyboard='keys')
        with patch.object(f, 'press_keys') as press, patch.object(f, 'emit'):
            link.serve()
        self.assertEqual(press.call_args_list, [
            call('keys', ('KEY_LEFTCTRL', 'KEY_Z')),
            call('keys', ('KEY_LEFTCTRL', 'KEY_LEFTSHIFT', 'KEY_Z')),
        ])
        self.assertEqual(link.reason, 'eof')

    def test_shortcut_without_keyboard_is_ignored(self):
        link = f.Link(io.BytesIO(b'K undo\n'), None, 1)
        with patch.object(f, 'press_keys') as press:
            link.serve()
        press.assert_not_called()
        self.assertEqual(link.reason, 'eof')

    def test_unknown_shortcut_is_rejected(self):
        link = f.Link(io.BytesIO(b'K delete\n'), 'ui', 1, keyboard='keys')
        with patch.object(f, 'press_keys'), patch.object(f, 'emit'):
            link.serve()
        self.assertEqual(link.reason, 'packet')


class KritaLinkTests(unittest.TestCase):
    def setUp(self):
        self.device = FakeGestureDevice()
        self.starts = []
        self.on_touch_start = lambda: self.starts.append(1)

    def make_link(self, payload, keyboard='keys', touchscreen=True, pointer=True):
        return f.Link(
            io.BytesIO(payload), None, 1, keyboard=keyboard,
            touchscreen=self.device if touchscreen else None,
            on_touch_start=self.on_touch_start if pointer else None)

    def fake_evdev(self):
        fake = types.ModuleType('evdev')
        fake.ecodes = KEYBOARD_CODES
        return patch.dict(sys.modules, {'evdev': fake})

    def test_brush_and_eraser_sequences(self):
        link = self.make_link(
            b'A brush\n'
            b'A eraser\n')
        with patch.object(f, 'press_keys') as press, \
                patch.object(f.time, 'sleep') as sleep:
            link.serve()
        self.assertEqual(press.call_args_list, [
            call('keys', ('KEY_B',)),
            call('keys', ('KEY_X',)),
            call('keys', ('KEY_X',)),
            call('keys', ('KEY_LEFTCTRL', 'KEY_LEFTALT', 'KEY_8')),
            call('keys', ('KEY_B',)),
            call('keys', ('KEY_X',)),
            call('keys', ('KEY_X',)),
            call('keys', ('KEY_LEFTCTRL', 'KEY_LEFTALT', 'KEY_7')),
        ])
        self.assertEqual(sleep.call_args_list,
                         [call(f.KRITA_SEQUENCE_DELAY)] * 6)
        self.assertEqual(link.reason, 'eof')

    def test_smudge_and_liquify_sequences(self):
        link = self.make_link(b'A smudge\nA liquify\n')
        with patch.object(f, 'press_keys') as press, \
                patch.object(f.time, 'sleep') as sleep:
            link.serve()
        self.assertEqual(press.call_args_list, [
            call('keys', ('KEY_B',)),
            call('keys', ('KEY_X',)),
            call('keys', ('KEY_X',)),
            call('keys', ('KEY_LEFTCTRL', 'KEY_LEFTALT', 'KEY_9')),
            call('keys', ('KEY_LEFTCTRL', 'KEY_LEFTALT', 'KEY_LEFTSHIFT', 'KEY_L')),
        ])
        self.assertEqual(sleep.call_args_list,
                         [call(f.KRITA_SEQUENCE_DELAY)] * 3)
        self.assertEqual(link.reason, 'eof')

    def test_transform_sequence(self):
        link = self.make_link(b'A transform\n')
        with patch.object(f, 'press_keys') as press:
            link.serve()
        press.assert_called_once_with('keys', ('KEY_LEFTCTRL', 'KEY_T'))
        self.assertEqual(link.reason, 'eof')

    def test_shift_holds_and_releases_keyboard_shift(self):
        keyboard = FakeFrameUI()
        link = self.make_link(
            b'A shift_down\nA shift_down\nA shift_up\nA shift_up\n',
            keyboard=keyboard)
        with self.fake_evdev(), patch.object(f.time, 'sleep'):
            link.serve()
        self.assertEqual(keyboard.frames, [
            [(KEYBOARD_CODES.EV_KEY, KEYBOARD_CODES.KEY_LEFTSHIFT, 1)],
            [(KEYBOARD_CODES.EV_KEY, KEYBOARD_CODES.KEY_LEFTSHIFT, 0)],
        ])
        self.assertEqual(link.reason, 'eof')

    def test_shift_is_released_and_restored_for_transform(self):
        keyboard = FakeFrameUI()
        link = self.make_link(b'A shift_down\nA transform\nA shift_up\n',
                              keyboard=keyboard)
        with self.fake_evdev(), patch.object(f.time, 'sleep'):
            link.serve()
        self.assertEqual(keyboard.frames, [
            [(KEYBOARD_CODES.EV_KEY, KEYBOARD_CODES.KEY_LEFTSHIFT, 1)],
            [(KEYBOARD_CODES.EV_KEY, KEYBOARD_CODES.KEY_LEFTSHIFT, 0)],
            [(KEYBOARD_CODES.EV_KEY, KEYBOARD_CODES.KEY_LEFTCTRL, 1),
             (KEYBOARD_CODES.EV_KEY, KEYBOARD_CODES.KEY_T, 1)],
            [(KEYBOARD_CODES.EV_KEY, KEYBOARD_CODES.KEY_T, 0),
             (KEYBOARD_CODES.EV_KEY, KEYBOARD_CODES.KEY_LEFTCTRL, 0)],
            [(KEYBOARD_CODES.EV_KEY, KEYBOARD_CODES.KEY_LEFTSHIFT, 1)],
            [(KEYBOARD_CODES.EV_KEY, KEYBOARD_CODES.KEY_LEFTSHIFT, 0)],
        ])
        self.assertEqual(link.reason, 'eof')

    def test_shift_is_released_and_restored_for_undo(self):
        keyboard = FakeFrameUI()
        link = self.make_link(b'A shift_down\nK undo\nA shift_up\n',
                              keyboard=keyboard)
        with self.fake_evdev(), patch.object(f.time, 'sleep'):
            link.serve()
        self.assertEqual(keyboard.frames, [
            [(KEYBOARD_CODES.EV_KEY, KEYBOARD_CODES.KEY_LEFTSHIFT, 1)],
            [(KEYBOARD_CODES.EV_KEY, KEYBOARD_CODES.KEY_LEFTSHIFT, 0)],
            [(KEYBOARD_CODES.EV_KEY, KEYBOARD_CODES.KEY_LEFTCTRL, 1),
             (KEYBOARD_CODES.EV_KEY, KEYBOARD_CODES.KEY_Z, 1)],
            [(KEYBOARD_CODES.EV_KEY, KEYBOARD_CODES.KEY_Z, 0),
             (KEYBOARD_CODES.EV_KEY, KEYBOARD_CODES.KEY_LEFTCTRL, 0)],
            [(KEYBOARD_CODES.EV_KEY, KEYBOARD_CODES.KEY_LEFTSHIFT, 1)],
            [(KEYBOARD_CODES.EV_KEY, KEYBOARD_CODES.KEY_LEFTSHIFT, 0)],
        ])
        self.assertEqual(link.reason, 'eof')

    def test_shift_is_released_when_link_closes(self):
        keyboard = FakeFrameUI()
        link = self.make_link(b'A shift_down\n', keyboard=keyboard)
        with self.fake_evdev(), patch.object(f.time, 'sleep'):
            link.serve()
        self.assertEqual(keyboard.frames, [
            [(KEYBOARD_CODES.EV_KEY, KEYBOARD_CODES.KEY_LEFTSHIFT, 1)],
            [(KEYBOARD_CODES.EV_KEY, KEYBOARD_CODES.KEY_LEFTSHIFT, 0)],
        ])
        self.assertEqual(link.reason, 'eof')

    def test_shift_is_ignored_without_advertised_controls(self):
        keyboard = FakeFrameUI()
        link = self.make_link(b'A shift_down\n', keyboard=keyboard,
                              pointer=False)
        with self.fake_evdev(), patch.object(f.time, 'sleep'):
            link.serve()
        self.assertEqual(keyboard.frames, [])
        self.assertEqual(link.reason, 'eof')
        self.assertEqual(link.frame_flags, f.FRAME_FLAG_TOUCH)

    def test_krita_actions_need_advertised_controls(self):
        link = self.make_link(b'A brush\nA eraser\n', keyboard=None)
        with patch.object(f, 'press_keys') as press:
            link.serve()
        press.assert_not_called()
        self.assertEqual(link.reason, 'eof')
        self.assertEqual(link.frame_flags, f.FRAME_FLAG_TOUCH)
        link = self.make_link(b'A brush\n', pointer=False)
        with patch.object(f, 'press_keys') as press:
            link.serve()
        press.assert_not_called()
        self.assertEqual(link.reason, 'eof')
        self.assertEqual(link.frame_flags, f.FRAME_FLAG_TOUCH)

    def test_unknown_krita_action_is_rejected(self):
        link = self.make_link(b'A delete\n')
        with patch.object(f, 'press_keys'):
            link.serve()
        self.assertEqual(link.reason, 'packet')

    def test_palette_uses_last_pen_position(self):
        link = self.make_link(b'P .25 .5 1 1\nA palette\n')
        with patch.object(f, 'krita_palette_tap') as tap, \
                contextlib.redirect_stdout(io.StringIO()):
            link.serve()
        self.assertEqual(tap.call_count, 1)
        args = tap.call_args.args
        self.assertIs(args[0], self.device)
        self.assertIs(args[1], self.on_touch_start)
        self.assertAlmostEqual(args[2], 8192 / 32767, places=5)
        self.assertAlmostEqual(args[3], 16384 / 32767, places=5)

    def test_palette_uses_center_without_a_pen_sample(self):
        link = self.make_link(b'A palette\n')
        with patch.object(f, 'krita_palette_tap') as tap:
            link.serve()
        tap.assert_called_once_with(self.device, self.on_touch_start, 0.5, 0.5)

    def test_palette_is_ignored_during_a_pc_touch_gesture(self):
        link = self.make_link(b'T 2 0 .25 .5 1 .75 .5\nA palette\n')
        with patch.object(f, 'krita_palette_tap') as tap:
            link.serve()
        tap.assert_not_called()
        self.assertEqual(link.reason, 'eof')


class KritaPaletteTapTests(unittest.TestCase):
    def test_tap_orders_focus_restore_and_release(self):
        events = []

        class Touch:
            def update(self, contacts):
                events.append(('touch', contacts))

        def nudge():
            events.append(('nudge', None))

        with patch.object(f.time, 'sleep',
                          side_effect=lambda seconds: events.append(('sleep', seconds))):
            f.krita_palette_tap(Touch(), nudge, 0.25, 0.5, hold=0.07)
        self.assertEqual(events, [
            ('touch', [(0, 0.25, 0.5)]),
            ('nudge', None),
            ('sleep', 0.07),
            ('touch', []),
        ])


class FakeChannel:
    """Minimal peer for stream(). Uses no real process or socket."""

    def __init__(self, alive=True):
        self._alive = alive
        self.sent = []
        self.closed = False

    def alive(self):
        return self._alive

    def send(self, payload, timeout):
        self.sent.append(payload)

    def close(self):
        self.closed = True


class AutoAckLink:
    """Receiver for stream(). Controls ACK and stop from the test."""

    def __init__(self):
        self.ready = threading.Event()
        self.stop = threading.Event()
        self.reason = None
        self.screen = None

    def fail(self, reason):
        if self.reason is None:
            self.reason = reason
        self.stop.set()
        self.ready.set()


class AutoAckChannel(FakeChannel):
    """ACK immediately after a send, and stop stream() after the specified number of frames."""

    def __init__(self, link, limit):
        super().__init__()
        self.link = link
        self.limit = limit

    def send(self, payload, timeout):
        super().send(payload, timeout)
        self.link.ready.set()
        if len(self.sent) >= self.limit:
            self.link.stop.set()


class StreamTests(unittest.TestCase):
    def setUp(self):
        self.channel = FakeChannel()
        self.args = f.options([])
        self.args.write_timeout = 0.5
        self.stats = f.Stats()
        # By default, make re-capture fail so tests do not touch the host display.
        self.monitor = patch.object(f, 'monitor', side_effect=SystemExit('test'))
        self.monitor.start()
        self.addCleanup(self.monitor.stop)
        self.capture_wait = patch.object(f, 'CAPTURE_RETRY_WAIT', 0)
        self.capture_wait.start()
        self.addCleanup(self.capture_wait.stop)

    def test_ack_timeout(self):
        link = f.Link(io.BytesIO(b''), None, 1)
        self.args.ack_timeout = 0.05
        with patch.object(f.sp, 'check_output', return_value=JPEG):
            f.stream(self.channel, link, 'DP-1', self.args, self.stats)
        self.assertEqual(link.reason, 'ack')
        self.assertEqual(self.stats.frames, 1)

    def test_grim_includes_cursor(self):
        """Include the PC mouse cursor in the mirrored image."""
        link = f.Link(io.BytesIO(b''), None, 1)
        self.args.ack_timeout = 0.05
        with patch.object(f.sp, 'check_output', return_value=JPEG) as capture:
            f.stream(self.channel, link, 'DP-1', self.args, self.stats)
        self.assertIn('-c', capture.call_args[0][0])

    def test_x11_capture_uses_maim(self):
        self.args.ack_timeout = 0.05
        screen = {'name': 'screen', 'width': 1280, 'height': 720,
                  'x': 0, 'y': 0, 'capture': 'maim'}
        link = f.Link(io.BytesIO(b''), None, 1)
        with patch.object(f.sp, 'check_output', return_value=JPEG) as capture:
            f.stream(self.channel, link, screen, self.args, self.stats)
        command = capture.call_args[0][0]
        self.assertEqual(command[0], 'maim')
        self.assertEqual(command[command.index('-g') + 1], '1280x720+0+0')
        self.assertNotIn('-u', command)

    def test_capture_probe_includes_cursor(self):
        with patch.object(f.sp, 'check_output', return_value=JPEG) as capture:
            ok, _ = f.capture_probe('DP-1')
        self.assertTrue(ok)
        self.assertIn('-c', capture.call_args[0][0])

    def test_peer_exit(self):
        self.channel._alive = False
        link = f.Link(io.BytesIO(b''), None, 1)
        with patch.object(f.sp, 'check_output', return_value=JPEG):
            f.stream(self.channel, link, 'DP-1', self.args, self.stats)
        self.assertEqual(link.reason, 'peer')

    def test_capture_failure(self):
        link = f.Link(io.BytesIO(b''), None, 1)
        error = f.sp.CalledProcessError(1, ['grim'])
        with patch.object(f.sp, 'check_output', side_effect=error) as capture:
            f.stream(self.channel, link, 'DP-1', self.args, self.stats)
        self.assertEqual(link.reason, 'capture')
        self.assertEqual(capture.call_count, 1 + f.CAPTURE_RETRIES)

    def test_capture_retries_transient_failure(self):
        link = f.Link(io.BytesIO(b''), None, 1)
        error = f.sp.CalledProcessError(1, ['grim'])
        with patch.object(f.sp, 'check_output', side_effect=[error, JPEG]) as capture:
            f.stream(self.channel, link, 'DP-1', self.args, self.stats)
        self.assertEqual(link.reason, 'ack')
        self.assertEqual(self.stats.frames, 1)
        self.assertEqual(capture.call_count, 2)

    def test_capture_retry_refreshes_screen(self):
        """Re-read the output and update coordinates when resolution or output changes."""
        link = f.Link(io.BytesIO(b''), None, 1,
                      screen={'name': 'old', 'width': 800, 'height': 600,
                              'x': 0, 'y': 0, 'capture': 'grim'})
        refreshed = {'name': 'screen', 'width': 1280, 'height': 720,
                     'x': 0, 'y': 0, 'capture': 'maim'}
        error = f.sp.CalledProcessError(1, ['grim'])
        with patch.object(f, 'monitor', return_value=refreshed), \
                patch.object(f.sp, 'check_output', side_effect=[error, JPEG]) as capture:
            f.stream(self.channel, link, link.screen, self.args, self.stats)
        self.assertEqual(link.reason, 'ack')
        self.assertEqual(link.screen, refreshed)
        command = capture.call_args_list[1][0][0]
        self.assertEqual(command[0], 'maim')
        self.assertEqual(command[command.index('-g') + 1], '1280x720+0+0')

    def test_broken_jpeg_is_capture(self):
        link = f.Link(io.BytesIO(b''), None, 1)
        with patch.object(f.sp, 'check_output', return_value=b'not a jpeg'):
            f.stream(self.channel, link, 'DP-1', self.args, self.stats)
        self.assertEqual(link.reason, 'capture')

    def test_write_timeout(self):
        link = f.Link(io.BytesIO(b''), None, 1)
        with patch.object(f.sp, 'check_output', return_value=JPEG), \
                patch.object(self.channel, 'send', side_effect=TimeoutError):
            f.stream(self.channel, link, 'DP-1', self.args, self.stats)
        self.assertEqual(link.reason, 'write')

    def test_ack_time_excludes_pacing_sleep(self):
        """Do not include the fps pacing wait in ACK time; measure ACK before waiting."""
        link = AutoAckLink()
        channel = AutoAckChannel(link, limit=2)
        args = f.options(['--fps', '5'])
        args.ack_timeout = 0.5
        args.write_timeout = 0.5
        stats = f.Stats()
        with patch.object(f.sp, 'check_output', return_value=JPEG):
            f.stream(channel, link, 'DP-1', args, stats)
        self.assertEqual(stats.frames, 2)
        self.assertEqual(len(stats.acks), 2)
        self.assertLess(max(stats.acks), 0.05)
        self.assertIsNone(link.reason)

    def test_touch_frame_flag(self):
        link = AutoAckLink()
        link.frame_flags = f.FRAME_FLAG_TOUCH
        channel = AutoAckChannel(link, limit=1)
        args = f.options(['--fps', '60'])
        args.ack_timeout = 0.5
        args.write_timeout = 0.5
        with patch.object(f.sp, 'check_output', return_value=JPEG):
            f.stream(channel, link, 'DP-1', args, f.Stats())
        self.assertEqual(len(channel.sent), 1)
        self.assertEqual(channel.sent[0][:4], bytes.fromhex('01000006'))
        self.assertEqual(channel.sent[0][4:], JPEG)


class OptionTests(unittest.TestCase):
    def test_defaults(self):
        args = f.options([])
        self.assertEqual((args.fps, args.gamma, args.quality, args.scale), (60, 1.0, 80, 1.0))
        self.assertEqual((args.ack_timeout, args.write_timeout, args.capture_timeout), (4.0, 2.0, 3.0))
        self.assertIsNone(args.output)
        self.assertFalse(args.probe or args.check or args.stats)

    def test_ranges(self):
        for argv in (['--gamma', '0.1'], ['--gamma', '5'], ['--fps', '0'], ['--fps', '61'],
                     ['--quality', '0'], ['--quality', '101'], ['--ack-timeout', '0'],
                     ['--scale', '0.1'], ['--scale', '1.5']):
            with self.assertRaises(SystemExit, msg=argv), contextlib.redirect_stderr(io.StringIO()):
                f.options(argv)

    def test_removed_options(self):
        """Wi-Fi, extended display, and rotation options were removed in 0.6."""
        for argv in (['--mode', 'extend'], ['--rotation', '90'],
                     ['--transport', 'wifi'], ['--host', '192.168.2.23']):
            with self.assertRaises(SystemExit, msg=argv), contextlib.redirect_stderr(io.StringIO()):
                f.options(argv)


class OutputTests(unittest.TestCase):
    """Check that niri and Hyprland output data is normalized and reduced to one output."""
    NIRI = {'name': 'eDP-1', 'current_mode': 0,
            'logical': {'x': 0, 'y': 0, 'width': 1920, 'height': 1080, 'scale': 1.0},
            'modes': [{'width': 1920, 'height': 1080, 'refresh_rate': 60000}]}
    ONE = [{'name': 'eDP-1', 'width': 1920, 'height': 1080, 'x': 0, 'y': 0,
            'scale': 1.0, 'rotated': False}]
    TWO = ONE + [{'name': 'HDMI-A-1', 'width': 1280, 'height': 800, 'x': 1920, 'y': 0,
                  'scale': 1.0, 'rotated': False}]

    def test_niri_landscape(self):
        self.assertEqual(f.niri_entries({'eDP-1': self.NIRI}), self.ONE)

    def test_niri_rotated(self):
        rotated = dict(self.NIRI, logical={'x': 0, 'y': 0, 'width': 1080, 'height': 1920, 'scale': 1.0})
        self.assertTrue(f.niri_entries({'eDP-1': rotated})[0]['rotated'])

    def test_niri_hidpi_is_not_rotation(self):
        data = dict(self.NIRI, modes=[{'width': 3840, 'height': 2160}],
                    logical={'x': 0, 'y': 0, 'width': 1920, 'height': 1080, 'scale': 2.0})
        self.assertFalse(f.niri_entries({'eDP-1': data})[0]['rotated'])

    def test_niri_skips_disabled(self):
        self.assertEqual(f.niri_entries({'HDMI-A-1': dict(self.NIRI, logical=None)}), [])

    def test_hyprland(self):
        entries = f.hyprland_entries([
            {'name': 'eDP-1', 'width': 1920, 'height': 1080, 'x': 0, 'y': 0,
             'scale': 1.0, 'transform': 0},
            {'name': 'DP-1', 'width': 1080, 'height': 1920, 'x': 1920, 'y': 0,
             'scale': 1.0, 'transform': 1}])
        self.assertEqual([entry['rotated'] for entry in entries], [False, True])

    def test_sway(self):
        entries = f.sway_entries([
            {'name': 'eDP-1', 'active': True, 'scale': 1.0, 'transform': 'normal',
             'rect': {'x': 0, 'y': 0, 'width': 1920, 'height': 1080}},
            {'name': 'DP-1', 'active': True, 'scale': 1.0, 'transform': '90',
             'rect': {'x': 1920, 'y': 0, 'width': 1080, 'height': 1920}},
            {'name': 'HDMI-A-1', 'active': False,
             'rect': {'x': 0, 'y': 0, 'width': 1, 'height': 1}},
        ])
        self.assertEqual([entry['name'] for entry in entries], ['eDP-1', 'DP-1'])
        self.assertEqual([entry['rotated'] for entry in entries], [False, True])

    def test_x11(self):
        entries = f.x11_entries(
            'Screen 0: minimum 1 x 1, current 3200 x 1080, maximum 32767 x 32767\n'
            'eDP-1 connected primary 1920x1080+0+0 '
            '(normal left inverted right x axis y axis) 300mm x 200mm\n'
            'DP-1 connected 1080x1920+1920+0 left '
            '(normal left inverted right x axis y axis) 300mm x 200mm\n'
            'HDMI-A-1 disconnected (normal left inverted right x axis y axis)\n')
        self.assertEqual(entries, [
            {'name': 'eDP-1', 'width': 1920, 'height': 1080, 'x': 0, 'y': 0,
             'scale': 1.0, 'rotated': False},
            {'name': 'DP-1', 'width': 1080, 'height': 1920, 'x': 1920, 'y': 0,
             'scale': 1.0, 'rotated': True},
        ])

    def test_layout(self):
        self.assertEqual(f.layout_of(self.TWO),
                         {'x': 0, 'y': 0, 'width': 3200, 'height': 1080})
        self.assertEqual(f.layout_of([self.TWO[1]]),
                         {'x': 1920, 'y': 0, 'width': 1280, 'height': 800})

    def test_monitor_choice(self):
        with patch.object(f, 'niri_outputs', return_value=self.ONE), \
                patch.object(f, 'hyprland_outputs', return_value=None):
            self.assertEqual(f.monitor()['name'], 'eDP-1')
            self.assertEqual(f.monitor('eDP-1')['width'], 1920)
            with self.assertRaises(SystemExit):
                f.monitor('HDMI-A-1')

    def test_monitor_requires_one_output(self):
        with patch.object(f, 'niri_outputs', return_value=self.TWO):
            with self.assertRaises(SystemExit) as caught:
                f.monitor()
        self.assertIn('exactly one output', str(caught.exception))

    def test_monitor_rejects_rotation(self):
        with patch.object(f, 'niri_outputs', return_value=[dict(self.ONE[0], rotated=True)]):
            with self.assertRaises(SystemExit) as caught:
                f.monitor()
        self.assertIn('rotated', str(caught.exception))

    def test_niri_falls_back_to_hyprland(self):
        with patch.object(f, 'niri_outputs', return_value=None), \
                patch.object(f, 'hyprland_outputs', return_value=self.ONE):
            self.assertEqual(f.monitor()['name'], 'eDP-1')

    def test_x11_fallback(self):
        with patch.object(f, 'niri_outputs', return_value=None), \
                patch.object(f, 'hyprland_outputs', return_value=None), \
                patch.object(f, 'sway_outputs', return_value=None), \
                patch.object(f, 'wayland_session', return_value=False), \
                patch.object(f, 'x11_outputs', return_value=self.ONE):
            chosen = f.monitor()
        self.assertEqual(chosen['name'], 'eDP-1')
        self.assertEqual(chosen['capture'], 'maim')

    def test_unsupported_wayland(self):
        with patch.object(f, 'niri_outputs', return_value=None), \
                patch.object(f, 'hyprland_outputs', return_value=None), \
                patch.object(f, 'sway_outputs', return_value=None), \
                patch.object(f, 'wayland_session', return_value=True):
            with self.assertRaises(SystemExit) as caught:
                f.monitor()
        self.assertIn('not supported', str(caught.exception))

    def test_no_compositor(self):
        with patch.object(f, 'niri_outputs', return_value=None), \
                patch.object(f, 'hyprland_outputs', return_value=None), \
                patch.object(f, 'sway_outputs', return_value=None), \
                patch.object(f, 'wayland_session', return_value=False), \
                patch.object(f, 'x11_outputs', return_value=None):
            with self.assertRaises(SystemExit) as caught:
                f.monitor()
        self.assertIn('niri', str(caught.exception))


class CaptureCommandTests(unittest.TestCase):
    def setUp(self):
        self.args = f.options([])

    def test_grim_command(self):
        self.args.scale = 0.75
        command = f.capture_command('DP-1', self.args)
        self.assertEqual(command[0], 'grim')
        self.assertIn('-c', command)
        self.assertEqual(command[command.index('-s') + 1], '0.75')

    def test_maim_command(self):
        screen = {'name': 'HDMI-A-1', 'width': 1280, 'height': 800,
                  'x': 1920, 'y': 0, 'capture': 'maim'}
        command = f.capture_command(screen, self.args)
        self.assertEqual(command[0], 'maim')
        self.assertEqual(command[command.index('-f') + 1], 'jpg')
        self.assertEqual(command[command.index('-m') + 1], '8')
        self.assertEqual(command[command.index('-g') + 1], '1280x800+1920+0')
        self.assertNotIn('-u', command)

    def test_maim_probe(self):
        screen = {'name': 'screen', 'width': 1280, 'height': 720,
                  'x': 0, 'y': 0, 'capture': 'maim'}
        with patch.object(f.sp, 'check_output', return_value=JPEG) as probe:
            ok, _ = f.capture_probe(screen)
        self.assertTrue(ok)
        command = probe.call_args[0][0]
        self.assertEqual(command[0], 'maim')
        self.assertEqual(command[command.index('-m') + 1], '8')


class MappingTests(unittest.TestCase):
    """Map coordinates to the rectangle of the output selected with --output."""

    def test_single_output_is_identity(self):
        screen = {'name': 'eDP-1', 'width': 1920, 'height': 1080, 'x': 0, 'y': 0,
                  'layout': {'x': 0, 'y': 0, 'width': 1920, 'height': 1080}}
        self.assertEqual(f.sample(b'P 0 0 0 0', 1, screen)[:2], (0, 0))
        self.assertEqual(f.sample(b'P 1 1 0 0', 1, screen)[:2], (32767, 32767))

    def test_second_output(self):
        screen = {'name': 'HDMI-A-1', 'width': 1280, 'height': 800, 'x': 1920, 'y': 0,
                  'layout': {'x': 0, 'y': 0, 'width': 3200, 'height': 1080}}
        left, top = f.sample(b'P 0 0 0 0', 1, screen)[:2]
        right, bottom = f.sample(b'P 1 1 0 0', 1, screen)[:2]
        self.assertEqual(left, round(32767 * 1920 / 3200))
        self.assertEqual(right, 32767)
        self.assertEqual(top, 0)
        self.assertLess(bottom, 32767)  # height from 800/1080


class StatsTests(unittest.TestCase):
    def test_percentile(self):
        self.assertEqual(f.percentile([], 95), 0.0)
        self.assertEqual(f.percentile([1], 50), 1)
        self.assertEqual(f.percentile([1, 2, 3, 4, 5], 0), 1)
        self.assertEqual(f.percentile([1, 2, 3, 4, 5], 100), 5)

    def test_reports(self):
        stats = f.Stats()
        stats.frame_sent(0.04)
        stats.ack_received(0.06)
        self.assertIn('fps', stats.report())
        self.assertIn('p50', stats.summary())
        self.assertFalse(stats.due())


class AdaptiveFrameRateTests(unittest.TestCase):
    def test_fast_link_reaches_cap(self):
        pacer = f.AdaptiveFrameRate(60)
        self.assertEqual(pacer.observe(0.010, 0.005), 60)

    def test_slow_link_lowers_target(self):
        pacer = f.AdaptiveFrameRate(60)
        self.assertEqual(pacer.observe(0.040, 0.010), 20)

    def test_cap_is_respected(self):
        pacer = f.AdaptiveFrameRate(30)
        self.assertEqual(pacer.observe(0.010, 0.000), 30)

    def test_smoothing_uses_recent_measurements(self):
        pacer = f.AdaptiveFrameRate(60)
        self.assertEqual(pacer.observe(0.020, 0.000), 50)
        self.assertEqual(pacer.observe(0.100, 0.000), 28)

    def test_invalid_measurement_is_ignored(self):
        pacer = f.AdaptiveFrameRate(60)
        self.assertEqual(pacer.observe(0.0, 0.0), 60)
        self.assertEqual(pacer.observe(float('nan'), 0.0), 60)

    def test_target_has_a_lower_bound(self):
        pacer = f.AdaptiveFrameRate(60)
        self.assertEqual(pacer.observe(10.0, 0.0), 1)


class EventTests(unittest.TestCase):
    def test_emits_json_when_asked(self):
        err = io.StringIO()
        with patch.dict(os.environ, {'FOXPEN_EVENTS': '1'}), contextlib.redirect_stderr(err):
            f.event('code', value='123456')
        self.assertEqual(json.loads(err.getvalue()), {'event': 'code', 'value': '123456'})

    def test_silent_by_default(self):
        err = io.StringIO()
        with patch.dict(os.environ, {'FOXPEN_EVENTS': ''}), contextlib.redirect_stderr(err):
            f.event('stop', reason='user')
        self.assertEqual(err.getvalue(), '')


class ReasonTests(unittest.TestCase):
    def test_every_reason_has_text(self):
        used = {'user', 'eof', 'packet', 'ack', 'write', 'capture', 'peer'}
        self.assertEqual(set(f.REASONS), used)


class CheckTests(unittest.TestCase):
    def test_evdev_installed_row(self):
        """--check does not crash on insufficient arguments even when evdev is installed."""
        output = io.StringIO()
        with patch.dict(sys.modules, {'evdev': types.ModuleType('evdev')}), \
                patch.object(f.shutil, 'which', return_value=None), \
                patch.object(f, 'monitor', side_effect=SystemExit('no screen')), \
                contextlib.redirect_stdout(output):
            f.check()
        self.assertIn('OK  python-evdev', output.getvalue())


if __name__ == '__main__':
    unittest.main()
