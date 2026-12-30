#!/usr/bin/env python3
"""FoxPen USB 0.11 — PC 側。

Wayland の出力（niri / Hyprland / sway）は grim、X11 は maim で JPEG にし、
USB（inetcat / usbmuxd）経由で iPad へ送る。iPad から届く P イベントを
uinput の仮想ペンへ流し、K undo / K redo を仮想キーボードで送る。
仕様は 設計書.md を参照。
"""
import argparse
import json
import math
import os
import re
import select
import shutil
import signal
import struct
import subprocess as sp
import sys
import threading
import time
from contextlib import ExitStack

MAX_FRAME = 16_000_000
LINE_LIMIT = 160
PORT = 49321
HELLO_TIMEOUT = 8.0
SCAN_PORTS = 10
SCAN_WAIT = 1.0
SCAN_INTERVAL = 1.0
PROBE_WAIT = 0.5
RETRY_WAIT = 1.0
CAPTURE_RETRIES = 2
CAPTURE_RETRY_WAIT = 0.15
RETRY_REASONS = frozenset({'eof', 'peer', 'ack', 'write'})
EXIT_ENV = 1
EXIT_LINK = 2

# 停止理由。実機で症状を切り分けるため、終了メッセージと終了コードに使う。
REASONS = {
    'user': 'ユーザー操作で停止しました',
    'eof': 'iPad との接続が切れました',
    'packet': 'プロトコル違反のデータを受信しました',
    'ack': '画面の受信確認がタイムアウトしました',
    'write': '送信がタイムアウトしました（iPad が読み取っていません）',
    'capture': '画面取得に失敗しました',
    'peer': 'inetcat が終了しました',
}


def event(name, **fields):
    """GUI 向けの 1 行 JSON。FOXPEN_EVENTS が立っているときだけ stderr に出る。"""
    if os.environ.get('FOXPEN_EVENTS'):
        print(json.dumps({'event': name, **fields}, ensure_ascii=False),
              file=sys.stderr, flush=True)


def niri_entries(data):
    """niri msg --json outputs の結果を共通の形にそろえる。

    回転は logical の縦横と現在のモードの縦横を比べて判定する。niri の
    transform は表記が変わりうるので、値そのものには依存しない。
    """
    entries = []
    for entry in data.values():
        logical = entry.get('logical')
        if not logical:
            continue  # 無効な出力
        width, height = int(logical['width']), int(logical['height'])
        scale = float(logical.get('scale') or 1)
        rotated = False
        modes = entry.get('modes') or []
        index = entry.get('current_mode')
        if isinstance(index, int) and 0 <= index < len(modes):
            mode = modes[index]
            rotated = (round(mode['width'] / scale), round(mode['height'] / scale)) != (width, height)
        entries.append({'name': entry['name'], 'width': width, 'height': height,
                        'x': int(logical.get('x') or 0), 'y': int(logical.get('y') or 0),
                        'scale': scale, 'rotated': rotated})
    return entries


def hyprland_entries(monitors):
    """hyprctl -j monitors の結果を共通の形にそろえる。"""
    return [{'name': m['name'], 'width': int(m['width']), 'height': int(m['height']),
             'x': int(m.get('x') or 0), 'y': int(m.get('y') or 0),
             'scale': float(m.get('scale', 1)), 'rotated': m.get('transform', 0) != 0}
            for m in monitors]


def niri_outputs():
    """niri の有効な出力。niri でなければ None。"""
    if not shutil.which('niri'):
        return None
    try:
        data = json.loads(sp.check_output(
            ['niri', 'msg', '--json', 'outputs'], timeout=3, stderr=sp.DEVNULL))
    except (OSError, sp.SubprocessError, json.JSONDecodeError, ValueError):
        return None
    return niri_entries(data)


def hyprland_outputs():
    """Hyprland の出力。Hyprland でなければ None。"""
    if not shutil.which('hyprctl'):
        return None
    try:
        monitors = json.loads(sp.check_output(
            ['hyprctl', '-j', 'monitors'], timeout=3, stderr=sp.DEVNULL))
    except (OSError, sp.SubprocessError, json.JSONDecodeError, ValueError):
        return None
    return hyprland_entries(monitors)


def sway_entries(outputs):
    """swaymsg -t get_outputs -r の結果を共通の形にそろえる。"""
    entries = []
    for output in outputs:
        if not output.get('active', True):
            continue
        rect = output.get('rect') or {}
        width = int(rect.get('width') or 0)
        height = int(rect.get('height') or 0)
        if width <= 0 or height <= 0:
            continue
        transform = output.get('transform', 'normal')
        entries.append({
            'name': output['name'], 'width': width, 'height': height,
            'x': int(rect.get('x') or 0), 'y': int(rect.get('y') or 0),
            'scale': float(output.get('scale') or 1),
            'rotated': transform not in (None, 'normal', 0, '0')})
    return entries


