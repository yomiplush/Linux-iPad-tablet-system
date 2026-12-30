# FoxPen USB Design

The reference device is an M2 iPad Pro 11-inch with Apple Pencil (2nd generation). The target is **every iPad that can run iPadOS 16 or later** (iPads limited to iPadOS 15 or earlier and iPhones are out of scope). The app supports the Apple Pencil (1st, 2nd, USB-C, and Pro) compatible with the user's iPad, plus generic styluses that iPadOS reports as finger touches. The Linux reference PC is a ThinkPad X13 Gen 1 (Ryzen 5 PRO 4650U, 1920x1080, niri output scale 1.25 giving logical 1536x864, tested with Omarchy's niri). One data-capable USB-C or Lightning cable mirrors one PC output to the iPad and sends pressure-sensitive pen input back to Krita. The PC side supports X11 and Wayland (niri, Hyprland, and sway). Installation is covered in [README.md](README.md).

**Version 0.12.0** is the English edition. The interface, PC tools, documentation, tests, CI, installer scripts, and website are in English. **The strict tap-priority gesture model, UIKit settings button, stable finger/palm classification, continued two-finger transforms after finger-count changes, and three-finger pan were validated on the maintainer's iPad during pre-release testing; the final 0.12.0 IPA was not installed for an additional device check.** Release v0.12.0 was built from commit `c48ac4a` by GitHub Actions run 52663995442: the unsigned IPA 0.12.0 build 22 and Linux AppImage were attached with SHA-256 files, and the ThinkPad and website were updated. The Linux suite has 113 passing tests. Earlier public builds (0.10.0 build 16 and 0.11.0 build 17) also succeeded for iOS 16 on GitHub Actions (macOS 15 / 15 Intel, Xcode 16.4) and were deployed to the ThinkPad and website. Current release and remaining device checks are in Section 6.

The 0.12.0 app keeps the earlier feature set: all iPads that can run iPadOS 16, one-finger generic-stylus drawing (about 80 ms delay when enabled), fixed pressure for pens without force, two-finger rotation, palm rejection, pressure-curve tuning, self-check and self-repair, two-finger tap undo, three-finger tap redo, and the draggable settings button. The PC supports X11 (maim) and niri / Hyprland / sway (grim), installs with curl or the AppImage, and adapts the frame rate from measured capture and USB acknowledgement times. Wi-Fi, extended display, and PC-side output rotation were prototyped in 0.5 and removed in 0.6. Rotation and all display transforms remain local to the iPad. Earlier touch, rotation, palm, iPadOS 16, generic-stylus, fixed-pressure, and palm-with-finger features were not all validated on iPad hardware; the remaining device checks are listed in Section 6.

## 1. Usage and scope

| Item | 0.12 specification |
|---|---|
| PC | A normal-user Linux desktop using Wayland (niri, Hyprland, or sway) or X11. GNOME / KDE Plasma Wayland are unsupported (an X11 session is allowed). One valid, non-rotated output by default; when two exist, choose one with `--output`. |
| iPad | iPadOS 16 or later on any supported iPad (iPhone excluded). Run **full screen with ▶ from Swift Playgrounds**, not App Preview. When the PC connects, tap **Connect** once on the iPad to authorize it. Supports two-finger zoom, rotation, and pan; two- and three-finger taps; one-finger generic-stylus drawing (when enabled); palm rejection; pressure tuning; fixed pressure; and finger gestures while a palm rests if Apple Pencil is away. |
| Pen | Apple Pencil (1st, 2nd, USB-C, or Pro) compatible with the iPad. Generic styluses and fingers draw through the **Draw with one finger** setting. Apple Pencil draws immediately. Apple Pencil (USB-C) has no force sensing and uses fixed pressure. |
| Video | Mirroring one output. grim on Wayland, maim on X11. Includes the PC mouse cursor. Preserves aspect ratio and never draws into letterbox margins. `--scale` works only on Wayland. Extended display was removed in 0.6. Zoom, rotation, and pan affect only the iPad display; the PC output is not rotated. |
| Frame rate | The PC adjusts from measured capture and acknowledgement times. `--fps` is an upper limit (default 60). Frames slower than the target are not delayed, so the actual rate is variable. A saved GUI value equal to the old default 24 is raised to 60 once. |
| Connection | One iPad over USB. No external server. Wi-Fi was removed in 0.6. |
| Out of scope for 0.12 | Wi-Fi, GNOME / KDE Plasma Wayland, virtual outputs, PC-side output rotation, hover, tilt, iPads limited to iPadOS 15 or earlier, and iPhone. |

The apps exchange video and input over USB. The iPad hosts the receiver app; the PC needs capture processing and a virtual pen. The PC pointer is included with `grim -c`.

Version 0.12.0 does not branch on iPad model names or A/M series processors. It uses the UIKit touch type (`.pencil` for Apple Pencil, `.direct` for most generic styluses and fingers) and whether force is available. The listener, rendering, and input code are shared across models. Adjust model-specific performance with `--fps`, `--quality`, and `--scale` on the PC.

Swift Playgrounds **App Preview** can show **Preview paused** or stay black on iPadOS 27 (a Swift Playgrounds defect). FoxPen therefore does not use App Preview as a run path; use **full-screen execution with ▶**. If the screen is black, first check whether you are looking at App Preview.

If an older Swift Playgrounds on iPadOS 16 cannot open the ZIP, use the sideload IPA. The `.swiftpm` minimum OS is iPadOS 16.0, and iOS 17-only SwiftUI calls were replaced with iPadOS 16-compatible equivalents.

Settings validation and repair, display-transform and pressure-curve self-checks, connection and capture retries, adaptive frame rate, and GUI setting migration are covered in Section 5.

## 2. Data flow

```mermaid
flowchart TD
    A["niri / Hyprland / sway / X11 output"] --> B["JPEG via grim / maim (with cursor)"]
    B --> C["foxpen.py (retry and re-detect output on capture failure)"]
    C -->|length and JPEG| D["inetcat and usbmuxd"]
    D --> E["Render on iPad (local zoom, rotation, pan)"]
    E -->|screen acknowledgement| D
    F["Apple Pencil / generic stylus / finger"] --> G["UIKit: position, force, contact radius, touch type"]
    G --> G2["Palm classification / one-finger hold / pressure curve or fixed pressure / inverse display transform"]
    G2 -->|P events| D
    P["Finger pinch / rotation / pan / taps"] --> Q["iPad-only zoom, rotation, pan / K undo, K redo"]
    Q -->|K events| D
    D -->|responses, pen and K input| C
    C --> H["evdev and uinput"]
    H --> I["Virtual pen and virtual keyboard"]
    I --> J["Krita / foreground application"]
```

