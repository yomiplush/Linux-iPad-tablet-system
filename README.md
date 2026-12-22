# FoxPen USB 0.1 ｜ Omarchy と M2 iPad Pro の液タブ試作

詳細な通信仕様、検証項目と改良計画は [設計書.md](設計書.md) を参照。

1台の横向き・回転なしのHyprlandモニターをiPadにミラー表示する。外部モニターを外し、作業を保存し、通知や個人情報を閉じる。iPadOS 17以降、Apple Pencil 第2世代、データ通信対応USB-Cケーブルを想定。Linux側のロジックのみテスト済み。Swiftビルドと実機の組み合わせは未検証。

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
bash run.sh --probe
```

iPad側に出る6桁をPCに入力すると、画面全体を送信する。コードは接続先を目視で確認するためのもの。暗号化や相互認証は実装していない。信頼できる端末だけで使う。iPadに表示されたPC画面上で弱く、続いて強く線を引く。PC端末の4列は X、Y、筆圧、接触。3列目が力に応じて変化し、離すと末尾2列が 0 0 なら入力経路は正常。4095は変換先の最大値。ハードウェアの実効分解能を示す値ではない。

Ctrl+Cで終了後、再接続待ちになったら次を実行する。

```bash
bash run.sh
```

再度番号を入力し、PCでKritaを起動。タブレットテスターと筆圧で太さの変わるブラシでテスト。初回は実際の線を画面の中央と四隅で確認する。反応がない場合はKritaを終了して端末から QT_QPA_PLATFORM=wayland krita で起動。XWaylandとの違いも確認。軽い力で太くするには bash run.sh --gamma 0.7 、負荷を下げるには bash run.sh --fps 12 を使う。

通常モードは必要に応じてsudoでuinputをロードし、実行ユーザーに一時的に /dev/uinput の権限を付ける。この間は同じユーザーの別プロセスも入力を生成できる。終了はCtrl+C。権限削除で再度パスワードを求められる場合がある。異常終了で本ツールが追加した権限が残った場合は bash で sudo setfacl -x "u:$(id -u)" /dev/uinput を実行。Pythonは一般ユーザーで実行する。

## 切り分け
- idevice_id に出ない場合はケーブル、ロック解除、usbmuxdの状態を確認。複数台のiOS端末接続は避ける。
- コードが出ない場合はSwiftアプリを再起動し、PCで inetcat 49321 を実行。FOX1と数字が出ればUSB経路は通っている。Ctrl+Cで終了してから再試行する。
- 映像が出なければ grim -t jpeg - > /dev/null を試す。画面取得が拒否されたらHyprlandの画面収録許可を確認。
- 筆圧が一定ならPencilの型番を確認。USB-C充電端子付きのApple Pencilは筆圧非対応。probeで値が変わる場合は hyprctl devices でFoxPenの認識を確認。ズレる場合は画面の回転や追加出力、Hyprlandのtablet設定を確認。
- 停止や切断後は両側を再起動。Pythonの単体テストは python3 -m unittest -v で実行。

## 実装範囲
grimでJPEGを毎回取得し、inetcat / usbmuxd 経由でiPadのループバック待受に送信。4バイトのビッグエンディアン長とJPEG本体を送る。受信確認後に次のフレームを送り、古い映像の蓄積を抑える。24fpsは上限目標。実際の遅延は未計測。ペンは逆方向に P x y pressure contact を改行区切りで送り、python-evdevでuinputに出力。指は無視。拡張画面、傾き、ホバー、ピンチ操作、自動再接続は未実装。

参照先 [libusbmuxd](https://github.com/libimobiledevice/libusbmuxd) / [grim](https://man.archlinux.org/man/grim.1.en) / [python-evdev](https://python-evdev.readthedocs.io/) / [Swift Playgrounds](https://developer.apple.com/swift-playgrounds/)
