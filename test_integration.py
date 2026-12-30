"""Integration tests for run(). Use fake hyprctl / grim / idevice_id / inetcat for one round trip.

Without hardware or USB, verify the path from start to stop: six-digit confirmation,
deadline writes, acknowledgement, stop reasons, exit codes, and pipe cleanup.
"""
import contextlib
import io
import json
import os
import sys
import tempfile
import threading
import time
import types
import unittest
from unittest.mock import patch

import foxpen as f
import foxpen_ui as ui

JPEG_HEX = 'ffd80102ffd9'

# Bodies of the fake commands. Put them at the front of PATH to run instead of the real ones.
FAKE = {
    # The target uses niri. The output is 1920x1080 and not rotated.
    'niri': 'print(\'{"eDP-1": {"name": "eDP-1", "current_mode": 0, '
            '"logical": {"x": 0, "y": 0, "width": 1920, "height": 1080, "scale": 1.0}, '
            '"modes": [{"width": 1920, "height": 1080}]}}\')',
    'idevice_id': 'print("fake-udid")',
    'grim': f'import sys; sys.stdout.buffer.write(bytes.fromhex("{JPEG_HEX}"))',
    'inetcat': '''
import json, os, struct, sys, time
port = sys.argv[-1]
if port not in os.environ.get("FAKE_PORTS", "49321").split(","):
    print("Error connecting to device: Connection refused", flush=True)
    raise SystemExit(1)
codes = json.loads(os.environ.get("FAKE_CODES", "{}"))
code = codes.get(port, "123456")
fox2 = port in os.environ.get("FAKE_FOX2_PORTS", "").split(",")
auth = port in os.environ.get("FAKE_AUTH_PORTS", "").split(",")
out = sys.stdout.buffer
out.write(f"FOX{2 if fox2 else 1} {code}\\n".encode())
out.flush()
if fox2 and auth:
    time.sleep(float(os.environ.get("FAKE_AUTH_DELAY", "0.2")))
    out.write(f"AUTH {code}\\n".encode())
    out.flush()
sent = 0
for _ in range(3):
    head = sys.stdin.buffer.read(4)
    if len(head) < 4:
        break
    header = struct.unpack("!I", head)[0]
    body = sys.stdin.buffer.read(header & 0xFFFFFF)
    if not body:
        break
    if sent == 0 and os.environ.get("FAKE_HEADER_FILE"):
        with open(os.environ["FAKE_HEADER_FILE"], "w") as handle:
            handle.write(f"{header:08x}")
    if sent == 0 and os.environ.get("FAKE_TOUCH"):
        out.write(b"T 2 0 0.25 0.25 1 0.75 0.75\\n")
    sent += 1
    out.write(b"OK\\nP 0.5 0.5 1 1\\nP 0.5 0.5 0 0\\n")
    out.flush()
''',
}


def fake_path(directory):
    for name, body in FAKE.items():
        path = os.path.join(directory, name)
        with open(path, 'w') as handle:
            handle.write('#!/usr/bin/env python3\n' + body + '\n')
        os.chmod(path, 0o755)
    return directory + os.pathsep + os.environ['PATH']


@contextlib.contextmanager
def stdin_text(text):
    """Replace sys.stdin with a real pipe that select can read."""
    read_fd, write_fd = os.pipe()
    try:
        os.write(write_fd, text.encode())
    finally:
        os.close(write_fd)
    reader = os.fdopen(read_fd, 'r')
    try:
        with patch.object(sys, 'stdin', reader):
            yield
    finally:
        reader.close()


class RunTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.env = {'PATH': fake_path(self.temp.name)}

    def test_probe_round_trip(self):
        out, err = io.StringIO(), io.StringIO()
        with patch.dict(os.environ, self.env), \
                stdin_text('123456\n'), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = f.run(['--probe', '--fps', '60'])
        self.assertEqual(code, f.EXIT_LINK, 'Report a link stop with exit code 2 when inetcat disappears')
        self.assertIn(f.REASONS['eof'], err.getvalue())
        self.assertIn('Streaming eDP-1 1920x1080', out.getvalue())
        self.assertEqual(out.getvalue().count('16384 16384 4095 1'), 3, 'Received input for 3 frames')

    def test_normal_mode_forwards_touch_events(self):
        updates, clears = [], []
        nudgers = []

        class Device:
            def update(self, contacts):
                updates.append(contacts)

            def clear(self):
                clears.append(1)

            def close(self):
                pass

        class Mouse:
            def close(self):
                pass

        class Nudge:
            def __init__(self, mouse):
                self.mouse = mouse
                self.calls = 0
                nudgers.append(self)

            def schedule(self):
                self.calls += 1

        device = Device()
        mouse = Mouse()
        header_file = os.path.join(self.temp.name, 'header.txt')
        env = dict(self.env, FAKE_TOUCH='1', FAKE_HEADER_FILE=header_file)
        out, err = io.StringIO(), io.StringIO()
        with patch.dict(os.environ, env), stdin_text('123456\n'), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), \
                patch.object(f, 'tablet', return_value=types.SimpleNamespace(close=lambda: None)), \
                patch.object(f, 'keyboard', return_value=types.SimpleNamespace(close=lambda: None)), \
                patch.object(f, 'touchscreen', return_value=device), \
                patch.object(f, 'mouse', return_value=mouse), \
                patch.object(f, 'PointerNudger', Nudge), \
                patch.object(f, 'emit'), \
                patch.object(f, 'start_inhibitor', return_value=None):
            code = f.run(['--fps', '60'])
        self.assertEqual(code, f.EXIT_LINK)
        self.assertEqual(updates, [[(0, 0.25, 0.25), (1, 0.75, 0.75)]])
        self.assertEqual(len(clears), 1)
        self.assertEqual([nudge.calls for nudge in nudgers], [1])
        with open(header_file) as handle:
            header = handle.read()
        self.assertEqual(header, '07000006',
                         'Touch, Krita, and extended Krita capabilities are advertised when the devices exist')
        self.assertIn('Streaming eDP-1 1920x1080', out.getvalue())

    def test_multiple_candidates_use_visible_code(self):
        codes = {'49321': '111111', '49322': '222222'}
        env = dict(self.env, FAKE_PORTS='49321,49322',
                   FAKE_CODES=json.dumps(codes), FOXPEN_EVENTS='1')
        out, err = io.StringIO(), io.StringIO()
        with patch.dict(os.environ, env), stdin_text('222222\n'), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = f.run(['--probe', '--fps', '60'])
        self.assertEqual(code, f.EXIT_LINK)
        self.assertIn('port 49322', out.getvalue())
        events = [json.loads(line) for line in err.getvalue().splitlines()
                  if line.startswith('{')]
        code_events = [e for e in events if e.get('event') == 'code']
        self.assertEqual(code_events[0]['count'], 2)
        self.assertEqual(code_events[0]['ports'], [49321, 49322])
        self.assertEqual(code_events[0]['value'], '', 'Do not send the code that is not shown on the screen')

    def test_tap_auth_selects_visible_candidate(self):
        env = dict(self.env, FAKE_PORTS='49321,49322',
                   FAKE_FOX2_PORTS='49321,49322',
                   FAKE_AUTH_PORTS='49322', FOXPEN_EVENTS='1')
        out, err = io.StringIO(), io.StringIO()
        with patch.dict(os.environ, env), stdin_text(''), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = f.run(['--probe', '--fps', '60'])
        self.assertEqual(code, f.EXIT_LINK)
        self.assertIn('port 49322', out.getvalue())
        events = [json.loads(line) for line in err.getvalue().splitlines()
                  if line.startswith('{')]
        code_events = [e for e in events if e.get('event') == 'code']
        self.assertFalse(code_events[0]['need_code'])
        self.assertTrue(code_events[0]['tap_ready'])

    def test_tap_candidate_cannot_use_typed_code(self):
        env = dict(self.env, FAKE_PORTS='49321',
                   FAKE_FOX2_PORTS='49321', FAKE_AUTH_PORTS='')
        with patch.dict(os.environ, env), stdin_text('123456\n'), \
                contextlib.redirect_stdout(io.StringIO()), \
                self.assertRaises(SystemExit) as caught:
            f.run(['--probe', '--fps', '60'])
        self.assertEqual(str(caught.exception), 'The code does not match')

    def test_wrong_code(self):
        with patch.dict(os.environ, self.env), \
                stdin_text('000000\n'), \
                contextlib.redirect_stdout(io.StringIO()), \
                self.assertRaises(SystemExit) as caught:
            f.run(['--probe'])
        self.assertEqual(str(caught.exception), 'The code does not match')

    def test_connection_refused_message(self):
        with tempfile.TemporaryDirectory() as directory:
            path = fake_path(directory)
            refused = os.path.join(directory, 'inetcat')
            with open(refused, 'w', encoding='utf-8') as handle:
                handle.write('#!/usr/bin/env python3\n'
                             'print("Error connecting to device: Connection refused", flush=True)\n'
                             'raise SystemExit(1)\n')
            os.chmod(refused, 0o755)
            with patch.dict(os.environ, {'PATH': path}), \
                    contextlib.redirect_stdout(io.StringIO()), \
                    self.assertRaises(SystemExit) as caught:
                f.run(['--probe'])
        self.assertIn('49321', str(caught.exception))

    def test_check_rows(self):
        out = io.StringIO()
        with patch.dict(os.environ, self.env), contextlib.redirect_stdout(out):
            f.run(['--check'])
        self.assertIn('OK  Screen eDP-1 1920x1080 (grim)', out.getvalue())
        self.assertIn('OK  Capture grim', out.getvalue())
        self.assertIn('USB-connected iOS devices: 1', out.getvalue())


