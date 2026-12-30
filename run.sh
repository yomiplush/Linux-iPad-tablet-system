#!/usr/bin/env bash
# FoxPen USB: for a normal start, grant temporary /dev/uinput permission for the virtual pen.
# --probe and --check do not create a virtual pen, so they do not touch permissions.
set -euo pipefail
cd -- "$(dirname -- "$0")"

python=${PYTHON:-python3}
command -v "$python" >/dev/null || { echo "python3 not found" >&2; exit 1; }

needs_uinput=true
for arg in "$@"; do
    case "$arg" in
        --probe|--check|--help|-h) needs_uinput=false ;;
    esac
done

if $needs_uinput && [[ ! -w /dev/uinput ]]; then
    command -v setfacl >/dev/null || { echo "The acl package (setfacl) is required" >&2; exit 1; }
    sudo modprobe uinput
    if [[ ! -w /dev/uinput ]]; then
        uid=$(id -u)
        if getfacl -cn /dev/uinput | grep -q "^user:$uid:"; then
            echo "An ACL already exists on /dev/uinput. Check it manually." >&2
            exit 1
        fi
        added=false
        cleanup() {
            # Remove only the entry we added. Leave existing ACLs alone.
            if $added; then
                sudo setfacl -x "u:$uid" /dev/uinput ||
                    echo "Run: sudo setfacl -x \"u:$uid\" /dev/uinput" >&2
            fi
        }
        trap cleanup EXIT
        sudo setfacl -m "u:$uid:rw" /dev/uinput
        added=true
    fi
fi

"$python" -B foxpen.py "$@"
