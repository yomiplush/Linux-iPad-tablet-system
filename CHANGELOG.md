# Changelog

## 0.15.0 — 2026-12-31

**Adds a hold-only Shift control for brush-size dragging and a Transform button to the Krita action bar.**

- **Shift hold.** With PC FoxPen 0.15.0 or later, the iPad Krita bar adds a hold-only **⇧** control. Holding it holds Left Shift on the PC virtual keyboard; dragging the Apple Pencil on the Krita canvas changes the primary setting (brush size with the Krita default profile) through Krita's `Change Primary Setting` action. Releasing the control releases Shift. The button cannot drag the bar. Generated Krita shortcuts and palette taps temporarily lift a held Shift and restore it afterward, and the PC releases Shift when the link ends.
- **Transform and layout.** The new **Transform** button activates Krita's Transform Tool for a layer or selection using the default `Ctrl+T` shortcut. Liquify remains available. With extended support the bar has seven controls: Shift, Eraser, Brush, Brush Palette, Smudge, Liquify, and Transform.
- **Protocol and compatibility.** The video header's top-byte feature bits gain bit 2 for the extended controls. The PC accepts `A shift_down`, `A shift_up`, and `A transform` in addition to the five 0.14.0 actions. Older iPads ignore bit 2 and never send the new actions; a 0.15.0 iPad hides Shift and Transform when the PC does not set bit 2, leaving the original five controls. FOX1, FOX2, AUTH, P, K, and T are unchanged, and PC gesture mode still interoperates with 0.13.0 and later.
- **Krita setup.** No additional Krita setup is needed when the Krita Default input profile keeps `Change Primary Setting` on Shift+left drag and the default Transform Tool shortcut is `Ctrl+T`. The existing Eraser, Brush, Smudge, Brush Palette, and Liquify setup (Krita Python/Qt bindings, Ten Brushes, preset and shortcut assignments, and default B/X) remains required for those controls. FoxPen does not modify Krita.
- **Tests and verification.** The Linux suite grows to 158 tests, adding frame flag bit 2, keyboard key T, Transform and Shift sequences, held-Shift release and restoration, disconnect cleanup, and Swift source and help checks. Krita 6.0.5's Shift+drag brush-size behavior and Ctrl+T Transform shortcut were verified in isolated X11 sessions. Test run 52843256654 passed all 158 tests. The iPad app is 0.15.0 build 27 for iPadOS 16 or later and is unsigned; the new controls' on-device check remains pending.
- **Release and deployment.** GitHub Actions run 52843259081 built the final unsigned IPA (0.15.0 build 27) on macOS 15 Intel and the AppImage on Linux from commit 266ba91 (tag v0.15.0); Release v0.15.0 is public with both and SHA-256 files. Verified the IPA metadata and symbols, AppImage contents, checksums, isolated curl bootstrap and AppImage installs, ThinkPad installed files, website deployment, and all four asset URLs. At verification time, the ThinkPad GUI/backend session predated the 0.15.0 backend and needs Stop then Start to load the new controls.

## 0.14.0 — 2026-12-30

**A draggable Krita action bar on the iPad selects Krita's eraser, brush, and Smudge presets, opens the brush pop-up palette at the pen position, and starts Liquify.**