def sway_outputs():
    """sway の出力。sway でなければ None。"""
    if not shutil.which('swaymsg'):
        return None
    try:
        outputs = json.loads(sp.check_output(
            ['swaymsg', '-t', 'get_outputs', '-r'], timeout=3, stderr=sp.DEVNULL))
    except (OSError, sp.SubprocessError, json.JSONDecodeError, ValueError):
        return None
    return sway_entries(outputs)


X11_OUTPUT = re.compile(
    r'^(\S+) connected(?: primary)? (\d+)x(\d+)\+(-?\d+)\+(-?\d+)(.*)$')


def x11_entries(text):
    """xrandr --query の出力を共通の形にそろえる。"""
    entries = []
    for line in text.splitlines():
        match = X11_OUTPUT.match(line)
        if match is None:
            continue
        name, width, height, x, y, rest = match.groups()
        before_paren = rest.split('(', 1)[0]
        rotated = any(token in ('left', 'right', 'inverted')
                      for token in before_paren.split())
        entries.append({
            'name': name, 'width': int(width), 'height': int(height),
            'x': int(x), 'y': int(y), 'scale': 1.0, 'rotated': rotated})
    return entries


def x11_outputs():
    """X11 の出力。xrandr が使えなければ None。"""
    if not os.environ.get('DISPLAY') or not shutil.which('xrandr'):
        return None
    try:
        text = sp.check_output(
            ['xrandr', '--query'], timeout=3, stderr=sp.DEVNULL).decode('utf-8', 'replace')
    except (OSError, sp.SubprocessError):
        return None
    return x11_entries(text)


def wayland_session():
    """Wayland のセッションで動いているか。"""
    return bool(os.environ.get('WAYLAND_DISPLAY')
                or os.environ.get('XDG_SESSION_TYPE') == 'wayland')


def layout_of(entries):
    """出力をまとめた論理座標の外接矩形。绝对デバイスはこの全体に写る。"""
    left = min(entry['x'] for entry in entries)
    top = min(entry['y'] for entry in entries)
    right = max(entry['x'] + entry['width'] for entry in entries)
    bottom = max(entry['y'] + entry['height'] for entry in entries)
    return {'x': left, 'y': top, 'width': right - left, 'height': bottom - top}


def choose_output(found, name, capture):
    if not found:
        raise SystemExit('有効な出力がありません')
    layout = layout_of(found)
    if name is not None:
        chosen = next((entry for entry in found if entry['name'] == name), None)
        if chosen is None:
            raise SystemExit(f'出力 {name} が見つかりません（'
                             + ', '.join(entry['name'] for entry in found) + '）')
    else:
        if len(found) != 1:
            names = ', '.join(entry['name'] for entry in found)
            raise SystemExit(f'ミラーには出力を 1 台にしてください（今は {names}）。'
                             '2 台あるときは --output で iPad に送る 1 台を選べます')
        chosen = found[0]
    if chosen['rotated']:
        raise SystemExit(f'出力 {chosen["name"]} が回転しています。回転なしで使ってください')
    return dict(chosen, layout=layout, capture=capture)


def monitor(name=None):
    """iPad に送る出力を 1 台決める。拡張は 0.6 で削除した。"""
    for find in (niri_outputs, hyprland_outputs, sway_outputs):
        found = find()
        if found is None:
            continue
        return choose_output(found, name, 'grim')
    if wayland_session():
        raise SystemExit('この Wayland セッションは未対応です（niri / Hyprland / sway に対応）。'
                         'X11 セッションで実行するか、対応コンポジタで使ってください')
    found = x11_outputs()
    if found is not None:
        return choose_output(found, name, 'maim')
    raise SystemExit('画面の出力を取得できません。X11 か niri / Hyprland / sway の'
                     'セッションで実行してください')


def tablet():
    """ペン用の仮想デバイスを作る。"""
    from evdev import AbsInfo, UInput, ecodes as e

    def axis(code, top, resolution):
        return code, AbsInfo(0, 0, top, 0, 0, resolution)

    return UInput(
        {e.EV_KEY: [e.BTN_TOOL_PEN, e.BTN_TOUCH, e.BTN_STYLUS],
         e.EV_ABS: [axis(e.ABS_X, 32767, 128),
                    axis(e.ABS_Y, 32767, 160),
                    axis(e.ABS_PRESSURE, 4095, 0)]},
        name='FoxPen USB Tablet', bustype=e.BUS_USB,
        input_props=[e.INPUT_PROP_DIRECT])


def keyboard():
    """元に戻す・やり直し用の仮想キーボードを作る。"""
    from evdev import UInput, ecodes as e

    return UInput(
        {e.EV_KEY: [e.KEY_LEFTCTRL, e.KEY_LEFTSHIFT, e.KEY_Z]},
        name='FoxPen USB Keyboard', bustype=e.BUS_USB)


SHORTCUTS = {
    b'undo': ('KEY_LEFTCTRL', 'KEY_Z'),
    b'redo': ('KEY_LEFTCTRL', 'KEY_LEFTSHIFT', 'KEY_Z'),
}


