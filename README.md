# FoxPen USB 0.11.0 ｜ Linux と iPadOS 16 以降の iPad の液タブ

詳細な通信仕様、検証項目と改良計画は [設計書.md](設計書.md)、版ごとの変更は [CHANGELOG.md](CHANGELOG.md) を参照。

PC の 1 画面を USB 経由で iPad にミラー表示し、ペンの座標と筆圧を PC の仮想ペンとして返す。PC のマウスカーソルもミラー画像に含む。0.11.0 では、Apple Pencil が画面に触れていないとき、手のひらを置いたままでも2本指の拡大・回転・移動と2本/3本指タップを使えるようにした。PC 側は画面取得と受信確認（USB）の実測からフレームレートを自動調整し、処理が目標より遅いときは待ちを入れず可変フレームレートにする。0.10.0 では、対応する iPad を iPadOS 16 以降の全機種に広げ、汎用スタイラスや指を 1 本で描けるモードと、筆圧が取れないペンの固定筆圧を追加した。Apple Pencil は設定に関係なく即時に描く。0.9.0 の2本指回転・パームリジェクション・筆圧カーブ・自己診断、0.8.0 のピンチズーム・2本指パン・2本指/3本指タップ、ドラッグできる設定ボタンも引き続き使える。PC は X11（maim）と Wayland の niri / Hyprland / sway（grim）に対応し、curl と AppImage で導入できる。