- **Krita action bar.** When the connected PC advertises Krita support, the iPad shows five round buttons: **Eraser**, **Brush**, **Brush Palette**, **Smudge**, and **Liquify**. The bar is always visible while support is advertised, unlike the hold-only ▼ button. Dragging any button moves the whole bar; the normalized center is saved on the iPad and restored after launch. **Settings → Floating buttons → Reset Krita bar position** restores the default. The bar follows the floating button opacity and is hidden when the PC does not advertise support.
- **PC Krita path.** The video header's top-byte feature flags gain bit 1 for Krita actions. The PC accepts exactly `A brush`, `A eraser`, `A palette`, `A smudge`, and `A liquify`; an unknown action closes the link with `packet`. Eraser, Brush, and Smudge select Ten Brushes slots 7, 8, and 9. The PC first selects the Freehand Brush tool and swaps foreground/background colors twice: on Krita 6.0.5, B alone leaves eraser mode active, while the double swap restores both colors and leaves eraser mode so the assigned preset paints. Brush Palette sends a synthetic one-finger touch tap at the last pen position (the screen center before the first pen sample) and ignores it while PC gesture forwarding is active. Liquify sends `Ctrl+Alt+Shift+L`. The PC advertises the capability only when its virtual keyboard, touchscreen, and pointer-focus mouse exist.
- **Krita setup.** The installer does not modify Krita. Users install Krita's Python/Qt bindings (PyQt6 for Krita 6), enable Ten Brushes, assign an eraser, brush, and Smudge preset to slots 7, 8, and 9, disable the previous-preset toggle, assign **Transform Tool (Liquify Transform)** to `Ctrl+Alt+Shift+L`, and keep Krita's default B and X shortcuts. The reference PC uses `a) Eraser Circle`, its last brush `m) RGBA 06 Rock`, and the active Color Smudge preset `k) Blender Smear`; `Smudge soft` is in the legacy Krita_3 bundle that was disabled on that PC. The Brush button recalls slot 8 rather than an arbitrary last-used brush. The palette expects the Krita Default profile's one-finger **Show Popup Widget** binding.
- **Compatibility.** FOX1, FOX2, AUTH, P, K, and T are unchanged. Older iPad apps ignore feature bit 1 and never send `A`. A 0.14.0 iPad hides the Krita bar when the PC does not set the flag, so older PC backends continue to work. PC gesture mode still interoperates with 0.13.0 and later. The Krita bar requires PC 0.14.0 or later and does not affect mirroring, pen input, or local iPad gestures.
- **Tests and verification.** The Linux suite grows to 151 tests, adding Krita feature-flag, keyboard-key, fixed action-sequence, palette-tap, settings-persistence, source, and help checks. Krita 6.0.5 behavior was reproduced in an isolated Krita: B alone keeps eraser mode, swapping colors twice clears it, preset selection clears it, and Ten Brushes activates the active Color Smudge preset. The five-button bar and actions were confirmed on the reference iPad/Krita setup. The iPad app is 0.14.0 build 26 for iPadOS 16 or later and is unsigned.
- **Release and deployment.** GitHub Actions run 52752788806 built the final unsigned IPA on macOS 15 Intel and the AppImage on Linux from commit d8bd032 (tag v0.14.0), and Release v0.14.0 has both with SHA-256 files. Verified the IPA metadata, AppImage contents, isolated curl and AppImage installs, ThinkPad deployment, website files, and all four release asset URLs. Test run 52752786326 passed all 151 tests. The Krita bar and its fixed sequences were verified in isolated Krita 6.0.5 and on the reference iPad/Krita setup.

## 0.13.2 — 2026-12-30

**PC gestures keep working after Apple Pencil strokes, and ▼ accepts Apple Pencil and fingers already on the canvas.**

- **Krita pointer focus.** Krita 6.0.5 suppresses canvas actions while the PC mouse pointer is outside the canvas, and a touch down can make niri remove pointer focus. After an Apple Pencil stroke, ▼ gestures could therefore stop working until Krita restarted. The PC now creates `FoxPen USB Mouse` and moves it by one pixel and back when a forwarded touch sequence begins, so the compositor sends a new pointer-enter event to Krita; no click is sent. Krita's development branch contains the underlying touch-focus fix. The failure and fix were reproduced and verified against Krita 6.0.5, and the fix was confirmed on the reference iPad/Krita setup.
- **Hold ▼ input.** The iPad app accepts Apple Pencil and pointer presses on the ▼ button, keeps fingers already on the canvas when PC gesture mode begins, and shows an outer ring and glow while held. This was tested first as the 0.13.1 build 24.
- **Pen lift ordering.** The virtual pen releases the tip while still in proximity, then removes the tool from proximity in a separate frame, matching a normal pen lift.
- **Compatibility.** FOX1, FOX2, AUTH, P, K, and T are unchanged. PC gesture mode still interoperates with 0.13.0 and later; update both the PC and iPad to 0.13.2 for the fixes in this release.
- **Tests and builds.** The Linux suite grows to 138 tests, adding virtual mouse creation, pointer-nudge frame order, scheduled nudge execution, once-per-gesture touch-start detection, and backend wiring. The iPad app is 0.13.2 build 25 for iPadOS 16 or later and is unsigned; the PC is 0.13.2.
- **Release and deployment.** GitHub Actions run 52727773647 built the final IPA on macOS 15 Intel and the AppImage on Linux, then attached both with SHA-256 files to Release v0.13.2. Verified the IPA metadata, AppImage contents, isolated curl and AppImage installs, ThinkPad deployment and environment checks, website files, and all four release asset URLs. Test run 52727663811 passed all 138 tests. The final 0.13.2 iPad/Krita check is tracked in DESIGN.md.