def press_keys(ui, names):
    """修飾キーを押したままキーを打ち、必ず全部離す。"""
    from evdev import ecodes as e

    codes = [getattr(e, name) for name in names]
    try:
        for code in codes:
            ui.write(e.EV_KEY, code, 1)
        ui.syn()
        time.sleep(0.02)
    finally:
        for code in reversed(codes):
            ui.write(e.EV_KEY, code, 0)
        ui.syn()


def sample(line, gamma, screen=None):
    """1 行の P イベントを、仮想ペンへ書く値に変換する。

    screen を渡すと、iPad が映している出力の矩形へ写す。出力が 1 台なら
    従来と同じ 0〜32767 の全体写像になる。
    """
    name, *values = line.split()
    if name != b'P' or len(values) != 4 or values[3] not in (b'0', b'1'):
        raise ValueError('Invalid sample')
    x, y, p = map(float, values[:3])
    if not all(0 <= v <= 1 for v in (x, y, p)):
        raise ValueError('Out of bounds')
    down = int(values[3])
    if screen is None:
        ax, ay = x, y
    else:
        box = screen['layout']
        ax = (screen['x'] + x * screen['width'] - box['x']) / box['width']
        ay = (screen['y'] + y * screen['height'] - box['y']) / box['height']
    ax = min(1.0, max(0.0, ax))
    ay = min(1.0, max(0.0, ay))
    return (round(32767 * ax), round(32767 * ay),
            max(1, round(4095 * p ** gamma)) if down else 0, down)


def emit(ui, data):
    """1 組のイベントとして同期送信する。"""
    from evdev import ecodes as e
    x, y, p, down = data
    ui.write(e.EV_KEY, e.BTN_TOUCH, down)
    ui.write(e.EV_KEY, e.BTN_TOOL_PEN, down)
    ui.write(e.EV_ABS, e.ABS_X, x)
    ui.write(e.EV_ABS, e.ABS_Y, y)
    ui.write(e.EV_ABS, e.ABS_PRESSURE, p)
    ui.syn()


def frame(data):
    """4 バイトの長さと JPEG 本体を組み立てる。"""
    if len(data) < 4 or len(data) > MAX_FRAME:
        raise ValueError('Invalid JPEG size')
    if not data.startswith(b'\xff\xd8') or not data.endswith(b'\xff\xd9'):
        raise ValueError('Invalid JPEG')
    return struct.pack('!I', len(data)) + data


def write_frame(fd, payload, timeout):
    """期限付きで全バイトを書く。詰まったら TimeoutError。

    0.1 では stdin への書き込みに期限がなく、iPad が読み取らないと
    プロセスがそのまま止まっていた。
    """
    view = memoryview(payload)
    deadline = time.monotonic() + timeout
    while view:
        left = deadline - time.monotonic()
        if left <= 0 or not select.select([], [fd], [], left)[1]:
            raise TimeoutError('write timeout')
        try:
            view = view[os.write(fd, view):]
        except BlockingIOError:
            continue


def percentile(values, q):
    """最も近い順位のパーセンタイル。値がなければ 0。"""
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, round(q / 100 * (len(ordered) - 1))))
    return ordered[index]


class Stats:
    """取得時間と受信確認の往復時間を記録する。

    「取得」は grim の実行時間、「受信確認」は送信から OK が届くまで。
    設計書 7.3 の切り分けはこの 2 つを別々に測るところから始める。
    """
    WINDOW = 5.0

    def __init__(self):
        self.captures = []
        self.acks = []
        self.frames = 0
        self.started = time.monotonic()
        self.window_start = self.started
        self.window_frames = 0

    def frame_sent(self, capture_s):
        self.frames += 1
        self.window_frames += 1
        self.captures.append(capture_s)

    def ack_received(self, ack_s):
        self.acks.append(ack_s)

    def due(self):
        return time.monotonic() - self.window_start >= self.WINDOW

    def report(self):
        elapsed = max(1e-6, time.monotonic() - self.window_start)
        recent_capture = self.captures[-60:]
        recent_ack = self.acks[-60:]
        line = (f'{self.window_frames / elapsed:5.1f} fps  '
                f'取得 {percentile(recent_capture, 50) * 1000:4.0f} ms  '
                f'受信確認 {percentile(recent_ack, 50) * 1000:4.0f} ms')
        self.window_start = time.monotonic()
        self.window_frames = 0
        return line

    def summary(self):
        elapsed = max(1e-6, time.monotonic() - self.started)
        return (f'合計 {self.frames} 枚 {self.frames / elapsed:.1f} fps  '
                f'取得 p50 {percentile(self.captures, 50) * 1000:.0f} ms / '
                f'p95 {percentile(self.captures, 95) * 1000:.0f} ms  '
                f'受信確認 p50 {percentile(self.acks, 50) * 1000:.0f} ms / '
                f'p95 {percentile(self.acks, 95) * 1000:.0f} ms')

    def restart_window(self):
        """再接続後は、待っていた時間を fps に含めない。"""
        self.window_start = time.monotonic()
        self.window_frames = 0


