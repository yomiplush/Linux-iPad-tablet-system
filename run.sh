#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
if [[ " $* " != *" --probe "* ]] && [[ ! -w /dev/uinput ]]; then
    sudo modprobe uinput
    if [[ ! -w /dev/uinput ]]; then
        uid=$(id -u)
        if getfacl -cn /dev/uinput | grep -q "^user:$uid:"; then
            echo "Existing restricted ACL on /dev/uinput. Check manually."
            exit 1
        fi
        cleanup() { sudo setfacl -x "u:$uid" /dev/uinput || echo "Check /dev/uinput ACL"; }
        sudo setfacl -m "u:$uid:rw" /dev/uinput
        trap cleanup EXIT
    fi
fi
/usr/bin/python3 foxpen.py "$@"