## 0.13.0 — 2026-12-30

**Hold ▼ beside the settings gear to send two-finger zoom and rotation plus three-finger pan to the PC as touch gestures.**

- **PC gesture mode.** The iPad app adds a round ▼ button next to the settings gear. It appears only when the connected PC advertises touch passthrough. While it is held, two-finger pinch and rotation and three-finger pan go to a virtual touchscreen on the PC; releasing it returns to iPad-local gestures. The iPad view does not transform, tap shortcuts and one-finger drawing are suppressed, and contacts with fewer than two visible fingers are withheld so a single finger cannot paint on the PC. Apple Pencil continues to draw. The button follows the gear when dragged.
- **Virtual touchscreen.** The PC creates `FoxPen USB Touchscreen`, a direct-input multitouch uinput device with up to five contacts. The video header's top byte now carries feature flags: bit 0 means the touchscreen exists. While ▼ is held, the iPad sends normalized `T` contact snapshots; the PC converts them to `BTN_TOUCH` and multitouch slot events and lifts all contacts when forwarding stops. If the touchscreen cannot be created, video and pen input continue and the PC advertises no support.
- **Compatibility.** FOX1, FOX2, AUTH, P, and K are unchanged. Older iPad apps ignore the high-bit flag and never send `T`. Older PCs leave the flag clear, so the 0.13.0 iPad hides ▼ and local gestures work as before. PC gesture mode requires both sides at 0.13.0 or later.
- **Krita.** The Krita Default input profile maps Pan Canvas to Three Finger Drag and zoom/rotation to two-finger gestures. If touch paints instead of navigating, disable **Enable Touch Painting** in the Krita general settings.
- **Tests and builds.** The Linux suite grows to 129 tests, adding the touch snapshot parser, virtual touchscreen event stream, header feature flag, normal-mode touch forwarding, and source regression checks for the hold-only, capability-gated button. The iPad app is 0.13.0 build 23 for iPadOS 16 or later and is unsigned; the PC is 0.13.0. The Linux PC checks and virtual touchscreen classification were verified on the ThinkPad.
- **Release and deployment.** GitHub Actions run 52696357685 built the final IPA on macOS 15 Intel and the AppImage on Linux, then attached both with SHA-256 files to Release v0.13.0. Verified the IPA metadata, AppImage contents, isolated curl and AppImage installs, ThinkPad deployment and environment check, website files, and release asset URLs. The final 0.13.0 iPad/Krita check is tracked in DESIGN.md.

## 0.12.0 — 2026-12-30

**English throughout, and finger gestures now follow a strict tap-priority model.**

- The app UI, PC GUI, CLI messages, docs, tests, CI, installer scripts, and website are in English. The design document is now `DESIGN.md`.
- **Finger input.** The settings button moved into the UIKit input view so SwiftUI gestures cannot consume direct finger touches. Stale Apple Pencil state is cleared on the next touch. Palm classification compares contact sizes and keeps an established finger/palm classification stable for the life of a touch. Two-finger zoom, rotation, and pan no longer depend on `maxFingers` remaining 2.
- **Three-finger pan.** Dragging with three fingers pans the display. A three-finger tap still sends redo.
- **Tap priority.** Two-finger tap sends undo (Ctrl+Z) and three-finger tap sends redo (Ctrl+Shift+Z). While a tap is still possible, the display is not changed at all. Two-finger zoom, rotation, and pan begin only after the fingers move more than 8 pt (per finger, midpoint, or inter-finger distance) or rotate more than 4°. Three-finger pan uses the same 8 pt movement boundary. Crossing either boundary turns the gesture into a transform, and no tap action is sent.
- **Rotation dead band.** Rotation starts after 4° and uses the same value to prevent finger jitter from shaking the display. Rotation requires the two fingers to be more than 12 pt apart.
- **Tests and builds.** The Linux suite has 113 tests. The iPad app is 0.12.0 build 22 with MinimumOSVersion 16.0; it is unsigned and iPad-only. Gesture behavior was validated on an iPad by the maintainer; iPadOS 16-specific device testing remains incomplete.
- **Release and deployment.** GitHub Actions built the IPA on macOS 15 Intel (Xcode 16.4) and the AppImage on Linux, then published them with SHA-256 files in Release v0.12.0. Verified the IPA metadata, AppImage contents, isolated-home AppImage and `FOXPEN_REF=v0.12.0` curl installs, ThinkPad deployment, and website file hashes. Existing release notes for 0.7.0 through 0.11.0 were translated to English.
- **Compatibility.** The FOX1 / FOX2 / AUTH / P / K protocol is unchanged from 0.11.0. The touch and gesture changes are in the iPad app.

