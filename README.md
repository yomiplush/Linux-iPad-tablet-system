# FoxPen USB 0.2 ｜ Omarchy と M2 iPad Pro の液タブ

詳細な通信仕様、検証項目と改良計画は [設計書.md](設計書.md)、版ごとの変更は [CHANGELOG.md](CHANGELOG.md) を参照。

1台の横向き・回転なしの出力（niri、Hyprlandも可）をiPadにミラー表示する。対象機はThinkPad X13 Gen 1（Ryzen 5 PRO 4650U、Radeon Vega、1920×1080、拡大率1）で、Omarchy標準のniriを使う。外部モニターを外し、作業を保存し、通知や個人情報を閉じる。iPadOS 17以降、Apple Pencil 第2世代、データ通信対応USB-Cケーブルを想定。Linux側のロジックのみテスト済み（36件）。Swiftビルドと実機の組み合わせは未検証。

## 0.2 の変更

- 送信に期限を付けた。iPadが読み取らないまま固まらず、`write` として止まる
- 停止理由を1行で表示し、終了コードで区別する（0 正常 / 1 環境 / 2 通信）
- Ctrl+C、SIGTERM、切断のどの経路でもペンを離してから仮想デバイスを閉じる
- `--check` で依存と環境を読み取り専用で検査できる
- `--stats` で「取得」と「受信確認」の時間を分けて表示する（遅延の切り分け用）
- iPad側は前面から外れた時点でペンを離し、画面に出ている間はスリープしない

## iPad
1. AppleのSwift Playgroundsを用意。ファイルアプリでZIPを展開し、FoxPenフォルダ内の FoxPen.swiftpm をSwift Playgroundsで開く。iPadを横向きにし、実行ボタンで起動する。アプリを前面に置く。
2. プロジェクト形式やアイコン指定で開けない場合は「新規App」を作成し、自動生成されたSwiftファイルの中身を全て消す。下記 FoxPen.txt の全文を1ファイルに貼り付けて実行する。@main は1つだけ残す。
3. 「USB 待機中」が表示されたらPCとUSB-Cで直接接続。ロック解除し、自分のPCだけを信頼する。Wi-Fiやテザリング設定は不要。

## Omarchy
ZIP展開後の FoxPen ディレクトリで実行。システムを通常の手順で更新した状態を想定。

```bash
sudo pacman -S --needed grim libusbmuxd usbmuxd libimobiledevice python-evdev acl krita
idevice_id -l
idevicepair pair
bash run.sh --check      # 依存・出力・接続台数・uinput を確認
bash run.sh --probe      # 仮想ペンなしで筆圧を確認
```

iPad側に出る6桁をPCに入力すると、画面全体を送信する。コードは接続先を目視で確認するためのもの。暗号化や相互認証は実装していない。信頼できる端末だけで使う。iPadに表示されたPC画面上で弱く、続いて強く線を引く。PC端末の4列は X、Y、筆圧、接触。3列目が力に応じて変化し、離すと末尾2列が 0 0 なら入力経路は正常。4095は変換先の最大値。ハードウェアの実効分解能を示す値ではない。

Ctrl+Cで終了後、再接続待ちになったら次を実行する。

```bash
bash run.sh
```

再度番号を入力し、PCでKritaを起動。タブレットテスターと筆圧で太さの変わるブラシでテスト。初回は実際の線を画面の中央と四隅で確認する。反応がない場合はKritaを終了して端末から QT_QPA_PLATFORM=wayland krita で起動。XWaylandとの違いも確認。軽い力で太くするには bash run.sh --gamma 0.7 、負荷を下げるには bash run.sh --fps 12 を使う。

通常モードは必要に応じてsudoでuinputをロードし、実行ユーザーに一時的に /dev/uinput の権限を付ける。この間は同じユーザーの別プロセスも入力を生成できる。終了はCtrl+C。権限削除で再度パスワードを求められる場合がある。異常終了で本ツールが追加した権限が残った場合は bash で sudo setfacl -x "u:$(id -u)" /dev/uinput を実行。Pythonは一般ユーザーで実行する。`--probe` と `--check` は権限を変更しない。

## オプション

