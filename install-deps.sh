#!/usr/bin/env bash
# FoxPen USB: check or install the system packages needed for capture, USB, and virtual input.
set -euo pipefail

python=${FOXPEN_PYTHON:-python3}

usage() {
    cat <<'EOF'
Usage: bash install-deps.sh [--check|--install|--print]

  --check    show missing dependencies (default)
  --print    show the install command for this distribution
  --install  install missing packages with sudo
EOF
}

manager() {
    if command -v apt-get >/dev/null 2>&1; then
        echo apt
    elif command -v dnf >/dev/null 2>&1; then
        echo dnf
    elif command -v pacman >/dev/null 2>&1; then
        echo pacman
    elif command -v zypper >/dev/null 2>&1; then
        echo zypper
    else
        echo unknown
    fi
}

packages() {
    case "$1" in
        apt)
            echo "python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 python3-evdev grim maim \
libusbmuxd-tools libimobiledevice-utils usbmuxd acl x11-xserver-utils"
            ;;
        dnf)
            echo "python3-gobject gtk4 libadwaita python3-evdev grim maim \
libusbmuxd-utils libimobiledevice-utils usbmuxd acl polkit xrandr"
            ;;
        pacman)
            echo "python-gobject gtk4 libadwaita python-evdev grim maim \
libusbmuxd libimobiledevice usbmuxd acl polkit xorg-xrandr"
            ;;
        zypper)
            echo "python3-gobject typelib-1_0-Gtk-4_0 typelib-1_0-Adw-1 python3-evdev \
grim maim libusbmuxd-tools imobiledevice-tools usbmuxd acl polkit xrandr"
            ;;
        *)
            return 1
            ;;
    esac
}

print_command() {
    local kind=${1:-auto}
    local mgr
    mgr=$(manager)
    local pkgs
    if ! pkgs=$(packages "$mgr"); then
        echo "Unknown package manager for this distribution."
        echo "Install python3 / GTK4 / libadwaita / python-evdev / grim / maim /"
        echo "libusbmuxd / libimobiledevice / usbmuxd / acl / xrandr."
        return 1
    fi
    if [ "$kind" = "local" ]; then
        echo "$pkgs"
        return 0
    fi
    case "$mgr" in
        apt) echo "sudo apt-get install -y $pkgs" ;;
        dnf) echo "sudo dnf install -y $pkgs" ;;
        pacman) echo "sudo pacman -S --needed --noconfirm $pkgs" ;;
        zypper) echo "sudo zypper --non-interactive install $pkgs" ;;
    esac
}

check_command() {
    local command=$1
    if command -v "$command" >/dev/null 2>&1; then
        printf 'OK  %s\n' "$command"
        return 0
    fi
    printf 'NG  %s\n' "$command"
    return 1
}

check_python() {
    local label=$1
    local code=$2
    if "$python" -c "$code" >/dev/null 2>&1; then
        printf 'OK  %s\n' "$label"
        return 0
    fi
    printf 'NG  %s\n' "$label"
    return 1
}

check() {
    local missing=0
    if ! command -v "$python" >/dev/null 2>&1; then
        printf 'NG  %s (the Python specified by PYTHON was not found)\n' "$python"
        return 1
    fi
    check_python "Python $("$python" -c 'import sys; print(sys.version.split()[0])')" \
        'import sys' || missing=1
    for command in idevice_id inetcat systemd-inhibit setfacl grim maim xrandr; do
        check_command "$command" || missing=1
    done
    check_python "GTK4 + libadwaita (python3-gi)" \
        'import gi; gi.require_version("Gtk", "4.0"); gi.require_version("Adw", "1"); from gi.repository import Gtk, Adw' \
        || missing=1
    check_python "python-evdev" 'import evdev' || missing=1
    if [ "$missing" -ne 0 ]; then
        echo
        print_command || true
    fi
    return "$missing"
}

install_packages() {
    local mgr
    mgr=$(manager)
    local pkgs
    if ! pkgs=$(packages "$mgr"); then
        echo "Unsupported package manager." >&2
        return 2
    fi
    local prefix=()
    if [ "$(id -u)" -ne 0 ]; then
        if ! command -v sudo >/dev/null 2>&1; then
            echo "sudo is required. Run as root or install sudo." >&2
            return 2
        fi
        prefix=(sudo)
    fi
    # shellcheck disable=SC2086
    case "$mgr" in
        apt) "${prefix[@]}" apt-get install -y $pkgs ;;
        dnf) "${prefix[@]}" dnf install -y $pkgs ;;
        pacman) "${prefix[@]}" pacman -S --needed --noconfirm $pkgs ;;
        zypper) "${prefix[@]}" zypper --non-interactive install $pkgs ;;
    esac
}

mode=${1:---check}
case "$mode" in
    --check) check ;;
    --print) print_command ;;
    --install)
        if check; then
            echo "Dependencies are satisfied."
        else
            install_packages
            echo
            echo "Check after installation:"
            check
        fi
        ;;
    -h|--help) usage ;;
    *)
        echo "Usage: bash install-deps.sh [--check|--install|--print]" >&2
        exit 2
        ;;
esac
