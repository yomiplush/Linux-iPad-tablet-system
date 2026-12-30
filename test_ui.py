"""Tests for foxpen_ui. They do not use GTK, so they run in a headless environment."""
import importlib.util
import json
import os
import pathlib
import sys
import tempfile
import time
import types
import unittest
from unittest.mock import MagicMock, Mock, patch

import foxpen_ui as ui

FAKE = '''\
import json, sys
print(json.dumps({"event": "code", "value": "123456"}), flush=True)
print("hello", flush=True)
code = sys.stdin.readline().strip()
print("code:" + code, flush=True)
print(json.dumps({"event": "stop", "reason": "user", "message": "test"}), flush=True)
sys.exit(0)
'''

SLEEP = '''\
import sys
print("started", flush=True)
line = sys.stdin.readline()
print("done", flush=True)
'''


def wait_for(predicate, timeout=10.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    return False


class OptionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = os.path.join(self.temp.name, 'foxpen', 'gui.json')

    def test_round_trip(self):
        options = dict(ui.DEFAULTS, probe=True, fps=30, scale=0.75)
        ui.save_options(options, self.path)
        self.assertEqual(ui.load_options(self.path), options)

    def test_missing_file_gives_defaults(self):
        self.assertEqual(ui.load_options(self.path), ui.DEFAULTS)

    def test_broken_file_gives_defaults(self):
        os.makedirs(os.path.dirname(self.path))
        with open(self.path, 'w', encoding='utf-8') as handle:
            handle.write('{not json')
        self.assertEqual(ui.load_options(self.path), ui.DEFAULTS)

    def test_unknown_keys_are_dropped(self):
        os.makedirs(os.path.dirname(self.path))
        with open(self.path, 'w', encoding='utf-8') as handle:
            json.dump({'fps': 12, 'nonsense': 1, 'transport': 'wifi',
                       'host': '192.168.2.23', 'mode': 'extend', 'rotation': '90'},
                      handle)
        loaded = ui.load_options(self.path)
        self.assertEqual(loaded['fps'], 12)
        for key in ('nonsense', 'transport', 'host', 'mode', 'rotation'):
            self.assertNotIn(key, loaded)

    def test_legacy_default_fps_is_raised_once(self):
        os.makedirs(os.path.dirname(self.path))
        with open(self.path, 'w', encoding='utf-8') as handle:
            json.dump({'fps': 24, 'quality': 80, 'scale': 1.0}, handle)
        loaded = ui.load_options(self.path)
        self.assertEqual(loaded['fps'], 60)
        self.assertEqual(loaded['config_version'], 2)

    def test_legacy_custom_fps_is_kept(self):
        os.makedirs(os.path.dirname(self.path))
        with open(self.path, 'w', encoding='utf-8') as handle:
            json.dump({'fps': 30, 'quality': 80, 'scale': 1.0}, handle)
        loaded = ui.load_options(self.path)
        self.assertEqual(loaded['fps'], 30)
        self.assertEqual(loaded['config_version'], 2)

    def test_current_version_keeps_fps_24(self):
        ui.save_options(dict(ui.DEFAULTS, fps=24), self.path)
        loaded = ui.load_options(self.path)
        self.assertEqual(loaded['fps'], 24)


class CommandTests(unittest.TestCase):
    def test_defaults(self):
        args = ui.command('/usr/bin/python3', 'foxpen.py', ui.DEFAULTS)
        self.assertEqual(args[:3], ['/usr/bin/python3', '-B', 'foxpen.py'])
        self.assertIn('--stats', args)
        self.assertIn('--auto', args)
        self.assertNotIn('--probe', args)
        self.assertEqual(args[args.index('--fps') + 1], '60')
        self.assertEqual(args[args.index('--quality') + 1], '80')
        self.assertEqual(args[args.index('--port') + 1], '49321')
        self.assertEqual(args[args.index('--scale') + 1], '1')

    def test_removed_options_are_not_passed(self):
        args = ui.command('python3', 'foxpen.py', ui.DEFAULTS)
        for option in ('--transport', '--host', '--mode', '--rotation'):
            self.assertNotIn(option, args)

    def test_missing_fps_uses_new_default(self):
        options = dict(ui.DEFAULTS)
        options.pop('fps')
        args = ui.command('python3', 'foxpen.py', options)
        self.assertEqual(args[args.index('--fps') + 1], '60')

    def test_probe_and_scale(self):
        args = ui.command('python3', 'foxpen.py', dict(ui.DEFAULTS, probe=True, scale=0.75, fps=12))
        self.assertIn('--probe', args)
        self.assertEqual(args[args.index('--scale') + 1], '0.75')
        self.assertEqual(args[args.index('--fps') + 1], '12')


class BackendTests(unittest.TestCase):
    def test_written_python_wins(self):
        with tempfile.TemporaryDirectory() as directory:
            with open(os.path.join(directory, 'backend-python'), 'w', encoding='utf-8') as handle:
                handle.write(sys.executable + '\n')
            self.assertEqual(ui.backend_python(directory), sys.executable)

    def test_falls_back_to_current(self):
        with tempfile.TemporaryDirectory() as directory:
            self.assertTrue(os.path.exists(ui.backend_python(directory)))

    def test_missing_written_path_is_ignored(self):
        with tempfile.TemporaryDirectory() as directory:
            with open(os.path.join(directory, 'backend-python'), 'w', encoding='utf-8') as handle:
                handle.write('/nonexistent/python3\n')
            self.assertEqual(ui.backend_python(directory), sys.executable)


class DeviceTests(unittest.TestCase):
    def test_usb_device_ids(self):
        with patch.object(ui.subprocess, 'check_output', return_value=b'abc\ndef\n'):
            self.assertEqual(ui.usb_device_ids(), ['abc', 'def'])

    def test_usb_device_ids_when_usbmuxd_is_absent(self):
        with patch.object(ui.subprocess, 'check_output', side_effect=FileNotFoundError):
            self.assertEqual(ui.usb_device_ids(), [])

    def test_focus_niri_window(self):
        windows = json.dumps([
            {'id': 1, 'app_id': 'other', 'pid': 10},
            {'id': 7, 'app_id': 'dev.yomiplush.FoxPen', 'pid': 20},
        ]).encode()
        with patch.object(ui.shutil, 'which', return_value='/usr/bin/niri'), \
                patch.object(ui, 'niri_socket', return_value='/tmp/niri.sock'), \
                patch.object(ui.subprocess, 'check_output', return_value=windows), \
                patch.object(ui.subprocess, 'run') as run:
            self.assertTrue(ui.focus_niri_window('dev.yomiplush.FoxPen', 20))
        args = run.call_args[0][0]
        self.assertEqual(args[-2:], ['--id', '7'])


class GuiPollTests(unittest.TestCase):
    def _load_gui(self):
        """Allow _poll_device to run even when GI is unavailable."""
        gi = types.ModuleType('gi')
        gi.require_version = lambda *args: None
        repository = types.ModuleType('gi.repository')
        repository.Gtk = MagicMock()
        repository.Adw = types.SimpleNamespace(
            ApplicationWindow=type('ApplicationWindow', (), {}),
            Application=type('Application', (), {}))
        repository.Gdk = MagicMock()
        repository.GLib = MagicMock()
        repository.Pango = MagicMock()
        gi.repository = repository
        path = pathlib.Path(__file__).with_name('foxpen_gui.py')
        spec = importlib.util.spec_from_file_location('foxpen_gui_headless', path)
        module = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {'gi': gi, 'gi.repository': repository}):
            spec.loader.exec_module(module)
        return module

    def test_usb_detection_prompts_without_starting_backend(self):
        gui = self._load_gui()
        window = object.__new__(gui.Window)
        window.demo = False
        window.device_present = False
        window.session = None
        window._append = Mock()
        window._bring_to_front = Mock()
        window._status = Mock()
        window.on_start = Mock()

        with patch.object(ui, 'usb_device_ids', return_value=['00008112-test']):
            self.assertTrue(window._poll_device())
        window.on_start.assert_not_called()
        window._bring_to_front.assert_called_once()
        self.assertEqual(window._status.call_args.args[0], 'Waiting to start')
        self.assertIn('Start', window._status.call_args.args[1])

        with patch.object(ui, 'usb_device_ids', return_value=['00008112-test']):
            window._poll_device()
        window._bring_to_front.assert_called_once()

        with patch.object(ui, 'usb_device_ids', return_value=[]):
            window._poll_device()
        window.on_start.assert_not_called()
        self.assertFalse(window.device_present)


