# FoxPen USB 0.7.1 ｜ Omarchy と M2 iPad Pro の液タブ

詳細な通信仕様、検証項目と改良計画は [設計書.md](設計書.md)、版ごとの変更は [CHANGELOG.md](CHANGELOG.md) を参照。

PC の 1 画面を USB-C 経由で iPad にミラー表示し、Apple Pencil の座標と筆圧を PC の仮想ペンとして返す。PC のマウスカーソルもミラー画像に含む。Wi-Fi（LAN）、拡張（2 台目の出力）、回転は 0.5 で試作し、0.6 で削除した。いまは USB のミラー専用。対象機はThinkPad X13 Gen 1（Ryzen 5 PRO 4650U、Radeon Vega、1920×1080、拡大率1）で、Omarchy標準のniriを使う。外部モニターを外し、作業を保存し、通知や個人情報を閉じる。iPadOS 17以降、Apple Pencil 第2世代、データ通信対応USB-Cケーブルを想定。PC側はメニューから起動する GUI もある（[GUI](#guiメニューから起動)）。Linux側のロジックはテスト済み（68件）。Xcodeのビルドは成功した（0.7.1 build 13）。iPad実機での起動と動作は未検証。

## 最初に: iPadOS 27 の Swift Playgrounds で黒いとき

Swift Playgrounds の右側に出る **App Preview** は、iPadOS 27 では「Preview paused」や真っ黒のまま止まることがある（Swift Playgrounds 側の不具合。例: [Swift Playground on iPadOS 27](https://developer.apple.com/forums/thread/848116)）。

FoxPen は **App Preview では使わない**。**再生ボタン（▶）を押して全画面実行**すること。全画面なら動く。右側が黒くても FoxPen の映像待ちではない。全画面で「FoxPen 0.7.1 / USB 待機中」が出れば正常。PC の GUI で「開始」を押して接続されると、「接続」ボタンが出るので1回タップする。

**0.7.0 build 11 は認証コードの型エラーでコンパイルできなかった。**「FoxPen Crashed / Build failed」が出る場合は build 13 を入れ直す。Swift Playgrounds のウィンドウを全部閉じて iPad を再起動し、FoxPen のプロジェクトを1つだけ開いて ▶ を押す。黒画面が続く場合も同じで、直らなければサイドロード用 IPA を使う。

## サイドロード用の IPA

Swift Playgrounds を経由せずに起動したい場合は、GitHub Releases の符号なし IPA を使う。Swift Playgrounds 4.7 のビルド失敗や黒画面を避けられる。

- [FoxPen 0.7.1（build 13）の符号なし IPA](https://github.com/yomiplush/Linux-iPad-tablet-system/releases/tag/v0.7.1)
- AltStore / SideStore / Sideloadly などで、Apple ID で署名してインストールする。IPA は署名されていないので、そのままでは入らない。無料の Apple ID 署名は一定期間で切れる
- PC 側は `git pull` して `bash install.sh` を実行する
- iPad で FoxPen を開き、PC の GUI で「開始」を押してから、iPad の「接続」を1回タップする
- IPA を作り直すときは GitHub の Actions →「iOS unsigned IPA」→ Run workflow。`publish_release` を有効にすると Release の IPA と sha256 が更新される。macOS ランナーは無料枠を消費する

実機での映像と筆圧の確認はまだ。

## 0.7.1 の変更

- **PC の GUI は iPad の USB 接続で自動で開くが、接続は自動で始めない**。GUI の「開始」を押すまで foxpen.py を起動せず、押したあとに iPad の「接続」を1回タップする二段階にした。権限を準備しただけでも開始しない
- **iPad アプリの版を 0.7.1（build 13）に上げた**。iPad アプリの機能は 0.7.0（build 12）と同じ。最新のソースから符号なし IPA を再ビルドして Release に添付した
- テストは 68 件。USB 検出時に GUI がバックエンドを自動開始しないことをテストする

## 0.7 の変更

- **iPad の「接続」を1回タップするシングルアクション認証**にした。PC から接続されると全画面アプリに「接続」ボタンが出て、押したアプリだけが `AUTH` を返す。PC はその接続だけを使う
- **PIN 入力欄は不要**（新しいアプリでは PC の窓に6桁欄を出さない）。App Preview は画面が見えないので押されず、選ばれない
- **旧 iPad アプリ 0.6.0 も使える**。旧アプリは従来どおり `FOX1` を返し、PC の6桁欄に iPad の番号を入力する（互換）
- **iPad アプリ 0.7.0 は、前の PC 接続が残っていても新しい接続で置き換える**。PC を再起動したときに待受が塞がったままになるのを防ぐ
- PC も 0.7.0。0.6 の USB ミラー専用、マウスカーソル込み、全待受の自動選択、接続開始後の自動再接続、USB 接続での GUI 自動起動はそのまま
- **build 12 で認証コードの型エラーを修正**。build 11 はコンパイルできず、Swift Playgrounds で「Build failed」になっていた
- **GitHub Actions の macOS ランナーで符号なし IPA をビルドし、GitHub Release に添付するようにした**。XcodeGen の定義と iPad 用アイコンも追加
- テストは 67 件。iPad は 0.7.0（build 12）

## GUI の自動起動と手動接続

- iPad を USB でつなぐと、`foxpen-watch.service` が GUI を自動で起動して前面に出します。**GUI は自動で開くだけで、接続は「開始」を押すまで試みません。**
- 「開始」を押すと、PC は 49321〜49330 の全待受を調べます。**新アプリは「接続」をタップした待受だけ**、旧アプリは **iPad の画面の6桁と一致した待受だけ**を使います。PC の画面に番号は表示しません。App Preview が裏で待受を張っていても、全画面側の操作で選べます。
- 接続を始めるには毎回「開始」を押します。開始したあと通信が切れた場合は、その実行中に限り自動で待受を探し直します。新アプリは「接続」をもう1回タップ、旧アプリは新しい6桁を入力すると再開します。
- 「停止」を押すと接続を終了します。次に接続するときは、もう一度「開始」を押します。
- 開始時点で iPad アプリがまだ待受を張っていなくても、▶ を押すまで PC は待ち続けます。
- 自動起動が不要なときは `systemctl --user disable --now foxpen-watch.service` で止められます。

## 使い方のページ

Tailscale の中から <https://foxpen.yomiplush.dev/> を開くと、手順とつまずきどころをまとめたページがあります（Authelia の 2 段階認証、`plushiesdealer@gmail.com` のみ）。Tailscale の外では 404 を返します。中身は [site/index.html](site/index.html) で、`bash site/apply.sh` が nginx と Authelia と DNS をまとめて適用します。

## GUI（メニューから起動）

```bash
git clone git@github.com:yomiplush/Linux-iPad-tablet-system.git ~/Projects/Linux-iPad-tablet-system
cd ~/Projects/Linux-iPad-tablet-system
bash install.sh
```

`install.sh` はホームの下だけを書き換え、sudo を使わない（消すときは `bash install.sh --uninstall`）。入るものは次の5つ。

- `~/.local/share/foxpen/` に `foxpen.py`、`foxpen_gui.py`、`foxpen_ui.py`、`foxpen_watch.py`
- 仮想ペン用の python-evdev を `uv` で `~/.local/share/foxpen/venv` に。system の Python に既にあればそれを使う
- アイコン `~/.local/share/icons/hicolor/scalable/apps/foxpen.svg`
- `~/.local/share/applications/dev.yomiplush.FoxPen.desktop`（メニューの「FoxPen USB」。名前はアプリ ID と同じ）
- `~/.config/systemd/user/foxpen-watch.service`（iPad の USB 接続で GUI を起動するユーザーサービス）

![FoxPen USB の窓](site/gui.png)

メニューは Super+Space。窓の見かたは次のとおり。

| 場所 | 内容 |
|---|---|
| 上 | 状態、出力名と解像度、直近の fps・取得・受信確認 |
| 下 | 「開始」で待受の探索と接続を始め、「停止」で止める |
| 6 桁の行 | 旧 iPad アプリのときだけ。iPad の画面の番号を入れて送信する（新アプリは iPad の「接続」を1回タップ） |
| ログ | `foxpen.py` の出力と停止理由 |
| 歯車 | fps、JPEG 品質、縮小率、待受ポート。次の開始から効く |
| ⓘ | 環境の診断。iPad は要らない |
| probe | 仮想ペンを作らず、筆圧の値だけを表示する |

`/dev/uinput` に書けない環境では窓の上に案内が出る。「権限を準備」で pkexec の認証から一時 ACL を足せる。表示なしの検査は `python3 ~/.local/share/foxpen/foxpen_gui.py --self-test`。

## iPad
1. Apple の Swift Playgrounds を用意。ファイルアプリで ZIP を展開し、FoxPen フォルダ内の FoxPen.swiftpm を Swift Playgrounds で開く（build 13 を使う）。iPad を横向きにする。
2. **右側の App Preview ではなく、再生ボタン（▶）を押して全画面実行する。** App Preview は iPadOS 27 では黒いままや「Preview paused」で止まることがある。FoxPen 0.7.1 の全画面に「USB 待機中」と出れば待受は生きている。「Build failed」や黒画面が続くときは build 13 を入れ直し、Swift Playgrounds を完全終了して iPad を再起動する。直らなければ上の IPA を使う。
3. PC から接続されると「**PC から接続されました**」と「**接続**」ボタンが出る。**1回タップ**すると転送が始まる。App Preview はタップできないので選ばれない。
4. プロジェクト形式やアイコン指定で開けない場合は「新規 App」を作成し、自動生成された Swift ファイルの中身を全て消す。下記 FoxPen.txt の全文を1ファイルに貼り付けて、同じく ▶ で全画面実行する。@main は1つだけ残す。
5. 「USB 待機中」が表示されたら PC と USB-C で直接接続。ロック解除し、自分の PC だけを信頼する。Wi-Fi やテザリング設定は不要。つなぐと PC の GUI が自動で立ち上がる。GUI の「開始」を押してから、iPad で「接続」をタップすると転送が始まる。
6. 旧 iPad アプリ 0.6.0 のままなら「接続」ボタンは出ない。PC の6桁の行に、iPad に表示された番号を入力する（互換）。新しい 0.7.1 への更新を勧める。

## Omarchy

ZIP展開後の FoxPen ディレクトリで実行。システムを通常の手順で更新した状態を想定。

```bash
sudo pacman -S --needed grim libusbmuxd usbmuxd libimobiledevice python-evdev acl krita
idevice_id -l
idevicepair pair
bash run.sh --check      # 依存・出力・接続台数・uinput を確認
bash run.sh --probe      # 仮想ペンなしで筆圧を確認
```

iPad 側に「USB 待機中」とポート番号が出ていることを確かめる。PC は 49321 番から 10 個の範囲で待受を探す。新アプリは iPad の「接続」をタップ、旧アプリは iPad の6桁を PC に入力すると、画面全体を送信する。番号 / AUTH は接続先の確認用で、暗号化や相互認証は実装していない。信頼できる端末だけで使う。iPadに表示されたPC画面上で弱く、続いて強く線を引く。PC端末の4列は X、Y、筆圧、接触。3列目が力に応じて変化し、離すと末尾2列が 0 0 なら入力経路は正常。4095は変換先の最大値。ハードウェアの実効分解能を示す値ではない。

Ctrl+Cで終了後、再接続待ちになったら次を実行する。

```bash
bash run.sh
```

再度接続し、新アプリは iPad の「接続」をタップ、旧アプリは画面の番号を入力してから、PCでKritaを起動。タブレットテスターと筆圧で太さの変わるブラシでテスト。初回は実際の線を画面の中央と四隅で確認する。反応がない場合はKritaを終了して端末から QT_QPA_PLATFORM=wayland krita で起動。XWaylandとの違いも確認。軽い力で太くするには bash run.sh --gamma 0.7 、負荷を下げるには bash run.sh --fps 12 を使う。

通常モードは必要に応じてsudoでuinputをロードし、実行ユーザーに一時的に /dev/uinput の権限を付ける。この間は同じユーザーの別プロセスも入力を生成できる。終了はCtrl+C。権限削除で再度パスワードを求められる場合がある。異常終了で本ツールが追加した権限が残った場合は bash で sudo setfacl -x "u:$(id -u)" /dev/uinput を実行。Pythonは一般ユーザーで実行する。`--probe` と `--check` は権限を変更しない。

## オプション

| オプション | 既定 | 内容 |
|---|---|---|
| `--probe` | 無効 | 仮想ペンを作らず、`X Y 筆圧 接触` を端末に表示する |
| `--check` | 無効 | 依存と環境を検査して終了する。読み取りのみ |
| `--auto` | 無効 | 待受が無くても待ち、切断後も自動で再接続する（GUI が使う） |
| `--fps` | 24 | 送信の上限（1〜60） |
| `--scale` | 1.0 | 取得時の縮小率（0.25〜1.0）。1080pなら0.75で帯域と遅延が下がる |
| `--output` | 自動 | キャプチャする出力名。既定は有効な出力を1台だけ選ぶ。2台あるときは iPad に送る1台を指定する |
| `--quality` | 80 | JPEGの品質（1〜100）。下げると遅延と帯域が減る |
| `--gamma` | 1.0 | 筆圧のカーブ（0.2〜4.0） |
| `--ack-timeout` | 4秒 | 受信確認を待つ時間 |
| `--write-timeout` | 2秒 | 1枚を書き切る期限 |
| `--capture-timeout` | 3秒 | grim 1回の期限 |
| `--stats` | 無効 | 5秒ごとに fps、取得、受信確認の時間を表示する |
| `--port` | 49321 | 待受ポートの開始番号。iPad はここから最大10個（49321〜49330）を順に使う |
| `--list-outputs` | — | 出力の一覧を出して終了する |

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
- 「FoxPen Crashed / Build failed」と出るときは、0.7.0 build 11 の認証コード型エラーだった。build 13 を使い、Swift Playgrounds のウィンドウを全部閉じて iPad を再起動し、FoxPen のプロジェクトを1つだけ開いて ▶ を押す。直らなければサイドロード用 IPA にする。
- iPad の右側が真っ黒、「Preview paused」のときは App Preview を見ている。**▶ を押して全画面実行**する。全画面でも黒い場合は、build 13 の zip を入れ直して iPad を再起動し、もう一度 ▶ を押す。それでも駄目ならサイドロード用 IPA にする。
- 「PC から接続されました」や「接続」ボタンが出ない場合は、PC の GUI で「開始」を押したか、iPad で **▶ 全画面実行**しているかを確認。PC は待っているので、画面が出たら1回タップする。
- 旧 iPad アプリ 0.6.0 のままなら「接続」ボタンは出ない。PC の6桁欄に、iPad に出た番号を入力する。0.7.1 に更新するとタップ認証になる。
- idevice_id に出ない場合はケーブル、ロック解除、usbmuxdの状態を確認。複数台のiOS端末接続は避ける。
- 2 回目に待機のままになるときは、PC の GUI で「開始」を押したか確認する。開始後は PC が全待受を調べる。新アプリなら全画面の「接続」をタップ、旧アプリなら画面の6桁を入力する。App Preview が裏で待受を張っていても、画面に見えている方で選ばれる。
- 映像が出なければ grim -t jpeg - > /dev/null を試す。niriはwlr-screencopyに対応しているので、失敗する場合はniriセッションの外で実行していないか確認する。
- 筆圧が一定ならPencilの型番を確認。USB-C充電端子付きのApple Pencilは筆圧非対応。probeで値が変わる場合は sudo libinput list-devices でFoxPen USB Tabletの分類を確認。ズレる場合は画面の回転や追加出力、`niri msg --json outputs` の内容と `--output` を確認。
- 接続を開始したあと通信が切れたら自動再接続する。新アプリは「接続」をもう1回、旧アプリは新しい6桁を入力する。何度も失敗するときは両側を再起動する。Pythonの単体テストは python3 -B -m unittest -v で実行。

## 実装範囲

grimでJPEGを毎回取得し、inetcat / usbmuxd 経由でiPadのループバック待受に送信。4バイトのビッグエンディアン長とJPEG本体を送る。PC のマウスカーソルは `grim -c` で画像に含める。受信確認後に次のフレームを送り、古い映像の蓄積を抑える。iPad は接続ごとに6桁の乱数を生成し、`FOX2` で PC に渡す。利用者が「接続」をタップすると `AUTH` を返し、PC は `AUTH` を返した待受だけを使う。旧アプリは `FOX1` の6桁を PC に入力する。PC は全待受を列挙し、切断後は自動で再接続する。GUI は USB 接続を検出すると自動で開くが、「開始」を押すまで接続しない。閉じていれば `foxpen-watch.service` が起動する。24fpsは上限目標。実際の遅延は未計測。ペンは逆方向に P x y pressure contact を改行区切りで送り、python-evdevでuinputに出力。指は無視。0.6 では Wi-Fi、拡張（2 台目の出力）、回転を削除した。傾き、ホバー、ピンチ操作は未実装。0.7 は iPad アプリを更新しないとタップ認証は使えないが、0.6.0 のままで6桁入力の互換は残る。

参照先 [libusbmuxd](https://github.com/libimobiledevice/libusbmuxd) / [grim](https://man.archlinux.org/man/grim.1.en) / [python-evdev](https://python-evdev.readthedocs.io/) / [Swift Playgrounds](https://developer.apple.com/swift-playgrounds/)