| File | Responsibility |
|---|---|
| [run.sh](run.sh) | Load uinput when needed, temporarily add a per-user ACL, and remove only what it added on exit. |
| [foxpen.py](foxpen.py) | Output discovery on niri / Hyprland / sway / xrandr; USB connection; FOX1/FOX2 discovery across all listeners and AUTH selection; deadline-bounded JPEG upload from grim / maim; capture retries and output re-detection; pen and K receive thread; stop reasons; virtual pen and keyboard. `--check` tests the environment; `--stats` reports timings. |
| [FoxPen.swiftpm/FoxPen.swift](FoxPen.swiftpm/FoxPen.swift) | Device listener and automatic retry; JPEG decoding and length/dimension checks; local zoom, rotation, pan, and two-/three-finger taps; palm rejection and stable classification; one-finger generic-stylus drawing (80 ms hold, switching to two-finger gestures); pressure curve, fixed pressure, and pressure test; setting validation, repair, and self-check; pen inverse transform, coalescing, and sending; Connect button and AUTH response; settings sheet. |
| [FoxPen.swiftpm/Package.swift](FoxPen.swiftpm/Package.swift) | Swift Playgrounds app definition (minimum iPadOS 16.0, version 0.12.0 build 22). |
| [FoxPen.txt](FoxPen.txt) | Paste-ready fallback when the project cannot be opened. Must remain identical to the Swift source. |
| [test_foxpen.py](test_foxpen.py) | Pressure, invalid values, JPEG framing, write deadlines, stop reasons, release on disconnect, K shortcuts, sway / X11 discovery, grim / maim commands, capture retry and output re-detection. |
| [foxpen_gui.py](foxpen_gui.py) | GTK4 and libadwaita window. Opens and raises on USB detection but does not connect until Start. Start/stop, six-digit input for older apps, diagnostics, and permission setup. |
| [foxpen_ui.py](foxpen_ui.py) | GTK-independent parts: child process start/stop, event parsing, settings persistence, USB device detection, raising the niri window. |
| [foxpen_watch.py](foxpen_watch.py) | Watches iPad USB connections and starts the GUI when it is closed. Fills missing Wayland/X11 session variables from the desktop without mixing systems, and never uses an internal Xwayland socket as a Wayland display. |
| [install.sh](install.sh) | Per-user install: desktop entry, icon, python-evdev venv, and `foxpen-watch.service`. |
| [install-deps.sh](install-deps.sh) | Dependency checks for apt / dnf / pacman / zypper, print install commands, or install with sudo. |
| [bootstrap.sh](bootstrap.sh) | Fetch a repository tag or branch with curl, check dependencies, run `install.sh`, and verify display capture. |
| [scripts/build-appimage.sh](scripts/build-appimage.sh) | Build the AppImage installer locally. |
| [packaging/appimage/](packaging/appimage/) | AppImage `AppRun`, desktop entry, and installer files. |
| [test_packaging.py](test_packaging.py) | Verify curl bootstrap, distribution packages, and AppRun arguments without modifying the host. |
| [.github/workflows/ipa.yml](.github/workflows/ipa.yml) | Build an unsigned IPA on a GitHub Actions macOS runner and an AppImage on Linux, then attach them to a manual or tag-triggered release. |
| [project.yml](project.yml) | XcodeGen spec to build the Swift Playgrounds source as a normal iOS app. |
| [Resources/Assets.xcassets](Resources/Assets.xcassets) | Sideload app icon and accent color. |
| [share/foxpen.svg](share/foxpen.svg) | Application icon. |
| [site/](site/) | Usage page (Tailscale only, Authelia 2FA). `site/apply.sh` applies nginx, Authelia, and DNS configuration. |
| [test_ui.py](test_ui.py) | Settings, arguments, events, and child process start/stop. |
| [test_integration.py](test_integration.py) | Fake niri / grim / idevice_id / inetcat exercise `run()`: AUTH and code matching, uploads, stop reasons, exit codes, and pipe cleanup. |
| [test_watch.py](test_watch.py) | Session environment completion: preserve existing values, prefer Wayland, do not mix X11, and fill an empty environment. |

## 3. Connection and protocol: FOX1 / FOX2 / AUTH / K

1. The iPad listens on IPv4 loopback TCP ports 49321-49330, skipping occupied ports. Since 0.8.0 a new incoming connection replaces an existing one (preventing a stale listener after a PC restart). If binding fails it tries the next port; if all fail it retries automatically, doubling the interval from 2 seconds up to 30 seconds. Since 0.9.0 it validates frame length and image dimensions, and on invalid data keeps the listener while reconnecting only the session.
2. If `WAYLAND_DISPLAY` is set, the PC tries `niri msg --json outputs`, `hyprctl -j monitors`, and `swaymsg -t get_outputs -r` in order; otherwise it uses `xrandr --query`. If no capture method is available in a recognized Wayland session, it prints the reason and exits. It counts devices with `idevice_id -l`. The GUI launches this logic as a foxpen.py child only after the user presses Start and reads the code and stop reason from `FOXPEN_EVENTS=1` JSON. Rotation comes from each compositor's output data or can be set with `--output`. Normal mode creates the virtual pen and virtual keyboard; probe mode suppresses the virtual pen. If the virtual keyboard cannot be created, video and pen continue with a warning, and two-/three-finger taps are disabled.
3. After Start, the PC opens **every** iPad listener on ports 49321-49330 via `inetcat -u UDID <port>` and collects each FOX1/FOX2 code. Since 0.8.0, tapping **Connect** on the iPad returns `AUTH <code>`, and the PC keeps only that connection. With the old 0.6.0 app, the user enters the FOX1 code into the PC window. The PC window never shows a code. While waiting, the PC keeps checking unused ports and adds a full-screen listener that appears later. The transport is USB only.
4. The iPad generates a random six-digit code per connection. Since 0.8.0 it does not display the code; it shows **The PC is connected** and a **Connect** button. The PC waits up to one second for FOX1/FOX2 from each listener. It selects a connection that returned AUTH or, for an older app, whose code matches the user input, and starts video.
5. The PC sends the first frame. Each later frame is captured after the previous `OK` acknowledgement. Acknowledgement time is measured from immediately after the send and excludes the fps wait. The target fps comes from measured capture and acknowledgement times (exponential moving averages) and does not exceed `--fps` (default 60). If a frame's work is shorter than the target interval, it waits; if longer, it continues without waiting. A failed capture retries after 0.15 seconds up to two additional times, re-detecting output and resolution on the first failure. If capture still fails, the run stops with `capture`. Input reception continues while waiting for video acknowledgement. Each frame write has a 2-second deadline and each acknowledgement a 4-second deadline; both are configurable.
6. Ctrl+C, SIGTERM, EOF, invalid data, and acknowledgement timeouts stop the run. It reports one stop reason and distinguishes exit code 0 (normal), 1 (environment), and 2 (link). The receive path lifts the pen at its last coordinate and closes the virtual devices on every exit.
7. The GUI opens and comes to the front when an iPad USB connection is detected, but does not launch foxpen.py or connect until Start is pressed. After Start it runs in `--auto` mode: it waits when no listener exists and searches again after EOF, inetcat exit, or an acknowledgement/write timeout. Tap Connect again on the new app, or enter the new six-digit code for the old app. If the GUI is closed, `foxpen-watch.service` detects USB and starts it. The watcher preserves existing environment variables and fills missing Wayland/X11 session variables from the running desktop; it never treats an internal Xwayland socket as a Wayland display.
8. By default, finger contacts do not produce P lines. Pinch, rotation, and pan change only the iPad display; Apple Pencil P lines are inverse-transformed into image coordinates. With palm rejection on, finger input is cancelled while Apple Pencil is touching. With Apple Pencil away, palm-classified contacts are ignored and two-finger zoom, rotation, and pan and two-/three-finger taps continue with a palm resting, regardless of one-finger drawing mode. In one-finger drawing mode, a non-Pencil single contact is held for about 80 ms, with movement recorded. A second finger discards the hold and enters two-finger gestures; after 80 ms the held points are sent as P lines. A second finger arriving after stroking begins lifts the one-finger stroke and switches to two-finger gestures. Apple Pencil always sends immediately. Two-finger tap sends `K undo` and three-finger tap sends `K redo` (since 0.8.0); the PC presses and releases Ctrl+Z or Ctrl+Shift+Z with the virtual keyboard. This has no effect unless the target application is in front. Taps reject more than the allowed maximum finger count, duration of 0.7 seconds or more, and movement that crosses the gesture threshold. See Section 4 for 0.12.0 details.
9. Saved settings are checked at launch for finiteness, ranges, pressure minimum/maximum gap, and fixed-pressure range; invalid values are repaired and saved. Self-check verifies settings, pressure-curve monotonicity, coordinate round trips, and the two-finger gesture anchor. Connection/capture retry, session environment completion, adaptive frame rate, and GUI setting migration are covered in Section 5.

