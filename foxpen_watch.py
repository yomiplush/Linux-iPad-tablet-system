#!/usr/bin/env python3
"""iPad の USB 接続を見て FoxPen GUI を起動する常駐処理。

GUI を閉じているときに iPad がつながったら、ここから GUI を起動する。
接続の開始は GUI の「開始」ボタンを押すまで行わない。接続が続いている
間に GUI を閉じた場合は、同じ接続では開き直さない（閉じた操作を尊重する）。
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


def session_env():
    """GUI を起動するための環境。systemd から空ならデスクトップから拾う。"""
    env = os.environ.copy()
    env.setdefault('XDG_RUNTIME_DIR', f'/run/user/{os.getuid()}')
    if env.get('WAYLAND_DISPLAY') or env.get('DISPLAY'):
        return env
    try:
        entries = os.listdir('/proc')
    except OSError:
        return env
    wayland = None
    x11 = None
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
        if found.get('WAYLAND_DISPLAY'):
            if wayland is None or comm in COMPOSITORS:
                wayland = found
        elif found.get('DISPLAY'):
            if x11 is None or comm in COMPOSITORS:
                x11 = found
    chosen = wayland or x11
    if chosen is not None:
        for key in SESSION_KEYS:
            if key in chosen:
                env.setdefault(key, chosen[key])
    return env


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
