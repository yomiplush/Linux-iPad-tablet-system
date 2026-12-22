"""foxpen.py の単体テスト。実機と USB がなくても全て通る。"""
import contextlib
import io
import json
import os
import threading
import time
import unittest
from unittest.mock import call, patch

import foxpen as f

JPEG = bytes.fromhex('ffd80102ffd9')


class SampleTests(unittest.TestCase):
    def test_pressure(self):
        self.assertEqual(f.sample(b'P 0 1 .5 1', 1), (0, 32767, 2048, 1))
        self.assertEqual(f.sample(b'P .5 .5 1 0', 1), (16384, 16384, 0, 0))
        self.assertEqual(f.sample(b'P 1 1 1 1', 1)[2], 4095)

    def test_gamma(self):
        self.assertGreater(f.sample(b'P 0 0 .5 1', .7)[2], 2048)
        self.assertEqual(f.sample(b'P 0 0 0 1', 1)[2], 1, '接触中は最低値 1 を出す')
        self.assertEqual(f.sample(b'P 0 0 0 0', 1)[2], 0, '離したら 0')

    def test_invalid(self):
        for data in (b'P nan 0 0 1', b'P 1 0 1.1 1', b'P 0 -1 1 0', b'P 0 0 1 2', b'X',
                     b'P 0 0 0 1 9', b'\n'):
            with self.assertRaises(ValueError, msg=data):
                f.sample(data, 1)


class FrameTests(unittest.TestCase):
    def test_header(self):
        self.assertEqual(f.frame(JPEG), bytes.fromhex('00000006') + JPEG)

    def test_rejects(self):
        for data in (b'', b'\xff\xd8', b'\xff\xd8abc', b'\xff\xd8' + b'x' * f.MAX_FRAME + b'\xff\xd9'):
            with self.assertRaises(ValueError):
                f.frame(data)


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
        self.assertLess(time.monotonic() - started, 2.0, '期限を過ぎても戻らない')


class LinkTests(unittest.TestCase):
    def test_ack_and_lift(self):
        link = f.Link(io.BytesIO(b'OK\nP 1 0 1 1\nP .5 .5 0 0\n'), 'ui', 1)
        with patch.object(f, 'emit') as emit:
            link.serve()
        self.assertEqual(emit.call_args_list, [
            call('ui', (32767, 0, 4095, 1)),
            call('ui', (16384, 16384, 0, 0)),
            call('ui', (16384, 16384, 0, 0)),
        ], '最後の 1 組は必ずペンを離す')
        self.assertEqual(link.reason, 'eof')
        self.assertTrue(link.stop.is_set())

    def test_ack_callback(self):
        acked = []
        f.Link(io.BytesIO(b'OK\n'), None, 1, on_ack=lambda: acked.append(1)).serve()
        self.assertEqual(acked, [1])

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


class FakeChannel:
    """stream() 用の最小の相手。実プロセスもソケットも使わない。"""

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


class StreamTests(unittest.TestCase):
    def setUp(self):
        self.channel = FakeChannel()
        self.args = f.options([])
        self.args.write_timeout = 0.5
        self.stats = f.Stats()

    def test_ack_timeout(self):
        link = f.Link(io.BytesIO(b''), None, 1)
        self.args.ack_timeout = 0.05
        with patch.object(f.sp, 'check_output', return_value=JPEG):
            f.stream(self.channel, link, 'DP-1', self.args, self.stats)
        self.assertEqual(link.reason, 'ack')
        self.assertEqual(self.stats.frames, 1)

    def test_peer_exit(self):
        self.channel._alive = False
        link = f.Link(io.BytesIO(b''), None, 1)
        with patch.object(f.sp, 'check_output', return_value=JPEG):
            f.stream(self.channel, link, 'DP-1', self.args, self.stats)
        self.assertEqual(link.reason, 'peer')

    def test_capture_failure(self):
        link = f.Link(io.BytesIO(b''), None, 1)
        error = f.sp.CalledProcessError(1, ['grim'])
        with patch.object(f.sp, 'check_output', side_effect=error):
            f.stream(self.channel, link, 'DP-1', self.args, self.stats)
        self.assertEqual(link.reason, 'capture')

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


class OptionTests(unittest.TestCase):
    def test_defaults(self):
        args = f.options([])
        self.assertEqual((args.fps, args.gamma, args.quality, args.scale), (24, 1.0, 80, 1.0))
        self.assertEqual((args.ack_timeout, args.write_timeout, args.capture_timeout), (4.0, 2.0, 3.0))
        self.assertIsNone(args.output)
        self.assertFalse(args.probe or args.check or args.stats)

    def test_ranges(self):
        for argv in (['--gamma', '0.1'], ['--gamma', '5'], ['--fps', '0'], ['--fps', '61'],
                     ['--quality', '0'], ['--quality', '101'], ['--ack-timeout', '0'],
                     ['--scale', '0.1'], ['--scale', '1.5']):
            with self.assertRaises(SystemExit, msg=argv), contextlib.redirect_stderr(io.StringIO()):
                f.options(argv)


