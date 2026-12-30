"""Parts shared by the GUI and tests that do not depend on GTK.

When FOXPEN_EVENTS=1, foxpen.py prints one JSON object per line to stderr.
This module reads those lines and handles child process start/stop and six-digit delivery.
"""
import json
import glob
import os
import signal
import shutil
import subprocess
import sys
import threading

CONFIG_VERSION = 2
DEFAULTS = {'config_version': CONFIG_VERSION, 'probe': False, 'fps': 60,
            'quality': 80, 'scale': 1.0, 'port': 49321}


def config_path():
    base = os.environ.get('XDG_CONFIG_HOME') or os.path.join(os.path.expanduser('~'), '.config')
    return os.path.join(base, 'foxpen', 'gui.json')


def load_options(path=None):
    """Read saved settings. Works with defaults even when the file is corrupt."""
    options = dict(DEFAULTS)
    try:
        with open(path or config_path(), encoding='utf-8') as handle:
            saved = json.load(handle)
    except (OSError, ValueError):
        return options
    if isinstance(saved, dict):
        for key in DEFAULTS:
            if key in saved:
                options[key] = saved[key]
        try:
            version = int(saved.get('config_version', 1))
        except (TypeError, ValueError):
            version = 1
        # Up through 0.10, the default 24 was fixed as the "upper limit". Raise only the
        # old default once so that the 0.11 adaptive control takes effect.
        if version < 2 and options.get('fps') == 24:
            options['fps'] = DEFAULTS['fps']
    try:
        options['port'] = int(options.get('port', 49321))
    except (TypeError, ValueError):
        options['port'] = 49321
    return options


def save_options(options, path=None):
    target = path or config_path()
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with open(target, 'w', encoding='utf-8') as handle:
        json.dump({key: options.get(key, value) for key, value in DEFAULTS.items()},
                  handle, ensure_ascii=False, indent=2)


def backend_python(app_dir):
    """Choose a Python that has evdev installed.

    The GUI needs gi (GTK), so it runs with the system Python; only the virtual
    pen side uses the evdev-enabled venv. install.sh writes backend-python.
    """
    written = ''
    try:
        with open(os.path.join(app_dir, 'backend-python'), encoding='utf-8') as handle:
            written = handle.read().strip()
    except OSError:
        pass
    for candidate in (os.environ.get('FOXPEN_PYTHON'), written, sys.executable):
        if candidate and os.path.exists(candidate):
            return candidate
    return sys.executable


def usb_device_ids():
    """USB-connected iOS device IDs, or empty when usbmuxd is unavailable."""
    try:
        out = subprocess.check_output(
            ['idevice_id', '-l'], stderr=subprocess.DEVNULL, timeout=3)
    except (OSError, subprocess.SubprocessError):
        return []
    return out.decode('utf-8', 'replace').split()


def niri_socket():
    """niri IPC socket. If it is not in the environment, search the runtime directory."""
    sock = os.environ.get('NIRI_SOCKET')
    if sock and os.path.exists(sock):
        return sock
    runtime = os.environ.get('XDG_RUNTIME_DIR') or f'/run/user/{os.getuid()}'
    sockets = glob.glob(os.path.join(runtime, 'niri.*.sock'))
    if not sockets:
        return None
    sockets.sort(key=os.path.getmtime, reverse=True)
    return sockets[0]


def focus_niri_window(app_id, pid):
    """Bring the niri window to the front. Do nothing outside niri."""
    if not shutil.which('niri'):
        return False
    sock = niri_socket()
    if not sock:
        return False
    env = dict(os.environ, NIRI_SOCKET=sock)
    try:
        raw = subprocess.check_output(
            ['niri', 'msg', '--json', 'windows'], env=env, timeout=2)
        windows = json.loads(raw)
        candidates = [window for window in windows if window.get('app_id') == app_id]
        target = next((window for window in candidates if window.get('pid') == pid),
                      candidates[0] if candidates else None)
        if target is None:
            return False
        subprocess.run(
            ['niri', 'msg', 'action', 'focus-window', '--id', str(target['id'])],
            env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            check=True, timeout=2)
        return True
    except (OSError, subprocess.SubprocessError, ValueError, KeyError):
        return False