An iPad app from 0.8.0 or later with a PC from 0.7.1 or earlier still shows video, but the PC cannot parse K lines from taps and disconnects with `packet`. Update the PC to 0.8.0 or later, or disable tap gestures on the iPad. iPad apps from 0.7.1 or earlier do not send K lines, so a newer PC is compatible with them. Version 0.12.0 does not change FOX1/FOX2/AUTH/P/K formats, so a PC from 0.8.0 or later works. Rotation, palm rejection, one-finger drawing, and fixed pressure are implemented inside the iPad and still appear in P pressure or contact fields. Adaptive frame rate is PC-only.

| Direction | Format | Meaning |
|---|---|---|
| iPad to PC | `FOX1 123456\n` | Old 0.6.0 app. Six digits change per connection. |
| iPad to PC | `FOX2 123456\n` | App from 0.8.0 onward. Waits for the matching AUTH. |
| iPad to PC | `AUTH 123456\n` | Connect button tap. Returned only by the matching FOX2 listener. |
| PC to iPad | 4-byte unsigned integer followed by JPEG body | Big-endian. Top 8 bits are 0 (unused in 0.6); low 24 bits are the body length. Maximum 16,000,000 bytes. |
| iPad to PC | `OK\n` | After the UIImage is set, not when display scanout has finished. |
| iPad to PC | `P 0.5 0.5 0.25 1\n` | Normalized x, y, pressure (after the iPad pressure curve or fixed pressure), and contact flag. LF-terminated. Apple Pencil and one-finger drawing use the same format. |
| iPad to PC | `K undo\n` | Two-finger tap, added in 0.8.0. The PC sends Ctrl+Z. |
| iPad to PC | `K redo\n` | Three-finger tap, added in 0.8.0. The PC sends Ctrl+Shift+Z. |

TCP read boundaries do not match frame boundaries. The iPad tracks the header and remaining body bytes separately. The PC reads input up to 160 bytes per line and rejects non-finite values, out-of-range coordinates, and invalid contact flags. K accepts only `undo` and `redo`; tests cover unknown actions and an environment without a virtual keyboard.

## 4. Display and pen mapping

Version 0.12.0 targets every iPad that can run iPadOS 16. It has no model or processor branches. It uses UIKit touch types: Apple Pencil (1st/2nd/USB-C/Pro) arrives as `.pencil`, and generic styluses usually arrive as `.direct`. The screen, listener, and coordinate code is shared across models. iPhone is out of scope.

| UIKit input | Condition to start drawing | Pressure |
|---|---|---|
| `.pencil` (Apple Pencil) | Immediately on touch down, regardless of settings. | `force / maximumPossibleForce` through the curve, or fixed pressure when force is unavailable. |
| `.direct` (generic stylus, finger) | When **Draw with one finger** is on. A single contact waits about 80 ms; a second finger switches to two-finger gestures. Off: no drawing. | Through the curve when force is available, otherwise fixed pressure. **Always use fixed pressure** forces fixed pressure. |

One-finger drawing adds no protocol messages; it uses the existing P and K lines. Waiting, held samples, and palm handling are all local to the iPad.

Let the PC image size be W,H and the iPad render viewport be w,h. Coordinates use UIKit points with the origin at the top left. The fit scale is `k = min(w/W, h/H)`, giving base dimensions `fw = W*k, fh = H*k`. The local display has zoom `s` (1-5), rotation `θ` (normalized to -π..π, clockwise positive), and pan `(dx,dy)`. With `R(θ) = [[cosθ, -sinθ], [sinθ, cosθ]]`, normalized image coordinate `(u,v)` renders at:

```text
p = (w/2, h/2) + (dx, dy) + R(θ) * (s * ((u - 0.5) * fw, (v - 0.5) * fh))
```

The pen inverse transform and PC values are:

```text
qx = touchX - w/2 - dx
qy = touchY - h/2 - dy
bx, by = R(-θ) * (qx, qy) / s
u = bx / fw + 0.5
v = by / fh + 0.5
if fixedPressureOnly or maximumPossibleForce <= 0:
    p_disp = clamp(pressureFallback, 0, 1)
else:
    raw = clamp(force / maximumPossibleForce, 0, 1)
    t = clamp((raw - low) / (high - low), 0, 1)
    p_disp = clamp(t^gamma * strength, 0, 1)
ABS_X = round(32767 * u)
ABS_Y = round(32767 * v)
ABS_PRESSURE = down ? max(1, round(4095 * p_disp^pc_gamma)) : 0
```