class CleanupTests(unittest.TestCase):
    def test_returns_list_and_keeps_self(self):
        stopped = ui.cleanup_stale('/nonexistent/foxpen.py')
        self.assertIsInstance(stopped, list)
        self.assertNotIn(os.getpid(), stopped)


class EventTests(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(ui.parse_event('{"event": "code", "value": "1"}'),
                         {'event': 'code', 'value': '1'})
        self.assertIsNone(ui.parse_event('plain log line'))
        self.assertIsNone(ui.parse_event('{"value": 1}'))
        self.assertIsNone(ui.parse_event('{broken'))


class SessionTests(unittest.TestCase):
    def _session(self, body, **kwargs):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        script = os.path.join(temp.name, 'fake.py')
        with open(script, 'w', encoding='utf-8') as handle:
            handle.write(body)
        return ui.Session(sys.executable, script, dict(ui.DEFAULTS), **kwargs)

    def test_events_lines_and_code(self):
        events, lines, exits = [], [], []
        session = self._session(
            FAKE, on_event=events.append, on_line=lines.append, on_exit=exits.append).start()
        self.assertTrue(wait_for(lambda: events), 'No code event')
        self.assertEqual(events[0], {'event': 'code', 'value': '123456'})
        self.assertTrue(session.send_code('123456\n'))
        self.assertTrue(wait_for(lambda: exits))
        self.assertEqual(lines[0], 'hello')
        self.assertIn('code:123456', lines)
        self.assertEqual(exits, [0])
        self.assertEqual(events[-1]['event'], 'stop')
        self.assertFalse(session.running())

    def test_stop_sends_sigterm(self):
        lines, exits = [], []
        session = self._session(SLEEP, on_line=lines.append, on_exit=exits.append).start()
        self.assertTrue(wait_for(lambda: 'started' in lines))
        session.stop()
        self.assertTrue(wait_for(lambda: exits), 'Could not stop')
        self.assertLess(exits[0], 0, 'Exits on SIGTERM')
        self.assertFalse(session.running())

    def test_send_code_when_not_running(self):
        session = self._session(FAKE)
        self.assertFalse(session.send_code('123456'))


if __name__ == '__main__':
    unittest.main()
