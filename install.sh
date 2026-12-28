#!/usr/bin/env bash
# FoxPen USB の GUI をユーザー単位で入れる。sudo は使わない。
#
#   bash install.sh              GUI とアイコン、メニュー登録を入れる
#   bash install.sh --uninstall  入れたものを消す
#
# 仮想ペンには python-evdev が要る。system の python に無ければ uv で
# ~/.local/share/foxpen/venv に作る（probe だけなら無くても動く）。
set -euo pipefail
here=$(cd -- "$(dirname -- "$0")" && pwd)

data=${XDG_DATA_HOME:-$HOME/.local/share}
apps=$data/applications
icons=$data/icons/hicolor/scalable/apps
app=$data/foxpen
python=${FOXPEN_GUI_PYTHON:-/usr/bin/python3}
config=${XDG_CONFIG_HOME:-$HOME/.config}
unit_dir=$config/systemd/user
unit=$unit_dir/foxpen-watch.service

case "${1:-}" in
    --uninstall)
        if command -v systemctl >/dev/null && systemctl --user show-environment >/dev/null 2>&1; then
            systemctl --user disable --now foxpen-watch.service >/dev/null 2>&1 || true
            rm -f "$unit"
            systemctl --user daemon-reload >/dev/null 2>&1 || true
        else
            rm -f "$unit"
        fi
        rm -rf "$app" "$apps/dev.yomiplush.FoxPen.desktop" "$apps/foxpen.desktop" "$icons/foxpen.svg"
        echo "FoxPen USB を消しました（設定は ~/.config/foxpen に残っています）"
        exit 0
        ;;
    -h|--help)
        sed -n '2,10p' "$0"
        exit 0
        ;;
    '') ;;
    *)
        echo "使い方: bash install.sh [--uninstall]" >&2
        exit 2
        ;;
esac

command -v "$python" >/dev/null || { echo "python3 が見つかりません" >&2; exit 1; }
if ! "$python" -c 'import gi; gi.require_version("Gtk", "4.0"); gi.require_version("Adw", "1")' 2>/dev/null; then
    echo "GTK4 と libadwaita の Python バインディングが要ります。" >&2
    echo "Debian/Ubuntu: sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1" >&2
    echo "Fedora:         sudo dnf install python3-gobject gtk4 libadwaita" >&2
    echo "Arch:           sudo pacman -S python-gobject gtk4 libadwaita" >&2
    echo "openSUSE:       sudo zypper install python3-gobject typelib-1_0-Gtk-4_0 typelib-1_0-Adw-1" >&2
    exit 1
fi

install -d "$app" "$apps" "$icons"
install -m 644 "$here/foxpen.py" "$here/foxpen_ui.py" "$app/"
install -m 755 "$here/foxpen_gui.py" "$app/"
install -m 755 "$here/foxpen_watch.py" "$app/"
install -m 644 "$here/share/foxpen.svg" "$icons/foxpen.svg"

backend=$python
if "$python" -c 'import evdev' 2>/dev/null; then
    :  # system の python で足りる
elif [ -x "$app/venv/bin/python" ] && "$app/venv/bin/python" -c 'import evdev' 2>/dev/null; then
    backend=$app/venv/bin/python
elif command -v uv >/dev/null; then
    echo "python-evdev を $app/venv に入れます（数十秒かかります）"
    uv venv --quiet "$app/venv" 2>/dev/null || uv venv --quiet --clear "$app/venv"
    uv pip install --quiet --python "$app/venv/bin/python" evdev
    backend=$app/venv/bin/python
else
    echo "python-evdev がありません。probe だけ動きます（各ディストリの python3-evdev を入れる）" >&2
fi
printf '%s\n' "$backend" > "$app/backend-python"

# 窓とメニューを結びつけるため、desktop entry の名前はアプリ ID に合わせる。
rm -f "$apps/foxpen.desktop"
cat > "$apps/dev.yomiplush.FoxPen.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=FoxPen USB
Name[ja]=FoxPen USB（iPad 液タブ）
GenericName=Tablet display for iPad
Comment=Mirror the screen to an iPad and draw with Apple Pencil
Comment[ja]=iPad に画面を映し、Apple Pencil で Krita に描く
Exec="$app/foxpen_gui.py"
TryExec=$app/foxpen_gui.py
Icon=foxpen
Terminal=false
Categories=Graphics;
Keywords=ipad;tablet;pen;stylus;krita;drawing;
StartupNotify=true
StartupWMClass=dev.yomiplush.FoxPen
DESKTOP
chmod 644 "$apps/dev.yomiplush.FoxPen.desktop"

if command -v desktop-file-validate >/dev/null; then
    desktop-file-validate "$apps/dev.yomiplush.FoxPen.desktop"
fi
if command -v update-desktop-database >/dev/null; then
    update-desktop-database "$apps" >/dev/null 2>&1 || true
fi
if command -v gtk-update-icon-cache >/dev/null; then
    gtk-update-icon-cache -q -t "$data/icons/hicolor" >/dev/null 2>&1 || true
fi

# iPad を USB でつないだとき、GUI が閉じていれば GUI を起動する。
install -d "$unit_dir"
cat > "$unit" <<UNIT
[Unit]
Description=FoxPen USB iPad watcher
After=graphical-session.target
PartOf=graphical-session.target

[Service]
Type=simple
ExecStart=$python $app/foxpen_watch.py
Restart=on-failure
RestartSec=2
Environment=PYTHONUNBUFFERED=1

[Install]
WantedBy=graphical-session.target
UNIT
chmod 644 "$unit"

if command -v systemctl >/dev/null && systemctl --user show-environment >/dev/null 2>&1; then
    systemctl --user daemon-reload
    systemctl --user enable foxpen-watch.service >/dev/null 2>&1 || true
    systemctl --user restart foxpen-watch.service >/dev/null 2>&1 || true
else
    echo "systemd のユーザーサービスが使えないため、USB 接続での自動起動は無効です" >&2
fi

echo
echo "入りました: $app"
echo "  メニュー（Super+Space）の「FoxPen USB」から起動できます"
echo "  iPad を USB でつなぐと GUI が自動で立ち上がります"
echo "  GUI の「開始」→ iPad の「接続」の順に押すと転送が始まります"
echo "  表示なしの検査: $python $app/foxpen_gui.py --self-test"
echo "  バックエンド: $backend"
