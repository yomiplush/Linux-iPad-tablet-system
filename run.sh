#!/usr/bin/env bash
# FoxPen USB: 通常起動では仮想ペン用に /dev/uinput の一時権限を用意する。
# --probe と --check は仮想ペンを作らないので権限を触らない。
set -euo pipefail
cd -- "$(dirname -- "$0")"

python=${PYTHON:-python3}
command -v "$python" >/dev/null || { echo "python3 が見つかりません" >&2; exit 1; }

needs_uinput=true
for arg in "$@"; do
    case "$arg" in
        --probe|--check|--help|-h) needs_uinput=false ;;
    esac
done

if $needs_uinput && [[ ! -w /dev/uinput ]]; then
    command -v setfacl >/dev/null || { echo "acl が必要です: sudo pacman -S acl" >&2; exit 1; }
    sudo modprobe uinput
    if [[ ! -w /dev/uinput ]]; then
        uid=$(id -u)
        if getfacl -cn /dev/uinput | grep -q "^user:$uid:"; then
            echo "既存の ACL が /dev/uinput にあります。手動で確認してください。" >&2
            exit 1
        fi
        added=false
        cleanup() {
            # 自分が足した分だけを消す。既存の ACL は残す。
            if $added; then
                sudo setfacl -x "u:$uid" /dev/uinput ||
                    echo "sudo setfacl -x \"u:$uid\" /dev/uinput を実行してください" >&2
            fi
        }
        trap cleanup EXIT
        sudo setfacl -m "u:$uid:rw" /dev/uinput
        added=true
    fi
fi

"$python" -B foxpen.py "$@"