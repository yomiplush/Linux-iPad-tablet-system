#!/usr/bin/env bash
# FoxPen USB: curl から取得してユーザー領域へインストールする。
set -euo pipefail

repo=${FOXPEN_REPO:-yomiplush/Linux-iPad-tablet-system}
ref=${FOXPEN_REF:-main}
assume_yes=${FOXPEN_INSTALL_DEPS:-0}
python=${FOXPEN_PYTHON:-python3}

case "${1:-}" in
    -h|--help)
        cat <<'EOF'
使い方:
  curl -fsSL https://raw.githubusercontent.com/yomiplush/Linux-iPad-tablet-system/main/bootstrap.sh | bash

環境変数:
  FOXPEN_REF=v0.8.0         取得するブランチまたはタグ（既定 main）
  FOXPEN_INSTALL_DEPS=1     不足しているシステムパッケージを確認なしで入れる
  FOXPEN_PYTHON=python3     GUI に使う Python
EOF
        exit 0
        ;;
    '') ;;
    *)
        echo "使い方: bootstrap.sh [--help]" >&2
        exit 2
        ;;
esac

if [ "$(id -u)" -eq 0 ]; then
    echo "root では実行しないでください。通常のデスクトップユーザーで実行します。" >&2
    exit 1
fi
for command in curl tar; do
    if ! command -v "$command" >/dev/null 2>&1; then
        echo "$command が必要です。" >&2
        exit 1
    fi
done

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
echo "FoxPen USB を取得しています（${repo} / ${ref}）…"
if ! curl -fsSL --retry 2 "https://github.com/${repo}/archive/${ref}.tar.gz" |
        tar -xz -C "$tmp" --strip-components=1; then
    echo "取得に失敗しました。リポジトリ名とブランチ/タグを確認してください。" >&2
    exit 1
fi
cd "$tmp"
if [ ! -f install.sh ]; then
    echo "取得したアーカイブに install.sh がありません。" >&2
    exit 1
fi

if ! bash install-deps.sh --check; then
    echo
    if [ "$assume_yes" = "1" ]; then
        bash install-deps.sh --install
    elif [ -r /dev/tty ]; then
        printf '不足しているパッケージを sudo でインストールしますか？ [y/N] ' > /dev/tty
        read -r answer < /dev/tty || answer=n
        case "$answer" in
            y|Y|yes|YES) bash install-deps.sh --install ;;
            *)
                echo "依存関係を入れてから、もう一度実行してください。" >&2
                exit 1
                ;;
        esac
    else
        echo "非対話環境では依存関係を自動インストールしません。" >&2
        echo "FOXPEN_INSTALL_DEPS=1 を付けるか、表示されたコマンドを実行してください。" >&2
        exit 1
    fi
fi

bash install.sh

echo
if ! "$python" -B foxpen.py --list-outputs; then
    echo "現在のセッションでは画面取得バックエンドを自動選択できませんでした。" >&2
    echo "X11 セッション、または niri / Hyprland / sway のWaylandセッションで使ってください。" >&2
fi
echo "FoxPen USB のインストールが完了しました。"
