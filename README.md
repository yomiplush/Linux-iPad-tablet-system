# FoxPen USB 0.5 ｜ Omarchy と M2 iPad Pro の液タブ

詳細な通信仕様、検証項目と改良計画は [設計書.md](設計書.md)、版ごとの変更は [CHANGELOG.md](CHANGELOG.md) を参照。

1台の横向き・回転なしの出力（niri、Hyprlandも可）をiPadにミラー表示する。iPadへはUSB-Cか、同じLANのWi-Fiでつなぐ。対象機はThinkPad X13 Gen 1（Ryzen 5 PRO 4650U、Radeon Vega、1920×1080、拡大率1）で、Omarchy標準のniriを使う。外部モニターを外し、作業を保存し、通知や個人情報を閉じる。iPadOS 17以降、Apple Pencil 第2世代、データ通信対応USB-Cケーブルを想定。PC側はメニューから起動する GUI もある（[GUI](#guiメニューから起動)）。Linux側のロジックのみテスト済み（64件）。Swiftビルドと実機の組み合わせは未検証。

## 0.5 の変更

- 画面モードを **ミラー** と **拡張（2 台目の出力）** から選べる。GUI の「画面」で切り替える
- 拡張では 2 台目の出力を iPad に送り、ペンの座標をその出力の矩形へ写す（`niri msg` の論理座標を使う）
- **回転**: 自動（iPad の傾きに合わせる）か 0/90/180/270 の固定。固定値はフレームの先頭 8 ビットで iPad に渡す
- 拡張には出力が 2 台必要（外部モニターか HDMI のダミープラグ）。1 台のときはミラーを使う
- 0.5.2 で iPad の描画を SwiftUI に戻したため、回転の適用は次の版で入れ直す（PC の `--rotation` は今は無視される）
- 0.5.3 で、iPad の待受が `49321 番が使用中` になるときの張り直しと、PC 側の残骸の掃除を入れた
- 0.5.4 で、iPad は 49321〜49330 を順に試し、PC はその番号を自動で探す（GUI に待受ポートの設定も追加）
- iPad 側は縦横の変化に追従して映像を回し、ペンの座標も回転を打ち消して送る

## 0.4 の変更

- 経路を USB（usbmuxd）と **Wi-Fi（LAN）** から選べる。GUI の「経路」で切り替える
- Wi-Fi のときは iPad のアドレス（例 192.168.2.23）を入れる。宛先は LAN と Tailscale の中だけ許可する
- iPad 側は左上の **Wi-Fi** を押すと待受が LAN に開き、アドレスが出る。OFF のときは従来どおり USB だけ
- Wi-Fi は暗号化なし。ON の間は同じネットワークから 49321 番に接続を試せるので、自宅など信頼できる網だけで使う

## 0.3 の変更

- メニューに登録する GUI を追加した（`foxpen_gui.py` + `install.sh`）。開始・停止、6 桁の入力、診断、probe の切り替えを 1 つの窓で行う
- 仮想ペンの権限が無いときは、窓から pkexec で一時 ACL を用意できる
- `foxpen.py` は `FOXPEN_EVENTS=1` のとき、番号・転送開始・停止理由を JSON 1 行で出す。GUI はこれだけを見る
- 停止理由と終了コード、送信の期限、niri 対応は 0.2 のまま

## 使い方のページ

Tailscale の中から <https://foxpen.yomiplush.dev/> を開くと、手順とつまずきどころをまとめたページがあります（Authelia の 2 段階認証、`plushiesdealer@gmail.com` のみ）。Tailscale の外では 404 を返します。中身は [site/index.html](site/index.html) で、`bash site/apply.sh` が nginx と Authelia と DNS をまとめて適用します。

## GUI（メニューから起動）

```bash
git clone git@github.com:yomiplush/Linux-iPad-tablet-system.git ~/Projects/Linux-iPad-tablet-system
cd ~/Projects/Linux-iPad-tablet-system
bash install.sh
```

`install.sh` はホームの下だけを書き換え、sudo を使わない（消すときは `bash install.sh --uninstall`）。入るものは次の 4 つ。

- `~/.local/share/foxpen/` に `foxpen.py`、`foxpen_gui.py`、`foxpen_ui.py`
- 仮想ペン用の python-evdev を `uv` で `~/.local/share/foxpen/venv` に。system の Python に既にあればそれを使う
- アイコン `~/.local/share/icons/hicolor/scalable/apps/foxpen.svg`
- `~/.local/share/applications/dev.yomiplush.FoxPen.desktop`（メニューの「FoxPen USB」。名前はアプリ ID と同じ）

![FoxPen USB の窓](site/gui.png)

メニューは Super+Space。窓の見かたは次のとおり。

| 場所 | 内容 |
|---|---|
| 上 | 状態、出力名と解像度、直近の fps・取得・受信確認 |
| 6 桁の行 | iPad に出た番号を入れて送信（Enter でも送れる） |
| ログ | `foxpen.py` の出力と停止理由 |
| 歯車 | fps、JPEG 品質、縮小率。次の開始から効く |
| ⓘ | 環境の診断。iPad は要らない |
| probe | 仮想ペンを作らず、筆圧の値だけを表示する |

`/dev/uinput` に書けない環境では窓の上に案内が出る。「権限を準備」で pkexec の認証から一時 ACL を足せる。表示なしの検査は `python3 ~/.local/share/foxpen/foxpen_gui.py --self-test`。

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
| `--mode` | mirror | `mirror`（1 台を複製）か `extend`（2 台目を送る） |
| `--rotation` | auto | `auto` か `0` / `90` / `180` / `270` |
| `--list-outputs` | — | 出力の一覧を出して終了する |
| `--transport` | usb | `usb`（usbmuxd）か `wifi`（LAN の TCP） |
| `--host` | なし | Wi-Fi のときの iPad のアドレス |
| `--port` | 49321 | 待受ポート（Wi-Fi） |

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