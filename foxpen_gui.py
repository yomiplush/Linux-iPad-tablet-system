#!/usr/bin/env python3
"""FoxPen USB の GUI。

メニューから起動し、開始・停止・6 桁の入力・診断を 1 つの窓で行う。
仮想ペンには /dev/uinput への書き込み権限が要るので、無いときは pkexec で
その場で用意できるようにする（probe はどちらの権限も要らない）。
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import threading

import gi

gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
gi.require_version('Gdk', '4.0')
from gi.repository import Adw, Gdk, GLib, Gtk, Pango  # noqa: E402

import foxpen_ui as ui  # noqa: E402

APP_ID = 'dev.yomiplush.FoxPen'
APP_DIR = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.join(APP_DIR, 'foxpen.py')
UINPUT = '/dev/uinput'
STATS = re.compile(r'^\s*([\d.]+) fps\s+取得\s+(\d+) ms\s+受信確認\s+(\d+) ms')

CSS = b"""
.status { font-size: 1.25em; font-weight: 600; }
.dim { opacity: 0.6; }
.code { font-family: monospace; font-size: 1.5em; letter-spacing: 0.25em; }
.log { font-family: monospace; font-size: 0.92em; }
.log, .log text { background: transparent; }
.card { border-radius: 12px; background-color: alpha(currentColor, 0.045); }
"""


def log_path():
    state = os.environ.get('XDG_STATE_HOME') or os.path.join(os.path.expanduser('~'), '.local', 'state')
    return os.path.join(state, 'foxpen', 'gui.log')


class Window(Adw.ApplicationWindow):
    def __init__(self, application, demo=False):
        super().__init__(application=application, title='FoxPen USB')
        self.set_default_size(880, 660)
        self.options = ui.load_options()
        self.session = None
        self.reason = ''
        self.demo = demo
        self.reason_message = ''
        self._install_css()
        self._build()
        self._check_permissions()
        if demo:
            self._show_demo()
        else:
            self._append('iPad で FoxPen を起動し、USB-C か Wi-Fi でつないでから「開始」を押します。')
            self._append('Wi-Fi のときは iPad のアドレスを入れます。画面はミラーと拡張、向きは自動か固定が選べます。')

    # ---- 画面 ----

    def _build(self):
        header = Adw.HeaderBar()
        check = Gtk.Button(icon_name='dialog-information-symbolic')
        check.set_tooltip_text('環境を診断する（iPad は不要）')
        check.connect('clicked', self.on_check)
        header.pack_end(check)
        header.pack_end(self._options_button())

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.set_margin_top(18)
        box.set_margin_bottom(18)
        box.set_margin_start(18)
        box.set_margin_end(18)
        box.append(self._status_card())
        box.append(self._transport_card())
        box.append(self._screen_card())
        box.append(self._code_row())
        box.append(self._log_card())

        self.banner = Adw.Banner(title='')
        self.banner.set_revealed(False)
        self.banner.connect('button-clicked', self.on_grant)

        self.start_button = Gtk.Button(label='開始')
        self.start_button.add_css_class('suggested-action')
        self.start_button.connect('clicked', self.on_start)
        self.stop_button = Gtk.Button(label='停止')
        self.stop_button.add_css_class('destructive-action')
        self.stop_button.set_sensitive(False)
        self.stop_button.connect('clicked', self.on_stop)

        self.probe_switch = Gtk.Switch()
        self.probe_switch.set_active(bool(self.options['probe']))
        self.probe_switch.set_valign(Gtk.Align.CENTER)
        self.probe_switch.connect('notify::active', self.on_probe)
        probe = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        probe.append(Gtk.Label(label='probe（仮想ペンなし）'))
        probe.append(self.probe_switch)

        bar = Gtk.ActionBar()
        bar.set_margin_top(6)
        bar.set_margin_bottom(6)
        bar.pack_start(probe)
        bar.pack_end(self.start_button)
        bar.pack_end(self.stop_button)

        view = Adw.ToolbarView()
        view.add_top_bar(header)
        view.add_top_bar(self.banner)
        view.set_content(box)
        view.add_bottom_bar(bar)
        self.set_content(view)

        self.connect('close-request', self.on_close_request)

    def _status_card(self):
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        card.add_css_class('card')
        card.set_margin_top(2)
        for side in ('top', 'bottom', 'start', 'end'):
            getattr(card, f'set_margin_{side}')(18)

        line = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        self.status_label = Gtk.Label(label='待機中', xalign=0)
        self.status_label.add_css_class('status')
        self.detail_label = Gtk.Label(label='iPad で FoxPen を起動 → 開始', xalign=1)
        self.detail_label.add_css_class('dim')
        self.detail_label.set_hexpand(True)
        self.detail_label.set_ellipsize(Pango.EllipsizeMode.END)
        line.append(self.status_label)
        line.append(self.detail_label)

        self.stats_label = Gtk.Label(label='統計はまだありません', xalign=0)
        self.stats_label.add_css_class('dim')
        self.stats_label.add_css_class('log')

        card.append(line)
        card.append(self.stats_label)
        return card

    def _transport_card(self):
        card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        card.add_css_class('card')
        for side in ('top', 'bottom', 'start', 'end'):
            getattr(card, f'set_margin_{side}')(14)

        label = Gtk.Label(label='経路', xalign=0)
        label.add_css_class('dim')

        self.usb_button = Gtk.ToggleButton(label='USB')
        self.wifi_button = Gtk.ToggleButton(label='Wi-Fi (LAN)')
        self.wifi_button.set_group(self.usb_button)
        pair = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        pair.add_css_class('linked')
        pair.append(self.usb_button)
        pair.append(self.wifi_button)
        self.usb_button.set_active(self.options['transport'] != 'wifi')
        self.wifi_button.set_active(self.options['transport'] == 'wifi')
        self.usb_button.connect('toggled', self.on_transport)
        self.wifi_button.connect('toggled', self.on_transport)

        self.host_entry = Gtk.Entry()
        self.host_entry.set_placeholder_text('iPad のアドレス（例 192.168.2.23）')
        self.host_entry.set_width_chars(20)
        self.host_entry.set_text(self.options.get('host', ''))
        self.host_entry.connect('changed', self.on_host)
        self.host_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.host_box.append(self.host_entry)
        self.host_box.set_visible(self.options['transport'] == 'wifi')

        card.append(label)
        card.append(pair)
        card.append(self.host_box)
        return card

    def _screen_card(self):
        card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        card.add_css_class('card')
        for side in ('top', 'bottom', 'start', 'end'):
            getattr(card, f'set_margin_{side}')(14)

        label = Gtk.Label(label='画面', xalign=0)
        label.add_css_class('dim')

        self.mirror_button = Gtk.ToggleButton(label='ミラー')
        self.extend_button = Gtk.ToggleButton(label='拡張（2台目）')
        self.extend_button.set_group(self.mirror_button)
        pair = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        pair.add_css_class('linked')
        pair.append(self.mirror_button)
        pair.append(self.extend_button)
        self.mirror_button.set_active(self.options['mode'] != 'extend')
        self.extend_button.set_active(self.options['mode'] == 'extend')
        self.mirror_button.connect('toggled', self.on_mode)
        self.extend_button.connect('toggled', self.on_mode)

        rotation = Gtk.Label(label='回転', xalign=0)
        rotation.add_css_class('dim')
        self.rotation_values = ('auto', '0', '90', '180', '270')
        self.rotation_drop = Gtk.DropDown.new_from_strings(
            ['自動', '0°', '90°', '180°', '270°'])
        self.rotation_drop.set_selected(self.rotation_values.index(self.options['rotation']))
        self.rotation_drop.connect('notify::selected', self.on_rotation)
        self.rotation_drop.set_tooltip_text('iPad に送る向き。自動は iPad の傾きに合わせる')

        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        card.append(label)
        card.append(pair)
        card.append(spacer)
        card.append(rotation)
        card.append(self.rotation_drop)
        return card

    def _code_row(self):
        self.code_revealer = Gtk.Revealer()
        self.code_revealer.set_transition_type(Gtk.RevealerTransitionType.SLIDE_DOWN)
        card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        card.add_css_class('card')
        for side in ('top', 'bottom', 'start', 'end'):
            getattr(card, f'set_margin_{side}')(18)

        self.code_label = Gtk.Label(label='·······')
        self.code_label.add_css_class('code')
        note = Gtk.Label(label='iPad と同じ番号か確かめて入力', xalign=0)
        note.add_css_class('dim')
        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        left.append(self.code_label)
        left.append(note)

        self.code_entry = Gtk.Entry()
        self.code_entry.set_max_length(6)
        self.code_entry.set_width_chars(8)
        self.code_entry.set_input_purpose(Gtk.InputPurpose.DIGITS)
        self.code_entry.set_alignment(0.5)
        self.code_entry.set_placeholder_text('123456')
        self.code_entry.connect('activate', self.on_send_code)

        send = Gtk.Button(label='送信')
        send.add_css_class('suggested-action')
        send.connect('clicked', self.on_send_code)

        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        card.append(left)
        card.append(spacer)
        card.append(self.code_entry)
        card.append(send)
        self.code_revealer.set_child(card)
        self.code_revealer.set_reveal_child(False)
        return self.code_revealer

    def _log_card(self):
        self.buffer = Gtk.TextBuffer()
        view = Gtk.TextView(buffer=self.buffer)
        view.set_editable(False)
        view.set_cursor_visible(False)
        view.set_monospace(True)
        view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        view.set_left_margin(16)
        view.set_right_margin(16)
        view.set_top_margin(12)
        view.set_bottom_margin(12)
        view.add_css_class('log')
        scroller = Gtk.ScrolledWindow()
        scroller.set_child(view)
        scroller.set_vexpand(True)
        scroller.set_min_content_height(220)
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.add_css_class('card')
        self.log_view = view
        return scroller

    def _options_button(self):
        popover = Gtk.Popover()
        grid = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        grid.set_margin_top(14)
        grid.set_margin_bottom(14)
        grid.set_margin_start(16)
        grid.set_margin_end(16)

        grid.append(Gtk.Label(label='送信の設定（次回の開始から）', xalign=0))
        grid.append(self._spin_row('上限 fps', 1, 60, 1, self.options['fps'], 'fps'))
        grid.append(self._spin_row('JPEG 品質', 1, 100, 1, self.options['quality'], 'quality'))
        grid.append(self._spin_row('縮小率', 25, 100, 5, round(self.options['scale'] * 100), 'scale'))
        grid.append(self._spin_row('待受ポート', 1024, 65535, 1, self.options['port'], 'port'))
        note = Gtk.Label(label='iPad 側に表示された番号に合わせる（自動で隣も試します）', xalign=0)
        note.add_css_class('dim')
        grid.append(note)
        popover.set_child(grid)

        button = Gtk.MenuButton()
        button.set_icon_name('emblem-system-symbolic')
        button.set_popover(popover)
        button.set_tooltip_text('設定')
        return button

    def _spin_row(self, label, lower, upper, step, value, key):
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        text = Gtk.Label(label=label, xalign=0)
        text.set_hexpand(True)
        adjustment = Gtk.Adjustment(value=value, lower=lower, upper=upper, step_increment=step)
        spin = Gtk.SpinButton(adjustment=adjustment, climb_rate=1, digits=0)
        spin.connect('value-changed', self.on_option, key)
        row.append(text)
        row.append(spin)
        return row

    def _install_css(self):
        provider = Gtk.CssProvider()
        if hasattr(provider, 'load_from_string'):
            provider.load_from_string(CSS.decode())
        else:
            provider.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

    # ---- 状態 ----

    def _append(self, text):
        try:
            path = log_path()
            os.makedirs(os.path.dirname(path), exist_ok=True)
            if os.path.exists(path) and os.path.getsize(path) > 1_000_000:
                os.replace(path, path + '.1')
            with open(path, 'a', encoding='utf-8') as handle:
                handle.write(text + '\n')
        except OSError:
            pass
        end = self.buffer.get_end_iter()
        self.buffer.insert(end, text + '\n')
        if self.buffer.get_line_count() > 2000:
            start = self.buffer.get_iter_at_line(500)
            self.buffer.delete(self.buffer.get_start_iter(), start)
        GLib.idle_add(self._scroll_to_end)

    def _scroll_to_end(self):
        adjustment = self.log_view.get_vadjustment()
        adjustment.set_value(adjustment.get_upper())
        return False

    def _status(self, text, detail=None, running=False):
        self.status_label.set_label(text)
        if detail is not None:
            self.detail_label.set_label(detail)
        self.detail_label.remove_css_class('dim')
        if not running:
            self.detail_label.add_css_class('dim')

    def _check_permissions(self):
        """仮想ペンを作れる状態か確かめ、駄目なら案内を出す。"""
        if self.options['probe'] or os.access(UINPUT, os.W_OK):
            self.banner.set_revealed(False)
            return False
        if not os.path.exists(UINPUT):
            self.banner.set_title('uinput が見つかりません。sudo modprobe uinput を実行してください')
            self.banner.set_button_label('再確認')
        else:
            self.banner.set_title('/dev/uinput への書き込み権限がありません')
            self.banner.set_button_label('権限を準備')
        self.banner.set_revealed(True)
        return True

    def _show_demo(self):
        self._append('# demo: 画面確認用の表示です')
        self._append('Streaming eDP-1 1920x1080  Ctrl+C で停止')
        self._append(' 23.8 fps  取得   38 ms  受信確認   61 ms')
        self._append('16384 16384 2048 1')
        self.code_label.set_label('482 913')
        self.code_revealer.set_reveal_child(True)
        self._status('iPad の番号を確認', 'eDP-1 1920×1080')
        self.stats_label.set_label('23.8 fps · 取得 38 ms · 受信確認 61 ms')
        self.detail_label.remove_css_class('dim')
        self.start_button.set_sensitive(False)
        self.stop_button.set_sensitive(True)

    # ---- 操作 ----

    def on_transport(self, button):
        if button is self.usb_button and not button.get_active():
            return
        transport = 'wifi' if button is self.wifi_button and button.get_active() else 'usb'
        if transport == self.options.get('transport'):
            return
        self.options['transport'] = transport
        ui.save_options(self.options)
        self.host_box.set_visible(transport == 'wifi')
        if transport == 'wifi' and not self.options.get('host'):
            self.host_entry.grab_focus()
            self._status('Wi-Fi', 'iPad のアドレスを入れる')
        else:
            self._status('待機中', self._idle_hint())

    def on_host(self, entry):
        self.options['host'] = entry.get_text().strip()
        ui.save_options(self.options)

    def _idle_hint(self):
        if self.options.get('mode') == 'extend':
            return '拡張: 2 台目の出力を iPad に送る'
        if self.options.get('transport') == 'wifi':
            return 'iPad で FoxPen を起動し Wi-Fi を ON → 開始'
        return 'iPad で FoxPen を起動 → 開始'

    def on_mode(self, button):
        if button is self.mirror_button and not button.get_active():
            return
        mode = 'extend' if button is self.extend_button else 'mirror'
        if mode == self.options.get('mode'):
            return
        self.options['mode'] = mode
        ui.save_options(self.options)
        self._status('待機中', self._idle_hint())
        if mode == 'extend':
            self._append('拡張モード: 2 台目の出力を iPad に送ります（外部モニターか HDMI のダミープラグが必要）。')

    def on_rotation(self, drop, _pspec):
        self.options['rotation'] = self.rotation_values[drop.get_selected()]
        ui.save_options(self.options)

    def on_probe(self, switch, _pspec):
        self.options['probe'] = switch.get_active()
        ui.save_options(self.options)
        self._check_permissions()

    def on_option(self, spin, key):
        value = spin.get_value()
        self.options[key] = value / 100 if key == 'scale' else int(value)
        ui.save_options(self.options)

    def on_check(self, *_):
        self._clear_log()
        self._append('環境を診断します…')
        python = ui.backend_python(APP_DIR)
        session = _OneShot([python, '-B', BACKEND, '--check'],
                           on_line=self._append, on_exit=self._check_done)
        session.start()

    def _check_done(self, code):
        self._append(f'診断が終わりました（終了コード {code}）')

    def on_grant(self, *_):
        uid = os.getuid()
        self._append(f'pkexec setfacl -m u:{uid}:rw {UINPUT}')
        try:
            result = subprocess.run(['pkexec', 'setfacl', '-m', f'u:{uid}:rw', UINPUT],
                                    capture_output=True, text=True, timeout=120)
        except (OSError, subprocess.SubprocessError) as error:
            self._append(f'権限の準備に失敗しました: {error}')
            return
        if result.returncode == 0 and os.access(UINPUT, os.W_OK):
            self._append('権限を用意しました')
            self._check_permissions()
            self.on_start()
        else:
            self._append((result.stderr or result.stdout or '中止しました').strip())

    def on_start(self, *_):
        if self.session and self.session.running():
            return
        if self.options.get('transport') == 'wifi' and not self.options.get('host'):
            self._append('Wi-Fi のときは iPad のアドレスを入れてください（iPad の'
                         '設定 > Wi-Fi > 接続中のネットワーク > IP アドレス）')
            self.host_entry.grab_focus()
            return
        if self._check_permissions():
            return
        self._clear_log()
        self.reason = ''
        self.stats_label.set_label('統計はまだありません')
        self.code_revealer.set_reveal_child(False)
        self._status('接続待ち', '', running=True)
        self.start_button.set_sensitive(False)
        self.stop_button.set_sensitive(True)
        stopped = ui.cleanup_stale(BACKEND)
        if stopped:
            self._append(f'前回の残りを止めました: {", ".join(str(pid) for pid in stopped)}')
        self._append('foxpen.py を起動しました')
        self.session = ui.Session(
            ui.backend_python(APP_DIR), BACKEND, self.options,
            on_line=self._line, on_event=self._event, on_exit=self._exit).start()

    def on_stop(self, *_):
        if self.session and self.session.running():
            self._status('停止しています…', '', running=True)
            self.session.stop()
            self.stop_button.set_sensitive(False)

    def on_send_code(self, *_):
        code = ''.join(ch for ch in self.code_entry.get_text() if ch.isdigit())
        if len(code) != 6:
            self._append('6 桁の数字を入力してください')
            return
        if self.session and self.session.send_code(code):
            self.code_entry.set_text('')
            self.code_revealer.set_reveal_child(False)
            self._status('番号を確認しました', '', running=True)

    def on_close_request(self, *_):
        if not (self.session and self.session.running()):
            return False
        dialog = Adw.AlertDialog(
            heading='転送中です',
            body='停止してから閉じますか？')
        dialog.add_response('cancel', '閉じない')
        dialog.add_response('stop', '停止して閉じる')
        dialog.set_response_appearance('stop', Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_default_response('stop')
        dialog.set_close_response('cancel')

        def answer(_dialog, response):
            if response == 'stop':
                self.session.stop()
                self.destroy()

        dialog.connect('response', answer)
        dialog.present(self)
        return True

    # ---- 子プロセスから ----

    def _line(self, line):
        GLib.idle_add(self._on_line, line)

    def _on_line(self, line):
        match = STATS.match(line)
        if match:
            fps, capture, ack = match.groups()
            self.stats_label.set_label(f'{fps} fps · 取得 {capture} ms · 受信確認 {ack} ms')
            return False
        self._append(line)
        return False

    def _event(self, event):
        GLib.idle_add(self._on_event, event)

    def _on_event(self, event):
        kind = event.get('event')
        if kind == 'code':
            code = event.get('value', '')
            self.code_label.set_label(' '.join(code))
            self.code_revealer.set_reveal_child(True)
            self.code_entry.grab_focus()
            self._status('iPad の番号を確認', 'iPad と見比べる', running=True)
            self._append(f'iPad の番号: {code}')
        elif kind == 'streaming':
            size = f"{event.get('width')}×{event.get('height')}"
            route = event.get('route', '')
            self._status('転送中', f"{event.get('output', '')} {size} · {route}".strip(' ·'),
                         running=True)
            self.code_revealer.set_reveal_child(False)
        elif kind == 'stop':
            self.reason = event.get('reason', '')
            self.reason_message = event.get('message', '')
        return False

    def _exit(self, code):
        GLib.idle_add(self._on_exit, code)

    def _on_exit(self, code):
        self.start_button.set_sensitive(True)
        self.stop_button.set_sensitive(False)
        self.code_revealer.set_reveal_child(False)
        detail = f'終了コード {code}'
        if self.reason and self.reason != 'user':
            self._status('停止しました', detail)
            self._append(f'停止理由: {self.reason_message or self.reason}')
        else:
            self._status('待機中', detail)
            self._append('停止しました')
        return False

    def _clear_log(self):
        self.buffer.set_text('')


class _OneShot:
    """診断のように 1 回だけ走るコマンド用。"""

    def __init__(self, args, on_line, on_exit):
        self.args = args
        self.on_line = on_line
        self.on_exit = on_exit

    def start(self):
        def run():
            proc = subprocess.Popen(self.args, stdin=subprocess.DEVNULL,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    text=True, bufsize=1)
            for line in proc.stdout:
                GLib.idle_add(self.on_line, line.rstrip('\n'))
            GLib.idle_add(self.on_exit, proc.wait())

        threading.Thread(target=run, daemon=True).start()


class App(Adw.Application):
    def __init__(self, demo=False):
        super().__init__(application_id=APP_ID, flags=0)
        self.demo = demo

    def do_activate(self):
        window = self.get_active_window() or Window(application=self, demo=self.demo)
        window.present()


def self_test():
    """表示なしで依存と設定を調べる。"""
    rows = []

    def add(ok, label, hint=''):
        rows.append((ok, label, hint))

    add(True, 'GTK 4 と libadwaita')
    add(os.path.exists(BACKEND), 'foxpen.py', 'install.sh をやり直す')
    python = ui.backend_python(APP_DIR)
    add(True, f'backend: {python}')
    for command, hint in (('grim', 'pacman -S grim'), ('idevice_id', 'pacman -S libusbmuxd'),
                          ('inetcat', 'pacman -S libimobiledevice'),
                          ('niri', 'niri のセッションで使う')):
        add(bool(shutil.which(command)), command, hint)
    try:
        subprocess.run([python, '-c', 'import evdev'], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        add(True, 'python-evdev')
    except (OSError, subprocess.SubprocessError):
        add(False, 'python-evdev', 'install.sh が uv で venv に入れる（probe は動く）')
    add(os.access(UINPUT, os.W_OK), f'{UINPUT} へ書き込み', 'probe なら不要')
    apps = os.environ.get('XDG_DATA_HOME') or os.path.join(os.path.expanduser('~'), '.local', 'share')
    entry = os.path.join(apps, 'applications', 'dev.yomiplush.FoxPen.desktop')
    add(os.path.exists(entry), 'desktop entry', 'install.sh をやり直す')
    for ok, label, hint in rows:
        print(f'{"OK " if ok else "NG "} {label}' + (f'  → {hint}' if not ok else ''))
    return 0 if all(ok for ok, _, _ in rows) else 1


def main():
    # ウィンドウの app_id を .desktop と同じにして、メニューと結びつける。
    GLib.set_prgname(APP_ID)
    GLib.set_application_name('FoxPen USB')
    parser = argparse.ArgumentParser(description='FoxPen USB の GUI')
    parser.add_argument('--self-test', action='store_true', help='表示なしで依存を調べる')
    parser.add_argument('--demo', action='store_true', help='画面確認用の表示で開く')
    args = parser.parse_args()
    if args.self_test:
        return self_test()
    app = App(demo=args.demo)
    return app.run([sys.argv[0]])


if __name__ == '__main__':
    sys.exit(main())