class AdaptiveFrameRate:
    """画面取得と受信確認の実測から、送信間隔の目標を自動調整する。

    目標は実測時間の逆数（端数は四捨五入）で、コンストラクタの上限を超えない。
    処理が目標より遅いフレームでは待ちを入れないため、実測どおりの可変
    フレームレートになる。単発の遅れは指数移動平均でならす。
    """

    SMOOTHING = 0.2

    def __init__(self, maximum):
        self.maximum = max(1, min(60, int(maximum)))
        self.work = None
        self.target = self.maximum

    def observe(self, capture_s, ack_s):
        work = capture_s + ack_s
        if not math.isfinite(work) or work <= 0:
            return self.target
        if self.work is None:
            self.work = work
        else:
            self.work += self.SMOOTHING * (work - self.work)
        self.target = max(1, min(self.maximum, int(1.0 / self.work + 0.5)))
        return self.target


class Link:
    """ペン入力とタッチショートカットの受信スレッド。

    停止理由と最終座標を保持し、終了時には必ずペンを離す。押下が残ると
    Krita 側で線が引きっぱなしになるため、解放は finally に置く。
    """

    def __init__(self, stream, ui, gamma, on_ack=None, screen=None, keyboard=None):
        self.stream = stream
        self.ui = ui
        self.gamma = gamma
        self.screen = screen
        self.on_ack = on_ack
        self.keyboard = keyboard
        self.ready = threading.Event()
        self.stop = threading.Event()
        self.reason = None
        self.last = (0, 0)
        self.thread = None

    def start(self):
        self.thread = threading.Thread(target=self.serve, daemon=True)
        self.thread.start()
        return self

    def fail(self, reason):
        if self.reason is None:
            self.reason = reason
        self.stop.set()
        self.ready.set()

    def join(self, timeout=2.0):
        if self.thread is not None and self.thread is not threading.current_thread():
            self.thread.join(timeout)

    def serve(self):
        try:
            while not self.stop.is_set():
                line = self.stream.readline(LINE_LIMIT)
                if not line:
                    self.fail('eof')
                    break
                if line == b'OK\n':
                    self.ready.set()
                    if self.on_ack is not None:
                        self.on_ack()
                    continue
                if not line.endswith(b'\n'):
                    raise ValueError('Packet too long')
                if line.startswith(b'K '):
                    action = line[2:-1]
                    if action not in SHORTCUTS:
                        raise ValueError('Unknown action')
                    if self.keyboard is not None:
                        try:
                            press_keys(self.keyboard, SHORTCUTS[action])
                        except OSError as exc:
                            print(f'仮想キーボードの入力に失敗しました: {exc}', file=sys.stderr)
                    continue
                point = sample(line, self.gamma, self.screen)
                self.last = point[:2]
                if self.ui is None:
                    print(*point, flush=True)
                else:
                    emit(self.ui, point)
        except ValueError:
            self.fail('packet')
        finally:
            self.stop.set()
            self.ready.set()
            if self.ui is not None:
                emit(self.ui, (*self.last, 0, 0))


def capture_command(output, args=None, probe=False):
    """選択した取得バックエンドのコマンドを返す。"""
    if isinstance(output, dict) and output.get('capture') == 'maim':
        quality = 8 if probe else max(1, min(10, round(args.quality / 10)))
        geometry = f"{output['width']}x{output['height']}+{output['x']}+{output['y']}"
        return ['maim', '-q', '-f', 'jpg', '-m', str(quality), '-g', geometry]
    name = output['name'] if isinstance(output, dict) else output
    command = ['grim', '-c', '-o', name]
    if probe:
        return command + ['-s', '1', '-t', 'jpeg', '-q', '80', '-']
    return command + ['-s', f'{args.scale:g}', '-t', 'jpeg', '-q', str(args.quality), '-']


def capture_probe(output, timeout=3.0):
    """画面取得バックエンドが実際に 1 枚取れるかを試す。"""
    backend = output.get('capture', 'grim') if isinstance(output, dict) else 'grim'
    try:
        data = sp.check_output(capture_command(output, probe=True), timeout=timeout)
    except sp.TimeoutExpired:
        return False, f'{timeout:g} 秒で返りません（画面スリープか {backend} を確認）'
    except (sp.CalledProcessError, OSError) as exc:
        return False, str(exc)
    if not data.startswith(b'\xff\xd8'):
        return False, 'JPEG が返りません'
    return True, f'{len(data) // 1024} KB'


