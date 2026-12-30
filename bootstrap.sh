#!/usr/bin/env bash
# FoxPen USB: fetch with curl and install into the user's home directory.
set -euo pipefail

repo=${FOXPEN_REPO:-yomiplush/Linux-iPad-tablet-system}
ref=${FOXPEN_REF:-main}
assume_yes=${FOXPEN_INSTALL_DEPS:-0}
python=${FOXPEN_PYTHON:-python3}

case "${1:-}" in
    -h|--help)
        cat <<'EOF'
Usage:
  curl -fsSL https://raw.githubusercontent.com/yomiplush/Linux-iPad-tablet-system/main/bootstrap.sh | bash

Environment:
  FOXPEN_REF=v0.13.2        branch or tag to fetch (default: main)
  FOXPEN_INSTALL_DEPS=1     install missing system packages without asking
  FOXPEN_PYTHON=python3     Python used for the GUI
EOF
        exit 0
        ;;
    '') ;;
    *)
        echo "Usage: bootstrap.sh [--help]" >&2
        exit 2
        ;;
esac

if [ "$(id -u)" -eq 0 ]; then
    echo "Do not run as root. Run as a normal desktop user." >&2
    exit 1
fi
for command in curl tar; do
    if ! command -v "$command" >/dev/null 2>&1; then
        echo "$command is required." >&2
        exit 1
    fi
done

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
echo "Fetching FoxPen USB (${repo} / ${ref})..."
if ! curl -fsSL --retry 2 "https://github.com/${repo}/archive/${ref}.tar.gz" |
        tar -xz -C "$tmp" --strip-components=1; then
    echo "Download failed. Check the repository name and branch/tag." >&2
    exit 1
fi
cd "$tmp"
if [ ! -f install.sh ]; then
    echo "The downloaded archive does not contain install.sh." >&2
    exit 1
fi

if ! bash install-deps.sh --check; then
    echo
    if [ "$assume_yes" = "1" ]; then
        bash install-deps.sh --install
    elif [ -r /dev/tty ]; then
        printf 'Install the missing packages with sudo? [y/N] ' > /dev/tty
        read -r answer < /dev/tty || answer=n
        case "$answer" in
            y|Y|yes|YES) bash install-deps.sh --install ;;
            *)
                echo "Install the dependencies and run again." >&2
                exit 1
                ;;
        esac
    else
        echo "Dependencies are not installed automatically in a non-interactive environment." >&2
        echo "Set FOXPEN_INSTALL_DEPS=1 or run the displayed command." >&2
        exit 1
    fi
fi

bash install.sh

echo
if ! "$python" -B foxpen.py --list-outputs; then
    echo "Could not automatically choose a screen capture backend in this session." >&2
    echo "Use an X11 session or a niri / Hyprland / sway Wayland session." >&2
fi
echo "FoxPen USB installation complete."