class SessionTests(unittest.TestCase):
    """Run the real foxpen.py end to end through the Session used by the GUI."""

    def test_gui_contract(self):
        events, lines, exits = [], [], []
        with tempfile.TemporaryDirectory() as directory:
            env = {'PATH': fake_path(directory)}

            def wait(predicate, timeout=15):
                deadline = time.monotonic() + timeout
                while time.monotonic() < deadline:
                    if predicate():
                        return True
                    time.sleep(0.02)
                return False

            session = ui.Session(
                sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'foxpen.py'),
                dict(ui.DEFAULTS, probe=True, fps=60),
                on_line=lines.append, on_event=events.append, on_exit=exits.append,
                extra_env=env).start()
            try:
                self.assertTrue(
                    wait(lambda: any(e.get('event') == 'code' for e in events)),
                    f'No code event: {events} {lines}')
                codes = [e for e in events if e.get('event') == 'code']
                self.assertEqual(codes[0]['count'], 1)
                self.assertEqual(codes[0]['ports'], [49321])
                self.assertEqual(codes[0]['value'], '')
                self.assertTrue(session.send_code('123456'))
                self.assertTrue(
                    wait(lambda: any(e.get('event') == 'streaming' for e in events)),
                    f'Streaming did not start: {events} {lines}')
                self.assertTrue(
                    wait(lambda: len([e for e in events if e.get('event') == 'code']) >= 2),
                    f'Did not reconnect after disconnect: {events} {lines}')
                self.assertTrue(any(e.get('event') == 'waiting' for e in events))
                self.assertTrue(session.send_code('123456'))
                self.assertTrue(
                    wait(lambda: len([e for e in events
                                      if e.get('event') == 'streaming']) >= 2),
                    f'Streaming did not restart after reconnect: {events} {lines}')
                session.stop()
                self.assertTrue(wait(lambda: bool(exits)), f'Could not stop: {events} {lines}')
            finally:
                session.close()

        codes = [e for e in events if e.get('event') == 'code']
        self.assertEqual([code['count'] for code in codes[:2]], [1, 1])
        kinds = [e.get('event') for e in events]
        self.assertIn('streaming', kinds, f'Streaming did not start: {lines}')
        self.assertEqual(exits, [0], 'GUI stop treats SIGTERM as a normal exit')
        self.assertTrue(any(line.startswith('16384 16384') for line in lines), lines)


if __name__ == '__main__':
    unittest.main()
