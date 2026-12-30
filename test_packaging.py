"""Verify distribution shell scripts without changing the real system."""
import os
import re
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent


class LauncherTests(unittest.TestCase):
    def run_script(self, relative, *args, path=None, extra_env=None):
        env = os.environ.copy()
        if path is not None:
            env['PATH'] = path
        if extra_env:
            env.update(extra_env)
        return subprocess.run(
            ['/bin/bash', str(ROOT / relative), *args], env=env,
            capture_output=True, text=True, timeout=10)

    def test_bootstrap_help(self):
        result = self.run_script('bootstrap.sh', '--help')
        self.assertEqual(result.returncode, 0)
        self.assertIn('curl -fsSL', result.stdout)
        self.assertIn('FOXPEN_REF', result.stdout)

    def test_bootstrap_rejects_unknown_argument(self):
        result = self.run_script('bootstrap.sh', '--nothing')
        self.assertEqual(result.returncode, 2)
        self.assertIn('Usage', result.stderr)

    def test_install_deps_help(self):
        result = self.run_script('install-deps.sh', '--help')
        self.assertEqual(result.returncode, 0)
        self.assertIn('--install', result.stdout)

    def run_print(self, manager):
        with tempfile.TemporaryDirectory() as tmp:
            executable = Path(tmp) / manager
            executable.write_text('#!/bin/sh\nexit 0\n', encoding='utf-8')
            executable.chmod(executable.stat().st_mode | stat.S_IXUSR)
            # --print uses only shell builtins, so this PATH is enough.
            return self.run_script('install-deps.sh', '--print', path=tmp)

    def test_package_command_for_each_distro(self):
        expected = {
            'apt-get': ('apt-get install -y ', 'libimobiledevice-utils'),
            'dnf': ('dnf install -y ', 'libusbmuxd-utils'),
            'pacman': ('pacman -S --needed --noconfirm ', 'libimobiledevice'),
            'zypper': ('zypper --non-interactive install ', 'imobiledevice-tools'),
        }
        for manager, (command, package) in expected.items():
            with self.subTest(manager=manager):
                result = self.run_print(manager)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(command, result.stdout)
                self.assertIn(package, result.stdout)
                self.assertIn('maim', result.stdout)
                self.assertIn('acl', result.stdout)

    def test_unknown_package_manager(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = self.run_script('install-deps.sh', '--print', path=tmp)
        self.assertEqual(result.returncode, 1)
        self.assertIn('Unknown package manager', result.stdout)


class AppRunTests(unittest.TestCase):
    def test_help(self):
        result = subprocess.run(
            ['/bin/sh', str(ROOT / 'packaging/appimage/AppRun'), '--help'],
            capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0)
        self.assertIn('AppImage', result.stdout)
        self.assertIn('FOXPEN_APPIMAGE_LAUNCH', result.stdout)

    def test_invokes_bundled_installer(self):
        with tempfile.TemporaryDirectory() as tmp:
            appdir = Path(tmp)
            src = appdir / 'usr/share/foxpen'
            src.mkdir(parents=True)
            marker = appdir / 'installed'
            (src / 'install-deps.sh').write_text(
                '#!/bin/sh\nexit 0\n', encoding='utf-8')
            (src / 'install.sh').write_text(
                f'#!/bin/sh\necho yes > "{marker}"\n', encoding='utf-8')
            result = subprocess.run(
                ['/bin/sh', str(ROOT / 'packaging/appimage/AppRun')],
                env={**os.environ, 'APPDIR': str(appdir)},
                capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(marker.exists())
            self.assertIn('FoxPen USB installation complete.', result.stdout)


class BuildAppImageTests(unittest.TestCase):
    def test_checksum_file_can_verify_downloaded_name(self):
        version = re.search(
            r'displayVersion: "([^"]+)"',
            (ROOT / 'FoxPen.swiftpm/Package.swift').read_text()).group(1)
        with tempfile.TemporaryDirectory() as tmp:
            tool = Path(tmp) / 'fake-appimagetool'
            tool.write_text(
                '#!/bin/sh\n'
                'for last do :; done\n'
                'printf "FAKE-APPIMAGE" > "$last"\n',
                encoding='utf-8')
            tool.chmod(tool.stat().st_mode | stat.S_IXUSR)
            outdir = Path(tmp) / 'dist'
            env = {
                **os.environ,
                'APPIMAGETOOL': str(tool),
                'OUTDIR': str(outdir),
                'APPIMAGE_EXTRACT_AND_RUN': '1',
            }
            result = subprocess.run(
                ['/bin/bash', str(ROOT / 'scripts/build-appimage.sh')],
                env=env, capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)
            image = outdir / f'FoxPen-USB-{version}-x86_64.AppImage'
            self.assertEqual(image.read_bytes(), b'FAKE-APPIMAGE')
            checksum = (outdir / (image.name + '.sha256')).read_text()
            self.assertEqual(
                checksum.split()[1], image.name,
                'Write only the file name so sha256sum -c works in the download directory')
            verify = subprocess.run(
                ['sha256sum', '-c', image.name + '.sha256'],
                cwd=outdir, capture_output=True, text=True, timeout=10)
            self.assertEqual(verify.returncode, 0, verify.stdout + verify.stderr)


class IpadCompatibilityTests(unittest.TestCase):
    def test_minimum_ipados_is_16(self):
        package = (ROOT / 'FoxPen.swiftpm/Package.swift').read_text(encoding='utf-8')
        project = (ROOT / 'project.yml').read_text(encoding='utf-8')
        self.assertIn('platforms: [.iOS("16.0")]', package)
        self.assertRegex(project, r'deploymentTarget:\s*\n\s*iOS: "16\.0"')

    def test_foxpen_txt_mirrors_swift_source(self):
        source = (ROOT / 'FoxPen.swiftpm/FoxPen.swift').read_text(encoding='utf-8')
        mirror = (ROOT / 'FoxPen.txt').read_text(encoding='utf-8')
        self.assertEqual(mirror, source)

    def test_palm_only_does_not_cancel_finger_gestures(self):
        """Placing a palm must not cancel finger gestures when Apple Pencil is not touching."""
        source = (ROOT / 'FoxPen.swiftpm/FoxPen.swift').read_text(encoding='utf-8')
        self.assertNotIn('!cfg.genericStylus && !palmTouches.isEmpty', source)
        self.assertNotIn('} else if !palmTouches.isEmpty {', source)

    def test_finger_input_is_not_behind_a_swiftui_gesture(self):
        """Direct touches must reach PenView instead of a SwiftUI drag gesture."""
        source = (ROOT / 'FoxPen.swiftpm/FoxPen.swift').read_text(encoding='utf-8')
        self.assertNotIn('DragGesture', source)
        self.assertIn('final class SettingsGearButton: UIView', source)
        self.assertIn(
            '.frame(width: geo.size.width, height: geo.size.height)', source)

    def test_pen_state_recovery_and_three_finger_pan(self):
        """Stale Pencil state must clear and three-finger pan must be implemented."""
        source = (ROOT / 'FoxPen.swiftpm/FoxPen.swift').read_text(encoding='utf-8')
        self.assertIn('clearInactivePenIfNeeded()', source)
        self.assertIn('var threeFingerPan: Bool = true', source)
        self.assertIn('private func applyPan(_ link: FoxPenLink)', source)
        self.assertNotIn('fingers.count == 2, maxFingers == 2', source)

    def test_taps_never_transform_before_recognition(self):
        """Taps must not modify the display; transforms begin after the gesture slop."""
        source = (ROOT / 'FoxPen.swiftpm/FoxPen.swift').read_text(encoding='utf-8')
        self.assertIn('private static let gestureDistanceSlop: CGFloat = 8', source)
        self.assertIn('static let rotationDeadzone: CGFloat = 0.07', source)
        self.assertIn('if thresholdReached { gestureMoved = true }', source)
        self.assertNotIn('sequenceStartDisplay', source)
        self.assertNotIn('transformMotionSlop', source)
        self.assertNotIn('tapRotationSlop', source)

    def test_pc_gesture_mode_is_hold_only_and_capability_gated(self):
        """The ▼ button is hold-only and only appears when the PC advertises touch support."""
        source = (ROOT / 'FoxPen.swiftpm/FoxPen.swift').read_text(encoding='utf-8')
        self.assertIn('final class PCGestureButton: UIView', source)
        self.assertIn('var onHoldChanged: ((Bool) -> Void)?', source)
        self.assertIn('accessibilityLabel = "PC gestures"', source)
        self.assertIn('pcGestureButton.isHidden = !available', source)
        self.assertIn('supportsPCTouch = false', source)
        self.assertIn('let flags = (header >> 24) & 0xFF', source)
        self.assertIn('let supported = (flags & 0x01) != 0', source)
        self.assertIn('self.expected = header & 0xFFFFFF', source)
        self.assertIn('private static let maxPCTouches = 5', source)
        self.assertIn('guard candidates.count >= 2 else', source)
        self.assertIn('guard contacts.count >= 2 else', source)
        self.assertIn('link.sendTouchSnapshot(contacts)', source)
        self.assertIn('text = "T \\(contacts.count)"', source)
        self.assertIn('Locale(identifier: "en_US_POSIX")', source)

    def test_local_transforms_are_bypassed_while_pc_gesture_mode_is_held(self):
        """PenView must not run the local gesture pipeline while the PC gesture button is held."""
        source = (ROOT / 'FoxPen.swiftpm/FoxPen.swift').read_text(encoding='utf-8')
        self.assertIn('if pcGestureHeld {\n            updatePCTouches()\n            return\n        }', source)
        self.assertIn('private func updatePCTouches()', source)
        self.assertIn('pcGestureHeld, pcGestureAvailable, pen == nil', source)
        self.assertIn('releasePCTouches(send: false)', source)

    def test_pc_gesture_button_accepts_apple_pencil(self):
        """Holding ▼ must work with an Apple Pencil, not only a finger."""
        source = (ROOT / 'FoxPen.swiftpm/FoxPen.swift').read_text(encoding='utf-8')
        button = source.split('final class PCGestureButton: UIView', 1)[1].split(
            'final class PenView: UIView', 1)[0]
        self.assertNotIn('$0.type == .direct', button)
        self.assertIn('let touch = touches.first else { return }', button)

    def test_pc_gesture_button_shows_hold_outside_a_fingertip(self):
        """The pressed state must add a visible ring and glow around the center."""
        source = (ROOT / 'FoxPen.swiftpm/FoxPen.swift').read_text(encoding='utf-8')
        button = source.split('final class PCGestureButton: UIView', 1)[1].split(
            'final class PenView: UIView', 1)[0]
        self.assertIn(
            'layer.borderColor = (pressed ? UIColor.white : UIColor.systemOrange)'
            '.withAlphaComponent(0.95).cgColor', button)
        self.assertIn(
            'layer.shadowColor = (pressed ? UIColor.systemOrange : UIColor.black).cgColor',
            button)
        self.assertIn('CGAffineTransform(scaleX: 1.06, y: 1.06)', button)

    def test_pc_gesture_mode_keeps_fingers_already_on_screen(self):
        """Pressing ▼ after touching the canvas must forward those fingers."""
        source = (ROOT / 'FoxPen.swiftpm/FoxPen.swift').read_text(encoding='utf-8')
        self.assertIn('private func beginPCGestureForwarding()', source)
        held = source.split('private func setPCGestureHeld', 1)[1].split(
            'private func releasePCTouches', 1)[0]
        self.assertIn('beginPCGestureForwarding()', held)
        self.assertIn('else {\n            cancelFingerGesture()', held)
        begin = source.split('private func beginPCGestureForwarding()', 1)[1].split(
            'private func releasePCTouches', 1)[0]
        self.assertIn('updatePCTouches()', begin)
        self.assertNotIn('fingers.removeAll()', begin)

    def test_pc_gesture_help_names_extra_fingers_and_target_focus(self):
        """Help must explain that the hold contact is separate and the PC app must be in front."""
        source = (ROOT / 'FoxPen.swiftpm/FoxPen.swift').read_text(encoding='utf-8')
        self.assertIn('use two other fingers on the canvas to zoom and rotate', source)
        self.assertIn('use three other fingers to pan', source)
        self.assertIn('Keep the target PC application in front', source)

    def test_krita_bar_is_capability_gated_and_sends_protocol(self):
        """The Krita bar is gated by header bit1 and sends only fixed A actions."""
        source = (ROOT / 'FoxPen.swiftpm/FoxPen.swift').read_text(encoding='utf-8')
        self.assertIn('enum KritaAction: String, CaseIterable {', source)
        for name in ('eraser', 'brush', 'palette', 'smudge', 'liquify',
                     'transform'):
            self.assertIn(f'    case {name}\n', source)
        self.assertIn('final class KritaBarView: UIView {', source)
        self.assertIn('final class KritaActionButton: UIView {', source)
        self.assertIn('for action in KritaAction.allCases {', source)
        self.assertIn('let kritaSupported = (flags & 0x02) != 0', source)
        self.assertIn('self.supportsKritaActions = kritaSupported', source)
        self.assertIn('@Published private(set) var supportsKritaActions = false', source)
        self.assertIn('supportsKritaActions = false', source)
        self.assertIn('func sendKritaAction(_ action: KritaAction) {', source)
        self.assertIn('guard image != nil, supportsKritaActions else { return }', source)
        self.assertIn('send("A \\(action.rawValue)\\n")', source)
        self.assertIn('let kritaActionsAvailable: Bool', source)
        self.assertIn('kritaActionsAvailable: link.supportsKritaActions', source)
        self.assertIn('kritaBar.isHidden = true', source)
        self.assertIn('kritaBar.isHidden = !available', source)
        self.assertEqual(source.count('kritaBar.isHidden ='), 2,
                         'The Krita bar visibility follows only the PC capability')
        self.assertIn('kritaBar.onAction = { [weak self] action in', source)
        self.assertIn('self?.link?.sendKritaAction(action)', source)

    def test_krita_extended_controls_are_gated_by_bit2(self):
        """Shift and Transform need the extended capability and fixed protocol values."""
        source = (ROOT / 'FoxPen.swiftpm/FoxPen.swift').read_text(encoding='utf-8')
        self.assertIn('let kritaExtendedSupported = (flags & 0x04) != 0', source)
        self.assertIn('self.supportsKritaExtendedActions = kritaExtendedSupported', source)
        self.assertIn('@Published private(set) var supportsKritaExtendedActions = false', source)
        self.assertGreaterEqual(
            source.count('supportsKritaExtendedActions = false'), 3,
            'Extended capability must reset on connection changes')
        self.assertIn('let kritaExtendedActionsAvailable: Bool', source)
        self.assertIn('kritaExtendedActionsAvailable: link.supportsKritaExtendedActions', source)
        self.assertIn('func setKritaExtendedActionsAvailable(_ available: Bool) {', source)
        self.assertIn('kritaBar.setExtendedAvailable(available)', source)
        self.assertIn('kritaBar.frame.size = KritaBarView.preferredSize(extended: available)', source)
        self.assertIn('final class KritaShiftButton: UIView {', source)
        self.assertIn('var onHeldChanged: ((Bool) -> Void)?', source)
        self.assertIn('var onShiftHold: ((Bool) -> Void)?', source)
        self.assertIn('kritaBar.onShiftHold = { [weak self] held in', source)
        self.assertIn('self?.link?.sendKritaShift(held)', source)
        self.assertIn('func sendKritaShift(_ held: Bool) {', source)
        self.assertIn('send(held ? "A shift_down\\n" : "A shift_up\\n")', source)
        self.assertIn('guard !action.requiresExtendedActions || supportsKritaExtendedActions else { return }', source)
        self.assertIn('var requiresExtendedActions: Bool {', source)
        self.assertIn('func setExtendedAvailable(_ available: Bool) {', source)
        self.assertIn('static func preferredSize(extended: Bool) -> CGSize {', source)
        self.assertIn('let count = KritaAction.allCases.filter {', source)
        self.assertIn('shiftButton.isHidden = true', source)
        self.assertIn('button.isHidden = action.requiresExtendedActions', source)
        self.assertIn('shiftButton.cancelTracking()', source)

    def test_krita_bar_moves_and_saves_position(self):
        """The Krita bar must drag as a bar, persist its center, and be resettable."""
        source = (ROOT / 'FoxPen.swiftpm/FoxPen.swift').read_text(encoding='utf-8')
        self.assertIn('var kritaBarX: Double = 0.5', source)
        self.assertIn('var kritaBarY: Double = 0.86', source)
        self.assertIn('fix(&next.kritaBarX, 0...1, fallback: 0.5, label: "Krita bar position")', source)
        self.assertIn('fix(&next.kritaBarY, 0...1, fallback: 0.86, label: "Krita bar position")', source)
        self.assertIn('static let kritaBarX = "foxpen.kritaBarX"', source)
        self.assertIn('static let kritaBarY = "foxpen.kritaBarY"', source)
        self.assertIn('loaded.kritaBarX = Self.doubleValue(defaults, Key.kritaBarX, loaded.kritaBarX)', source)
        self.assertIn('defaults.set(config.kritaBarX, forKey: Key.kritaBarX)', source)
        self.assertIn('func resetKritaBarPosition() {', source)
        self.assertIn('Button("Reset Krita bar position") {', source)
        self.assertIn('private func positionKritaBar() {', source)
        self.assertIn('private func moveKritaBar(to center: CGPoint) {', source)
        self.assertIn('var onDragBegan: (() -> Void)?', source)
        self.assertIn('var onDragMoved: ((CGPoint) -> Void)?', source)
        self.assertIn('var onDragEnded: (() -> Void)?', source)
        self.assertIn('if !dragged, dx * dx + dy * dy > 64 {', source)
        self.assertIn('kritaBar.onDrop = { [weak self] center in', source)
        self.assertIn('self?.moveKritaBar(to: center)', source)
        self.assertIn('onDragEnded?()', source)

    def test_krita_help_names_action_setup(self):
        """Help must name the Krita actions, shortcuts, and Python plugin requirement."""
        source = (ROOT / 'FoxPen.swiftpm/FoxPen.swift').read_text(encoding='utf-8')
        self.assertIn('Keep Krita in front with the canvas focused', source)
        self.assertIn('Eraser selects the eraser preset in Ten Brushes slot 7.', source)
        self.assertIn('Brush selects the brush preset in slot 8.', source)
        self.assertIn('Smudge selects the Smudge preset in slot 9.', source)
        self.assertIn('Transform Tool (Liquify Transform) via Ctrl+Alt+Shift+L', source)
        self.assertIn("Ten Brushes enabled and Krita's Python plugin support (Qt Python bindings)", source)
        self.assertIn('Assign an eraser, brush, and Smudge preset to Ten Brushes slots 7, 8, and 9', source)
        self.assertIn('Activate previous brush preset when pressing the shortcut for the second time', source)
        self.assertIn("buttons assume Krita's default B and X shortcuts", source)
        self.assertIn('Ctrl+Alt+7, Ctrl+Alt+8, and Ctrl+Alt+9 shortcuts', source)
        self.assertIn(
            'Selects the eraser preset assigned to Ten Brushes slot 7.', source)
        self.assertIn(
            'Selects the brush preset assigned to Ten Brushes slot 8.', source)
        self.assertIn(
            'With PC FoxPen 0.15.0 or later, Shift and Transform appear too.', source)
        self.assertIn(
            "Transform uses Krita's Transform Tool (default Ctrl+T) for a layer or selection.", source)
        self.assertIn(
            'Hold Shift while dragging the pen on the Krita canvas to change the brush size; release Shift to stop.', source)
        self.assertIn(
            'The Shift control is hold-only and does not move the bar.', source)
        self.assertIn(
            "The Shift control assumes Krita's default Shift+left-drag binding for Change Primary Setting.", source)
        self.assertIn(
            'Transform assumes the default Ctrl+T shortcut.', source)
        self.assertIn(
            'Hold Shift and drag the pen to change brush size.', source)
        self.assertIn(
            'Shift and Transform require PC FoxPen 0.15.0 or later; the other Krita buttons require 0.14.0 or later.', source)


if __name__ == '__main__':
    unittest.main()