## 0.11.0 — 2026-12-30

**With Apple Pencil lifted, finger gestures work while a palm rests on the screen. The PC adjusts frame rate from measured capture and USB acknowledgement times.**

- iPad app 0.11.0 (build 17): removed the branch that stopped all finger gestures whenever any contact was classified as a palm. While Apple Pencil touches the screen, finger input is still stopped. When Apple Pencil is away, two-finger zoom, rotation, and pan and two-/three-finger taps work with a palm resting, regardless of one-finger drawing mode. Turning palm rejection off treats large contacts as fingers.
- The PC computes a target frame interval from capture time and acknowledgement round-trip time. It uses the reciprocal of an exponential moving average of the work time and never exceeds the `--fps` upper limit (default 60). Frames slower than the target are sent without waiting, so actual fps is variable. Acknowledgement time is measured before the fps wait and does not include it.
- `--fps` default changed from 24 to 60. A saved GUI value that is still the old default 24 is raised to 60 once by 0.11.0. A value explicitly set to 24 in the current GUI is kept. The GUI label and `--stats` show fps, capture, and ACK times.
- On the reference machine (niri), grim capture alone had a p50 of about 38 ms (26 fps) at one time and about 65 ms (15 fps) at another. Even with a small ACK time, capture can limit fps. `--stats` reports the two separately. Lowering `--scale` does not necessarily make capture faster.
- Tests: 110. Added source regression coverage for the palm branch, ACK timing excluding fps waits, target fps calculation, migration of the old GUI default, and GUI command defaults.
- Built IPA and AppImage on GitHub Actions (macOS 15 Intel, Xcode 16.4; Linux runner) and attached them to Release v0.11.0. Verified that bundled PC files match the repository, and tested AppImage and `FOXPEN_REF=v0.11.0` curl installs in isolated home directories. Deployed to the ThinkPad and website.
- Compatibility: FOX1 / FOX2 / AUTH / P / K formats unchanged from 0.10.0. iPad app 0.10.0 with PC 0.11.0, and iPad app 0.11.0 with PC 0.10.0, still interoperate. Adaptive frame rate is a PC-side change.
- iPadOS 16 device validation for palm-with-finger gestures remains unconfirmed.

## 0.10.0 — 2026-12-29

**Support all iPads with iPadOS 16 or later, one-finger generic-stylus drawing, and fixed pressure.**