class OutputTests(unittest.TestCase):
    """niri と Hyprland の出力情報を同じ形にそろえ、1 台に絞れることを確認する。"""
    NIRI = {'name': 'eDP-1', 'current_mode': 0,
            'logical': {'x': 0, 'y': 0, 'width': 1920, 'height': 1080, 'scale': 1.0},
            'modes': [{'width': 1920, 'height': 1080, 'refresh_rate': 60000}]}
    ONE = [{'name': 'eDP-1', 'width': 1920, 'height': 1080, 'scale': 1.0, 'rotated': False}]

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
            {'name': 'eDP-1', 'width': 1920, 'height': 1080, 'scale': 1.0, 'transform': 0},
            {'name': 'DP-1', 'width': 1080, 'height': 1920, 'scale': 1.0, 'transform': 1}])
        self.assertEqual([entry['rotated'] for entry in entries], [False, True])

    def test_monitor_choice(self):
        with patch.object(f, 'niri_outputs', return_value=self.ONE), \
                patch.object(f, 'hyprland_outputs', return_value=None):
            self.assertEqual(f.monitor()['name'], 'eDP-1')
            self.assertEqual(f.monitor('eDP-1')['width'], 1920)
            with self.assertRaises(SystemExit):
                f.monitor('HDMI-A-1')

    def test_monitor_requires_one_output(self):
        two = self.ONE + [{'name': 'DP-1', 'width': 2560, 'height': 1440,
                           'scale': 1.0, 'rotated': False}]
        with patch.object(f, 'niri_outputs', return_value=two):
            with self.assertRaises(SystemExit) as caught:
                f.monitor()
        self.assertIn('1 台', str(caught.exception))

    def test_monitor_rejects_rotation(self):
        with patch.object(f, 'niri_outputs', return_value=[dict(self.ONE[0], rotated=True)]):
            with self.assertRaises(SystemExit) as caught:
                f.monitor()
        self.assertIn('回転', str(caught.exception))

    def test_niri_falls_back_to_hyprland(self):
        with patch.object(f, 'niri_outputs', return_value=None), \
                patch.object(f, 'hyprland_outputs', return_value=self.ONE):
            self.assertEqual(f.monitor()['name'], 'eDP-1')

    def test_no_compositor(self):
        with patch.object(f, 'niri_outputs', return_value=None), \
                patch.object(f, 'hyprland_outputs', return_value=None):
            with self.assertRaises(SystemExit) as caught:
                f.monitor()
        self.assertIn('niri', str(caught.exception))

class LocalnetTests(unittest.TestCase):
    def test_allowed(self):
        for host in ('192.168.2.23', '10.0.0.5', '172.20.1.9', '127.0.0.1',
                     '100.113.121.112', 'fe80::1', 'fd7a:115c:a1e0::1', 'ipad.local'):
            self.assertTrue(f.localnet(host), host)

    def test_rejected(self):
        for host in ('8.8.8.8', 'example.com', '::1a2b', '', '1.1.1.1'):
            self.assertFalse(f.localnet(host), host)


class WifiTests(unittest.TestCase):
    def test_connect_and_send(self):
        import socket
        server = socket.socket()
        server.bind(('127.0.0.1', 0))
        server.listen(1)
        port = server.getsockname()[1]
        received = []

        def accept():
            conn, _ = server.accept()
            with conn:
                received.append(conn.recv(64))

        thread = threading.Thread(target=accept, daemon=True)
        thread.start()
        channel = f.connect_wifi('127.0.0.1', port, 2)
        try:
            channel.send(b'hello', 1)
        finally:
            channel.close()
        thread.join(2)
        server.close()
        self.assertEqual(received, [b'hello'])

    def test_rejects_public(self):
        with self.assertRaises(SystemExit) as caught:
            f.connect_wifi('8.8.8.8', 49321, 1)
        self.assertIn('LAN', str(caught.exception))

    def test_refused(self):
        import socket
        probe = socket.socket()
        probe.bind(('127.0.0.1', 0))
        port = probe.getsockname()[1]
        probe.close()
        with self.assertRaises(SystemExit) as caught:
            f.connect_wifi('127.0.0.1', port, 1)
        self.assertIn('接続できません', str(caught.exception))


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


if __name__ == '__main__':
    unittest.main()