def command(python, script, options):
    """Arguments for starting foxpen.py."""
    args = [python, '-B', script, '--stats', '--auto']
    if options.get('probe'):
        args.append('--probe')
    args += ['--port', str(int(options.get('port', 49321)))]
    args += ['--fps', str(int(options.get('fps', DEFAULTS['fps']))),
             '--quality', str(int(options.get('quality', 80))),
             '--scale', f"{float(options.get('scale', 1.0)):g}"]
    return args


def cleanup_stale(script, exclude='foxpen_gui.py'):
    """Stop leftovers from a previous run (the same foxpen.py and inetcat), and return their PIDs.

    If the GUI crashes, foxpen.py and inetcat remain and occupy the iPad's single
    connection slot. Do not remove this process or the GUI.
    """
    stopped = []
    if not os.path.isdir('/proc'):
        return stopped
    me = os.getpid()
    for entry in os.listdir('/proc'):
        if not entry.isdigit():
            continue
        pid = int(entry)
        if pid == me:
            continue
        try:
            with open(f'/proc/{pid}/cmdline', 'rb') as handle:
                parts = handle.read().split(b'\0')
            with open(f'/proc/{pid}/comm', encoding='utf-8', errors='replace') as handle:
                comm = handle.read().strip()
        except OSError:
            continue
        line = b' '.join(parts).decode('utf-8', 'replace')
        if comm == 'inetcat' or (script in line and exclude not in line):
            try:
                os.kill(pid, signal.SIGTERM)
                stopped.append(pid)
            except OSError:
                pass
    return stopped


def parse_event(line):
    """Return a dict for a JSON event line, otherwise None."""
    if not line.startswith('{'):
        return None
    try:
        data = json.loads(line)
    except ValueError:
        return None
    if isinstance(data, dict) and 'event' in data:
        return data
    return None


class Session:
    """Run foxpen.py as a child process and pass lines and events to callbacks.

    Callbacks are called from the reader thread. GTK receives them through idle_add.
    """

    def __init__(self, python, script, options, on_line=None, on_event=None,
                 on_exit=None, extra_env=None):
        self.command_line = command(python, script, options)
        self.on_line = on_line or (lambda line: None)
        self.on_event = on_event or (lambda event: None)
        self.on_exit = on_exit or (lambda code: None)
        self.extra_env = extra_env or {}
        self.proc = None
        self.thread = None

    def start(self):
        env = dict(os.environ)
        env['FOXPEN_EVENTS'] = '1'
        env.update(self.extra_env)
        self.proc = subprocess.Popen(
            self.command_line, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True, bufsize=1, env=env,
            start_new_session=True)
        self.thread = threading.Thread(target=self._read, daemon=True)
        self.thread.start()
        return self

    def _read(self):
        for line in self.proc.stdout:
            line = line.rstrip('\n')
            event = parse_event(line)
            if event is None:
                self.on_line(line)
            else:
                self.on_event(event)
        code = self.proc.wait()
        self.close()
        self.on_exit(code)

    def send_code(self, code):
        """Pass the six digits to stdin."""
        if self.proc is None or self.proc.poll() is not None:
            return False
        try:
            self.proc.stdin.write(code.strip() + '\n')
            self.proc.stdin.flush()
        except (BrokenPipeError, OSError, ValueError):
            return False
        return True

    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def stop(self):
        """Stop with SIGTERM. foxpen.py lifts the pen and cleans up inetcat."""
        if self.running():
            try:
                self.proc.terminate()
            except OSError:
                pass

    def close(self):
        """Close the pipes. Call after exit."""
        for pipe in (getattr(self.proc, 'stdout', None), getattr(self.proc, 'stdin', None)):
            try:
                if pipe is not None:
                    pipe.close()
            except (OSError, ValueError):
                pass
