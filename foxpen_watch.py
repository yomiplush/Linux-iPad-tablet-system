#!/usr/bin/env python3
"""Watch for an iPad USB connection and start the FoxPen GUI.

If an iPad connects while the GUI is closed, start the GUI from here. Do not
start a connection until the user presses Start in the GUI. If the GUI is
closed while a connection remains, do not reopen it for the same connection
(honor the close).
"""
import os
import subprocess
import sys
import time

APP_DIR = os.path.dirname(os.path.abspath(__file__))
GUI = os.path.join(APP_DIR, 'foxpen_gui.py')
PYTHON = os.environ.get('FOXPEN_GUI_PYTHON') or sys.executable
SESSION_KEYS = ('WAYLAND_DISPLAY', 'DISPLAY', 'XAUTHORITY', 'NIRI_SOCKET',
                'HYPRLAND_INSTANCE_SIGNATURE', 'SWAYSOCK', 'XDG_RUNTIME_DIR',
                'DBUS_SESSION_BUS_ADDRESS', 'XDG_SESSION_TYPE')
WAYLAND_KEYS = ('WAYLAND_DISPLAY', 'NIRI_SOCKET',
                'HYPRLAND_INSTANCE_SIGNATURE', 'SWAYSOCK')
WAYLAND_SESSION_KEYS = WAYLAND_KEYS + (
    'XDG_RUNTIME_DIR', 'DBUS_SESSION_BUS_ADDRESS', 'XDG_SESSION_TYPE')
X11_SESSION_KEYS = ('DISPLAY', 'XAUTHORITY', 'XDG_RUNTIME_DIR',
                    'DBUS_SESSION_BUS_ADDRESS', 'XDG_SESSION_TYPE')
# Xwayland's WAYLAND_DISPLAY is an internal Xwayland-only socket (xwls-*),
# not a display for launching normal Wayland clients.
WAYLAND_SOURCE_BLOCK = {'Xwayland'}
COMPOSITORS = {'niri', 'Hyprland', 'sway', 'gnome-shell', 'kwin_wayland',
               'Xorg', 'Xwayland', 'weston', 'plasmashell', 'ksmserver'}


def usb_present():
    try:
        out = subprocess.check_output(
            ['idevice_id', '-l'], stderr=subprocess.DEVNULL, timeout=3)
    except (OSError, subprocess.SubprocessError):
        return False
    return bool(out.split())


def gui_running():
    me = os.getpid()
    try:
        entries = os.listdir('/proc')
    except OSError:
        return False
    for entry in entries:
        if not entry.isdigit() or int(entry) == me:
            continue
        try:
            with open(f'/proc/{entry}/cmdline', 'rb') as handle:
                parts = handle.read().split(b'\0')
        except OSError:
            continue
        if any(part.endswith(b'/foxpen_gui.py') or part == b'foxpen_gui.py'
               for part in parts):
            return True
    return False


def session_kind(values):
    """Determine Wayland or X11 from environment variables."""
    if any(values.get(key) for key in WAYLAND_KEYS):
        return 'wayland'
    if values.get('DISPLAY'):
        return 'x11'
    return None


def preferred_session_kind(env):
    """Decide which display system to use from the environment of the process starting the GUI."""
    if env.get('WAYLAND_DISPLAY') or env.get('XDG_SESSION_TYPE') == 'wayland':
        return 'wayland'
    if any(env.get(key) for key in WAYLAND_KEYS[1:]):
        return 'wayland'
    if env.get('DISPLAY'):
        return 'x11'
    return None


def session_candidates():
    """Collect variables that can be passed to the GUI from desktop process environments."""
    candidates = []
    try:
        entries = os.listdir('/proc')
    except OSError:
        return candidates
    for entry in entries:
        if not entry.isdigit():
            continue
        try:
            with open(f'/proc/{entry}/comm', encoding='utf-8') as handle:
                comm = handle.read().strip()
            with open(f'/proc/{entry}/environ', 'rb') as handle:
                raw = handle.read().split(b'\0')
        except OSError:
            continue
        found = {}
        for item in raw:
            if b'=' not in item:
                continue
            key, _, value = item.partition(b'=')
            key = key.decode('utf-8', 'replace')
            if key in SESSION_KEYS:
                found[key] = value.decode('utf-8', 'replace')
        if found:
            candidates.append((comm, found))
    return candidates


def merge_session_env(env, candidates):
    """Fill in missing display variables. Do not change existing values or the display system."""
    kind = preferred_session_kind(env)
    if kind is None:
        kinds = {session_kind(values) for _, values in candidates}
        if 'wayland' in kinds:
            kind = 'wayland'
        elif 'x11' in kinds:
            kind = 'x11'
    if kind is None:
        return env
    if kind == 'wayland':
        keys = WAYLAND_SESSION_KEYS
        matches = [(comm, values) for comm, values in candidates
                   if comm not in WAYLAND_SOURCE_BLOCK
                   and session_kind(values) == 'wayland']
    else:
        keys = X11_SESSION_KEYS
        matches = [(comm, values) for comm, values in candidates
                   if session_kind(values) == 'x11']
    matches.sort(key=lambda item: (
        0 if item[0] in COMPOSITORS else 1,
        -sum(1 for key in keys if item[1].get(key))))
    for _, values in matches:
        for key in keys:
            if not env.get(key) and values.get(key):
                env[key] = values[key]
    return env


def session_env():
    """Environment for starting the GUI. Fill empty variables from the running desktop."""
    env = os.environ.copy()
    env.setdefault('XDG_RUNTIME_DIR', f'/run/user/{os.getuid()}')
    return merge_session_env(env, session_candidates())


def launch():
    env = session_env()
    if not (env.get('WAYLAND_DISPLAY') or env.get('DISPLAY')):
        return False
    try:
        subprocess.Popen(
            [PYTHON, GUI], env=env, stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=True)
    except OSError:
        return False
    return True


def main():
    launched = False
    while True:
        if usb_present():
            if not launched and (gui_running() or launch()):
                launched = True
                print('iPad connected; FoxPen GUI is up', flush=True)
        else:
            launched = False
        time.sleep(1)


if __name__ == '__main__':
    main()