- iPad app 0.10.0 (build 16): lowered the minimum OS from iPadOS 17 to iPadOS 16, targeting every iPad that can run iPadOS 16 (iPhone excluded). Replaced iOS 17-only SwiftUI calls. Use the IPA if older Swift Playgrounds on iPadOS 16 cannot open the ZIP.
- Added `Draw with one finger` for generic styluses reported as finger touches and for drawing with a finger (default off). Apple Pencil always draws immediately. One-finger drawing waits about 80 ms and records movement during the wait. If a second finger arrives, the pending drawing is discarded and two-finger gestures take over. If the second finger arrives after drawing starts, a short line can remain.
- With palm rejection on and one-finger drawing mode, contacts classified as palms are ignored while Apple Pencil is not in use, so drawing and two-finger gestures continue. While Apple Pencil touches the screen, finger input stops. Turning palm rejection off treats large contacts as fingers.
- Added fixed pressure. Pens without force (Apple Pencil (USB-C) and generic styluses without pressure) send `Pressure for pens without force` (5–100%, default 50%). The fixed value bypasses the pressure curve; PC `--gamma` still applies. When force detection is unavailable or unstable, `Always use fixed pressure (ignore force)` can be enabled.
- The three new settings (one-finger drawing, fixed pressure, always fixed pressure) are saved in UserDefaults. Fixed pressure is validated and repaired at launch within 5–100%. `Reset pressure` restores the pressure curve, fixed pressure, and fixed-pressure mode to defaults. The pressure test notes fixed-pressure mode.
- Tests: 98. Added checks for minimum iPadOS 16 and `FoxPen.txt` synchronization. Built for iOS 16 on GitHub Actions (macOS 15, Xcode 16.4). iPadOS 16 device validation for generic stylus, one-finger drawing, palm rejection, and fixed pressure, plus validation across all iPad models, remains incomplete.
- Built IPA on macOS 15 Intel (Xcode 16.4) and AppImage on Linux, and attached them to Release v0.10.0. Verified IPA 0.10.0/build 16, MinimumOSVersion 16.0, and iPad-only.
- Compatibility: FOX1 / FOX2 / AUTH / P / K formats unchanged from 0.9.0. The 0.10.0 iPad app connects to PC 0.8.0 or later, and PC 0.10.0 does the same. One-finger drawing uses the same `P` lines. The PC side has no changes other than version display.
- Wi-Fi remains unimplemented. The protocol is plaintext TCP without authentication or encryption; it will not be extended to LAN until TLS, pairing, operation authentication, and device measurements are in place.

## 0.9.0 — 2026-12-29

**Added two-finger rotation, palm rejection, pressure adjustment, self-check, and self-repair.**

- iPad app 0.9.0 (build 15): added rotation to two-finger pinch and pan. Rotation affects only the iPad display; the PC screen and Krita canvas are unchanged. Apple Pencil coordinates are inverse-transformed before sending. Added a rotation slider and `Reset view` to the settings sheet.
- Two-finger rotation has a dead zone of about 0.03 radians (about 1.7°) so small finger movement does not shake the display. Rotation is stored in the -180° to 180° range.
- Added palm rejection. While Apple Pencil touches, or while a contact is classified as a palm, finger pinch, rotation, and taps are cancelled and only pen drawing is accepted. A palm is a contact with `UITouch.majorRadius` above the configured size (default 30 pt, adjustable from 18 to 60 pt). This is not a replacement for the OS palm rejection; if iPadOS does not deliver a large contact, the OS decides.
- Added a pressure curve with `Start force`, `Max force`, `Curve`, and `Strength` sliders and a graph. Defaults are linear from 0 to 1, matching previous output. PC `--gamma` still applies.
- Added the `Pressure test and auto-tune` screen. It records Apple Pencil force and can set the response range from observed minimum and maximum values. Auto-tuning requires at least 12 samples, an observed span of at least 8%, a low value of at most 70%, a high value of at least 10%, and a high value of at most 100%. The test is not sent to the PC.
- Added Diagnostics. It checks finite in-range settings, the pressure low/high gap, pressure-curve monotonicity, display-transform coordinate round trips, and the two-finger gesture anchor, showing each result separately.
- Settings are checked at launch and invalid values are repaired and saved. Repaired fields are shown on the settings sheet; there is also a manual re-check and repair action.
- Strengthened reconnection self-repair. The iPad moves to the next listener port when a port fails.
- Tests: 96. Added capture retry and output re-detection plus watcher session environment completion (including Xwayland socket exclusion). Built the IPA and AppImage and attached them to Release v0.9.0. Rotation, palm rejection, and pressure tests were not yet checked on iPad hardware.
- Compatibility: the 0.9.0 iPad app connects to PC 0.8.0 or later. Two-/three-finger tap K lines were added in 0.8.0, so a PC at 0.7.1 or earlier disconnects. Updating only the PC to 0.9.0 still allows video from older iPad apps.
- Wi-Fi remains unimplemented pending TLS, pairing, operation authentication, and hardware measurements.

## 0.8.0 — 2026-12-28

**Made the iPad a touch-enabled display tablet and expanded Linux support to X11 and major distributions.**

