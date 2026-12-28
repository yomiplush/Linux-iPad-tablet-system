#!/usr/bin/env python3
"""iPad の USB 接続を見て FoxPen GUI を起動する常駐処理。

GUI が起動していれば GUI 自身が接続を検出して自動開始する。GUI を閉じて
いるときに iPad がつながったら、ここから GUI を起動する。接続が続いている
間に GUI を閉じた場合は、同じ接続では開き直さない（閉じた操作を尊重する）。
"""
import os
import subprocess
import sys
import time

APP_DIR = os.path.dirname(os.path.abspath(__file__))
GUI = os.path.join(APP_DIR, 'foxpen_gui.py')
PYTHON = os.environ.get('FOXPEN_GUI_PYTHON') or sys.executable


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
    """GUI を起動するための環境。systemd から空なら niri から拾う。"""
    env = os.environ.copy()
    env.setdefault('XDG_RUNTIME_DIR', f'/run/user/{os.getuid()}')
    if env.get('WAYLAND_DISPLAY') or env.get('DISPLAY'):
        return env
    try:
        entries = os.listdir('/proc')
    except OSError:
        return env
    for entry in entries:
        if not entry.isdigit():
            continue
        try:
            with open(f'/proc/{entry}/comm', encoding='utf-8') as handle:
                comm = handle.read().strip()
            if comm not in ('niri', 'Hyprland'):
                continue
            with open(f'/proc/{entry}/environ', 'rb') as handle:
                raw = handle.read().split(b'\0')
        except OSError:
            continue
        for item in raw:
            if b'=' not in item:
                continue
            key, _, value = item.partition(b'=')
            key = key.decode('utf-8', 'replace')
            if key in ('WAYLAND_DISPLAY', 'DISPLAY', 'NIRI_SOCKET',
                       'HYPRLAND_INSTANCE_SIGNATURE', 'XDG_RUNTIME_DIR'):
                env.setdefault(key, value.decode('utf-8', 'replace'))
        if env.get('WAYLAND_DISPLAY'):
            break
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