| オプション | 既定 | 内容 |
|---|---|---|
| `--probe` | 無効 | 仮想ペンを作らず、`X Y 筆圧 接触` を端末に表示する |
| `--check` | 無効 | 依存と環境を検査して終了する。読み取りのみ |
| `--fps` | 24 | 送信の上限（1〜60） |
| `--scale` | 1.0 | 取得時の縮小率（0.25〜1.0）。1080pなら0.75で帯域と遅延が下がる |
| `--output` | 自動 | キャプチャする出力名。既定は有効な出力を1台だけ選ぶ |
| `--quality` | 80 | JPEGの品質（1〜100）。下げると遅延と帯域が減る |
| `--gamma` | 1.0 | 筆圧のカーブ（0.2〜4.0） |
| `--ack-timeout` | 4秒 | 受信確認を待つ時間 |
| `--write-timeout` | 2秒 | 1枚を書き切る期限 |
| `--capture-timeout` | 3秒 | grim 1回の期限 |
| `--stats` | 無効 | 5秒ごとに fps、取得、受信確認の時間を表示する |

`--stats` は終了時に p50 と p95 も出す。「取得」は grim の実行時間、「受信確認」は送信から `OK` が届くまでで、ペン先から線までの遅延はこの2つにiPad側の描画時間を足したもの。まずこの2つを分けて記録する。

対象機（1080p・Radeon Vega）では、まず既定値で `--stats` を取る。24fpsに届かない、または受信確認が40msを超える場合は `--scale 0.75`（1440×810で送る）か `--quality 65` を試す。`--scale` を変えても、iPadは受け取った画像の寸法で座標を正規化するためペンの対応は変わらない。比較は同じ操作で行い、数値は設計書6の表に残す。

## 終了コードと停止理由

0 は Ctrl+C を含む正常終了、1 は引数か環境の誤り、2 は通信の停止。2 のときは理由を stderr に1行で出す。

| 理由 | 意味 |
|---|---|
| `user` | Ctrl+C で止めた |
| `eof` | iPad との接続が切れた |
| `packet` | 不正な行を受信した（範囲外、非有限値、長すぎる行） |
| `ack` | 受信確認が来ない。iPad側の停止か描画待ちを疑う |
| `write` | 送信が詰まった。iPadが読み取っていない |
| `capture` | grim が失敗した。単独で `grim -t jpeg - > /dev/null` を試す |
| `peer` | inetcat が終了した。USBかusbmuxdを疑う |

## 切り分け
- idevice_id に出ない場合はケーブル、ロック解除、usbmuxdの状態を確認。複数台のiOS端末接続は避ける。
- コードが出ない場合はSwiftアプリを再起動し、PCで inetcat 49321 を実行。FOX1と数字が出ればUSB経路は通っている。Ctrl+Cで終了してから再試行する。
- 映像が出なければ grim -t jpeg - > /dev/null を試す。niriはwlr-screencopyに対応しているので、失敗する場合はniriセッションの外で実行していないか確認する。
- 筆圧が一定ならPencilの型番を確認。USB-C充電端子付きのApple Pencilは筆圧非対応。probeで値が変わる場合は sudo libinput list-devices でFoxPen USB Tabletの分類を確認。ズレる場合は画面の回転や追加出力、`niri msg --json outputs` の内容と `--output` を確認。
- 停止や切断後は両側を再起動。Pythonの単体テストは python3 -B -m unittest -v で実行。

## 実装範囲
grimでJPEGを毎回取得し、inetcat / usbmuxd 経由でiPadのループバック待受に送信。4バイトのビッグエンディアン長とJPEG本体を送る。受信確認後に次のフレームを送り、古い映像の蓄積を抑える。24fpsは上限目標。実際の遅延は未計測。ペンは逆方向に P x y pressure contact を改行区切りで送り、python-evdevでuinputに出力。指は無視。拡張画面、傾き、ホバー、ピンチ操作、自動再接続は未実装。

参照先 [libusbmuxd](https://github.com/libimobiledevice/libusbmuxd) / [grim](https://man.archlinux.org/man/grim.1.en) / [python-evdev](https://python-evdev.readthedocs.io/) / [Swift Playgrounds](https://developer.apple.com/swift-playgrounds/)