- Do not draw when `u` or `v` is outside 0-1. Ignore touches that start in the letterbox margins and lift at the previous position if a stroke leaves the image. Start again by putting the pen down. Always inverse-transform touch coordinates with the current display transform.
- Normalize rotation beyond ±π. The y-down coordinate system treats clockwise as positive, matching SwiftUI `rotationEffect`. Rotation, zoom, and pan affect only the iPad display, not the PC screen or the Krita canvas.
- Example: fitting 1920x1080 into 1200x900 gives 1200x675 with 112.5 px top and bottom margins. At rotation 0, the center touch maps to virtual pen (16384,16384).
- Let a two-finger gesture start at `(s0, θ0, pan0)`, with starting and current finger midpoints `m0, m1`, finger distances `d0, d1`, and angle change `φ`. Set `s = clamp(s0 * max(1,d1) / max(1,d0), 1, 5)`. Subtract the 0.07 rad (about 4°) dead zone from `φ`, preserving sign, and add the effective angle to `θ0`. Rotation is disabled when the starting finger distance is 12 points or less.
- Keep the image point under the starting midpoint under the current midpoint through zoom and rotation. Compute `offset = m0 - (w/2,h/2) - pan0`, rotate it by `R(-θ0)`, divide by `s0`, apply the current scale and rotation, then set the new pan to `m1 - (w/2,h/2) - the rotated point`.
- **Strict tap priority.** A display transform is not applied at all until recognized. For two fingers, recognition requires at least one of: either finger moving more than 8 points, midpoint moving more than 8 points, finger distance changing more than 8 points, or (when rotation is enabled and the fingers started more than 12 points apart) rotation exceeding 0.07 rad. For three fingers, recognition requires the centroid moving more than 8 points. These thresholds are combined with OR. Crossing any one marks the sequence as a gesture (`gestureMoved = true`) permanently, so it cannot become a tap. A three-finger tap also requires that the centroid stayed within 8 points; movement of individual fingers beyond 8 points also invalidates the tap.
- A recognized two-finger gesture applies zoom, rotation, and pan from its starting basis. A recognized three-finger gesture applies pan only, when **Three-finger pan** is on. If the number of fingers changes, a new basis is established for the current fingers. When two fingers remain and two-finger transforms are enabled, the transform can continue; taps are separate and require the maximum finger count to have been exactly 2 (undo) or 3 (redo). The maximum is tracked from touch-down and deliberate movement still disqualifies a tap. Four or more fingers, or a long press, are never a tap.
- Two-finger tap sends `K undo` and three-finger tap sends `K redo`. A tap requires the sequence to end in less than 0.7 seconds, movement thresholds not to be crossed, and the maximum finger count to be exactly 2 or 3. A four-finger or long-press sequence never taps. The settings sheet can disable two-finger transforms, three-finger pan, undo, and redo independently. In one-finger drawing mode, a second finger placed before drawing starts switches to a two-finger gesture; once drawing has started, the stroke takes priority.
- Taps send undo/redo through the PC virtual keyboard. The target window must be in front. K processing is disabled when the keyboard device could not be created.
- The pan is clamped so the rotated image bounding box does not leave the viewport. With `fw*s*|cosθ| + fh*s*|sinθ|` for width, `fw*s*|sinθ| + fh*s*|cosθ|` for height, `limitX = max(0,(boxW - w)/2)` and `limitY = max(0,(boxH - h)/2)`, clamp pan within limits. Rotation is normalized to -π..π.
- With palm rejection on, classify a contact as a palm when its `majorRadius` exceeds the configured distance (default 30 pt, adjustable 18-60 pt). To avoid blocking all two- and three-finger gestures on large fingertips, classification also compares relative sizes: when every active contact exceeds the configured size, contacts larger than `max(configured size, smallest radius * 1.35)` are palms; otherwise any contact above the configured size is a palm. A single new contact above the configured size is a palm. Once a contact has been accepted as a finger, it does not become a palm mid-gesture. When Apple Pencil touches, finger gestures are cancelled and new finger transforms are suppressed. When Apple Pencil is away, palm-classified contacts are removed from finger tracking and ignored; two-finger zoom, rotation, and pan and taps continue with a palm resting, regardless of one-finger drawing mode. If the first finger was provisionally classified as a palm but the full contact set shows it is a usable finger, it is rescued as a finger. Palm detection is a contact-radius heuristic and does not replace iPadOS system palm rejection or detect hover.
- In one-finger drawing mode, hold a non-Pencil single contact for about 80 ms. Record `touchesMoved` positions during the hold. If a second non-palm finger arrives, discard the candidate and samples and enter two-finger handling. After 80 ms, send the held samples as P and continue the stroke. If a second finger arrives after drawing has begun, lift the one-finger stroke and switch to two-finger handling, which can leave a short line after the delayed second finger touches down. Apple Pencil draws immediately regardless of this setting.
- The iPad pressure curve uses `low` (0-0.7, default 0), `high` (0.1-1.0, default 1, at least `low + 0.08`), `gamma` (0.3-3.0, default 1), and `strength` (0.25-1.0, default 1). Below `low` output is 0; at or above `high` it is `strength`. The PC `--gamma` defaults to 1.0 and accepts 0.2-4.0. Changing both yields `p_disp^pc_gamma`.
- The pressure test records the same `force / maximumPossibleForce` on a dedicated pad and shows minimum, maximum, and sample count. Contacts with maximal possible force 0 are not recorded. With at least 12 samples, a minimum at most 0.7, a maximum at least 0.1 and at most 1.0, and a span of at least 0.08, the observed minimum and maximum can be applied to `low` and `high`. The test screen does not send P. In fixed-pressure mode, the screen notes that test values are not used for drawing.
- Fixed pressure uses `pressureFallback` (5%-100%, default 50%) and `fixedPressureOnly` (default false). When maximal force is unavailable, or `fixedPressureOnly` is on, `p_disp = pressureFallback` without applying the iPad curve. PC `--gamma` still applies. Even when maximal force is nonzero, enable `fixedPressureOnly` for a pen whose force is near zero or unstable. If the curve maps to zero, PC output while touching still has a minimum of 1.
- PC `--gamma` defaults to 1.0 with a 0.2-4.0 range. To thicken light strokes, try 0.7. To evaluate iPad gamma separately, return PC gamma to 1.0.
- Synchronize BTN_TOUCH, BTN_TOOL_PEN, ABS_X/Y, and ABS_PRESSURE as one event group. Contact and proximity toggle together; hover needs a separate state.
- X11 (maim) ignores `--scale` and captures at native size. Wayland (grim) applies `--scale`. In both cases the iPad normalizes using the received image dimensions, so P mapping does not change.
- The settings button is a UIKit child of the input view, not a SwiftUI gesture target, so it cannot consume direct finger touches meant for gestures. A missed Apple Pencil end is cleared on the next touch. These changes are part of the 0.12.0 fix for finger input being blocked.