def check(args=None):
    """依存と環境を読み取り専用で検査する。"""
    rows = []
    notes = []

    def add(ok, label, hint=''):
        rows.append((ok, label, hint))

    add(sys.version_info >= (3, 9), f'Python {sys.version.split()[0]}', '3.9 以上が必要')
    add(bool(shutil.which('systemd-inhibit')), 'systemd-inhibit（画面スリープ抑止）',
        'systemd の標準コマンドを入れる')
    for command, hint in (('idevice_id', 'libusbmuxd を入れる'),
                          ('inetcat', 'libimobiledevice を入れる')):
        add(bool(shutil.which(command)), command, hint)
    try:
        import evdev  # noqa: F401
        add(True, 'python-evdev')
    except ImportError:
        add(False, 'python-evdev', 'python3-evdev / python-evdev を入れる')

    try:
        chosen = monitor()
        add(True, f'画面 {chosen["name"]} {chosen["width"]}x{chosen["height"]}'
                  f'（{chosen["capture"]}）',
            '回転なしの出力を 1 台だけにする')
        ok, detail = capture_probe(chosen)
        add(ok, f'画面取得 {chosen["capture"]} {detail}',
            '画面がスリープしていないか、取得ツールとセッションを確認する')
    except SystemExit as exc:
        add(False, f'画面: {exc}', 'X11 か niri / Hyprland / sway のセッションで実行する')
    except (OSError, sp.SubprocessError, json.JSONDecodeError, KeyError) as exc:
        add(False, f'画面: {exc}', 'デスクトップのセッションで実行する')

    if shutil.which('idevice_id'):
        try:
            ids = sp.check_output(['idevice_id', '-l']).decode().split()
            add(len(ids) == 1, f'USB 接続の iOS 端末 {len(ids)} 台',
                '1 台だけ接続しロックを解除する')
        except (OSError, sp.SubprocessError) as exc:
            add(False, f'idevice_id: {exc}', 'usbmuxd の状態を確認する')

    add(os.geteuid() != 0, '一般ユーザーで実行', 'root では起動しない')
    writable = os.access('/dev/uinput', os.W_OK)
    notes.append(('OK ' if writable else 'NG ') + '/dev/uinput へ書き込み可能'
                 + ('' if writable else '  → run.sh から起動すると一時 ACL を追加する（--probe は不要）'))
    notes.append('iPad の Swift Playgrounds は ▶ で全画面実行する（App Preview は使わない）')

    for ok, label, hint in rows:
        print(f'{"OK " if ok else "NG "} {label}' + (f'  → {hint}' if not ok else ''))
    for line in notes:
        print(line)
    return 0 if all(ok for ok, _, _ in rows) else EXIT_ENV


def list_outputs():
    """出力の名前と位置を出す（GUI と切り分け用）。"""
    for find, capture in ((niri_outputs, 'grim'), (hyprland_outputs, 'grim'),
                          (sway_outputs, 'grim'), (x11_outputs, 'maim')):
        found = find()
        if found is None:
            continue
        for entry in found:
            mark = '（回転）' if entry['rotated'] else ''
            print(f"{entry['name']}  {entry['width']}x{entry['height']}  "
                  f"at {entry['x']},{entry['y']}  [{capture}]{mark}")
        return 0
    raise SystemExit('画面の出力を取得できません。X11 か niri / Hyprland / sway の'
                     'セッションで実行してください')


def options(argv=None):
    parser = argparse.ArgumentParser(
        description='FoxPen USB: Linux（Wayland/X11）の画面を iPad に映し、Pencil 入力を仮想ペンへ送る')
    parser.add_argument('--probe', action='store_true', help='仮想ペンを作らずに値を表示する')
    parser.add_argument('--check', action='store_true', help='環境を検査して終了する')
    parser.add_argument('--auto', action='store_true',
                        help='待受が無くても待ち、切断後も自動で再接続する（GUI が使う）')
    parser.add_argument('--fps', type=int, default=60,
                        help='自動調整する上限 (1-60, 既定 60)')
    parser.add_argument('--gamma', type=float, default=1.0, help='筆圧のカーブ (0.2-4.0, 既定 1.0)')
    parser.add_argument('--quality', type=int, default=80, help='JPEG の品質 (1-100, 既定 80)')
    parser.add_argument('--scale', type=float, default=1.0,
                        help='取得時の縮小率 (0.25-1.0, 既定 1.0)。0.75 で帯域と遅延が下がる（X11 は原寸）')
    parser.add_argument('--output', help='キャプチャする出力名（既定は自動で 1 台を選ぶ）')
    parser.add_argument('--port', type=int, default=PORT, help='TCP のポート（既定 49321）')
    parser.add_argument('--ack-timeout', type=float, default=4.0, help='受信確認の待ち時間（秒）')
    parser.add_argument('--write-timeout', type=float, default=2.0, help='1 枚を書き切る期限（秒）')
    parser.add_argument('--capture-timeout', type=float, default=3.0, help='画面取得の期限（秒）')
    parser.add_argument('--stats', action='store_true', help='取得と受信確認の所要時間を表示する')
    parser.add_argument('--list-outputs', action='store_true', help='出力の一覧を出して終了する')
    args = parser.parse_args(argv)
    if not 0.2 <= args.gamma <= 4:
        parser.error('gamma 0.2 to 4')
    if not 1 <= args.fps <= 60:
        parser.error('fps 1 to 60')
    if not 1 <= args.quality <= 100:
        parser.error('quality 1 to 100')
    if not 0.25 <= args.scale <= 1:
        parser.error('scale 0.25 to 1')
    for name in ('ack_timeout', 'write_timeout', 'capture_timeout'):
        if getattr(args, name) <= 0:
            parser.error(f'{name.replace("_", "-")} must be positive')
    if not 1 <= args.port <= 65535:
        parser.error('port 1 to 65535')
    return args


