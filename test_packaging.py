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
        self.assertIn('let supported = ((header >> 24) & 0x01) != 0', source)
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


if __name__ == '__main__':
    unittest.main()
