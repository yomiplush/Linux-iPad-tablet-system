# FoxPen USB 0.15.0

Turn an iPad into a USB pen display for a Linux PC. FoxPen mirrors one PC output to the iPad and sends Apple Pencil position, pressure, and finger gestures back to the PC as a virtual pen and virtual keyboard. PC gesture mode can also send two-finger zoom and rotation and three-finger pan as touch gestures. The 0.15.0 Krita action bar adds a hold-only Shift control for Krita's brush-size drag and a Transform button alongside the eraser, brush, brush pop-up palette, Smudge, and Liquify controls.

- [Release v0.15.0](https://github.com/yomiplush/Linux-iPad-tablet-system/releases/tag/v0.15.0)
- [Design document](DESIGN.md)
- [Changelog](CHANGELOG.md)
- [Usage page](https://foxpen.yomiplush.dev/) (Tailscale and Authelia only)

FoxPen 0.15.0 extends the optional Krita action bar. The new hold-only Shift control holds the PC Shift key while a finger presses it, so dragging the Apple Pencil on the canvas changes the brush size through Krita's default Change Primary Setting binding. The new Transform button selects Krita's Transform Tool for a layer or selection. These two controls require PC FoxPen 0.15.0 or later; the original five Krita controls still require 0.14.0 or later. The new controls add no Krita setup when the Krita Default input profile keeps Change Primary Setting on Shift+left drag and the default Ctrl+T shortcut remains in use. Existing mirroring, input, and PC gesture behavior is unchanged.

## What's new in 0.15.0

- **Hold-to-Shift brush sizing.** With PC FoxPen 0.15.0 or later, the Krita bar adds a hold-only **⇧** control. While a finger holds it, the PC holds Left Shift on its virtual keyboard; dragging the Apple Pencil on the Krita canvas changes the primary setting (brush size by default) through Krita's default `Change Primary Setting` action. Releasing the control releases Shift. The Shift control cannot drag the bar. Generated Krita button actions and tap shortcuts temporarily lift the held Shift and restore it afterward; the PC releases Shift when the link ends. Restart FoxPen USB on the PC after upgrading so the new backend advertises the control.
- **Transform and bar layout.** The new **Transform** button activates Krita's Transform Tool, whose tooltip is `Transform a layer or a selection`, using the default `Ctrl+T` shortcut. The Liquify button remains available. With extended support, the bar contains Shift, Eraser, Brush, Brush Palette, Smudge, Liquify, and Transform; a 0.14.0 PC shows only the original five controls.
- **Compatibility and protocol.** The video header's top-byte bit 2 marks the extended Krita controls. The PC additionally accepts `A transform`, `A shift_down`, and `A shift_up`. Older iPad apps ignore bit 2 and never send these values. A 0.15.0 iPad hides Shift and Transform when the PC does not set bit 2, so PC 0.14.0 backends remain usable with the original five controls. FOX1, FOX2, AUTH, P, K, and T are unchanged, and PC gesture mode still interoperates with 0.13.0 and later.
- **Krita setup and limits.** The original eraser, brush, and Smudge controls still need Krita's Python/Qt bindings, Ten Brushes, slots 7-9, the previous-preset toggle off, the Liquify shortcut, and the default B and X shortcuts. The new controls need no additional Krita setup when the Krita Default input profile keeps `Change Primary Setting` on Shift+left drag and the default Transform Tool shortcut remains `Ctrl+T`. If those bindings are changed, Shift+drag or Transform will not match the bar. The Shift control is hold-only; it is not a toggle and it does not make the bar draggable.
- **Tests and verification.** The Linux suite has 158 tests, adding Shift hold/release and temporary-lift behavior, Shift cleanup on disconnect, the Transform sequence, frame feature bit 2, keyboard key T, and Swift source/help checks. The Shift+drag behavior and the Ctrl+T Transform shortcut were verified in an isolated Krita 6.0.5 X11 session. GitHub Actions test run 52843256654 passed all 158 tests, and tag build run 52843259081 produced the final IPA (0.15.0 build 27) and AppImage. The final iPad app is 0.15.0 build 27 for iPadOS 16 or later; the new controls' on-device check is still listed in [DESIGN.md](DESIGN.md).

## Supported iPads and pens

- **Every iPad that can run iPadOS 16 or later.** iPadOS 15 and earlier (iPad Air 2, iPad mini 4, and similar models) and iPhone are not supported.
- **Apple Pencil (1st, 2nd, USB-C, or Pro).** Apple Pencil always draws immediately and is independent of the one-finger drawing setting. Pressure-capable models use pressure; Apple Pencil (USB-C) has no pressure support and uses the fixed pressure setting. While Apple Pencil is touching the screen, finger gestures are stopped. Lift Apple Pencil to use two-finger zoom, rotation, pan, and two-/three-finger taps, even while a palm rests on the screen.
- **Generic styluses and fingers.** Turn on `Settings > Generic stylus > Draw with one finger` to draw with a generic stylus that iPadOS reports as a finger, or with one finger. This is off by default. Two-finger zoom, rotation, and taps still work. Drawing begins after a short delay so it can be distinguished from two-finger gestures; a short line can remain if the second finger is placed too late.
- **Pens without pressure.** Use `Settings > Pressure > Pressure for pens without force` and `Always use fixed pressure (ignore force)`. Fixed pressure bypasses the pressure curve; the PC-side `--gamma` still applies.

## Quick start

### 1. Install on the Linux PC

Download, check dependencies, and install into the user's home directory with curl:

```bash
curl -fsSL https://raw.githubusercontent.com/yomiplush/Linux-iPad-tablet-system/main/bootstrap.sh | bash
```

Pin the release version:

```bash
curl -fsSL https://raw.githubusercontent.com/yomiplush/Linux-iPad-tablet-system/main/bootstrap.sh | FOXPEN_REF=v0.15.0 bash
```

Install dependencies without asking:

```bash
curl -fsSL https://raw.githubusercontent.com/yomiplush/Linux-iPad-tablet-system/main/bootstrap.sh | FOXPEN_INSTALL_DEPS=1 bash
```

`bootstrap.sh` checks the required system packages, offers to install what is missing with sudo, then runs `install.sh`. The installer writes only into the user's home directory and does not use sudo.

Alternatively, install from a clone:

```bash
git clone https://github.com/yomiplush/Linux-iPad-tablet-system.git ~/Projects/Linux-iPad-tablet-system
cd ~/Projects/Linux-iPad-tablet-system
bash install.sh
```

The installer adds:

- `foxpen.py`, `foxpen_gui.py`, `foxpen_ui.py`, and `foxpen_watch.py` under `~/.local/share/foxpen/`
- a Python environment for `python-evdev` under `~/.local/share/foxpen/venv/` when the system Python lacks it; `install.sh` uses `uv` if available
- the icon at `~/.local/share/icons/hicolor/scalable/apps/foxpen.svg`
- `~/.local/share/applications/dev.yomiplush.FoxPen.desktop` (the menu entry **FoxPen USB**)
- `~/.config/systemd/user/foxpen-watch.service`, which opens the GUI when an iPad is connected over USB

Uninstall with `bash install.sh --uninstall`. Configuration under `~/.config/foxpen` is kept.

### 2. Install on the iPad

1. Install Apple's Swift Playgrounds. In the Files app, unzip the project, then open `FoxPen.swiftpm` in Swift Playgrounds. Rotate the iPad to landscape.
2. Press the **Play button (▶)** to run full screen. **Do not use the App Preview on the right.** On iPadOS 27 the App Preview can stay black or stop at "Preview paused"; the Play button and full-screen mode work. If the screen shows `FoxPen 0.15.0` and `Waiting for USB`, the listener is running.
3. If Swift Playgrounds cannot open the ZIP, or reports a build failure, use the unsigned IPA below instead.
4. On the PC, the GUI opens when the iPad is connected. Press **Start**, then tap **Connect** once on the iPad. Never connect an iPad you do not trust; there is no encryption or mutual authentication.

Downloads:

- [Unsigned IPA](https://github.com/yomiplush/Linux-iPad-tablet-system/releases/download/v0.15.0/FoxPen-0.15.0-unsigned.ipa)
- [Swift Playgrounds project ZIP](https://foxpen.yomiplush.dev/foxpen.zip)
- [Linux AppImage](https://github.com/yomiplush/Linux-iPad-tablet-system/releases/download/v0.15.0/FoxPen-USB-0.15.0-x86_64.AppImage)
- Checksums (`.sha256`) are attached to the same release.

The IPA is unsigned. Sign it with AltStore, SideStore, Sideloadly, or another sideloading tool using your Apple ID. Free Apple ID signatures expire after a period.

## App Preview is black on iPadOS 27

On iPadOS 27, Swift Playgrounds can leave the **App Preview** on the right black or paused ("Preview paused"). This is a Swift Playgrounds issue (see [Swift Playground on iPadOS 27](https://developer.apple.com/forums/thread/848116)). FoxPen is used in **full-screen run mode**, not in App Preview. Press the Play button (▶). If full-screen mode still shows a black screen, close all Swift Playgrounds windows, restart the iPad, open only this project, and press ▶ again. If it still fails, use the unsigned IPA.

## Linux desktops

| Session | Output detection | Capture | Notes |
|---|---|---|---|
| X11 (GNOME, KDE, Xfce, and other X11 sessions) | `xrandr` | `maim` | Mouse cursor included. `--scale` is unavailable, so frames are native size. |
| Wayland niri | `niri msg --json outputs` | `grim` | Mouse cursor included. |
| Wayland Hyprland | `hyprctl -j monitors` | `grim` | Mouse cursor included. |
| Wayland sway | `swaymsg -t get_outputs -r` | `grim` | Mouse cursor included. |
| Wayland GNOME / KDE Plasma | — | — | Not supported. Choose an X11 session at login or use a supported compositor. |

GNOME and KDE Plasma Wayland sessions stop with `This Wayland session is not supported`. X11 sessions work even on GNOME and KDE because FoxPen uses `maim`.

Check or install dependencies:

```bash
bash install-deps.sh --check
bash install-deps.sh --install
bash install-deps.sh --print
```

The package sets used by `install-deps.sh`:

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

Package names were checked against the distributions' package lists. Ubuntu 24.04 package installation and captures with Xvfb plus maim were verified. Actual installations on Fedora, Arch, and openSUSE were not verified.

## AppImage installer

The AppImage is an installer that bundles FoxPen's install scripts. It is not an application running from FUSE. When started, it checks dependencies and installs into `~/.local/share/foxpen`, registering the desktop entry and user service.

```bash
chmod +x FoxPen-USB-0.15.0-x86_64.AppImage
./FoxPen-USB-0.15.0-x86_64.AppImage
```

- `FOXPEN_INSTALL_DEPS=1 ./FoxPen-USB-0.15.0-x86_64.AppImage` installs missing packages without asking.
- `./FoxPen-USB-0.15.0-x86_64.AppImage --check` checks dependencies only.
- `--print-deps` prints the install command for the detected distribution.
- `FOXPEN_APPIMAGE_LAUNCH=1 ./FoxPen-USB-0.15.0-x86_64.AppImage` starts the GUI after installation.
- Without FUSE: `APPIMAGE_EXTRACT_AND_RUN=1 ./FoxPen-USB-0.15.0-x86_64.AppImage`.
- Only x86_64 AppImages are built.

The AppImage is built from `scripts/build-appimage.sh` on the GitHub Actions Linux runner. To build it yourself, provide `appimagetool` and run:

```bash
APPIMAGETOOL=/path/to/appimagetool bash scripts/build-appimage.sh
```

## PC GUI and connection flow

- Connecting an iPad over USB starts `foxpen-watch.service`, which opens the GUI and brings it to the front. **The GUI opens automatically, but it does not try to connect until Start is pressed.**
- Start scans ports 49321 through 49330. The new app uses only the listener whose **Connect** button was tapped. The old app uses only the listener whose six-digit code matches the code entered in the PC window. The PC window does not display the code.
- Press Start each time you connect. If communication drops after Start, the PC automatically searches for the listener again during that run. Tap Connect again in the new app, or enter the new six-digit code for the old app.
- Press Stop to end communication. Press Start before the next connection.
- If the iPad app is not listening yet, the PC waits until the Play button (▶) starts it.
- To disable automatic GUI launch: `systemctl --user disable --now foxpen-watch.service`.

The GUI's control buttons and indicators:

| Location | Purpose |
|---|---|
| Top | Status, output name and resolution, and recent fps / capture / ACK times |
| Bottom | Start searches and connects; Stop ends communication |
| Six-digit row | Shown only for the old iPad app. Enter the code shown on the iPad and press Send. |
| Log | `foxpen.py` output and stop reasons |
| Gear | fps limit, JPEG quality, scale, listener port. Changes apply on the next Start. |
| Info icon | Environment diagnostics (no iPad required) |
| probe | Shows pressure values without creating a virtual pen |

If `/dev/uinput` is not writable, the window shows a banner. **Prepare permissions** uses pkexec to add a temporary ACL. Run the headless check with:

```bash
python3 ~/.local/share/foxpen/foxpen_gui.py --self-test
```

The three-step connection is:

1. Press **Start** in the PC GUI.
2. Tap **Connect** once on the iPad (or enter the six-digit code for an app older than 0.7.0).
3. Draw with Apple Pencil.

## Finger gestures and settings

With default settings, Apple Pencil draws and fingers control the display and send shortcuts. Turn on `Generic stylus > Draw with one finger` when using a generic stylus, or to draw with one finger. Only one-finger drawing sends finger contact to the PC as pen input. While ▼ is held, multi-finger contacts are sent to the PC as touch gestures instead; the local controls in the table below apply while ▼ is not held.

| Gesture | Action |
|---|---|
| One-finger drawing (`Draw with one finger` enabled) | Draws with a generic stylus or one finger. Apple Pencil always draws immediately. A second finger switches to two-finger gestures. |
| Two-finger pinch | Zooms the iPad display only, from 1x to 5x. The PC screen and Krita canvas are unchanged. |
| Two-finger rotation | Rotates the iPad display only, from -180° to 180°. |
| Two-finger drag | Pans the display while zoomed or rotated. |
| Three-finger drag | Pans the display. |
| Two-finger tap | Sends Ctrl+Z to the PC (undo). |
| Three-finger tap | Sends Ctrl+Shift+Z to the PC (redo). |

- **Tap priority.** A two- or three-finger gesture stays a tap while the fingers move no more than 8 pt, the midpoint changes by no more than 8 pt, the distance between the fingers changes by no more than 8 pt, and rotation stays below 4°. While none of these thresholds is crossed, the display is not changed; lifting the fingers sends undo or redo. Once any threshold is crossed, the gesture becomes a transform and no tap is sent.
- **Three-finger pan.** Three fingers need more than 8 pt of movement before panning begins. A three-finger tap that stays within the threshold sends redo.
- **Rotation requires separation.** Rotation is enabled only when the two fingers are more than 12 pt apart. Rotation uses a 4° dead band so small finger jitter does not rotate the display.
- **Coordinates stay aligned.** When the display is zoomed, rotated, or panned, Apple Pencil coordinates are transformed so the PC receives the same canvas position. Drawing on a rotated 5x display still lands at the correct PC location.
- **Palm rejection.** While Apple Pencil is touching the screen, finger input is stopped and only pen drawing is accepted. When Apple Pencil is not touching the screen, contacts classified as palms are ignored while you keep using two-finger zoom/rotation/pan and two-/three-finger taps. Turning palm rejection off treats large contacts as fingers. The palm detection size is configurable. This is a supplemental radius-based check; it does not replace iPadOS's built-in palm rejection.
- **Stable classification.** Classification compares contact radii across active contacts. A contact already treated as a finger is not turned into a palm mid-gesture. The floating buttons and Krita bar buttons are UIKit controls inside the touch view, so they do not interfere with finger gestures.
- **Tap timing.** A tap must complete in less than 0.7 seconds. Four or more fingers are not tap gestures.
- **Tap shortcuts require PC FoxPen 0.8.0 or later.** The PC uses a virtual keyboard for Ctrl+Z and Ctrl+Shift+Z. Keep the target application (for example Krita) in front. An older PC cannot parse `K undo` / `K redo` and can disconnect.
- **Apple Pencil drawing.** Apple Pencil draws immediately regardless of finger settings. With palm rejection on, fingers are stopped while Apple Pencil touches the screen. With Apple Pencil away, fingers continue to work with a resting palm.
- **One-finger drawing mode.** With `Draw with one finger` on, a single finger or generic stylus is held for about 0.08 seconds before drawing begins. Movement during that delay is recorded; if a second finger arrives, the recording is discarded and the input switches to two-finger gestures. If the second finger arrives after drawing has started, a short line can remain.
- **Pressure.** With force available, iPad-side pressure settings apply; without force, or with fixed pressure enabled, the fixed strength (5–100%, default 50%) is sent. Fixed pressure bypasses the pressure curve. The PC then applies `--gamma` and converts to uinput's 0–4095 range.
- **Floating settings button.** The round gear button opens the settings sheet. Drag it to move it; its position and opacity persist across launches. `Reset position to lower left` returns it to the default corner. The separate Krita action bar is dragged by any of its buttons; `Reset Krita bar position` restores its default center, and both bars use the floating button opacity.
- **Settings sheet.** It contains display zoom and rotation, two-finger transform on/off, three-finger pan on/off, image interpolation, two-finger undo and three-finger redo on/off, one-finger drawing, palm rejection and size, pressure settings, floating button opacity, Krita bar position reset, diagnostics, and connection/version information. `Reset view` restores 1x, 0°, and no pan. Settings are stored on the iPad.
- **Diagnostics.** Self-checks cover settings (including fixed-pressure range), the pressure curve, and the display transform (rotation, zoom, and coordinate round trips). Repaired settings are reported in Diagnostics. A manual re-check and repair button is available. Pressing Done does not disconnect the session.

## PC gesture mode (hold ▼)

PC gesture mode forwards multi-finger contacts to the PC instead of applying them to the iPad display. It requires FoxPen 0.13.0 or later on both the PC and the iPad; update both sides to 0.15.0 for the current Krita controls and input fixes. If the PC is older or its virtual touchscreen cannot be created, the iPad hides ▼ and local gestures continue to work.

When a forwarded touch sequence starts, the PC nudges a virtual mouse named `FoxPen USB Mouse` by one pixel and back. Krita 6.0.5 otherwise ignores canvas gestures when touch begins and its pointer focus is lost; the nudge makes the compositor send a pointer-enter event without clicking. The mouse is a workaround for that Krita behavior and is harmless with newer Krita versions that include the touch-focus fix.

PC gesture mode is intended for one non-rotated display. Mapping the virtual touchscreen to the output selected by `--output` when multiple displays are present is not implemented.

1. Keep the target application (for example Krita) in front with its canvas under the fingers. Krita 6.0.5's default input profile uses three-finger drag for Pan Canvas and two-finger gestures for zoom and rotate.
2. Hold ▼ next to the settings gear with one finger or Apple Pencil. The hold contact is not a canvas touch.
3. With other fingers on the canvas:
   - two fingers: zoom and rotate the PC canvas through the application's touch gestures;
   - three fingers: pan the PC canvas (three canvas fingers in addition to the hold contact).
4. Release ▼ to return to iPad-local gestures. If the mode changes while canvas fingers are still down, lift and replace those fingers.

While ▼ is held:

- The iPad view is not zoomed, rotated, or panned.
- Two- and three-finger tap shortcuts and one-finger drawing are suppressed.
- Fewer than two visible finger contacts are not sent to the PC, so one finger cannot paint there.
- When a finger holds ▼, Apple Pencil still draws and still sends P events; finger contacts are not forwarded while the pen is touching the screen. Holding ▼ with Apple Pencil itself does not draw on the canvas.
- The PC lifts all virtual touch contacts when forwarding stops or the connection closes.

If Krita does not react, confirm that **Settings → Configure Krita → Canvas Input Settings** uses a touch-aware profile. The Krita Default profile has **Pan Canvas** on **Three Finger Drag**. If touch draws lines instead of navigating, set **Settings → Configure Krita → General → Tools → Enable Touch Painting** to **Disabled**. Applications without touch-gesture handling cannot be controlled this way.

## Krita action bar (PC FoxPen 0.14.0 or later)

When the connected PC advertises Krita support, the iPad shows a second round bar. The original five action buttons are **Eraser**, **Brush**, **Brush Palette**, **Smudge**, and **Liquify**. With PC FoxPen 0.15.0 or later, the bar adds **Shift** first and **Transform** last, for seven controls in total. The bar is always visible while support is advertised (unlike ▼, it is not hold-only). Drag any action button except Shift to move the bar; its normalized center is stored on the iPad and restored after launches. `Settings > Floating buttons > Reset Krita bar position` restores the default. The bar uses the floating button opacity. It is hidden when the PC is older than 0.14.0 or cannot create its virtual keyboard, touchscreen, or pointer-focus mouse; Shift and Transform are hidden when the PC is older than 0.15.0 or does not advertise the extended controls.

- **Shift (⇧)** is hold-only. While a finger holds it, the PC holds Left Shift on its virtual keyboard. Drag the Apple Pencil on the Krita canvas to change the primary setting (brush size with the Krita Default profile) through `Change Primary Setting`; release the button to release Shift. The Shift button does not move the bar. The PC temporarily lifts a held Shift for generated button actions, palette taps, and undo/redo, then restores it. Shift is released when the link ends.
- **Eraser** selects the eraser preset in Ten Brushes slot 7.
- **Brush** selects the brush preset in Ten Brushes slot 8.
- **Brush Palette** opens Krita's Pop-up Palette (`Show Popup Widget`) at the last pen position. Before the first pen sample it uses the screen center. It is ignored while PC gesture mode is forwarding touches.
- **Smudge** selects the Smudge (Color Smudge) preset in Ten Brushes slot 9.
- **Liquify** activates `Transform Tool (Liquify Transform)`.
- **Transform** activates Krita's Transform Tool for a layer or selection using the default `Ctrl+T` shortcut.

Before each Ten Brushes selection, the PC selects the Freehand Brush tool and swaps foreground and background colors twice. Krita 6.0.5 leaves eraser mode active when only B is pressed; the double swap restores both colors and leaves eraser mode, so the assigned preset is used in paint mode. The palette uses a synthetic one-finger touch tap and the pointer-focus nudge. The buttons assume Krita's default B (Freehand Brush) and X (Swap Foreground and Background Colors) shortcuts and the default Ten Brushes Ctrl+Alt+7, Ctrl+Alt+8, and Ctrl+Alt+9 shortcuts.

### Krita setup

The FoxPen installer does not change Krita. Configure Krita once:

1. Install Krita's Python/Qt bindings. Krita 6 requires PyQt6 (on Arch, `sudo pacman -S python-pyqt6`; Debian and Ubuntu use the equivalent `python3-pyqt6` package where available). Krita 5 packages used PyQt5. Restart Krita after installing the bindings.
2. Enable **Ten Brushes** in **Settings → Configure Krita → Python Plugin Manager**.
3. Open **Tools → Scripts → Ten Brushes** and assign an eraser preset to slot 7, a brush preset to slot 8, and a Smudge/Color Smudge preset to slot 9. Leave the default slot shortcuts. Uncheck **Activate previous brush preset when pressing the shortcut for the second time** so repeated button presses keep the assigned preset.
4. Assign **Transform Tool (Liquify Transform)** to `Ctrl+Alt+Shift+L` in **Settings → Configure Krita → Keyboard Shortcuts**.
5. Keep Krita's default **B** and **X** shortcuts. Confirm that **Show Popup Widget** has a one-finger touch binding in **Canvas Input Settings**. The Krita Default profile has it. If touch paints instead of opening the palette, set **General → Tools → Enable Touch Painting** to **Disabled**.
6. For Shift and Transform, keep the Krita Default input profile with **Change Primary Setting** on Shift+left drag in **Canvas Input Settings**, and keep **Transform Tool** assigned to `Ctrl+T` in **Keyboard Shortcuts**. Restore those defaults if you remapped them.
7. Keep Krita in front with the canvas focused. For the palette, keep the PC pointer over the canvas.

Choose any active eraser, brush, and Smudge (Color Smudge) preset. Presets from a disabled resource bundle do not appear in Ten Brushes.

The Brush button always recalls slot 8 and does not restore an arbitrary last-used preset. Change the slots in Ten Brushes if the defaults do not match your workflow. The bar is not a Krita plugin: it sends the fixed keyboard sequences and palette tap described above.

## Manual use (Omarchy / Arch example)

Use this from an unzipped FoxPen directory after updating the system normally.

```bash
sudo pacman -S --needed grim libusbmuxd usbmuxd libimobiledevice python-evdev acl krita
idevice_id -l
idevicepair pair
bash run.sh --check      # check dependencies, output, USB device count, and uinput
bash run.sh --probe      # show pressure values without a virtual pen
```

For other distributions, use `bash install-deps.sh --check` / `--install`. X11 needs `maim` and `xorg-xrandr` instead of grim; sway needs `swaymsg`. GNOME / KDE Wayland is not supported; choose an X11 session.

If `install.sh` created `~/.local/share/foxpen/venv` because the system Python lacks python-evdev, prefix these commands with `PYTHON=~/.local/share/foxpen/venv/bin/python` (or put that venv's `bin` directory first on `PATH`).

The PC searches ports 49321 through 49330. The iPad normally shows `Waiting for USB`. Tap Connect on the iPad (or enter the six-digit code in the PC window for an old app). The authentication code protects the connection against accidental pairing but is not encryption or mutual authentication; use only a trusted device.

To test the input path, press lightly and then firmly on the iPad screen while Krita is in front. `--probe` prints four columns: X, Y, pressure, and contact. The third column changes with force, and the second-to-last column becomes 0 0 when released. 4095 is the uinput maximum, not the pen's physical resolution.

After Ctrl+C ends the PC process, reconnect by starting it again and tapping Connect on the iPad. In Krita, use the tablet tester and a pressure-sensitive brush. Test strokes first in the center and near the corners. If there is no stroke, quit Krita and try `QT_QPA_PLATFORM=wayland krita` to compare XWayland and Wayland. `bash run.sh --gamma 0.7` makes strokes thicker with less force; `bash run.sh --fps 12` reduces load.

A normal start loads uinput with sudo if needed and grants the current user temporary access to `/dev/uinput`. While that ACL exists, other processes of the same user can also create input events. `--probe` and `--check` do not change permissions. If an abnormal exit leaves the temporary ACL behind, run:

```bash
sudo setfacl -x "u:$(id -u)" /dev/uinput
```

## Options

| Option | Default | Description |
|---|---|---|
| `--probe` | off | Print `X Y pressure contact` without creating a virtual pen |
| `--check` | off | Check dependencies and environment, then exit. Read-only. |
| `--auto` | off | Wait for a listener and reconnect after disconnects (used by the GUI) |
| `--fps` | 60 | Upper bound for automatic frame-rate adjustment (1–60) |
| `--scale` | 1.0 | Capture scale (0.25–1.0). Reduces image bandwidth; it does not always reduce capture time. X11 (maim) always sends native size. |
| `--output` | automatic | Output to capture. The default requires exactly one valid output. With two outputs, choose the one to send to the iPad. |
| `--quality` | 80 | JPEG quality (1–100). Lower values reduce bandwidth. |
| `--gamma` | 1.0 | PC-side pressure curve (0.2–4.0). Applied in addition to iPad-side pressure settings. |
| `--ack-timeout` | 4 s | Time to wait for the acknowledgement |
| `--write-timeout` | 2 s | Deadline to write one frame |
| `--capture-timeout` | 3 s | Deadline for one capture (grim / maim) |
| `--stats` | off | Show fps, capture, and ACK times every 5 seconds |
| `--port` | 49321 | First listener port. The iPad tries up to ten ports (49321–49330). |
| `--list-outputs` | — | List outputs and exit |

`--fps` is an upper bound, not a fixed frame rate. The PC computes a target from the exponential moving average of capture + ACK time (rounded), then waits to match that interval. Frames slower than the target are sent without waiting, so the actual frame rate is variable. The GUI's `Upper fps limit (auto-adjusted)` uses the same rule. Since 0.12.0, a saved GUI config with the old default fps 24 is raised to 60 once; a value explicitly set to 24 in the current version is kept.

`--stats` prints p50 and p95 at exit. **capture** is the time used by the screen capture command; **ack** is the time from sending until `OK` arrives, without the fps wait. Pen-tip-to-stroke latency is the sum of these plus drawing time on the iPad. The two values are measured separately first.

On the reference ThinkPad X13 Gen 1 with niri and eDP-1 at 1536×864, capture time with grim alone varied between p50 about 38 ms (26 fps) and about 65 ms (15 fps). Even with a small USB ACK time, capture alone can set the upper limit. Use `--stats` to see which side is slow. `--scale 0.75` reduced image size but increased capture time on this machine; `--quality` had little effect on capture time. Changing `--scale` does not change pen mapping, because the iPad normalizes coordinates to the received image size.

## Exit codes and stop reasons

Exit 0 is a normal stop, including Ctrl+C. Exit 1 is an argument or environment error. Exit 2 is a communication stop; the reason is printed once to stderr.

| Reason | Meaning |
|---|---|
| `user` | Stopped with Ctrl+C |
| `eof` | Connection to the iPad closed |
| `packet` | Invalid input line (out of range, non-finite, or too long) |
| `ack` | No acknowledgement. Check whether the iPad app stopped or is slow to draw. |
| `write` | Send blocked; the iPad is not reading |
| `capture` | Screen capture failed. Run `--check`. On Wayland try `grim -t jpeg - > /dev/null`; on X11 try `maim -q -f jpg`. |
| `peer` | inetcat exited. Check USB and usbmuxd. |

## Troubleshooting

- **Swift Playgrounds says "FoxPen Crashed" or "Build failed".** Use the current project ZIP or reinstall the unsigned IPA. Close all Swift Playgrounds windows, restart the iPad, open only this project, and press ▶. If it still fails, use the IPA.
- **The right-hand App Preview is black or "Preview paused".** Run full screen with ▶. If the full-screen app is also black, reinstall the current ZIP, restart the iPad, and press ▶ again. Otherwise use the IPA.
- **An older Swift Playgrounds on iPadOS 16 cannot open the ZIP.** Use the unsigned IPA. Move the ZIP into On My iPad, then unzip it there.
- **The Connect button never appears.** Confirm that Start was pressed in the PC GUI and that the iPad is running FoxPen full screen with ▶ (not App Preview).
- **Using an app older than 0.7.0.** There is no Connect button. Enter the code shown on the iPad in the PC's six-digit row. Update to 0.8.0 or later for tap authentication.
- **The iPad is not listed by `idevice_id`.** Check the cable, unlock the iPad, and check usbmuxd. Avoid connecting multiple iOS devices.
- **The second connection stays in Waiting.** Press Start in the PC GUI again. After Start, the PC scans all listeners. Tap the full-screen Connect button for the new app or enter the six-digit code for the old app. A listener running in App Preview is not selectable because it cannot be tapped.
- **No video.** Run `bash install-deps.sh --check` and `bash run.sh --check`. On niri, Hyprland, or sway, try `grim -t jpeg - > /dev/null`; on X11 try `maim -q -f jpg`. GNOME / KDE Wayland reports that the session is unsupported; use an X11 session.
- **Two-/three-finger taps do nothing.** Check that the iPad app and PC are 0.8.0 or later, that the video connection is established, and that the target application (for example Krita) is in front. Check that tap gestures are enabled in the iPad settings. Lift Apple Pencil; finger gestures are stopped while Apple Pencil is touching the screen. An older PC can disconnect on `K undo` / `K redo` lines.
- **The ▼ button is missing.** Check that both sides are FoxPen 0.13.0 or later and that video is connected. The button appears after the PC advertises support in a video frame. If the PC cannot create its virtual touchscreen, the backend logs `Cannot create the virtual touchscreen. PC gesture mode is disabled` and continues without support; check python-evdev and `/dev/uinput`.
- **The ▼ button does not move Krita.** Keep the target application in front and put the fingers on its canvas, not on a dialog or docker. Check that **Pan Canvas** uses **Three Finger Drag** and that the zoom gesture is two-finger in **Canvas Input Settings**. If touch paints instead of navigating, disable **Enable Touch Painting**. Release and replace fingers if ▼ was pressed or released while they were down.
- **▼ works until you draw with Apple Pencil in Krita.** Update the PC to FoxPen 0.15.0 (0.13.2 first added this fix). It creates `FoxPen USB Mouse` and nudges it at each forwarded touch start so Krita gets a new pointer-enter event; a Krita restart is not required. If the PC log reports `Cannot create the virtual mouse`, check python-evdev and `/dev/uinput`.
- **Local finger gestures stop while ▼ is held.** This is by design. Release ▼ to return to local zoom, rotation, pan, taps, and one-finger drawing.
- **The Krita bar, Shift, or Transform is missing.** Check that both sides are FoxPen 0.14.0 or later and video is connected; the five original buttons need header bit 1. For Shift and Transform, update both sides to 0.15.0 and confirm the PC advertises bit 2. After upgrading the PC, press Stop and then Start in FoxPen USB so the new backend runs before reconnecting; Krita does not need to be restarted. If the PC log reports virtual-device creation errors, check python-evdev and `/dev/uinput`.
- **Shift does not change the brush size, or Transform does nothing.** Hold Shift with a finger while dragging the Apple Pencil on Krita's canvas. Confirm that Krita is in front with the canvas focused, and that **Change Primary Setting** is still assigned to Shift+left drag and **Transform Tool** to `Ctrl+T`. The PC temporarily lifts a held Shift for generated button actions, palette taps, and undo/redo; the bar restores it afterward. Releasing Shift, ending the link, or pressing Stop releases the held key.
- **Two-finger rotation does not work.** Check that the connection is established, that `Two-finger zoom, rotation, and pan` is on, and that the two fingers are more than 12 pt apart. Lift Apple Pencil. Rotation affects only the iPad display; the PC screen is unchanged.
- **A two-finger tap rotates or zooms the display.** Keep finger movement below 8 pt and rotation below 4°. Those are the tap boundaries; crossing them is treated as a display gesture by design. The display is not changed while a tap is still possible.
- **A generic stylus or finger cannot draw.** Check `Generic stylus > Draw with one finger`. Apple Pencil draws regardless of this setting. One-finger drawing starts after about 0.08 seconds; a late second finger can leave a short line.
- **A palm interrupts a generic-stylus stroke or finger gestures.** Turn on `Ignore palms` and adjust `Palm detection size`. Turning it off treats large contacts as fingers.
- **Two-finger gestures or taps fail while a palm rests on the screen.** Confirm that Apple Pencil is not touching the screen. While Apple Pencil touches, finger input is stopped. Once it is away, palm rejection ignores palm-classified contacts.
- **Pressure is constant.** Check the pen model. Apple Pencil (USB-C) has no pressure; use `Pressure for pens without force`. If pressure changes in probe but strokes look constant, try fixed pressure. If probe values change but strokes look stiff or weak, run `Pressure test and auto-tune` and set the PC `--gamma` back to 1.0.
- **Video or drawing is slow on an older iPad.** Try `--fps 12`, `--quality 65`, and `--scale 0.75` (Wayland only). Keep the iPad zoom at 1x and the PC output at scale 1 without rotation.
- **fps is low or fluctuates.** Check `--stats` in the PC GUI. `--fps` is an upper limit (default 60); actual fps is determined by capture and ACK time. Capture in this test machine took tens of milliseconds, so grim or maim can be the bottleneck. Lowering `--fps` can make the rate more stable.
- **Strokes are offset.** Use `Reset view` in the iPad settings sheet. Keep the PC output at scale 1 without extra monitors or rotation, and check `niri msg --json outputs` and `--output`.
- **Rotation, palm detection, one-finger drawing, or pressure behaves unexpectedly.** Run Diagnostics in the settings sheet and press `Check and repair settings` if a check fails. Adjust `Palm detection size`. This works alongside iPadOS's own palm rejection.
- **The connection drops after Start.** The PC reconnects automatically. Tap Connect again in the new app or enter the new six-digit code for the old app. If failures repeat, restart both sides. Run the Python tests with `python3 -B -m unittest -v`.

## Scope and limits

- The PC captures with `grim` on niri, Hyprland, and sway, and with `maim` on X11, then sends JPEG frames over inetcat / usbmuxd to the iPad's loopback listener. Frames are a 4-byte big-endian length followed by JPEG data. The mouse cursor is included by `grim -c` and by maim's default behavior. X11 ignores `--scale`. A failed capture is retried twice after 0.15 seconds; on the first failure, the output and resolution are detected again. One frame is sent per acknowledgement to avoid a backlog of stale images.
- The iPad generates a six-digit code for each connection and provides it in `FOX2`. Tapping Connect returns `AUTH`; the PC uses only the listener that returned AUTH. The old app provides `FOX1` six-digit codes entered on the PC. The PC enumerates every listener and reconnects after a drop. The iPad tries ports 49321–49330, moving to the next port on failure and retrying with backoff.
- Received images are checked against the declared length and dimensions; invalid data closes the connection.
- `foxpen-watch.service` opens the GUI on USB connection but does not connect. If launched from the watcher, missing Wayland / X11 session variables are filled from desktop processes. Xwayland's internal socket is not used.
- `--fps` is an upper bound (default 60) derived from measured capture and ACK time. When work is slower than the target, frames are sent without waiting and the rate varies.
- Pen input uses `P x y pressure contact`, one line per event, and writes to uinput with python-evdev. By default, display zoom, rotation, and pan affect only the iPad view; finger contacts are not sent as pen input. Two-/three-finger taps send `K undo` / `K redo`; the PC turns them into Ctrl+Z / Ctrl+Shift+Z with a virtual keyboard.
- PC gesture mode uses a virtual touchscreen (`FoxPen USB Touchscreen`) on the PC. While ▼ is held, the iPad sends at most five normalized touch contacts and the PC lifts them when forwarding stops. Single-finger contacts and tap shortcuts are suppressed in this mode. The PC clears the touch capability when it cannot create the device. The video header's top byte carries the capability flags. PC gesture mode requires PC 0.13.0 or later (update both sides to 0.15.0; 0.13.2 added the pointer-focus fix) and an application that interprets touch gestures. At the start of each forwarded touch sequence, a virtual mouse (`FoxPen USB Mouse`) is moved one pixel and back to restore canvas pointer focus for Krita; it never clicks.
- The Krita action bar uses feature bit 1 of the same header and the fixed input lines `A brush`, `A eraser`, `A palette`, `A smudge`, and `A liquify`; an unknown action stops the link with `packet`. Feature bit 2 adds the hold-only Shift control (`A shift_down`, `A shift_up`) and `A transform`. Shift holds Left Shift on the virtual keyboard; the PC temporarily lifts it for generated actions and taps, and releases it on disconnect. The PC advertises Krita support only when its virtual keyboard, touchscreen, and pointer-focus mouse exist. Eraser, Brush, and Smudge send B, X, X followed by Ctrl+Alt+7/8/9; Liquify sends Ctrl+Alt+Shift+L; Transform sends Ctrl+T; Brush Palette sends one synthetic one-finger touch at the last pen position and ignores it while T forwarding is active. The bar assumes Krita's Python/Qt bindings, Ten Brushes, slots 7-9, default B/X shortcuts, the configured Liquify shortcut, Change Primary Setting on Shift+left drag, and the default Transform Tool shortcut. It is not a general keyboard or mouse path and does not modify Krita.
- In one-finger drawing mode, a non-Apple-Pencil contact is held for about 80 ms. Movement during that time is recorded; if a second finger arrives, the pending drawing is discarded and the input becomes a two-finger gesture. If the second finger arrives after drawing begins, a short line can remain. Apple Pencil always sends immediately.
- Palm rejection is supplemental. It does not replace iPadOS's palm rejection.
- **Not supported:** Wi-Fi / LAN, extended display (a second output), PC-side output rotation, iPhone, iPadOS 15 or earlier, GNOME / KDE Plasma Wayland, AppImage on architectures other than x86_64, PC gesture control of applications that do not interpret touch gestures, multi-output PC gesture mapping, arbitrary keyboard or mouse control from the iPad, Krita plugin or API integration, and the full five-action Krita bar without Python/Qt or Ten Brushes. Wi-Fi was prototyped in 0.5 and removed in 0.6 because its protocol was plaintext; it will not return until encryption and pairing are implemented.
- The reference PC is a ThinkPad X13 Gen 1 (Ryzen 5 PRO 4650U, Radeon Vega, 1920×1080, niri output scale 1.25, logical 1536×864). Remove external monitors, save work, and close notifications and personal information before testing.
- The 158-test Linux suite covers backend, UI, watcher, packaging, and regression checks, including the PC touch snapshot, virtual touchscreen, virtual mouse, pointer-focus paths, and the Krita action bar with Shift and Transform. iPadOS 16-specific device validation and full-model coverage are still incomplete. See [DESIGN.md](DESIGN.md) for the current device-check status.

## Development and verification

- iPad app source: `FoxPen.swiftpm/FoxPen.swift`; the Swift Playgrounds mirror is `FoxPen.txt`.
- Linux backend, GUI, watcher, tests, and distribution scripts are in the repository root.
- Design and verification plan: [DESIGN.md](DESIGN.md).
- Build CI: GitHub Actions workflow `Release build (IPA / AppImage)`.
- Release v0.15.0: [test run 52843256654](https://github.com/yomiplush/Linux-iPad-tablet-system/actions/runs/52843256654) passed all 158 tests on release commit 266ba91. [Tag build 52843259081](https://github.com/yomiplush/Linux-iPad-tablet-system/actions/runs/52843259081) built the IPA (0.15.0 build 27) and AppImage, and the [GitHub Release](https://github.com/yomiplush/Linux-iPad-tablet-system/releases/tag/v0.15.0) has the assets and SHA-256 files. Verified the IPA and AppImage metadata and contents, isolated curl and AppImage installs, website deployment, and all four asset URLs; the ThinkPad installed files match v0.15.0. See [DESIGN.md](DESIGN.md) for verification details.
- Tests: `python3 -B -m unittest -v` (158 tests).
- Headless GUI check: `python3 ~/.local/share/foxpen/foxpen_gui.py --self-test`.