class UsbChannel:
    """usbmuxd の inetcat 越しの 1 本。"""

    def __init__(self, proc):
        self.proc = proc
        self.reader = proc.stdout
        self.fd = proc.stdin.fileno()
        os.set_blocking(self.fd, False)

    def alive(self):
        return self.proc.poll() is None

    def send(self, payload, timeout):
        write_frame(self.fd, payload, timeout)

    def stop(self):
        """読み取りを終わらせる（inetcat を止める）。"""
        if self.proc.poll() is None:
            self.proc.terminate()

    def close(self):
        stop_stream(self.proc)


def usb_udid():
    """USB 接続の iPad を 1 台だけ返す。"""
    try:
        ids = sp.check_output(['idevice_id', '-l']).decode().split()
    except (OSError, sp.SubprocessError) as exc:
        raise SystemExit(f'idevice_id: {exc}（libusbmuxd と usbmuxd を確認してください）')
    if len(ids) != 1:
        raise SystemExit('USB 接続の iPad を 1 台だけ接続し、ロックを解除してください')
    return ids[0]


def open_usb(udid, port):
    """usbmuxd 経由で端末のループバック待受へ 1 本開く。"""
    try:
        proc = sp.Popen(['inetcat', '-u', udid, str(port)],
                        stdin=sp.PIPE, stdout=sp.PIPE)
    except OSError as exc:
        raise SystemExit(f'inetcat: {exc}（libimobiledevice を確認してください）')
    return UsbChannel(proc)


def start_inhibitor():
    """画面がスリープすると niri が描かず grim が返らない。送っている間だけ抑止する。"""
    if not shutil.which('systemd-inhibit'):
        return None
    try:
        return sp.Popen(
            ['systemd-inhibit', '--what=idle', '--who=FoxPen',
             '--why=画面を iPad に送っている間はスリープさせない', 'sleep', 'infinity'],
            stdout=sp.DEVNULL, stderr=sp.DEVNULL)
    except OSError:
        return None


def stop_inhibitor(proc):
    if proc is None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=2)
    except sp.TimeoutExpired:
        proc.kill()


def read_hello(channel, wait):
    """FOX1/FOX2 の番号を 1 行待つ。待受でなければ None。

    FOX2 は「接続」ボタンのタップ認証に対応したアプリ。FOX1 は従来の
    6 桁入力のアプリで、互換のために残している。
    """
    try:
        if not select.select([channel.reader], [], [], wait)[0]:
            return None
        line = channel.reader.readline(64)
    except OSError:
        return None
    if len(line) != 12 or not line[5:11].isdigit():
        return None
    if line.startswith(b'FOX1 '):
        return line[5:11].decode('ascii'), False
    if line.startswith(b'FOX2 '):
        return line[5:11].decode('ascii'), True
    return None


def scan_ports(udid, ports, wait=SCAN_WAIT):
    """指定の番号を全部調べ、FOX1/FOX2 を返した待受を port -> 接続 で返す。

    全員から番号を聞くので、同じ iPad に App Preview と全画面の両方が
    待受を張っていても取りこぼさない。どれが画面に見えているかは、
    その後の AUTH タップ（旧アプリは利用者が入力した 6 桁）で選ぶ。
    """
    found = {}
    for port in ports:
        channel = open_usb(udid, port)
        hello = read_hello(channel, wait)
        if hello is None:
            channel.close()
            continue
        code, tap = hello
        found[port] = {'port': port, 'channel': channel, 'code': code, 'tap': tap}
    return found


def emit_code(candidates, retry=False):
    """認証待ちを GUI に知らせる。コード自体は画面に出さない。"""
    need_code = any(not candidate['tap'] for candidate in candidates.values())
    tap_ready = any(candidate['tap'] for candidate in candidates.values())
    event('code', value='', count=len(candidates),
          ports=sorted(candidates), retry=bool(retry),
          need_code=need_code, tap_ready=tap_ready)