## 5. Error handling and permissions

FoxPen is intended for personal use between trusted devices. Since 0.8.0, FOX2 passes a per-connection code to the PC, and only the connection where the user taps Connect on the iPad returns AUTH. The old FOX1 app requires code entry on the PC. Both use the same transport. There is no mutual authentication and no custom encryption. The iPad listener binds only IPv4 loopback and is not exposed to LAN. The whole screen is sent, so close notifications and credentials first. The app does not save images to files. Version 0.12.0's rotation, palm rejection, one-finger drawing, and fixed pressure stay inside the iPad, and adaptive frame rate is PC-only. No new network path or image storage is added.

Wi-Fi is not implemented in 0.12.0. The current video, input, and K protocol is plaintext TCP; exposing it to LAN without authentication and encryption would let a third party on the same network read screen and input or inject a fake connection. Adding Wi-Fi requires TLS encryption, device pairing and operation authentication, a listener that rejects unauthenticated connections, and real-device bandwidth and latency measurements. These are not present, so Wi-Fi remains out of scope.

In normal mode, other processes of the same user can temporarily use `/dev/uinput`. The Python backend refuses to run as root. After a forced exit or a failed sudo re-authentication, check added ACL entries with `getfacl /dev/uinput`. Never remove all pre-existing ACLs.

The virtual keyboard only creates KEY_LEFTCTRL, KEY_LEFTSHIFT, and KEY_Z, and accepted K actions are limited to undo and redo. It is not a path for injecting arbitrary key sequences from the iPad. If the virtual keyboard cannot be created, K lines are not executed and video and pen continue.

### Version 0.12.0 self-check and self-repair

- **Settings.** At launch, validate UserDefaults for finiteness, button position and opacity, palm size, the four pressure fields, fixed pressure (5%-100%), and the gap between pressure low and high (at least 0.08). Also persist the booleans for one-finger drawing and always-fixed-pressure. Invalid values are reset to defaults or range limits and saved; the settings sheet shows which fields were repaired. **Check and repair settings** re-runs this.
- **Finger input.** The settings button lives in the UIKit view. Finger/palm classification uses absolute and relative contact sizes and keeps established classifications stable. A contact accepted as a finger is not reclassified as a palm mid-gesture; a first contact incorrectly classified as a palm can be rescued when the full set shows it is usable. Missed Apple Pencil ends are cleared on the next touch. Connection changes and background transitions cancel pending candidate strokes and active transforms.
- **Tap priority.** No display transform is applied until the 8-point movement, 8-point distance/midpoint, 8-point centroid, or 0.07 rad rotation threshold is crossed. The sequence records `gestureMoved` as soon as any threshold is crossed. Tap actions occur only when the sequence stayed below all thresholds, lasted less than 0.7 seconds, and had a maximum of 2 or 3 fingers.
- **Frame rate.** The PC computes target fps from exponential moving averages of successful capture and acknowledgement times and stays within `--fps` (default 60). A slower frame is not delayed. The GUI config has `config_version`; the old default 24 migrates once to 60. Explicit values and an explicitly saved 24 remain.
- **Runtime self-check.** The settings sheet reports settings re-validation, pressure-curve validation, and display-transform validation separately. Pressure validates finiteness, range, and monotonicity over 101 points from 0 to 1. Display transform validates coordinate round trips at four points within 1e-5, rejects an out-of-range point, and validates the two-finger anchor, zoom, and rotation (including the dead zone).
- **Connection.** On binding failure the listener moves to the next port; if all fail it retries with intervals doubling from 2 to 30 seconds. It re-binds when returning to foreground. Received images are validated for declared length (1-16,000,000 bytes) and dimensions; invalid data keeps the listener and reconnects only the session. On a connection change, `interactionSerial` advances and clears PenView touch tracking, one-finger candidate/samples held during the 80 ms delay, and active strokes.
- **Capture.** The PC waits 0.15 seconds and retries capture up to twice, re-detecting output and resolution on the first failure. If retries fail it stops with `capture`. If re-detection changes output dimensions, subsequent P transforms use the new dimensions.
- **Session environment.** The watcher prefers existing values and fills only missing keys from desktop candidates. It selects Wayland when a Wayland hint exists (`WAYLAND_DISPLAY`, `NIRI_SOCKET`, `HYPRLAND_INSTANCE_SIGNATURE`, `SWAYSOCK`) or `XDG_SESSION_TYPE=wayland`; otherwise it selects X11 when `DISPLAY` exists. When selecting Wayland it excludes Xwayland's internal sockets (`xwls-*`) and fills only Wayland and shared keys. When selecting X11 it fills only DISPLAY/XAUTHORITY and shared keys, never mixing in Wayland keys.
- **Limits.** Capture retry, listener retry, and settings repair handle transient failures or corrupt values locally. A physical USB unplug, authentication failure, app crash, or unsupported compositor is not auto-repaired; the app reports a stop reason or error and waits for the user. Swift self-check runs when the settings sheet opens, not continuously during drawing. The 80 ms one-finger hold is a fixed delay to favor two-finger gestures, not self-repair. Adaptive fps follows measured capture and acknowledgement and never exceeds `--fps`; it does not automatically lower resolution or quality when capture is slow.
- Regression coverage includes capture retry and session environment completion, target fps calculation, independent acknowledgment timing, GUI setting migration, palm-branch source checks, strict tap-priority source checks, and the absence of the old maximum-finger-count requirement for continuing two-finger transforms. Swift settings repair and self-check are in-app and are included in the device checks in Section 6.

