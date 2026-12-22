# 変更履歴

## 0.5.1 — 2026-12-22

- iPad 側が真っ黒になる問題への対処。SwiftUI の WindowGroup をやめ、UIKit の
  ウィンドウに Panel を直接置く（0 サイズで置かれる経路を無くす）
- 映像はまず画面いっぱいに置いてから、90/270 度のときだけ回転して収める。
  角度 0/180 は変換なし・180 度回転だけにして、寸法計算を単純にした
- 起動時の表示に版（0.5.1）を出す。何も見えないときは描画自体が止まっていると分かる

## 0.5 — 2026-12-22

- 画面モードの切り替え: ミラー（1 台を複製）と拡張（2 台目を iPad に送る）
- 拡張では `niri msg --json outputs` の論理座標から、出力の矩形へペン座標を写す
- 回転: 自動（iPad の傾き）と 0/90/180/270 の固定。固定値はフレーム先頭 8 ビットで渡す
- iPad 側は映像を回して置き、タッチは映像の変換を打ち消して正規化する
- GUI に「画面（ミラー／拡張）」と「回転」を追加
- テストを 64 件に（layout、拡張の選択、座標の写像、向きのヘッダ）

## 0.4 — 2026-12-22

Wi-Fi (LAN) の経路を追加した。USB は従来どおり。

- GUI の「経路」で USB / Wi-Fi (LAN) を切り替え、Wi-Fi では iPad のアドレスを入れる
- `foxpen.py` に `--transport usb|wifi`、`--host`、`--port`。Wi-Fi は socket で直結し、FOX1 の手順は同じ
- 宛先は LAN と Tailscale の中だけ許可（100.64/10、ULA、link-local、`.local`）
- 停止時は shutdown で readline を起こしてから閉じる（読み取りスレッドのデッドロックを避ける）
- `Package.swift` の `appIcon: .placeholder(icon: .swift)` を削除。Playgrounds の版によっては
  `PlaceholderIcon` に `swift` が無く、マニフェストの評価に失敗する（既定のアイコンになる）
- iPad の左上に Wi-Fi の切り替え。ON で LAN に待受を開き、アドレスを表示する。OFF は 127.0.0.1 だけで USB 専用
- テストを 62 件に。TCP の擬似 iPad で Wi-Fi を一周させる結合テストを追加

## 0.3 — 2026-12-22

メニューから起動する GUI を追加した。通信仕様 FOX1 は 0.2 と同じ。

### GUI（foxpen_gui.py / foxpen_ui.py / install.sh）
- `install.sh` でユーザーのホーム以下に入り、メニュー（Super+Space）の「FoxPen USB」に出る。sudo は使わない
- 窓から開始・停止、6 桁の入力、環境の診断、probe の切り替えができる
- `--stats` の fps・取得・受信確認を窓に出す
- `/dev/uinput` に書けないときは pkexec の認証で一時 ACL を用意できる
- 仮想ペン用の python-evdev は `uv` で venv に入れる（system に既にあればそれを使う）

### 使い方のページ（site/）
- `https://foxpen.yomiplush.dev/` に手順・切り分け・ダウンロードをまとめた。Tailscale 内のみ、Authelia 2FA、Tailscale 外は 404
- `Connection refused` のときは「49321 番で待ち受けていない」と具体的に案内する

### PC（foxpen.py）
- `FOXPEN_EVENTS=1` で番号・転送開始・停止理由を JSON 1 行で stderr へ出す。tty でないときはプロンプトを出さない
- 単体テストを 53 件に増やし、GUI が使う Session で foxpen.py を一周させる結合テストを追加

### iPad
- 表示版を 0.3 に更新（中身は 0.2 と同じ）

## 0.2 — 2026-12-22

停止処理と診断を追加した。通信仕様 FOX1 は 0.1 と同じで、iPad 側の更新は任意（同時に更新するのが望ましい）。

### PC（foxpen.py / run.sh）
- niri に対応した（対象機の Omarchy 標準）。出力は `niri msg --json outputs` から取り、回転は logical と現在のモードの縦横で判定する。Hyprland も従来どおり動く
- `--output`（出力の明示）と `--scale`（取得時の縮小）を追加
- 1 枚の書き込みに期限（既定 2 秒）を付け、詰まったら `write` として止まる。0.1 は期限がなく、iPad が読み取らないと固まった
- 受信確認と画面取得の期限をオプション化（`--ack-timeout` / `--capture-timeout`）
- 停止理由を 1 行で表示し、終了コード 0（正常）/ 1（環境）/ 2（通信）で区別する
- SIGTERM を含む全経路で、最後の座標でペンを離してから仮想デバイスを閉じる
- `--check`（環境検査）、`--stats`（fps と取得・受信確認の所要時間）、`--quality` を追加
- run.sh は `--probe` と `--check` で権限を触らず、自分が足した ACL だけを消す
- 単体テストを 4 件から 36 件へ。停止系の回帰テストと、疑似コマンドで一周させる結合テストを追加

### iPad（FoxPen.swift）
- 前面から外れた時点でペンを離す。押下が残って線が引きっぱなしになるのを防ぐ
- 画面に出ている間はスリープしない
- 表示版を 0.2 に更新

### 未確認
- Swift のビルド、USB の疎通、筆圧、遅延は実機で未確認（設計書 6 の D1〜D6）

## 0.1 — 2026-12-22
- 初版。ミラー表示、6 桁コード、JPEG 転送、仮想ペン、probe、単体テスト 4 件