def await_code(args, candidates):
    """iPad の画面の「接続」タップ（または旧アプリの 6 桁入力）を待つ。

    待っている間も、まだ開いていない番号に新しい待受が現れていないか
    探し続ける。プレビューだけが先に待受を張り、後から全画面の番号が
    出てくる場合でも、その番号を候補に追加できる。
    """
    emit_code(candidates)
    if sys.stdout.isatty():
        sys.stdout.write('iPad の画面の「接続」をタップ（古いアプリは6桁を入力） > ')
        sys.stdout.flush()
    stdin_open = True
    while True:
        removed = False
        for port, candidate in list(candidates.items()):
            if not candidate['channel'].alive():
                candidate['channel'].close()
                del candidates[port]
                removed = True
        if not candidates:
            return None
        if removed:
            emit_code(candidates)

        readers = [candidates[port]['channel'].reader for port in sorted(candidates)]
        if stdin_open:
            readers.append(sys.stdin)
        try:
            ready = select.select(readers, [], [], SCAN_INTERVAL)[0]
        except (OSError, ValueError):
            return None
        if stdin_open and sys.stdin in ready:
            line = sys.stdin.readline()
            if not line:
                if any(candidate['tap'] for candidate in candidates.values()):
                    stdin_open = False
                else:
                    raise SystemExit('番号が入力されませんでした')
            else:
                code = line.strip()
                if code:
                    # 6 桁の入力は旧アプリ（FOX1）の互換だけ。
                    # 新アプリ（FOX2）は、必ず AUTH のタップを必要とする。
                    match = next((candidate for candidate in candidates.values()
                                  if not candidate['tap'] and candidate['code'] == code), None)
                    if match is not None:
                        return match
                    if not args.auto:
                        raise SystemExit('番号が一致しません')
                    emit_code(candidates, retry=True)
                    if sys.stdout.isatty():
                        sys.stdout.write('番号が違います。iPad の画面の番号 > ')
                        sys.stdout.flush()
        for candidate in list(candidates.values()):
            reader = candidate['channel'].reader
            if reader not in ready:
                continue
            try:
                line = reader.readline(64)
            except OSError:
                line = b''
            if candidate['tap'] and line.startswith(b'AUTH ') \
                    and line[5:].strip() == candidate['code'].encode():
                return candidate
            if not line or not line.startswith(b'AUTH '):
                candidate['channel'].close()
                del candidates[candidate['port']]
                removed = True
            else:
                # 番号が合わない AUTH。この接続は使わない。
                candidate['channel'].close()
                del candidates[candidate['port']]
                removed = True
        if not candidates:
            return None
        if removed:
            emit_code(candidates)

        # 待っている間に、別の FoxPen（たとえば全画面実行）が
        # 新しい番号で待受を張ることがある。まだ開いていない番号だけ見る。
        try:
            current = usb_udid()
        except SystemExit:
            for candidate in candidates.values():
                candidate['channel'].close()
            return None
        open_ports = [args.port + offset for offset in range(SCAN_PORTS)
                      if args.port + offset not in candidates]
        if open_ports:
            added = scan_ports(current, open_ports, PROBE_WAIT)
            if added:
                candidates.update(added)
                emit_code(candidates)


def refresh_capture_output(output, args):
    """取得に失敗したとき、出力と解像度を読み直す。失敗なら元の設定を使う。"""
    try:
        return monitor(args.output)
    except SystemExit:
        return output


def stream(channel, link, output, args, stats):
    """受信確認のたびに 1 枚送る。停止理由を link に残して戻る。

    目標fpsは取得と受信確認の実測から自動で決める。処理が目標より遅い
    ときは待ちを入れず、実測どおりの可変フレームレートで送る。
    """
    pacer = AdaptiveFrameRate(args.fps)
    try:
        while not link.stop.is_set():
            if not channel.alive():
                link.fail('peer')
                return
            link.ready.clear()
            attempts = 0
            while True:
                started = time.monotonic()
                try:
                    data = sp.check_output(
                        capture_command(output, args), timeout=args.capture_timeout)
                    payload = frame(data)
                except (sp.TimeoutExpired, sp.CalledProcessError, OSError, ValueError):
                    attempts += 1
                    if attempts > CAPTURE_RETRIES:
                        link.fail('capture')
                        return
                    if attempts == 1:
                        refreshed = refresh_capture_output(output, args)
                        if refreshed is not output:
                            output = refreshed
                            link.screen = output
                    if link.stop.wait(CAPTURE_RETRY_WAIT):
                        return
                    continue
                break
            if link.stop.is_set():
                return
            capture_s = time.monotonic() - started
            stats.frame_sent(capture_s)
            sent_at = time.monotonic()
            try:
                channel.send(payload, args.write_timeout)
            except TimeoutError:
                link.fail('write')
                return
            except OSError:
                link.fail('peer')
                return
            if not link.ready.wait(args.ack_timeout):
                if link.stop.is_set():
                    return
                if not channel.alive():
                    link.fail('peer')
                else:
                    link.fail('ack')
                return
            ack_s = time.monotonic() - sent_at
            stats.ack_received(ack_s)
            if link.stop.is_set():
                return
            target = pacer.observe(capture_s, ack_s)
            if args.stats and stats.due():
                print(stats.report(), flush=True)
            budget = 1 / target - (time.monotonic() - started)
            if budget > 0 and link.stop.wait(budget):
                return
    except KeyboardInterrupt:
        link.fail('user')