- iPad app 0.8.0 (build 14): added a draggable floating settings button at the bottom of the screen; tapping opens the settings sheet. Settings are saved in AppStorage.
- Two-finger pinch zoom and pan affect only the iPad display (1–5x). The PC screen is unchanged, and Apple Pencil coordinates are inverse-transformed before sending.
- Two-finger tap sends undo (`K undo` → Ctrl+Z) and three-finger tap sends redo (`K redo` → Ctrl+Shift+Z). Added a virtual keyboard to the PC to deliver these shortcuts to Krita and other apps. At this point taps required less than 0.7 seconds, movement of at most 8 points, and at most three fingers. They can be disabled in settings.
- Connecting only a 0.8.0 iPad app to an older PC still shows video, but tapping disconnects with a protocol error because the old PC cannot parse `K` lines. Update the PC to 0.8.0 or disable taps.
- PC Linux support expanded:
  - Wayland now supports sway in addition to niri and Hyprland; X11 uses maim. Unsupported Wayland sessions (GNOME / KDE Plasma) report a reason and stop.
  - Output discovery uses niri msg, hyprctl, swaymsg, or xrandr. The installer and GUI diagnostics know distribution-specific package names.
  - `foxpen_watch.py` collects Wayland/X11 session variables from the empty systemd environment.
- Added `install-deps.sh` (apt, dnf, pacman, zypper), `bootstrap.sh` (fetch and install with curl), and the AppImage installer (`scripts/build-appimage.sh` and `packaging/appimage/`).
- GitHub Actions builds the IPA on macOS and AppImage on Linux and attaches both to the same release.
- Tests: 88. Covers X11/sway discovery and capture commands, virtual keyboard, and curl/AppImage helper scripts.
- Wi-Fi remains unimplemented. The protocol is plaintext TCP without authentication or encryption; it will not be extended to LAN until TLS, pairing, operation authentication, and hardware measurements are in place.

## 0.7.1 — 2026-12-28

- The PC GUI still opens on USB connection but no longer starts the backend automatically. Press Start, then tap Connect on the iPad. Preparing permissions also does not start streaming.
- iPad app version 0.7.1 (build 13); functionality unchanged from 0.7.0 (build 12). Rebuilt the unsigned IPA from current sources and attached it to the release.
- Tests: 68. Added coverage that USB detection does not start the backend automatically.

## 0.7.0 — 2026-12-28

- Added single-action authentication: the full-screen iPad app shows a Connect button; only the tapped app returns `AUTH`, and the PC uses that connection.
- The PIN entry field is no longer needed for the new app. The old 0.6.0 app still returns `FOX1` and uses the six-digit code entered on the PC.
- The iPad app replaces a stale PC connection with the new one, so the listener does not remain occupied after a PC reboot.
- PC 0.7.0 keeps USB mirroring, mouse cursor, multi-listener selection, automatic reconnect, and GUI launch on USB.
- Fixed the type error in the authentication code in build 12; build 11 failed to compile and showed `Build failed` in Swift Playgrounds.
- GitHub Actions builds the unsigned IPA on a macOS runner and attaches it to the GitHub Release. Added the XcodeGen definition and iPad icon.
- Tests: 67. iPad app 0.7.0 (build 12).

## 0.6.0 — 2026-12-28

**Returned to USB mirroring only.** This release isolated and fixed the main causes of black screens and connection failures.

- Removed Wi-Fi (LAN), extended display, and output rotation. Removed the network, display, and rotation cards from the PC GUI and dropped `--transport`, `--host`, `--mode`, and `--rotation`. Listener-port discovery (49321–49330) remains.
- Included the PC mouse cursor in the mirrored image (`grim -c`). The grim diagnostic uses the same settings.
- Stopped using Swift Playgrounds App Preview on iPadOS 27: full-screen ▶ execution is now documented in README, GUI, site, and app. Full screen works.
- Restored iPad screen-sleep prevention. Without it the display turned off, `scenePhase` moved to background, the listener stopped, and the PC saw `Connection refused`.
- The iPad starts listening after displaying its screen, releases its listener and connection when backgrounded, and rebinds 49321–49330 when foregrounded.
- The PC checks all listeners on ports 49321–49330 and streams only to the listener matching the six-digit code shown on the iPad. If both App Preview and full screen listen, the visible code selects the right one. The PC window does not show the code and keeps discovering new listeners while waiting. No iPad app reinstall is needed.
- Automatic reconnection after a link failure, including a new six-digit code. The GUI starts with `--auto`.
- USB detection opens and raises the GUI with the code prompt. If the GUI is closed, `foxpen-watch.service` starts it.
- Kept SwiftUI composition because direct UIKit hosting in 0.5.1 crashed with an App Preview `AppPreviewHost` assertion.
- iPad app 0.6.0 (build 10), PC 0.6.0. Tests: 65.
- The 0.5 Wi-Fi, extended-display, and rotation history remains below but is unavailable in 0.6 and later.