| Symptom | Check |
|---|---|
| No device or multiple devices | Check the cable, trust setting, usbmuxd, and connected device count. |
| Connect button / code does not appear | Check that Start was pressed in the PC GUI and that the iPad is running full screen with ▶, not App Preview. App 0.8.0 or later shows Connect; 0.6.0 shows a code. Check the inetcat 49321 response, close diagnostic connections, and retry. |
| Black iPad | In App Preview this is the iPadOS 27 Swift Playgrounds defect. Run full screen with ▶. If it is still black, check the version and restart. |
| Video stops | Check the exit code and stop reason. `capture` is capture failure (grim / maim, 3-second timeout, up to two retries); `write` is a 2-second send blockage; `ack` is no acknowledgement within 4 seconds; `peer` is inetcat exit. Use `--stats` to separate capture and acknowledgement times. |
| Low or variable frame rate | `--fps` is an upper limit (default 60); actual fps is automatic from capture and acknowledgement. Use `--stats` (or the live GUI display). If capture takes tens of milliseconds, grim / maim is the limit. On this machine grim capture alone had p50 about 38 ms (26 fps) at one point and 65 ms (15 fps) at another. Lowering `--scale` may not speed capture. Set `--fps` if you need a stable cap. |
| Wayland reports an unsupported session | It is a GNOME / KDE Plasma or other unsupported Wayland session. Choose X11 at login or use niri / Hyprland / sway. |
| Two-/three-finger undo or redo does nothing | Check that the connection is active, the PC is 0.8.0 or later, the target app (for example Krita) is in front, taps are enabled on the iPad, and Apple Pencil is not touching. An old PC disconnects on K lines. |
| Two-finger rotation does not start | Check iPad app 0.12.0, active video, that two-finger zoom, rotation, and pan is on, that the fingers are more than 12 points apart, and that Apple Pencil is not touching. Rotation affects only the iPad display. Rotation requires more than 4° of angular change before it starts. |
| Palm rejection or finger gestures do not work | Check **Ignore palms** and **Palm detection size**. While Apple Pencil is touching, finger input stops by design. With Apple Pencil away, 0.12.0 ignores palm-classified contacts and keeps finger gestures working regardless of one-finger mode. When palm rejection is off, large contacts are treated as fingers. iPadOS system palm rejection also applies; contacts it never delivers cannot be classified here. |
| Generic stylus or finger does not draw | Turn on **Draw with one finger** under generic stylus. Apple Pencil draws regardless. One-finger drawing starts after about 80 ms, so placing a second finger late can leave a short line. Turn on palm rejection when resting a palm. |
| Older Swift Playgrounds on iPadOS 16 cannot open the ZIP | Use the sideload IPA. To open the ZIP, move it into "On My iPad" in Files and extract it there. |
| Slow video or drawing on an older iPad | Lower PC `--fps`, `--quality`, and `--scale` (Wayland only). Use display zoom 1 on the iPad, and no PC output rotation or scaling. |
| probe pressure is constant, or lines are stiff/weak | Check the pen model (Apple Pencil (USB-C) has no pressure) and UIKit force / maximum. Check fixed-pressure settings for pens without force and always-fixed-pressure. Use **Pressure test and auto-tune** on the iPad, or tune the pressure curve and strength manually, and return PC `--gamma` to 1.0. |
| probe works but Krita receives nothing | Check `sudo libinput list-devices` for FoxPen USB Tablet, Krita's tablet tester, and whether Krita was started under Wayland. |
| Settings were repaired or a diagnostic fails | Check each item in **Diagnostics** and press **Check and repair settings** to re-run. If the pressure curve or display transform still fails, reset pressure and reset view, then check again. Restart the app if it persists. |
| Pen position is offset | Reset view on the iPad and record output count, PC rotation, and scaling. Restart after changing the output layout. Check `niri msg --json outputs` and `--output`. If iPad rotation, zoom, or pan is active, reset view and retest. |

## 6. Verification plan

Every iPad that can run iPadOS 16 is supported. There are no model-name branches, but device checks should cover Apple Pencil 1st generation (Lightning), 2nd generation / Pro (USB-C), Apple Pencil (USB-C), generic stylus, and finger input on at least one representative device per path. Keep models you cannot test marked unconfirmed.

Start with `--check` from the [installation instructions](README.md), then use probe. Use a blank test canvas and record results in this table.