def stop_stream(proc):
    """inetcat を止めてパイプを閉じる。既に終了していても失敗しない。"""
    proc.terminate()
    try:
        proc.wait(timeout=2)
    except sp.TimeoutExpired:
        proc.kill()
        try:
            proc.wait(timeout=2)
        except sp.TimeoutExpired:
            pass
    for pipe in (proc.stdin, proc.stdout):
        try:
            if pipe is not None:
                pipe.close()
        except (OSError, ValueError):
            pass


def run(argv=None):
    args = options(argv)
    if args.check:
        return check(args)
    if args.list_outputs:
        return list_outputs()
    if os.geteuid() == 0:
        raise SystemExit('Run as desktop user')
    chosen = monitor(args.output)
    if chosen['capture'] == 'maim' and args.scale != 1:
        print('X11（maim）では --scale は使えないため原寸で送ります', file=sys.stderr)
    stats = Stats()
    ports = [args.port + offset for offset in range(SCAN_PORTS)]
    reason = 'user'
    last_wait = None

    def note_wait(kind, message):
        nonlocal last_wait
        key = (kind, message)
        if key != last_wait:
            event('waiting', reason=kind, message=message)
            last_wait = key

    with ExitStack() as stack:
        if args.probe:
            ui = None
            keyboard_ui = None
        else:
            try:
                ui = tablet()
            except ImportError:
                raise SystemExit('python-evdev がありません（各ディストリの python3-evdev を入れる）')
            stack.callback(ui.close)
            try:
                keyboard_ui = keyboard()
                stack.callback(keyboard_ui.close)
            except (ImportError, OSError) as exc:
                keyboard_ui = None
                print(f'仮想キーボードを作れません。2本指/3本指タップは無効です: {exc}',
                      file=sys.stderr)
        while True:
            try:
                udid = usb_udid()
            except SystemExit as exc:
                if not args.auto:
                    raise
                note_wait('device', str(exc))
                time.sleep(RETRY_WAIT)
                continue
            found = scan_ports(udid, ports, SCAN_WAIT)
            if not found:
                message = (f'{ports[0]}〜{ports[-1]} 番で待ち受けていません。'
                           'iPad の Swift Playgrounds で ▶ を押して FoxPen を'
                           '全画面実行し、「USB 待機中」が出ているか確認してください')
                if not args.auto:
                    raise SystemExit(message)
                note_wait('app', message)
                time.sleep(RETRY_WAIT)
                continue
            last_wait = None
            try:
                with ExitStack() as phase:
                    phase.callback(stop_inhibitor, start_inhibitor())
                    candidate = await_code(args, found)
                    if candidate is None:
                        if not args.auto:
                            raise SystemExit('待受がなくなりました')
                        continue
                    for port, item in found.items():
                        if item is not candidate:
                            item['channel'].close()
                    channel = candidate['channel']
                    link = Link(channel.reader, ui, args.gamma, screen=chosen,
                                keyboard=keyboard_ui).start()
                    route = 'USB'
                    print(f'Streaming {chosen["name"]} {chosen["width"]}x{chosen["height"]}'
                          f'（{route} / ミラー / {chosen["capture"]} / {candidate["port"]} 番）'
                          '  Ctrl+C で停止'
                          + ('（probe: 仮想ペンなし）' if args.probe else ''))
                    event('streaming', output=chosen['name'],
                          width=chosen['width'], height=chosen['height'],
                          route=route, capture=chosen['capture'], port=candidate['port'])
                    stats.restart_window()
                    stream(channel, link, chosen, args, stats)
                    if link.reason is None:
                        link.fail('user')
                    channel.stop()
                    link.join(2)
                    reason = link.reason or 'user'
                    channel.close()
            finally:
                for item in found.values():
                    item['channel'].close()
            if reason == 'user':
                break
            if not args.auto or reason not in RETRY_REASONS:
                break
            note_wait('link', f'{REASONS.get(reason, reason)}。自動で再接続します…')
            time.sleep(0.5)
    event('stop', reason=reason, message=REASONS.get(reason, reason))
    if args.stats:
        print(stats.summary())
    if reason != 'user':
        print(f'停止: {REASONS.get(reason, reason)}', file=sys.stderr)
        return EXIT_LINK
    print('停止しました')
    return 0


def interrupt(signum, frame):
    """SIGTERM も Ctrl+C と同じ経路で片付ける。"""
    raise KeyboardInterrupt


def main():
    signal.signal(signal.SIGTERM, interrupt)
    try:
        return run()
    except KeyboardInterrupt:
        return 0
    except BrokenPipeError:
        return 0


if __name__ == '__main__':
    sys.exit(main())