Wi-Fi（LAN）、拡張（2 台目の出力）、PC 側の出力回転は 0.5 で試作し、0.6 で削除した。0.9.0 の回転は iPad 内の表示だけで、PC 側の出力回転は復活させていない。Wi-Fi は現行プロトコルが平文のため、暗号化とペアリングで品質と秘密保持を担保できるまで実装しない。いまは USB のミラー専用。PC 側の検証機は ThinkPad X13 Gen 1（Ryzen 5 PRO 4650U、Radeon Vega、1920×1080、niri の出力拡大率 1.25 で論理 1536×864）で、Omarchy 標準の niri を使う。外部モニターを外し、作業を保存し、通知や個人情報を閉じる。PC 側はメニューから起動する GUI もある（[GUI](#guiメニューから起動)）。Linux 側のロジックはテスト済み（110件）。0.11.0 build 17 は GitHub Actions の macOS 15 Intel ランナー（Xcode 16.4）で iOS 16 向けビルドに成功し、IPA の版・iPad 専用・MinimumOSVersion 16.0・符号なしを確認して Release v0.11.0 に添付した。0.11.0 のパーム中の指操作と、0.10.0 の iPadOS 16 対応・汎用スタイラス・固定筆圧、0.9.0 の回転・パームリジェクション・筆圧調整、0.8.0 のタッチ操作は iPad 実機で未確認。

## 対応する iPad とペン

- **iPadOS 16 以降の iPad 全機種**。iPadOS 16 に更新できるモデルが対象で、iPadOS 15 以前の iPad（Air 2、mini 4 など）と iPhone は対象外。
- お使いの iPad に対応する **Apple Pencil（第1/第2/USB-C/Pro）**。Apple Pencil は設定に関係なく即時に描く。筆圧対応モデルは筆圧を使い、USB-C の Apple Pencil は筆圧非対応なので固定筆圧になる。Apple Pencil が画面に触れている間は指の操作を止める。Apple Pencil を画面から離せば、パームリジェクションがオンのとき、手のひらを置いたままでも2本指の拡大・回転・移動と2本/3本指タップができる。
- **汎用スタイラス**（iPadOS から指タッチとして届くもの）や指で描く場合は、設定の「汎用スタイラス」→「1本指でも描く」をオンにする（既定オフ）。2本指の拡大・回転・タップはオンでも使える。描き始めは2本指操作と区別するため約0.08秒待ち、2本目の指を遅れて置くと短い線が残ることがある。
- 筆圧が取れないペン、または筆圧が不安定なときは、設定の「筆圧調整」→「筆圧が取れないペンの強さ」と「常に固定筆圧で描く（筆圧を使わない）」を使う。固定筆圧は筆圧カーブを通さないが、PC 側の `--gamma` は掛かる。
- 汎用スタイラスで手のひらを置く場合は「パームリジェクション」をオンにする。オンのときは手のひらと判定した接触を無視し、パームを置いたまま1本指描画と2本指操作を続ける。オフのときは大きな接触も指として扱う。
- フレームレートは PC 側が画面取得と USB の受信確認を実測して自動調整する。GUI の「上限 fps（自動調整）」と `--stats` で実際のフレームレート、取得、受信確認を確認できる。
- 古い iPad は性能が低い。重いときは PC 側の `--fps`、`--quality`、`--scale` を下げる。iPadOS 16 の古い Swift Playgrounds で zip を開けない場合は、符号なし IPA を使う。

## 最初に: Swift Playgrounds の App Preview が黒いとき

Swift Playgrounds の右側に出る **App Preview** は、iPadOS 27 では「Preview paused」や真っ黒のまま止まることがある（Swift Playgrounds 側の不具合。例: [Swift Playground on iPadOS 27](https://developer.apple.com/forums/thread/848116)）。

FoxPen は **App Preview では使わない**。**再生ボタン（▶）を押して全画面実行**すること。全画面なら動く。右側が黒くても FoxPen の映像待ちではない。全画面で「FoxPen 0.11.0 / USB 待機中」が出れば正常。PC の GUI で「開始」を押して接続されると、「接続」ボタンが出るので1回タップする。

**0.7.0 build 11 は認証コードの型エラーでコンパイルできなかった。**「FoxPen Crashed / Build failed」が出る場合は build 17 を入れ直す。Swift Playgrounds のウィンドウを全部閉じて iPad を再起動し、FoxPen のプロジェクトを1つだけ開いて ▶ を押す。黒画面が続く場合も同じで、直らなければサイドロード用 IPA を使う。

## サイドロード用の IPA

Swift Playgrounds を経由せずに起動したい場合は、GitHub Releases の符号なし IPA を使う。Swift Playgrounds のビルド失敗や黒画面を避けられる。iPadOS 16 の古い Swift Playgrounds で zip を開けない場合も、この IPA を使う。

- [FoxPen 0.11.0（build 17）の符号なし IPA](https://github.com/yomiplush/Linux-iPad-tablet-system/releases/tag/v0.11.0)
- AltStore / SideStore / Sideloadly などで、Apple ID で署名してインストールする。IPA は署名されていないので、そのままでは入らない。無料の Apple ID 署名は一定期間で切れる
- PC 側は `curl` で入れる（下記）か、`git pull` して `bash install.sh` を実行する
- iPad で FoxPen を開き、PC の GUI で「開始」を押してから、iPad の「接続」を1回タップする
- IPA を作り直すときは GitHub の Actions →「リリースビルド（IPA / AppImage）」→ Run workflow。`publish_release` を有効にすると Release の IPA、AppImage、それぞれの sha256 が更新される。macOS ランナーは無料枠を消費する

0.11.0 のパーム中の指操作、0.10.0 の iPadOS 16 対応・汎用スタイラス・1本指描画・固定筆圧、0.9.0 の回転・パームリジェクション・筆圧テスト、0.8.0 のピンチ/パン・2本指/3本指タップと設定シートは実機未確認。

## curl で Linux PC に導入

`git clone` せずに、公開リポジトリから取得してインストールできます。

```bash
curl -fsSL https://raw.githubusercontent.com/yomiplush/Linux-iPad-tablet-system/main/bootstrap.sh | bash
```

取得したアーカイブで依存関係を確認し、足りなければ sudo で入れるか尋ねます。そのあと `install.sh` がユーザー領域（`~/.local/share/foxpen`）へ導入します。PC 側はビルド不要です。

- 版を固定する: `curl -fsSL https://raw.githubusercontent.com/yomiplush/Linux-iPad-tablet-system/main/bootstrap.sh | FOXPEN_REF=v0.11.0 bash`
- 確認なしで依存も入れる（非対話向け）: `curl -fsSL https://raw.githubusercontent.com/yomiplush/Linux-iPad-tablet-system/main/bootstrap.sh | FOXPEN_INSTALL_DEPS=1 bash`
- 取得先を変える場合は `FOXPEN_REPO` と `FOXPEN_REF`。詳しくは `bash bootstrap.sh --help`

## AppImage（自動展開・インストール）

[Release v0.11.0](https://github.com/yomiplush/Linux-iPad-tablet-system/releases/tag/v0.11.0) の `FoxPen-USB-0.11.0-x86_64.AppImage` は、FoxPen の導入スクリプトを束ねたインストーラ AppImage です。アプリ本体を FUSE 上で動かす形式ではなく、起動すると依存を確認し、`~/.local/share/foxpen` へ展開してデスクトップエントリとユーザーサービスを登録します。

```bash
chmod +x FoxPen-USB-0.11.0-x86_64.AppImage
./FoxPen-USB-0.11.0-x86_64.AppImage
```

- 依存が足りない場合は端末で sudo インストールするか尋ねます。確認なしで入れるなら `FOXPEN_INSTALL_DEPS=1 ./FoxPen-USB-0.11.0-x86_64.AppImage`
- 依存だけ確認: `./FoxPen-USB-0.11.0-x86_64.AppImage --check`。インストールコマンドの表示: `--print-deps`
- インストール後に GUI を起動: `FOXPEN_APPIMAGE_LAUNCH=1 ./FoxPen-USB-0.11.0-x86_64.AppImage`
- FUSE が無い環境: `APPIMAGE_EXTRACT_AND_RUN=1 ./FoxPen-USB-0.11.0-x86_64.AppImage`
- Release の `.sha256` でファイルを確認できる。アーキテクチャは x86_64 のみ

この AppImage は GitHub Actions の Linux ランナーで `scripts/build-appimage.sh` からビルドする。自分で作るときは `appimagetool` を用意して `APPIMAGETOOL=/path/to/appimagetool bash scripts/build-appimage.sh`。

## 対応する Linux デスクトップ

| セッション | 出力検出 | 画像取得 | 備考 |
|---|---|---|---|
| X11（GNOME / KDE / Xfce などの X11 セッション） | `xrandr` | `maim` | カーソル込み。`--scale` は使えないため原寸 |
| Wayland niri | `niri msg --json outputs` | `grim` | カーソル込み |
| Wayland Hyprland | `hyprctl -j monitors` | `grim` | カーソル込み |
| Wayland sway | `swaymsg -t get_outputs -r` | `grim` | カーソル込み |
| Wayland GNOME / KDE Plasma | — | — | 未対応。ログイン時に X11 セッションを選ぶか、対応コンポジタで使う |

GNOME / KDE の Wayland では「この Wayland セッションは未対応です」と案内して停止します。Wayland の画面取得はコンポジタごとに仕組みが違うため、確実な取得手段が用意できるまで対応を限定しています。X11 では `maim` を使うため、GNOME / KDE でも X11 セッションなら使えます。

パッケージを一括確認・導入するには:

```bash
bash install-deps.sh --check
bash install-deps.sh --install
bash install-deps.sh --print
```

`install-deps.sh` が使うパッケージ名は次のとおりです。Ubuntu 24.04 では apt のパッケージ取得と Xvfb + maim の実取得を確認済みです。Fedora / Arch / openSUSE は 2026-12 時点のパッケージ情報で名前を確認しましたが、各ディストリビューションでの実機導入は未確認です。

```bash
# Debian / Ubuntu
sudo apt-get install -y python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 python3-evdev grim maim \
  libusbmuxd-tools libimobiledevice-utils usbmuxd acl x11-xserver-utils
# Fedora
sudo dnf install -y python3-gobject gtk4 libadwaita python3-evdev grim maim \
  libusbmuxd-utils libimobiledevice-utils usbmuxd acl polkit xrandr
# Arch Linux
sudo pacman -S --needed python-gobject gtk4 libadwaita python-evdev grim maim \
  libusbmuxd libimobiledevice usbmuxd acl polkit xorg-xrandr
# openSUSE
sudo zypper --non-interactive install python3-gobject typelib-1_0-Gtk-4_0 \
  typelib-1_0-Adw-1 python3-evdev grim maim libusbmuxd-tools imobiledevice-tools \
  usbmuxd acl polkit xrandr
```

## 0.11.0 の変更

- **iPad アプリ 0.11.0（build 17）**。パームリジェクションがオンのとき、Apple Pencil が画面に触れていなければ、手のひらと判定した接触を無視するだけで、2本指の拡大・回転・移動と2本/3本指タップを止めないようにした。Apple Pencil が触れている間は従来どおり指の操作を止め、ペンの描画だけを受け付ける。パームリジェクションをオフにすると、大きな接触も指として扱う。1本指描画モードに限らず、指を表示操作に使う既定モードでも同じ。
- **フレームレートの自動調整**。PC は画面取得と受信確認の実測時間から送信間隔の目標を自動で決め、`--fps` の上限（既定60）内でフレームレートを調整する。処理が目標より遅いフレームでは待ちを入れず次を送るので、実際のフレームレートは可変になる。受信確認の時間は `fps` の待ち時間を含めずに測る。GUI の「上限 fps（自動調整）」と `--stats` で、実際の fps、取得、受信確認を確認できる。
- **既定値と設定移行**。`--fps` の既定を24から60へ変更した。GUI の保存済み設定が旧既定の24のままなら、0.11.0 で一度だけ60へ移行する。0.11.0 の GUI で明示的に24にした設定はそのままにする。コマンドラインで `--fps 24` を指定すれば、従来どおり上限24で動く。
- **互換性**。FOX1/FOX2/AUTH/P/K の形式は 0.10.0 から変えない。iPad アプリ 0.10.0 と PC 0.11.0、iPad アプリ 0.11.0 と PC 0.10.0 を組み合わせても同じ形式で動く。フレームレートの自動調整は PC 側だけの変更で、iPad アプリの更新はパーム処理と版表示のため。
- **テスト**。Linux 側のテストは110件成功した。パーム接触だけで指ジェスチャーを止めないためのソース回帰テスト、受信確認時間がfpsの待ちを含まないこと、実測からの目標fps計算、旧GUI設定の移行、GUIコマンドの既定値を追加した。iOS 16 向けのビルドは GitHub Actions の macOS 15 Intel ランナー（Xcode 16.4）で成功し、IPA は 0.11.0/build 17、MinimumOSVersion 16.0、iPad 専用、符号なしを確認した。iPadOS 16 実機でのパーム中の指操作は実機未確認。
- **リリース**。GitHub Actions の macOS 15 Intel ランナー（Xcode 16.4）で 0.11.0 build 17 の符号なし IPA、Linux ランナーで AppImage をビルドし、Release v0.11.0 に添付した。AppImage の同梱 PC ファイルがリポジトリと一致すること、隔離 HOME での AppImage と `FOXPEN_REF=v0.11.0` の curl 導入を確認した。ThinkPad の PC と Web サイトにも配備した。

## 0.10.0 の変更

- **iPad アプリ 0.10.0（build 16）**。対応OSの下限を iPadOS 17 から **iPadOS 16** に下げ、iPadOS 16 に更新できる iPad 全機種を対象にした（iPhone は対象外）。iOS 17 専用の SwiftUI 呼び出しを置き換えた。iPadOS 16 の古い Swift Playgrounds で zip を開けない場合は、符号なし IPA を使う。
- **汎用スタイラスの1本指描画**。設定シートに「汎用スタイラス」→「1本指でも描く」を追加した（既定オフ）。Apple Pencil はこの設定に関係なく即時に描く。オンでは、iPadOS が指として届ける汎用スタイラスや指1本で描ける。2本目の指が来たら1本指の保留を破棄し、2本指の拡大・回転・移動と2本/3本指タップは従来どおり使える。描き始めは2本指操作と区別するため約0.08秒（80ms）待つ。2本目の指を遅れて置くと短い線が残ることがある。手のひらを置く場合はパームリジェクションをオンにする。
- **パームリジェクションとの併用**。パームリジェクションがオンで1本指描画モードのとき、手のひらと判定した接触があっても、Apple Pencil でない1本の細い接触は描画を続ける。Apple Pencil が触れている間は従来どおり指の操作を止める。パームリジェクションをオフにすると、大きな接触も指として扱う。
- **固定筆圧**。筆圧が取れないペン（USB-C の Apple Pencil や筆圧非対応の汎用スタイラス）は「筆圧が取れないペンの強さ」（5〜100%、既定50%）を送る。固定値は筆圧カーブを通さず、PC の `--gamma` は掛かる。筆圧の有無を自動判定できない、または値が不安定な場合は「常に固定筆圧で描く（筆圧を使わない）」をオンにできる。既存の Apple Pencil 第1/第2/Pro の筆圧は従来どおりカーブを通る。
- **設定の保存と自己診断**。新しい設定3項目（1本指描画、固定筆圧、常に固定筆圧）は UserDefaults に保存し、固定筆圧は起動時に5〜100%へ検査・修復する。「筆圧をリセット」は筆圧カーブ、固定筆圧、常に固定筆圧を既定に戻す。筆圧テスト画面は固定筆圧モードのとき注記を出す。
- **互換性**。FOX1/FOX2/AUTH/P/K の形式は 0.9.0 から変えない。iPad アプリ 0.10.0 は PC 0.8.0 以降と接続でき、PC 0.10.0 も同じ。1本指描画も同じ `P` 行を使うため、PC に追加対応は要らない。PC 側は版表示以外の変更がない。
- **テスト**。Linux 側のテストは98件成功した。iPadOS 16 の最低OSと FoxPen.txt の同期を確認するテストを追加した。iOS 16 向けのビルドは GitHub Actions の macOS ランナー（macOS 15・Xcode 16.4）で成功した。iPadOS 16 実機での汎用スタイラス・1本指描画・パーム・固定筆圧、および iPad 全機種での動作は実機未確認。
- **リリース**。GitHub Actions の macOS 15 Intel ランナー（Xcode 16.4）で 0.10.0 build 16 の符号なし IPA、Linux ランナーで AppImage をビルドし、Release v0.10.0 に添付した。IPA は MinimumOSVersion 16.0、iPad 専用（`UIDeviceFamily=[2]`）を確認した。
- **Wi-Fi は実装していない**。現在の画面転送と入力は認証・暗号化のない平文の TCP であり、LAN にそのまま広げると画面と入力を盗み見られる。Wi-Fi を追加するには TLS、端末ペアリング、操作の認証に加えて、帯域と遅延の実測が必要。品質と秘密保持を担保できるまで追加しない。

## 0.9.0 の変更

- **iPad アプリ 0.9.0（build 15）**。2本指のピンチ・パンに**回転**を追加した。画面は iPad の表示だけが回り、PC の画面と Krita のキャンバスは変わらない。Apple Pencil の座標は回転・拡大・移動を打ち消して PC に送る。設定シートに回転スライダー（-180〜180度）と「表示をリセット」を追加した。2本指回転には約 1.7 度のデッドゾーンを置き、2本の指が近すぎるときは回転せず拡大・移動だけにする
- **パームリジェクション**。設定「手のひらを無視する」がオンのとき、Apple Pencil が触れている間、または手のひらと判定した接触がある間は、指のピンチ・回転・タップを中止し、ペンの描画だけを受け付ける。判定は `UITouch.majorRadius` を設定値（既定 30 pt、18〜60 pt）と比べる補助的な方法で、iPadOS 側のパームリジェクションを置き換える保証ではない
- **筆圧調整と自動調整**。設定シートに筆圧カーブのグラフと、反応し始める力・最大になる力・カーブ・強さのスライダーを追加した。専用の「筆圧テスト・自動調整」画面で観測した最小・最大から反応範囲を自動設定できる。テストは PC に送信しない。USB-C 充電モデルの Apple Pencil は筆圧非対応
- **自己診断と設定の自動修復**。設定値は起動時に有限性・範囲・筆圧の最小最大の間隔を検査し、不正値を自動で修復して保存する。設定シートの自己診断では、設定値、筆圧カーブの単調性、表示変換の座標往復と2本指ジェスチャーのアンカーを確認し、項目ごとに結果を表示する。手動の再検査と再修復もできる
- **接続と画面取得の自己修復**。iPad 側の待受は、失敗したポートから次の番号へ移り、全ポートが塞がっているときはバックオフしながら自動再試行する。受信画像は宣言長と解像度を検査し、不正なら接続を切り直す。接続が変わったらタッチの追跡状態を捨てる。PC 側は画面取得に失敗したときに 0.15 秒待って最大2回再試行し、最初の失敗で出力と解像度を検出し直す。2回再試行しても失敗したら `capture` で停止する。`foxpen_watch.py` は不足した Wayland / X11 のセッション変数を実行中のデスクトップから補い、Wayland と X11 を混ぜず、Xwayland の内部ソケットは Wayland の表示先に使わない
- **テストは 96 件**。画面取得の再試行と出力再検出、watch のセッション環境補完（Xwayland の内部ソケット除外を含む）のテストを追加した。Linux 側はテスト済みだが、Swift 側の回転・パームリジェクション・筆圧テストは実機未確認
- **互換性**: 0.9.0 の iPad アプリは PC 0.8.0 以降と接続できる。2本指/3本指タップの `K` 行は PC 0.8.0 以降が必要。PC が 0.7.1 以前だと `K` 行で接続が切れるので、タップ操作をオフにするか PC を更新する。PC だけ 0.9.0 にしても古い iPad アプリの画面転送は続けられる
- **Wi-Fi は実装していない**。現在の画面転送と入力は認証・暗号化のない平文の TCP であり、LAN にそのまま広げると画面と入力を盗み見られる。Wi-Fi を追加するには TLS、端末ペアリング、操作の認証に加えて、帯域と遅延の実測が必要。品質と秘密保持を担保できるまで追加しない

## 0.8.0 の変更

- **iPad アプリ 0.8.0（build 14）**。画面下にドラッグできる丸い設定ボタンを追加し、タップで設定シートを開く。ピンチで iPad の表示だけを拡大・縮小（1〜5倍）、2本指ドラッグで拡大中の表示を移動する。Apple Pencil の座標は表示の拡大・移動を打ち消して PC に送るので、PC 側の画面は変わらない
- **2本指タップで元に戻す（Ctrl+Z）、3本指タップでやり直す（Ctrl+Shift+Z）**。PC 側に仮想キーボードを追加し、iPad から届く `K undo` / `K redo` をキー入力に変換する。Krita などのショートカットとして使うには、ショートカットを受け取るアプリを PC の前面に置く。設定でそれぞれ無効にできる
- **設定シート**で表示倍率、ピンチの有効・無効、画像補間、2本指/3本指タップ、フローティングボタンの不透明度と位置、接続状態、版を確認できる。設定は iPad 内に保存される
- **PC 側の Linux 対応を拡張**。Wayland の niri / Hyprland に加えて sway と X11（maim）を追加し、インストーラと診断をディストリビューションごとのパッケージ名に対応させた。GNOME / KDE の Wayland は未対応
- **curl セットアップと AppImage インストーラ**を追加。GitHub Actions で AppImage をビルドし、IPA と同じ Release に添付した
- **テストは 88 件**。タッチショートカット、仮想キーボード、X11 / sway の出力検出、curl と AppImage の補助スクリプトを含む
- **互換性**: 0.8.0 の iPad アプリは古い PC の 0.7.1 以前でも画面転送はできるが、古い PC は `K undo` / `K redo` を解釈できない。2本指/3本指タップをすると接続が切れるので、PC も 0.8.0 にするか、設定でタップ操作をオフにする。逆に PC だけ 0.8.0 にしても旧 iPad アプリは今までどおり使える
- **Wi-Fi は実装していない**。現在の画面転送と入力は認証・暗号化のない平文の TCP であり、LAN にそのまま広げると画面と入力を盗み見られる。Wi-Fi を追加するには TLS、端末ペアリング、操作の認証に加えて、帯域と遅延の実測が必要。品質と秘密保持を担保できるまで追加しない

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

`install.sh` はホームの下だけを書き換え、sudo を使わない（消すときは `bash install.sh --uninstall`）。システムパッケージは上の `install-deps.sh` で別に確認する。入るものは次の5つ。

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

## 指の操作と設定

0.11.0 の iPad アプリは、既定では Apple Pencil を描画に、指を表示操作とショートカットに使う。設定「汎用スタイラス」の「1本指でも描く」をオンにすると、iPadOS が指として届ける汎用スタイラスや指1本でも描ける。Apple Pencil は設定に関係なく即時に描く。指の接触は、1本指描画モードのときだけペンとして PC に送る。

| 操作 | 動き |
|---|---|
| 1本指描画（「1本指でも描く」がオンのとき） | 汎用スタイラスや指1本で描く。Apple Pencil は常に即時。2本目の指が来たら2本指操作に切り替える |
| 2本指ピンチ | iPad の表示だけを拡大・縮小（1〜5倍）。PC の画面と Krita のキャンバスは変わらない |
| 2本指回転 | iPad の表示だけを左右に回す（-180〜180度）。PC の画面は回らない |
| 2本指ドラッグ | 拡大・回転中の表示を移動する |
| 2本指タップ | PC の Ctrl+Z（元に戻す） |
| 3本指タップ | PC の Ctrl+Shift+Z（やり直す） |

- 1本指描画は、最初の指を置いてから約0.08秒待って始める。その間の移動も記録し、2本目の指が来たら記録を捨てて2本指操作に切り替える。1本指描画が始まったあとに2本目の指を置くと、短い線が残ることがある
- 1本指描画をオフにすると、指は表示操作とショートカットだけに使う。オンでも Apple Pencil は即時に描く。パームリジェクションがオンのとき、Apple Pencil が触れている間は指の操作を止める。Apple Pencil を画面から離せば、手のひらを置いたままでも2本指操作とタップができる
- タップは最初の指から最後の指が離れるまで 0.7 秒未満、移動が 8 ポイント以下のときだけ送る。4本以上の指や長押しは使わない
- 2本指/3本指タップは PC 側 FoxPen 0.8.0 以降の仮想キーボードでキー入力になる。Krita などショートカットを受け取るアプリを PC の前面に置く。PC を 0.7.1 以前のままにするとタップ時の `K undo` / `K redo` を解釈できず接続が切れるので、PC 側も更新する
- 「手のひらを無視する」がオンのとき、Apple Pencil が触れている間は指のピンチ・回転・タップを中止し、Apple Pencil の描画だけを受け付ける。Apple Pencil が画面に触れていなければ、1本指描画モードかどうかに関係なく、手のひらと判定した接触を無視し、手のひらを置いたまま2本指の拡大・回転・移動と2本/3本指タップを続ける。パームリジェクションをオフにすると、大きな接触も指として扱う。判定サイズは設定の「手のひら判定サイズ」で変えられる。これは接触の大きさを使う補助的な判定で、iPadOS 側のパームリジェクションを置き換えるものではない
- 2本指回転は、2本の指がある程度離れている（12 ポイント超）ときだけ使う。約 1.7 度のデッドゾーンを置き、わずかな指のぶれでは回らない
- 拡大・回転・移動しても、Apple Pencil の位置はその変形を打ち消して PC に送る。5倍で回して描いても、PC 側には同じキャンバス位置として届く
- 設定シートの「筆圧テスト・自動調整」を開くと、専用画面で Apple Pencil の力を試して反応範囲を自動設定できる。筆圧非対応のペンはこのテストで値が取れないので、固定筆圧を使う。手動では「筆圧調整」のグラフとスライダーで反応開始・最大・カーブ・強さを変える。筆圧が取れないペンには「筆圧が取れないペンの強さ」（5〜100%）を送り、必要なら「常に固定筆圧で描く（筆圧を使わない）」をオンにする。固定筆圧はカーブを通らない。PC 側の `--gamma` はどちらにも掛かるので、通常は PC 側を 1.0 のままにする
- 画面左下の丸い歯車ボタンをタップすると設定シートが開く。ボタンはドラッグで移動でき、位置と不透明度は再起動後も保たれる。設定シートから位置を左下へ戻せる
- 設定シートで変えられるもの: 表示倍率、回転、2本指での拡大・回転・移動の有効/無効、画像の補間、2本指/3本指タップの有効/無効、1本指でも描く（汎用スタイラス）、パームリジェクションと判定サイズ、筆圧カーブと固定筆圧、常に固定筆圧で描く、フローティングボタンの不透明度、自己診断、接続状態と版。表示を元に戻すときは「表示をリセット」を使う。設定は iPad 内に保存する
- 自己診断には、設定値（固定筆圧の範囲を含む）、筆圧カーブ、表示変換（回転・拡大・座標）の検査がある。起動時に修復された設定は「自己診断」に表示される。手動で再検査・再修復するボタンもある
- 設定シートの「完了」を押しても接続は切れない

## iPad（iPadOS 16 以降）
1. Apple の Swift Playgrounds を用意。ファイルアプリで ZIP を展開し、FoxPen フォルダ内の FoxPen.swiftpm を Swift Playgrounds で開く（0.11.0 build 17 を使う）。iPad を横向きにする。iPadOS 16 の古い Swift Playgrounds で開けない場合は、上の符号なし IPA を使う。
2. **右側の App Preview ではなく、再生ボタン（▶）を押して全画面実行する。** App Preview は iPadOS 27 では黒いままや「Preview paused」で止まることがある。FoxPen 0.11.0 の全画面に「USB 待機中」と出れば待受は生きている。「Build failed」や黒画面が続くときは build 17 を入れ直し、Swift Playgrounds を完全終了して iPad を再起動する。直らなければ上の IPA を使う。
3. PC から接続されると「**PC から接続されました**」と「**接続**」ボタンが出る。**1回タップ**すると転送が始まる。App Preview はタップできないので選ばれない。
4. プロジェクト形式やアイコン指定で開けない場合は「新規 App」を作成し、自動生成された Swift ファイルの中身を全て消す。下記 FoxPen.txt の全文を1ファイルに貼り付けて、同じく ▶ で全画面実行する。@main は1つだけ残す。
5. 「USB 待機中」が表示されたら、PC とデータ通信対応の USB-C または Lightning ケーブルで直接接続。ロック解除し、自分の PC だけを信頼する。Wi-Fi やテザリング設定は不要。つなぐと PC の GUI が自動で立ち上がる。GUI の「開始」を押してから、iPad で「接続」をタップすると転送が始まる。
6. 旧 iPad アプリ 0.6.0 のままなら「接続」ボタンは出ない。PC の6桁の行に、iPad に表示された番号を入力する（互換）。新しい 0.11.0 への更新を勧める。設定シートなど指の操作を使うには 0.8.0 以降が必要。

## 手動で使う（Omarchy / Arch の例）

ZIP展開後の FoxPen ディレクトリで実行。システムを通常の手順で更新した状態を想定。

```bash
sudo pacman -S --needed grim libusbmuxd usbmuxd libimobiledevice python-evdev acl krita
idevice_id -l
idevicepair pair
bash run.sh --check      # 依存・出力・接続台数・uinput を確認
bash run.sh --probe      # 仮想ペンなしで筆圧を確認
```

Arch 以外では `bash install-deps.sh --check` / `--install` を使う。X11 では `grim` の代わりに `maim` と `xorg-xrandr`、sway では `swaymsg` が必要。Wayland の GNOME / KDE は未対応なので、X11 セッションを選ぶ。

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
| `--fps` | 60 | 取得と受信確認の実測から自動調整する上限（1〜60） |
| `--scale` | 1.0 | 取得時の縮小率（0.25〜1.0）。送る画像の帯域を減らす。取得時間が短くなるとは限らない。X11（maim）では原寸のまま |
| `--output` | 自動 | キャプチャする出力名。既定は有効な出力を1台だけ選ぶ。2台あるときは iPad に送る1台を指定する |
| `--quality` | 80 | JPEGの品質（1〜100）。下げると送る画像の帯域が減る |
| `--gamma` | 1.0 | PC 側の筆圧カーブ（0.2〜4.0）。iPad 側の筆圧調整と両方掛かる |
| `--ack-timeout` | 4秒 | 受信確認を待つ時間 |
| `--write-timeout` | 2秒 | 1枚を書き切る期限 |
| `--capture-timeout` | 3秒 | 画面取得1回の期限（grim / maim） |
| `--stats` | 無効 | 5秒ごとに fps、取得、受信確認の時間を表示する |
| `--port` | 49321 | 待受ポートの開始番号。iPad はここから最大10個（49321〜49330）を順に使う |
| `--list-outputs` | — | 出力の一覧を出して終了する |

`--fps` は固定の送信速度ではなく、自動調整の上限。PC は「取得＋受信確認」の指数移動平均から目標fps（端数は四捨五入）を求め、その間隔に合わせて待つ。処理が目標より遅いときは待たず、実際のfpsは可変になる。GUI の「上限 fps（自動調整）」も同じ。保存済み GUI 設定が旧既定の24のままなら、0.11.0 で一度だけ60へ移行する。

`--stats` は終了時に p50 と p95 も出す。「取得」は画面取得コマンドの実行時間、「受信確認」は送信から `OK` が届くまでで、fps の待ち時間を含めない。ペン先から線までの遅延はこの2つにiPad側の描画時間を足したもの。まずこの2つを分けて記録する。

この検証機（niri・eDP-1 1536×864）で既定の grim 取得だけを反復計測したところ、p50 が約38ms（26fps）のときと約65ms（15fps）のときがあった。USB の受信確認が小さくても、画面取得だけで上限が決まる場合がある。`--stats` でどちらが遅いか確認する。`--scale 0.75` は送る画像を減らすが、この機では取得時間がむしろ長くなった。`--quality` も取得時間にはほとんど影響しなかった。`--scale` を変えても、iPad は受け取った画像の寸法で座標を正規化するためペンの対応は変わらない。比較は同じ操作で行い、数値は設計書の検証記録に残す。

## 終了コードと停止理由

0 は Ctrl+C を含む正常終了、1 は引数か環境の誤り、2 は通信の停止。2 のときは理由を stderr に1行で出す。

| 理由 | 意味 |
|---|---|
| `user` | Ctrl+C で止めた |
| `eof` | iPad との接続が切れた |
| `packet` | 不正な行を受信した（範囲外、非有限値、長すぎる行） |
| `ack` | 受信確認が来ない。iPad側の停止か描画待ちを疑う |
| `write` | 送信が詰まった。iPadが読み取っていない |
| `capture` | 画面取得が失敗した。`--check` を見て、Wayland なら `grim -t jpeg - > /dev/null`、X11 なら `maim -q -f jpg` を試す |
| `peer` | inetcat が終了した。USBかusbmuxdを疑う |

## 切り分け
- 「FoxPen Crashed / Build failed」と出るときは、0.7.0 build 11 の認証コード型エラーだった。build 17 を使い、Swift Playgrounds のウィンドウを全部閉じて iPad を再起動し、FoxPen のプロジェクトを1つだけ開いて ▶ を押す。直らなければサイドロード用 IPA にする。
- iPad の右側が真っ黒、「Preview paused」のときは App Preview を見ている。**▶ を押して全画面実行**する。全画面でも黒い場合は、build 17 の zip を入れ直して iPad を再起動し、もう一度 ▶ を押す。それでも駄目ならサイドロード用 IPA にする。
- iPadOS 16 の古い Swift Playgrounds で zip を開けないときは、符号なし IPA を使う。zip はファイル App の「この iPad 内」へ移してから展開する。
- 「PC から接続されました」や「接続」ボタンが出ない場合は、PC の GUI で「開始」を押したか、iPad で **▶ 全画面実行**しているかを確認。PC は待っているので、画面が出たら1回タップする。
- 旧 iPad アプリ 0.6.0 のままなら「接続」ボタンは出ない。PC の6桁欄に、iPad に出た番号を入力する。0.8.0 以降に更新するとタップ認証になる。
- idevice_id に出ない場合はケーブル、ロック解除、usbmuxdの状態を確認。複数台のiOS端末接続は避ける。
- 2 回目に待機のままになるときは、PC の GUI で「開始」を押したか確認する。開始後は PC が全待受を調べる。新アプリなら全画面の「接続」をタップ、旧アプリなら画面の6桁を入力する。App Preview が裏で待受を張っていても、画面に見えている方で選ばれる。
- 映像が出ないときは `bash install-deps.sh --check` と `bash run.sh --check` を見る。Wayland（niri / Hyprland / sway）は `grim -t jpeg - > /dev/null`、X11 は `maim -q -f jpg` を単体で試す。GNOME / KDE の Wayland では「この Wayland セッションは未対応です」と出るので、X11 セッションで起動する。
- 2本指/3本指タップが効かないときは、iPad アプリと PC が 0.8.0 以降で、映像の接続が始まっていること、Krita など対象アプリが PC の前面にあることを確認する。設定シートでタップ操作が有効かも確認する。Apple Pencil を画面に触れたままにしている場合は、指の操作を止める仕様なので Pencil を画面から離す。PC が古いままだと K 行で接続が切れる。
- 2本指回転が効かないときは、iPad アプリと PC の接続が始まっていること、設定「2本指で拡大・回転・移動」がオンであること、2本の指を離して置いたことを確認する。Apple Pencil を画面に触れたままにしている場合は Pencil を離す。回転は iPad の表示だけで、PC 側の画面は回らない。
- 汎用スタイラスや指で描けないときは、設定の「汎用スタイラス」→「1本指でも描く」がオンか確認する。オフのときは指を描画に使わない。Apple Pencil は設定に関係なく描ける。1本指描画の開始には約0.08秒の待ちがあり、2本目の指を遅れて置くと短い線が残る。
- 汎用スタイラスで手のひらを置くと線が途切れる・指の操作が効かないときは、設定の「手のひらを無視する」をオンにし、「手のひら判定サイズ」を調整する。オフのときは大きな接触も指として扱う。
- 手のひらを置いたまま2本指操作やタップが効かないときは、Apple Pencil が画面に触れていないことを確認する。Apple Pencil が触れている間は指の操作を止める仕様。Pencil を離せば、パームリジェクションがオンのとき、0.11.0 は既定モードでも1本指描画モードでも手のひらを無視して指の操作を続ける。
- 筆圧が一定ならペンの型番を確認。USB-C の Apple Pencil は筆圧非対応なので、設定の「筆圧調整」→「筆圧が取れないペンの強さ」を使う。値が変わるのに一定に見える、または筆圧が不安定なときは「常に固定筆圧で描く（筆圧を使わない）」を試す。probe で値が変わる場合は sudo libinput list-devices で FoxPen USB Tablet の分類を確認。値は変わるが線が硬い・弱いときは、設定シートの「筆圧テスト・自動調整」で観測して自動調整し、PC 側の `--gamma` は 1.0 に戻す。
- 古い iPad で映像や描画が重いときは、PC 側で `--fps 12`、`--quality 65`、`--scale 0.75`（Wayland のみ）を試す。iPad の表示倍率は1倍、PC 側の出力は回転なし・拡大率1にする。
- fps を上げたい、または fps が変動するときは、PC 側の `--stats`（GUI では実行中の表示）で取得と受信確認を見る。`--fps` は上限（既定60）で、実際の fps は取得と受信確認から自動で決まる。取得が数十 ms の場合は grim / maim が上限になる。この検証機では grim の取得だけで p50 が約38ms（26fps）のときと約65ms（15fps）のときがあった。`--scale` を下げても速くなるとは限らない。上限を下げて安定させたいときは `--fps` を指定する。
- 線がずれるときは、設定シートの「表示をリセット」で拡大・回転・移動を戻す。PC 側の出力は追加モニターなし・出力回転なし・拡大率 1 にして、`niri msg --json outputs` の内容と `--output` を確認する。
- 回転・パーム・1本指描画・固定筆圧・筆圧の動作がおかしいときは、設定シートの「自己診断」で設定値・筆圧カーブ・表示変換を確認し、NG なら「設定を検証して修復」を押す。パーム判定は「手のひら判定サイズ」を調整する。iPadOS 自体のパームリジェクションと併用される。
- 接続を開始したあと通信が切れたら自動再接続する。新アプリは「接続」をもう1回、旧アプリは新しい6桁を入力する。何度も失敗するときは両側を再起動する。Pythonの単体テストは python3 -B -m unittest -v で実行。

## 実装範囲

Wayland（niri / Hyprland / sway）は `grim`、X11 は `maim` で JPEG を毎回取得し、inetcat / usbmuxd 経由で iPad のループバック待受に送信する。4バイトのビッグエンディアン長と JPEG 本体を送る。PC のマウスカーソルは `grim -c` と `maim` の既定で画像に含める。X11 では `--scale` を使わず原寸で送る。画面取得に失敗したときは 0.15 秒待って最大2回再試行し、最初の失敗で出力と解像度を検出し直す。受信確認後に次のフレームを送り、古い映像の蓄積を抑える。

iPad は接続ごとに6桁の乱数を生成し、`FOX2` で PC に渡す。利用者が「接続」をタップすると `AUTH` を返し、PC は `AUTH` を返した待受だけを使う。旧アプリは `FOX1` の6桁を PC に入力する。PC は全待受を列挙し、切断後は自動で再接続する。iPad の待受は 49321〜49330 を順に試し、失敗時は次の番号へ移り、全滅時はバックオフしながら自動再試行する。受信画像は宣言長と寸法を検査し、不正なら接続を切り直す。GUI は USB 接続を検出すると自動で開くが、「開始」を押すまで接続しない。閉じていれば `foxpen-watch.service` が起動し、不足した Wayland / X11 のセッション変数を実行中のデスクトップから補う（Xwayland の内部ソケットは使わない）。`--fps` は自動調整の上限（既定60）で、画面取得と受信確認の実測から目標を決める。処理が目標より遅いときは待ちを入れず可変フレームレートになる。実際の遅延は未計測。

ペンは逆方向に `P x y pressure contact` を改行区切りで送り、python-evdev で uinput に出力する。iPad のピンチ・パン・回転は iPad 内の表示だけを変え、ペンの座標はその変形を打ち消して送る。既定では指の接触を P にせず、2本指/3本指タップは `K undo` / `K redo` を送る。PC は仮想キーボードで Ctrl+Z / Ctrl+Shift+Z を入力する。

0.11.0 の1本指描画モードでは、Apple Pencil 以外の1本の接触を約80ms保留し、その間の移動も記録する。2本目の指が来たら保留を破棄して2本指操作へ移り、80ms経過したら記録済みの点から P を送る。描き始めのあとに2本目の指を置くと短い線が残ることがある。Apple Pencil はこのモードに関係なく即時に P を送る。iPad アプリの対応OSは iPadOS 16 以降で、iPhone は対象外。

パームリジェクションは、Apple Pencil が触れている間は指の操作を止める。Apple Pencil が画面に触れていないときは、オンの間、1本指描画モードかどうかに関係なく、手のひらと判定した接触を無視し、パームを置いたまま描画、2本指の拡大・回転・移動、2本/3本指タップを続ける。オフのときは大きな接触も指として扱う。判定は接触半径による補助で、iPadOS 自体のパームリジェクションを置き換えるものではない。

筆圧は、force が取れる場合は iPad 側のカーブを通し、取れない場合または「常に固定筆圧で描く」がオンの場合は固定値（5〜100%、既定50%）を P に載せる。固定値はカーブを通さない。PC 側で `--gamma` を掛けて uinput の 0〜4095 に変換する。iPadOS 16 に更新できる iPad 全機種を対象にし、お使いの iPad に対応する Apple Pencil 第1/第2/USB-C/Pro と、iPadOS が指として届ける汎用スタイラスを使える。

0.6 では Wi-Fi、拡張（2 台目の出力）、PC 側の出力回転を削除した。0.9.0 の回転は iPad の表示だけで、PC 側の出力回転は復活させていない。傾き、ホバーは未実装。Wi-Fi は現行の平文プロトコルでは安全と品質を担保できないため実装していない。

参照先 [libusbmuxd](https://github.com/libimobiledevice/libusbmuxd) / [grim](https://man.archlinux.org/man/grim.1.en) / [maim](https://github.com/naelstrof/maim) / [swaymsg](https://man.archlinux.org/man/swaymsg.1.en) / [python-evdev](https://python-evdev.readthedocs.io/) / [Swift Playgrounds](https://developer.apple.com/swift-playgrounds/) / [Apple Pencil の互換性](https://support.apple.com/en-us/108937) / [Apple Pencil（USB-C）技術仕様](https://support.apple.com/en-us/121318)