| ID | Operation | Pass condition | Status |
|---|---|---|---|
| U1 | `python3 -B -m unittest -v` | 113 tests pass (fake commands and fake iPad integration, GUI not auto-starting on USB detection, capture retry and output re-detection, watcher session environment and Xwayland socket exclusion, packaging, iPadOS 16 minimum and FoxPen.txt synchronization, palm-branch source regression, strict tap-priority source checks, adaptive fps, GUI setting migration, and GUI command defaults, among others) | Pass (Linux suite, 2026-12-30) |
| U2 | `bash -n run.sh install.sh install-deps.sh bootstrap.sh scripts/build-appimage.sh packaging/appimage/AppRun` and `cmp FoxPen.swiftpm/FoxPen.swift FoxPen.txt` | All exit 0 | Pass (2026-12-30) |
| U3 | `bash run.sh --check` | Dependencies and output all OK. `/dev/uinput` may be NG before probe. | Pass with the installed venv Python on 2026-12-30 (`PYTHON=~/.local/share/foxpen/venv/bin/python`; all checks OK including capture and one USB device). Plain `run.sh --check` used system Python 3.14, which lacks python-evdev. |
| U4 | Launch FoxPen USB from the menu, press Start, then tap Connect on the iPad (or enter six digits for the old app) | Window opens, connection is selected, streaming starts, and Stop shows a reason | Unconfirmed on this release |
| U5 | On iPadOS 27, even if App Preview is black, press ▶ full screen and start the listener | Full screen shows waiting for USB and the PC can connect | Unconfirmed on this release |
| U6 | Start from the GUI, then tap Connect on the iPad | Video arrives and a stop reason is reported | Unconfirmed on this release |
| U7 | With both App Preview and full screen listening, tap Connect on full screen | Only the visible full-screen listener streams. The PC shows no code | Unconfirmed on this release |
| U8 | Connect the iPad over USB | GUI opens and comes forward but does not connect until Start; after Start, tapping Connect starts streaming | Unconfirmed on this release |
| U9 | Run the GitHub Actions release build and inspect the GitHub Release | Xcode IPA and Linux AppImage builds succeed, and the release has the unsigned IPA, AppImage, and both SHA-256 files | Pass on 2026-12-30, GitHub Actions run 52663995442 (IPA 0.12.0/build 22 and AppImage built; MinimumOSVersion 16.0, iPad-only, unsigned; four release assets; SHA-256 files verified; bundled PC files match the repository) |
| U10 | Sideload the release IPA on an iPad and launch FoxPen | FoxPen appears without Swift Playgrounds | Unconfirmed on this release |
| U11 | Run the curl bootstrap in an isolated HOME | Fetch, dependency check, install.sh, desktop entry, and user service are created | Pass for `FOXPEN_REF=v0.12.0` on 2026-12-30 in an isolated HOME (host-tool stand-ins; desktop entry, service, and PC files matched the repository) |
| U12 | Run the release AppImage for dependency check and installation | `--check` works and files install into the user's home. Missing dependencies are explained with commands | Pass for v0.12.0 on 2026-12-30 in an isolated HOME (`--help`, `--print-deps`, `--check`, and installation exit 0; desktop entry, service, PC files, and icon matched; host-tool stand-ins) |
| U13 | Discover an X11 output and capture a JPEG with maim | xrandr output and maim JPEG are obtained | Pass with Xvfb and maim 5.7.4; a real X11 desktop remains unconfirmed |
| U14 | With Krita in front, two-finger tap | Previous action is undone (Ctrl+Z) | Unconfirmed |
| U15 | With Krita in front, three-finger tap | Undone action is redone (Ctrl+Shift+Z) | Unconfirmed |
| U16 | Pinch to 2x, pan with two fingers, then draw with Apple Pencil | Only the iPad display changes and the PC receives the same image coordinates | Unconfirmed |
| U17 | Run the new `foxpen.py --check` in the real niri session with the watcher's environment | Screen capture and python-evdev succeed | Pass for 0.12.0 on 2026-12-30 with watcher environment completion (WAYLAND_DISPLAY=wayland-1, NIRI_SOCKET, eDP-1 1536x864, grim 128 KB, python-evdev, one USB device, exit 0) |
| U18 | Rotate the view right and left with two fingers, then draw in the center and corners | Only the iPad rotates; the PC screen does not. PC coordinates match the rotated view, and Reset view restores it | Unconfirmed |
| U19 | Keep Apple Pencil touching while resting a palm and moving fingers / two-finger tapping | Only pen drawing continues; finger pinch, rotation, and taps do not occur. Turning palm rejection off restores finger input | Unconfirmed |
| U20 | In Pressure test and auto-tune, move light to heavy, auto-tune, then draw with a pressure brush | Observed range appears, auto-tune succeeds with at least 12 samples and 8% span, graph and PC stroke width change, and Reset pressure restores defaults | Unconfirmed |
| U21 | Open Diagnostics, inspect settings, pressure curve, and display transform, and run re-check and repair | Three items appear and pass when healthy, re-check works after reset, and repair works | Unconfirmed |
| U22 | Build 0.12.0 in GitHub Actions and inspect the release IPA Info.plist | `CFBundleShortVersionString=0.12.0`, `CFBundleVersion=22`, `MinimumOSVersion=16.0`, `UIDeviceFamily=[2]`, and no `_CodeSignature` | Pass on 2026-12-30 (release IPA; English labels found in the compiled app) |
| U23 | With each compatible Apple Pencil on iPadOS 16, draw with one-finger mode on and off | Apple Pencil draws immediately; pressure-capable models vary force; USB-C uses fixed pressure; Apple Pencil behavior does not change with one-finger mode | Unconfirmed |
| U24 | With a generic stylus and a finger, enable one-finger drawing and draw. Try a quick and a slow second finger | On: drawing works. Off: fingers do not draw. A quick second finger cancels the candidate and enters two-finger gestures. After drawing begins, the second finger leaves a short line and then two-finger gestures take over | Unconfirmed |
| U25 | Rest a palm while drawing with a generic stylus and while using two-finger zoom, rotation, and tap. Compare palm rejection on and off | On: palm contacts are ignored and drawing/finger gestures continue. Off: large contacts are fingers. With Apple Pencil touching and palm rejection on, finger input stops | Unconfirmed |
| U26 | Compare fixed pressure with Apple Pencil (USB-C) or a force-less pen and Apple Pencil 2nd generation; toggle always-fixed-pressure | Force-less pens use the fixed value and Apple Pencil 2nd generation uses the curve; always-fixed affects both; the setting survives restart; PC `--gamma` affects fixed pressure | Unconfirmed |
| U27 | Lift Apple Pencil, rest a palm, and try two-finger zoom/rotation/pan and two-/three-finger taps in default and one-finger modes. Repeat with Apple Pencil touching | With Apple Pencil away, all finger gestures work despite the palm. With Apple Pencil touching, finger gestures stop and pen drawing continues | Unconfirmed |
| U28 | Run `--fps 60 --stats`, move the screen, and record fps, capture, and acknowledgement. Also try a demanding foreground app | fps never exceeds `--fps`; target comes from capture and acknowledgment, and slow frames are not delayed. Old saved GUI default 24 migrates to 60 | Unconfirmed |
| U29 | Deploy 0.12.0 to the ThinkPad while the iPad is connected | Installed PC files match the repo, watcher is active, GUI runs 0.12.0, old saved 24 migrates to 60, GUI self-check and venv `foxpen.py --check` succeed | Pass on 2026-12-30 (installed from c48ac4a; installed files matched; watcher active; new English GUI launched after the watcher restart and waits for Start; GUI self-check all OK; backend `--check` exit 0; `load_options` fps=60/config_version=2) |
| U30 | Deploy index.html, gui.png, icon.svg, and foxpen.zip to the website | Local and deployed SHA-256 match and the tailnet URL redirects to authentication | Pass on 2026-12-30 (four SHA-256 pairs matched, ZIP contents match, tailnet URL returns 302 to Authelia, release asset URLs return 200) |
| U31 | Two-finger and three-finger sequences near the tap thresholds: move slightly, then more than 8 points; rotate slightly, then more than 4° | No transform occurs while only a tap is possible; lifting sends undo/redo. Once the threshold is crossed, transforms begin and no tap is sent | Device behavior validated for the same strict-priority implementation during pre-release testing; final 0.12.0 build check pending |
| U32 | Touch with the settings button visible; stretch a two-finger gesture; continue after lifting one of three fingers | The button does not consume finger touches meant for gestures, and two-finger transforms continue after the finger count changes whenever two remain | Device behavior validated during pre-release testing; final 0.12.0 build check pending |
| U33 | Check English UI, docs, website, and CI, then rebuild | App, GUI, CLI, help, tests, README, DESIGN.md, CHANGELOG, site, and workflows contain English only. The release and deployment artifacts match the repository | Pass on 2026-12-30 (repository text scan found no Japanese characters or full-width punctuation; compiled IPA English labels confirmed; existing GitHub release notes for 0.7.0-0.11.0 translated; CI build and tests succeeded; website and PC artifacts matched) |
| D1 | Run full screen from Swift Playgrounds ▶ and connect over USB only | Screen updates after Connect, and invalid AUTH is rejected | Unconfirmed |
| D2 | Use probe for weak, medium, and strong strokes and finger touches (one-finger mode off) | Pressure varies, release gives 0, fingers do not draw, and two-finger tap sends only `K undo` | Unconfirmed |
| D3 | Mark the center and inside corners in Krita at 1x and 2x | Drawing lands at the same position, with no stray strokes in margins | Unconfirmed |
| D4 | Vary force within one stroke with a pressure brush | Width changes continuously and ends on release | Unconfirmed |
| D5 | Unplug USB, switch apps, or press Ctrl+C during drawing | No button stays pressed; after PC stops, no virtual pen or temporary ACL remains | Unconfirmed |
| D6 | Draw continuously for 10 minutes | No stalls or accumulated latency, and drawing resumes after reconnect | Unconfirmed |
| D7 | Leave the iPad idle for 10 minutes, then draw | Screen remains on, listener remains, and drawing works immediately | Unconfirmed |
| D8 | Move the PC mouse | Cursor moves at the corresponding position in the iPad mirror | Unconfirmed |
| D9 | Unplug and reconnect the cable during streaming | Listener is found again automatically and tapping Connect resumes | Unconfirmed |
| D10 | Rotate left and right with two fingers while streaming, then draw with Apple Pencil | Rotation is smooth, strokes land correctly, and PC coordinates have no offset or extra lines | Unconfirmed |
| D11 | Draw with Apple Pencil while a palm rests; try finger pinch, rotation, and two-finger tap | Palm and fingers are ignored, only Pencil strokes are drawn, and undo/redo shortcuts do not fire | Unconfirmed |
| D12 | Record weak, medium, and heavy forces in Pressure test, auto-tune, and draw a stroke in Krita | Observed range and graph update and Krita line width reflects light versus heavy force | Unconfirmed |
| D13 | On iPadOS 16-capable Lightning and USB-C devices, check connection, video, pen input, and two-finger gestures | The same procedure connects, draws, and gestures on each device, with model performance adjusted through PC fps/quality/scale | Unconfirmed |

