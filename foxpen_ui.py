"""GUI とテストで共有する、GTK に依存しない部分。

foxpen.py は `FOXPEN_EVENTS=1` のとき、stderr に 1 行ずつ JSON を出す。
ここではその読み取りと、子プロセスの起動・停止・6 桁の受け渡しを持つ。
"""
import json
import os
import signal
import subprocess
import sys
import threading

DEFAULTS = {'probe': False, 'fps': 24, 'quality': 80, 'scale': 1.0,
            'transport': 'usb', 'host': '', 'mode': 'mirror', 'rotation': 'auto',
            'port': 49321}


def config_path():
    base = os.environ.get('XDG_CONFIG_HOME') or os.path.join(os.path.expanduser('~'), '.config')
    return os.path.join(base, 'foxpen', 'gui.json')


def load_options(path=None):
    """保存した設定を読む。壊れていても既定値で動く。"""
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
    if options['transport'] not in ('usb', 'wifi'):
        options['transport'] = 'usb'
    if options['mode'] not in ('mirror', 'extend'):
        options['mode'] = 'mirror'
    if options['rotation'] not in ('auto', '0', '90', '180', '270'):
        options['rotation'] = 'auto'
    try:
        options['port'] = int(options.get('port', 49321))
    except (TypeError, ValueError):
        options['port'] = 49321
    options['host'] = str(options.get('host') or '')
    return options


def save_options(options, path=None):
    target = path or config_path()
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with open(target, 'w', encoding='utf-8') as handle:
        json.dump({key: options.get(key, value) for key, value in DEFAULTS.items()},
                  handle, ensure_ascii=False, indent=2)


def backend_python(app_dir):
    """evdev が入っている Python を選ぶ。

    GUI は gi（GTK）が要るので system の python で動かし、仮想ペンを作る
    側だけ evdev 入りの venv を使う。install.sh が backend-python に書く。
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


def command(python, script, options):
    """foxpen.py の起動引数。"""
    args = [python, '-B', script, '--stats']
    if options.get('probe'):
        args.append('--probe')
    if options.get('transport') == 'wifi':
        args += ['--transport', 'wifi', '--host', str(options.get('host', ''))]
    args += ['--mode', str(options.get('mode', 'mirror')),
             '--rotation', str(options.get('rotation', 'auto')),
             '--port', str(int(options.get('port', 49321)))]
    args += ['--fps', str(int(options.get('fps', 24))),
             '--quality', str(int(options.get('quality', 80))),
             '--scale', f"{float(options.get('scale', 1.0)):g}"]
    return args


def cleanup_stale(script, exclude='foxpen_gui.py'):
    """前回の残り（同じ foxpen.py と inetcat）を止めて、PID の一覧を返す。

    GUI が異常終了すると foxpen.py と inetcat が残り、iPad 側の 1 本だけの
    接続枠を塞いでいた。自分自身と GUI は消さない。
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
    """JSON イベントの行なら dict、それ以外は None。"""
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
    """foxpen.py を子プロセスとして動かし、行とイベントをコールバックへ渡す。

    コールバックは読み取りスレッドから呼ばれる。GTK 側は idle_add で受ける。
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
        """6 桁を stdin へ渡す。"""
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
        """SIGTERM で止める。foxpen.py がペンを離して inetcat も片付ける。"""
        if self.running():
            try:
                self.proc.terminate()
            except OSError:
                pass

    def close(self):
        """パイプを閉じる。終了後に呼ぶ。"""
        for pipe in (getattr(self.proc, 'stdout', None), getattr(self.proc, 'stdin', None)):
            try:
                if pipe is not None:
                    pipe.close()
            except (OSError, ValueError):
                pass