## 0.5.5 — 2026-12-22

- Added a real grim capture probe to diagnostics, reporting whether one frame can be captured and how long it takes.
- GUI logs are stored at `~/.local/state/foxpen/gui.log` so they can be inspected over ssh.
- `systemd-inhibit` keeps the screen awake only while streaming. Without this, niri stopped drawing while asleep and grim returned nothing, which was the main cause of "nothing streams after pairing."

## 0.5.4 — 2026-12-22

- iPad tries ports 49321–49330 when 49321 is in use and shows the active port on screen.
- PC scans ten ports automatically; the GUI gained a listener-port setting.

## 0.5.3 — 2026-12-22

- Fixed `49321 in use (NWError 48 / EADDRINUSE)` on the iPad: one shared listener, retry every 0.6 seconds up to eight times, then show Retry.
- iPad releases its listener when leaving the foreground and rebinds when returning.
- PC stops leftovers of the same foxpen.py and inetcat before starting, to avoid blocking the iPad's single connection slot after a GUI crash.

## 0.5.2 — 2026-12-22

- Returned screen rendering to SwiftUI (`Image` and `Text`); only pen input uses a transparent UIView. Direct UIKit hosting in 0.5.1 also showed a black screen.
- Video is not rotated yet; PC `--rotation` is ignored.
- Moved Wi-Fi switching to the top-right button.
- Served the distribution ZIP with `no-store` to prevent stale-cache problems.

## 0.5.1 — 2026-12-22

- Attempted to fix the black iPad screen by replacing SwiftUI WindowGroup with a UIKit window and direct panel.
- Fit video to the screen and rotated only for 90°/270°; 0°/180° use no rotation or a 180° transform.
- The app shows its version at startup, making a stalled renderer distinguishable from an empty connection.

## 0.5 — 2026-12-22

- Added mirror and extended modes; extended mapping uses `niri msg --json outputs`.
- Added automatic rotation (iPad orientation) and fixed 0/90/180/270; fixed values are sent in a header.
- Added GUI controls for display mode and rotation.
- Tests: 64 (layout, extended-output selection, coordinate mapping, orientation header).

## 0.4 — 2026-12-22

- Added a Wi-Fi (LAN) route alongside USB.
- Added `--transport usb|wifi`, `--host`, and `--port` to `foxpen.py`. Wi-Fi connects directly with the same FOX1 procedure.
- Destinations are restricted to LAN and Tailscale ranges (`100.64/10`, ULA, link-local, `.local`).
- Stop shuts down the connection to wake `readline` before closing.
- Removed `appIcon: .placeholder(icon: .swift)` from `Package.swift` because older Playgrounds versions lacked `PlaceholderIcon.swift` and failed manifest evaluation.
- Added Wi-Fi switch and address display on the iPad; off opens a listener on 127.0.0.1 only.
- Tests: 62, including a TCP mock iPad round-trip.

## 0.3 — 2026-12-22

- Added the menu-launched GUI and installation into the user's home directory; no sudo.
- GUI supports Start/Stop, six-digit entry, environment diagnostics, probe switch, fps/capture/ACK display, and temporary ACL setup with pkexec.
- Added the Tailscale-only documentation site with Authelia 2FA.
- `FOXPEN_EVENTS=1` emits one-line JSON events for code, streaming, and stop reasons.
- Tests: 53 including Session integration.

## 0.2 — 2026-12-22

- Added niri support, `--output`, `--scale`, write deadlines, configurable ACK and capture timeouts, stop reasons, and exit codes 0/1/2.
- Ensures the pen is lifted on all exit paths including SIGTERM.
- Added `--check`, `--stats`, and `--quality`.
- `run.sh` does not touch permissions for `--probe` and `--check`, and removes only the ACL it added.
- Tests: 36.

## 0.1 — 2026-12-22

- Initial release: mirror display, six-digit code, JPEG transfer, virtual pen, probe, and four unit tests.