Verification records should note iPad model, iPadOS version, Apple Pencil model, generic stylus presence, compositor or X11 session, Krita version, display resolution, scale, cable, fps limit, and symptoms. Do not share UDIDs or full-screen captures.

## 7. Improvement order

1. **Device compatibility.** Work through U4-U8, U14-U28, U31-U32, and D1-D13. If USB fails, verify loopback listeners and usbmuxd first. If the PC does not see a pen, inspect uinput capability bits and libinput classification. Check iPadOS 16-capable Lightning and USB-C devices, Apple Pencil 1st/2nd/USB-C/Pro, and generic styluses in order.
2. **Stop handling.** Version 0.2 added write deadlines, release paths including SIGTERM, stop reasons, and pen lift on deactivation. Remaining work is device verification and handling ACLs left by abnormal exits.
3. **Drawing latency and frame rate.** Each frame launches grim or maim. Defaults are scale 1, JPEG quality 80, and an fps cap of 60 (changeable with `--scale`, `--quality`, and `--fps`; `--scale` does not apply on X11). The PC selects target fps from an exponential moving average of successful captures and acknowledgements, and frames that cannot keep up are not delayed. `--stats` separately reports capture and acknowledgement. Measure pen-to-screen latency with external high-speed video over at least 30 runs and record median and 95th percentile.
4. **Extended display (if reintroduced).** Removed in 0.6. niri has no virtual outputs, so reintroduction would require a second physical output. If virtual outputs become available, create an iPad-only output and move windows to it.
5. **Performance.** Version 0.11.0 added adaptive frame rate and independent acknowledgement timing. Remaining candidates are overlapping capture and acknowledgement (one-frame lookahead), continuous capture through PipeWire, GPU-dependent H.264 encoding, and iPad VideoToolbox. Target 60 fps at the same resolution, compare CPU load, latency, and fine-line sharpness, and keep any new format separate from FOX1 with a path back to JPEG.
6. **Drawing features.** Consider tilt, hover, then a dedicated virtual output. For multiple displays, bind the capture target and pen destination to the same output before enabling input.
7. **More Linux desktops.** Add GNOME / KDE Plasma Wayland once xdg-desktop-portal and PipeWire screen sharing can be driven reliably from the CLI. Until then use an X11 session or a supported compositor.
8. **Wi-Fi (conditional).** Design TLS, device pairing, and operation authentication, and measure band, latency, and reconnection on hardware. Do not implement until quality and confidentiality can be guaranteed.
9. **Self-repair evaluation and expansion.** Validate settings repair, transform and pressure self-check, and listener/capture retry on hardware, and record mis-repairs or cases that fail to recover. Consider network-path monitoring, saved diagnostic logs, and per-user pressure auto-tuning only after device data exists.

## 8. References

- [Swift Playgrounds](https://developer.apple.com/swift-playgrounds/) / [UITouch.maximumPossibleForce](https://developer.apple.com/documentation/uikit/uitouch/maximumpossibleforce) / [UITouch.majorRadius](https://developer.apple.com/documentation/uikit/uitouch/majorradius)
- [Apple Pencil compatibility](https://support.apple.com/en-us/108937) / [Apple Pencil (USB-C) technical specifications](https://support.apple.com/en-us/121318) — supported iPad/pen combinations and the USB-C model's lack of pressure sensing
- [iPadOS 16 supported devices (EveryMac)](https://everymac.com/systems/apple/ipad/ipad-faq/ipados-16-supported-devices-ipad-system-requirements.html) — reference for iPads that can update to iPadOS 16
- [SwiftUI rotationEffect](<https://developer.apple.com/documentation/swiftui/view/rotationeffect(_:anchor:)>) / [Network NWListener](https://developer.apple.com/documentation/network/nwlistener)
- [Swift Playground on iPadOS 27 (Apple Developer Forums)](https://developer.apple.com/forums/thread/848116) — reports of stalled App Preview
- [niri IPC](https://github.com/niri-wm/niri/wiki/IPC) / [niri screencasting](https://github.com/niri-wm/niri/wiki/Screencasting)
- [inetcat](https://man.archlinux.org/man/inetcat.1.en) / [usbmuxd](https://man.archlinux.org/man/usbmuxd.8.en) / [grim](https://man.archlinux.org/man/grim.1.en)
- [maim](https://github.com/naelstrof/maim) / [swaymsg](https://man.archlinux.org/man/swaymsg.1.en) / [xrandr](https://man.archlinux.org/man/xrandr.1.en)
- [AppImage](https://appimage.org/) / [libimobiledevice](https://github.com/libimobiledevice/libimobiledevice) / [usbmuxd](https://github.com/libimobiledevice/usbmuxd)
- [python-evdev](https://python-evdev.readthedocs.io/) / [Linux uinput](https://docs.kernel.org/input/uinput.html)
- Comparable projects: [Weylus](https://github.com/H-M-H/Weylus) and [InkWand](https://github.com/LorenzoFerri/InkWand). Neither needs to be installed.
