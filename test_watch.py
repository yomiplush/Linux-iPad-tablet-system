"""Session environment completion tests for foxpen_watch."""
import os
import unittest
from unittest.mock import patch

import foxpen_watch as w


class SessionEnvironmentTests(unittest.TestCase):
    def test_fills_missing_niri_socket(self):
        env = {'WAYLAND_DISPLAY': 'wayland-1', 'XDG_RUNTIME_DIR': '/run/user/1000'}
        candidates = [
            ('niri', {'NIRI_SOCKET': '/run/user/1000/niri.sock',
                      'XDG_RUNTIME_DIR': '/run/user/1000'}),
            ('chrome', {'WAYLAND_DISPLAY': 'wayland-1',
                        'NIRI_SOCKET': '/run/user/1000/niri.sock',
                        'DBUS_SESSION_BUS_ADDRESS': 'unix:path=/run/user/1000/bus'}),
        ]
        w.merge_session_env(env, candidates)
        self.assertEqual(env['WAYLAND_DISPLAY'], 'wayland-1')
        self.assertEqual(env['NIRI_SOCKET'], '/run/user/1000/niri.sock')
        self.assertEqual(env['DBUS_SESSION_BUS_ADDRESS'],
                         'unix:path=/run/user/1000/bus')

    def test_does_not_mix_wayland_into_x11(self):
        env = {'DISPLAY': ':0'}
        candidates = [
            ('niri', {'WAYLAND_DISPLAY': 'wayland-1',
                      'NIRI_SOCKET': '/run/user/1000/niri.sock'}),
            ('i3', {'DISPLAY': ':0', 'XAUTHORITY': '/home/user/.Xauthority'}),
        ]
        w.merge_session_env(env, candidates)
        self.assertEqual(env['XAUTHORITY'], '/home/user/.Xauthority')
        self.assertNotIn('WAYLAND_DISPLAY', env)
        self.assertNotIn('NIRI_SOCKET', env)

    def test_xwayland_login_prefers_wayland(self):
        env = {'DISPLAY': ':0', 'XDG_SESSION_TYPE': 'wayland'}
        candidates = [
            ('niri', {'WAYLAND_DISPLAY': 'wayland-1',
                      'NIRI_SOCKET': '/run/user/1000/niri.sock'}),
            ('xterm', {'DISPLAY': ':0', 'XAUTHORITY': '/home/user/.Xauthority'}),
        ]
        w.merge_session_env(env, candidates)
        self.assertEqual(env['WAYLAND_DISPLAY'], 'wayland-1')
        self.assertEqual(env['NIRI_SOCKET'], '/run/user/1000/niri.sock')
        self.assertNotIn('XAUTHORITY', env)

    def test_keeps_existing_values(self):
        env = {'WAYLAND_DISPLAY': 'wayland-1', 'NIRI_SOCKET': '/mine.sock'}
        candidates = [
            ('niri', {'WAYLAND_DISPLAY': 'wayland-9',
                      'NIRI_SOCKET': '/other.sock',
                      'XDG_RUNTIME_DIR': '/run/user/1000'}),
        ]
        w.merge_session_env(env, candidates)
        self.assertEqual(env['WAYLAND_DISPLAY'], 'wayland-1')
        self.assertEqual(env['NIRI_SOCKET'], '/mine.sock')
        self.assertEqual(env['XDG_RUNTIME_DIR'], '/run/user/1000')

    def test_session_env_reads_candidates_when_empty(self):
        with patch.dict(os.environ, {}, clear=True), \
                patch.object(w, 'session_candidates', return_value=[
                    ('app', {'DISPLAY': ':0',
                             'XAUTHORITY': '/home/user/.Xauthority'})
                ]):
            env = w.session_env()
        self.assertEqual(env['DISPLAY'], ':0')
        self.assertEqual(env['XAUTHORITY'], '/home/user/.Xauthority')
        self.assertEqual(env['XDG_RUNTIME_DIR'], f'/run/user/{os.getuid()}')

    def test_wayland_environment_ignores_xwayland_private_display(self):
        env = {}
        candidates = [
            ('Xwayland', {'WAYLAND_DISPLAY': 'xwls-1',
                          'NIRI_SOCKET': '/run/user/1000/niri.sock',
                          'DISPLAY': ':0',
                          'XDG_SESSION_TYPE': 'wayland',
                          'XDG_RUNTIME_DIR': '/run/user/1000'}),
            ('krita', {'WAYLAND_DISPLAY': 'wayland-1',
                       'NIRI_SOCKET': '/run/user/1000/niri.sock',
                       'DISPLAY': ':0',
                       'XDG_SESSION_TYPE': 'wayland',
                       'XDG_RUNTIME_DIR': '/run/user/1000'}),
            ('gsr-ui', {'WAYLAND_DISPLAY': 'wayland-1',
                        'NIRI_SOCKET': '/run/user/1000/niri.sock',
                        'DISPLAY': ':0',
                        'XDG_SESSION_TYPE': 'wayland',
                        'XDG_RUNTIME_DIR': '/run/user/1000',
                        'XAUTHORITY': '/run/flatpak/Xauthority'}),
        ]
        w.merge_session_env(env, candidates)
        self.assertEqual(env['WAYLAND_DISPLAY'], 'wayland-1')
        self.assertEqual(env['NIRI_SOCKET'], '/run/user/1000/niri.sock')
        self.assertEqual(env['XDG_SESSION_TYPE'], 'wayland')
        self.assertNotIn('DISPLAY', env)
        self.assertNotIn('XAUTHORITY', env)


if __name__ == '__main__':
    unittest.main()
