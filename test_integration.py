"""run() の結合テスト。疑似の hyprctl / grim / idevice_id / inetcat で一周させる。

実機も USB も使わず、起動から停止までの経路（6桁の確認、期限付き送信、
受信確認、停止理由、終了コード、パイプの後始末）を確認する。
"""
import builtins
import contextlib
import io
import os
import socket
import struct
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import foxpen as f
import foxpen_ui as ui

JPEG_HEX = 'ffd80102ffd9'

# 疑似コマンドの本体。PATH の先頭に置いて本物の代わりに動かす。
FAKE = {
    # 対象機は niri。出力は 1920x1080、回転なし。
    'niri': 'print(\'{"eDP-1": {"name": "eDP-1", "current_mode": 0, '
            '"logical": {"x": 0, "y": 0, "width": 1920, "height": 1080, "scale": 1.0}, '
            '"modes": [{"width": 1920, "height": 1080}]}}\')',
    'idevice_id': 'print("fake-udid")',
    'grim': f'import sys; sys.stdout.buffer.write(bytes.fromhex("{JPEG_HEX}"))',
    'inetcat': '''
import struct, sys
out = sys.stdout.buffer
out.write(b"FOX1 123456\\n")
out.flush()
for _ in range(3):
    head = sys.stdin.buffer.read(4)
    if len(head) < 4:
        break
    body = sys.stdin.buffer.read(struct.unpack("!I", head)[0])
    if not body:
        break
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


class WifiPad:
    """iPad 側の最小の相手。TCP で FOX1 と OK を返す。"""

    def __init__(self, code='123456', frames=3):
        self.code = code
        self.frames = frames
        self.server = socket.socket()
        self.server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.server.bind(('127.0.0.1', 0))
        self.server.listen(1)
        self.port = self.server.getsockname()[1]
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.thread.start()

    def _serve(self):
        try:
            conn, _ = self.server.accept()
        except OSError:
            return
        with conn:
            handle = conn.makefile('rwb')
            handle.write(f'FOX1 {self.code}\n'.encode())
            handle.flush()
            for _ in range(self.frames):
                head = handle.read(4)
                if len(head) < 4:
                    break
                size = struct.unpack('!I', head)[0]
                if len(handle.read(size)) < size:
                    break
                handle.write(b'OK\nP 0.5 0.5 1 1\nP 0.5 0.5 0 0\n')
                handle.flush()

    def close(self):
        self.server.close()


class RunTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.env = {'PATH': fake_path(self.temp.name)}

    def test_probe_round_trip(self):
        out, err = io.StringIO(), io.StringIO()
        with patch.dict(os.environ, self.env), \
                patch.object(builtins, 'input', return_value='123456'), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = f.run(['--probe', '--fps', '60'])
        self.assertEqual(code, f.EXIT_LINK, 'inetcat が消えたら通信の停止として 2')
        self.assertIn(f.REASONS['eof'], err.getvalue())
        self.assertIn('Streaming eDP-1 1920x1080', out.getvalue())
        self.assertEqual(out.getvalue().count('16384 16384 4095 1'), 3, '3 枚ぶんの入力を受けた')

    def test_wifi_round_trip(self):
        pad = WifiPad()
        out = io.StringIO()
        with tempfile.TemporaryDirectory() as directory:
            env = {'PATH': fake_path(directory)}
            with patch.dict(os.environ, env), \
                    patch.object(builtins, 'input', return_value='123456'), \
                    contextlib.redirect_stdout(out):
                code = f.run(['--probe', '--transport', 'wifi', '--host', '127.0.0.1',
                              '--port', str(pad.port), '--fps', '60'])
        pad.close()
        self.assertEqual(code, f.EXIT_LINK, out.getvalue())
        self.assertIn('Wi-Fi 127.0.0.1', out.getvalue())
        self.assertIn('16384 16384 4095 1', out.getvalue())

    def test_wifi_scans_ports(self):
        pad = WifiPad()
        out = io.StringIO()
        with tempfile.TemporaryDirectory() as directory:
            env = {'PATH': fake_path(directory)}
            with patch.dict(os.environ, env), \
                    patch.object(builtins, 'input', return_value='123456'), \
                    contextlib.redirect_stdout(out):
                code = f.run(['--probe', '--transport', 'wifi', '--host', '127.0.0.1',
                              '--port', str(pad.port - 1), '--fps', '60'])
        pad.close()
        self.assertEqual(code, f.EXIT_LINK, out.getvalue())
        self.assertIn('16384 16384 4095 1', out.getvalue())

    def test_wifi_requires_host(self):
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            f.options(['--transport', 'wifi'])

    def test_wrong_code(self):
        with patch.dict(os.environ, self.env), \
                patch.object(builtins, 'input', return_value='000000'), \
                contextlib.redirect_stdout(io.StringIO()), \
                self.assertRaises(SystemExit) as caught:
            f.run(['--probe'])
        self.assertEqual(str(caught.exception), '番号が一致しません')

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
                    patch.object(builtins, 'input', return_value='123456'), \
                    contextlib.redirect_stdout(io.StringIO()), \
                    self.assertRaises(SystemExit) as caught:
                f.run(['--probe'])
        self.assertIn('49321', str(caught.exception))

    def test_check_rows(self):
        out = io.StringIO()
        with patch.dict(os.environ, self.env), contextlib.redirect_stdout(out):
            f.run(['--check'])
        self.assertIn('OK  コンポジタ（niri か Hyprland）', out.getvalue())
        self.assertIn('OK  出力 eDP-1 1920x1080', out.getvalue())
        self.assertIn('USB 接続の iOS 端末 1 台', out.getvalue())


class SessionTests(unittest.TestCase):
    """GUI が使う Session で、実物の foxpen.py を一周させる。"""

    def test_gui_contract(self):
        events, lines, exits = [], [], []
        with tempfile.TemporaryDirectory() as directory:
            env = {'PATH': fake_path(directory)}

            def finished():
                return bool(exits)

            session = ui.Session(
                sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'foxpen.py'),
                dict(ui.DEFAULTS, probe=True, fps=60),
                on_line=lines.append, on_event=events.append, on_exit=exits.append,
                extra_env=env).start()
            deadline = time.monotonic() + 15
            while not any(e.get('event') == 'code' for e in events) and time.monotonic() < deadline:
                time.sleep(0.02)
            codes = [e for e in events if e.get('event') == 'code']
            self.assertTrue(codes, f'番号のイベントが来ない: {events} {lines}')
            self.assertEqual(codes[0]['value'], '123456')
            self.assertTrue(session.send_code(codes[0]['value']))

            while not finished() and time.monotonic() < deadline:
                time.sleep(0.02)
            session.close()

        self.assertTrue(finished(), f'終わらない: {lines}')
        kinds = [e.get('event') for e in events]
        self.assertIn('streaming', kinds, f'転送が始まらない: {lines}')
        self.assertEqual(kinds[-1], 'stop')
        self.assertEqual(events[-1]['reason'], 'eof')
        self.assertTrue(any(line.startswith('16384 16384') for line in lines), lines)


if __name__ == '__main__':
    unittest.main()