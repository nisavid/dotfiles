"""Tests for disk-space-warning.

Portable unit tests run on every platform. The mount-namespace integration
tests fill small memory disks that only the test can see, so nothing on the
computer changes:

    unshare -Urm python3 -I -B tests/test_disk_space_warning.py

When invoked without the suite's own namespace marker, the suite probes whether
a new mount namespace can be entered via `unshare` (`unshare -Urm`, or
`unshare -m` when already root), runs inside that namespace when possible, and
otherwise runs the portable unit tests, prints a clear skip notice for the
namespace tests, and exits successfully.
"""
import contextlib
import errno
import importlib.machinery
import importlib.util
import io
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / "home/private_dot_local/bin/executable_disk-space-warning"
SERVICE = REPO_ROOT / "home/dot_config/systemd/user/disk-space-warning.service"
MIB = 1 << 20
_IN_USERNS_ENV = "_DISK_SPACE_WARNING_IN_USERNS"
_NAMESPACE_PROBE = None
_SCRIPT_MOD = None


def load_script_module():
    global _SCRIPT_MOD
    if _SCRIPT_MOD is None:
        loader = importlib.machinery.SourceFileLoader("disk_space_warning_script", str(SCRIPT))
        spec = importlib.util.spec_from_loader(loader.name, loader)
        mod = importlib.util.module_from_spec(spec)
        loader.exec_module(mod)
        _SCRIPT_MOD = mod
    return _SCRIPT_MOD


def _first_line(text):
    for line in (text or "").splitlines():
        stripped = line.strip()
        if stripped:
            return stripped
    return ""


def probe_mount_namespace():
    """Check whether tmpfs mounts work inside the suite's own mount namespace.

    Always enters a new mount namespace via `unshare` unless `_IN_USERNS_ENV=1`
    is set, so running as real root never mounts over `/tmp` in the caller's
    mount namespace.

    Returns `(status, detail)` where `status` is `"ready"`, `"can_unshare"`, or
    `"unavailable"`. When `status` is `"can_unshare"`, `detail` is the `unshare`
    command prefix list.
    """
    global _NAMESPACE_PROBE
    if _NAMESPACE_PROBE is not None:
        return _NAMESPACE_PROBE

    if sys.platform != "linux":
        _NAMESPACE_PROBE = (
            "unavailable",
            f"requires Linux mount namespaces (unshare); platform is {sys.platform}",
        )
        return _NAMESPACE_PROBE

    shm = Path("/dev/shm")
    if not shm.is_dir() or not os.access(shm, os.W_OK | os.X_OK):
        _NAMESPACE_PROBE = ("unavailable", "/dev/shm is not a writable directory")
        return _NAMESPACE_PROBE

    in_userns = os.environ.get(_IN_USERNS_ENV) == "1"
    with tempfile.TemporaryDirectory(dir="/dev/shm") as tmp:
        mountpoint = Path(tmp) / "probe"
        mountpoint.mkdir()
        if in_userns:
            if os.geteuid() != 0:
                _NAMESPACE_PROBE = (
                    "unavailable",
                    f"{_IN_USERNS_ENV}=1 set without root uid inside namespace",
                )
                return _NAMESPACE_PROBE
            try:
                mounted = subprocess.run(
                    ["mount", "-t", "tmpfs", "-o", "size=1m", "tmpfs", str(mountpoint)],
                    capture_output=True, text=True, timeout=10,
                )
            except (OSError, subprocess.TimeoutExpired) as error:
                _NAMESPACE_PROBE = (
                    "unavailable",
                    f"cannot mount tmpfs inside namespace: {error}",
                )
                return _NAMESPACE_PROBE
            if mounted.returncode == 0:
                subprocess.run(["umount", "-l", str(mountpoint)], check=False, timeout=10)
                _NAMESPACE_PROBE = ("ready", "")
                return _NAMESPACE_PROBE
            direct_reason = _first_line(mounted.stderr) or f"mount exited {mounted.returncode}"
            _NAMESPACE_PROBE = (
                "unavailable",
                f"cannot mount tmpfs inside namespace: {direct_reason}",
            )
            return _NAMESPACE_PROBE

        if not shutil.which("unshare"):
            _NAMESPACE_PROBE = ("unavailable", "unshare is not available on PATH")
            return _NAMESPACE_PROBE

        candidates = (
            [["unshare", "-m"], ["unshare", "-Urm"]]
            if os.geteuid() == 0 else [["unshare", "-Urm"]]
        )
        last_error = ""
        for cmd in candidates:
            try:
                probed = subprocess.run(
                    [
                        *cmd, "/bin/sh", "-c",
                        'mount -t tmpfs -o size=1m tmpfs "$1" && umount -l "$1"',
                        "sh", str(mountpoint),
                    ],
                    capture_output=True, text=True, timeout=10,
                )
            except (OSError, subprocess.TimeoutExpired) as error:
                last_error = f"{' '.join(cmd)} failed: {error}"
                continue
            if probed.returncode == 0:
                _NAMESPACE_PROBE = ("can_unshare", cmd)
                return _NAMESPACE_PROBE
            reason = _first_line(probed.stderr) or f"{' '.join(cmd)} exited {probed.returncode}"
            last_error = f"{' '.join(cmd)} failed: {reason}"

        _NAMESPACE_PROBE = ("unavailable", last_error)
        return _NAMESPACE_PROBE


class DiskSpaceWarningUnitTests(unittest.TestCase):
    """Portable unit and in-process integration tests that need no mount namespace."""

    def setUp(self):
        self.mod = load_script_module()
        keep = tempfile.TemporaryDirectory()
        self.addCleanup(keep.cleanup)
        self.base = Path(keep.name)
        self.state = self.base / "state"
        self.report = self.base / "log/report.log"
        self.config = self.base / "config.toml"
        self.shown = self.base / "shown"
        self.fake = self.base / "notify"
        self.fake.write_text(f'#!/bin/sh\nshift\nprintf "%s|%s\\n" "$1" "$2" >> "{self.shown}"\n')
        self.fake.chmod(0o755)

    def notes(self):
        return self.shown.read_text().splitlines() if self.shown.exists() else []

    def run_main(self, expect=0):
        stderr = io.StringIO()
        argv = [
            str(SCRIPT),
            "--config", str(self.config),
            "--state", str(self.state),
            "--report", str(self.report),
        ]
        with mock.patch.object(sys, "argv", argv), contextlib.redirect_stderr(stderr):
            code = self.mod.main()
        self.assertEqual(code, expect, stderr.getvalue())
        return stderr.getvalue()

    def test_probe_mount_namespace_requires_unshare_even_as_root(self):
        global _NAMESPACE_PROBE
        saved_probe = _NAMESPACE_PROBE
        self.addCleanup(lambda: globals().__setitem__("_NAMESPACE_PROBE", saved_probe))
        calls = []

        def fake_run(cmd, **kwargs):
            calls.append(cmd)
            if cmd[0] == "unshare" and cmd[1] == "-m":
                return subprocess.CompletedProcess(cmd, 0, "", "")
            return subprocess.CompletedProcess(cmd, 1, "", "denied")

        # As real root without the suite's own marker: must never invoke mount directly.
        _NAMESPACE_PROBE = None
        env = {k: v for k, v in os.environ.items() if k != _IN_USERNS_ENV}
        with mock.patch.object(sys, "platform", "linux"), \
             mock.patch.dict(os.environ, env, clear=True), \
             mock.patch.object(os, "geteuid", return_value=0), \
             mock.patch.object(Path, "is_dir", return_value=True), \
             mock.patch.object(os, "access", return_value=True), \
             mock.patch.object(tempfile, "TemporaryDirectory", return_value=tempfile.TemporaryDirectory(dir=self.base)), \
             mock.patch.object(shutil, "which", return_value="/usr/bin/unshare"), \
             mock.patch.object(subprocess, "run", side_effect=fake_run):
            status, detail = probe_mount_namespace()
        self.assertEqual(status, "can_unshare")
        self.assertEqual(detail, ["unshare", "-m"])
        self.assertTrue(all(cmd[0] == "unshare" for cmd in calls), calls)

        # If unshare fails as root without marker, must skip rather than mount in caller ns.
        calls.clear()
        _NAMESPACE_PROBE = None
        with mock.patch.object(sys, "platform", "linux"), \
             mock.patch.dict(os.environ, env, clear=True), \
             mock.patch.object(os, "geteuid", return_value=0), \
             mock.patch.object(Path, "is_dir", return_value=True), \
             mock.patch.object(os, "access", return_value=True), \
             mock.patch.object(tempfile, "TemporaryDirectory", return_value=tempfile.TemporaryDirectory(dir=self.base)), \
             mock.patch.object(shutil, "which", return_value="/usr/bin/unshare"), \
             mock.patch.object(subprocess, "run", return_value=subprocess.CompletedProcess(["unshare"], 1, "", "EPERM")):
            status, _ = probe_mount_namespace()
        self.assertEqual(status, "unavailable")

        # Only with _IN_USERNS_ENV=1 and uid 0 may probe mount directly.
        calls.clear()
        _NAMESPACE_PROBE = None
        with mock.patch.object(sys, "platform", "linux"), \
             mock.patch.dict(os.environ, {**env, _IN_USERNS_ENV: "1"}, clear=True), \
             mock.patch.object(os, "geteuid", return_value=0), \
             mock.patch.object(Path, "is_dir", return_value=True), \
             mock.patch.object(os, "access", return_value=True), \
             mock.patch.object(tempfile, "TemporaryDirectory", return_value=tempfile.TemporaryDirectory(dir=self.base)), \
             mock.patch.object(subprocess, "run", return_value=subprocess.CompletedProcess(["mount"], 0, "", "")):
            status, _ = probe_mount_namespace()
        self.assertEqual(status, "ready")

    def test_bad_settings_rejected_and_notifies_once(self):
        bad_configs = [
            'notify_command = "notify-send"\n[[disk]]\nname = "a"\npath = "/"\nwarn_used_percent = [80]\nrearm_used_percent = 70\n',
            'notify_command = []\n[[disk]]\nname = "a"\npath = "/"\nwarn_used_percent = [80]\nrearm_used_percent = 70\n',
            'notify_command = [123]\n[[disk]]\nname = "a"\npath = "/"\nwarn_used_percent = [80]\nrearm_used_percent = 70\n',
            'notify_command = [""]\n[[disk]]\nname = "a"\npath = "/"\nwarn_used_percent = [80]\nrearm_used_percent = 70\n',
            '[[disk]]\nname = "a"\npath = "/"\nwarn_used_percent = [80]\nrearm_used_percent = 70\nlook_in = "/tmp"\n',
            '[[disk]]\nname = "a"\npath = "/"\nwarn_used_percent = [80]\nrearm_used_percent = 70\nlook_in = [123]\n',
            '[[disk]]\nname = "a"\npath = "/"\nwarn_used_percent = [-1, 50]\nrearm_used_percent = 0\n',
            '[[disk]]\nname = "a"\npath = "/"\nwarn_used_percent = [50, 101]\nrearm_used_percent = 40\n',
            '[[disk]]\nname = "a"\npath = "/"\nwarn_used_percent = [nan]\nrearm_used_percent = 40\n',
            '[[disk]]\nname = "a"\npath = "/"\nwarn_used_percent = [inf]\nrearm_used_percent = 40\n',
            '[[disk]]\nname = "a"\npath = "/"\nwarn_used_percent = [80]\nrearm_used_percent = -5\n',
            '[[disk]]\nname = "a"\npath = "/"\nwarn_used_percent = [80]\nrearm_used_percent = nan\n',
            '[[disk]]\nname = "a"\npath = "/"\nwarn_used_percent = [true]\nrearm_used_percent = 0\n',
            '[[disk]]\nname = "a"\npath = "/"\nwarn_used_percent = [80, 80]\nrearm_used_percent = 70\n',
            '[[disk]]\nname = "a"\npath = "/"\nwarn_used_percent = [80, 60]\nrearm_used_percent = 50\n',
            '[[disk]]\nname = "a"\npath = "/"\nwarn_free = ["20 GB", "20 GB"]\nrearm_free = "30 GB"\n',
            '[[disk]]\nname = "a"\npath = "/"\nwarn_free = ["1000 GB", "1 TB"]\nrearm_free = "2 TB"\n',
            '[[disk]]\nname = "a"\npath = "/"\nwarn_free = ["10 GB", "20 GB"]\nrearm_free = "30 GB"\n',
            '[[disk]]\nname = "a"\npath = "/"\nwarn_free = ["10 GB"]\nrearm_free = "10 GB"\n',
            '[[disk]]\nname = "a"\npath = "/"\nwarn_used_percent = [80]\nrearm_used_percent = 80\n',
            '[[disk]]\nname = "a"\npath = "/"\nwarn_free = ["10 GB"]\nrearm_free = "20 GB"\nrearm_used_percent = 50\n',
            'look_seconds = 0\n[[disk]]\nname = "a"\npath = "/"\nwarn_used_percent = [80]\nrearm_used_percent = 70\n',
            'look_seconds = nan\n[[disk]]\nname = "a"\npath = "/"\nwarn_used_percent = [80]\nrearm_used_percent = 70\n',
            'look_seconds = true\n[[disk]]\nname = "a"\npath = "/"\nwarn_used_percent = [80]\nrearm_used_percent = 70\n',
            f'look_seconds = {"1" + "0" * 400}\n[[disk]]\nname = "a"\npath = "/"\nwarn_used_percent = [80]\nrearm_used_percent = 70\n',
            f'[[disk]]\nname = "a"\npath = "/"\nwarn_used_percent = [{"1" + "0" * 400}]\nrearm_used_percent = 70\n',
            f'[[disk]]\nname = "a"\npath = "/"\nwarn_used_percent = [80]\nrearm_used_percent = {"1" + "0" * 400}\n',
            '[[disk]]\nname = "a\\u0000b"\npath = "/"\nwarn_used_percent = [80]\nrearm_used_percent = 70\n',
            '[[disk]]\nname = "a"\npath = "/\\u0000x"\nwarn_used_percent = [80]\nrearm_used_percent = 70\n',
            '[[disk]]\nname = "a"\npath = "/"\nwarn_used_percent = [80]\nrearm_used_percent = 70\nlook_in = ["/tmp/a\\u0000b"]\n',
            'notify_command = ["/bin/echo", "a\\u0000b"]\n[[disk]]\nname = "a"\npath = "/"\nwarn_used_percent = [80]\nrearm_used_percent = 70\n',
        ]
        for text in bad_configs:
            with self.subTest(config=text):
                import tomllib
                settings = tomllib.loads(text)
                with self.assertRaises(self.mod.SettingsError):
                    self.mod.parse_notify_command(settings)
                    self.mod.parse_rest_of_settings(settings)

        # End-to-end loop: bad settings report and notify exactly once.
        bad_bodies = [
            '[[disk]]\nname = "a"\npath = "/"\nwarn_used_percent = [80, 80]\nrearm_used_percent = 70\n',
            '[[disk]]\nname = "a"\npath = "/"\nwarn_used_percent = [105]\nrearm_used_percent = 70\n',
            '[[disk]]\nname = "a"\npath = "/"\nwarn_free = ["5 GB", "5 GB"]\nrearm_free = "10 GB"\n',
            '[[disk]]\nname = "a"\npath = "/"\nwarn_used_percent = [80]\nrearm_used_percent = 70\nlook_in = "/tmp"\n',
        ]
        for body in bad_bodies:
            self.config.write_text(f'notify_command = ["{self.fake}"]\n{body}')
            err = self.run_main(expect=1)
            self.assertIn("<3>settings:", err)
        self.assertEqual(len(self.notes()), 1)
        self.assertEqual(self.report.read_text().count("PROBLEM"), 1)

    def test_disk_named_like_internal_state_key_does_not_collide(self):
        self.config.write_text(
            f'notify_command = ["{self.fake}"]\n'
            '[[disk]]\nname = "settings_problem"\npath = "/"\nwarn_used_percent = [60]\nrearm_used_percent = 50\n'
            '[[disk]]\nname = "disks"\npath = "/"\nwarn_used_percent = [60]\nrearm_used_percent = 50\n'
        )
        reading = {"used": 70.0}

        def fake_read(disk_self):
            disk_self.free = 30 * MIB
            disk_self.used_percent = reading["used"]
            disk_self.room = 100.0 - reading["used"]

        with mock.patch.object(self.mod.Disk, "read", fake_read):
            self.run_main()
            self.run_main()
            self.assertEqual(len(self.notes()), 2)
            state_data = json.loads((self.state / "state.json").read_text())
            self.assertNotIn("settings_problem", state_data)
            self.assertIn("settings_problem", state_data["disks"])
            self.assertIn("disks", state_data["disks"])
            reading["used"] = 40.0
            self.run_main()
            self.assertNotIn("settings can be read again", self.report.read_text())
            self.assertIn("OK settings_problem:", self.report.read_text())

    def test_failed_notification_logs_priority_3_on_stderr(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            ok = self.mod.notify(["/bin/sh", "-c", "exit 1"], "Title", "Body")
        self.assertFalse(ok)
        self.assertIn("<3>notification could not be sent:", err.getvalue())

        err2 = io.StringIO()
        with contextlib.redirect_stderr(err2):
            ok2 = self.mod.notify([str(self.base / "missing-notifier")], "Title", "Body")
        self.assertFalse(ok2)
        self.assertIn("<3>notification could not be sent:", err2.getvalue())

    def test_huge_look_seconds_and_nul_settings_reported_not_crashed(self):
        cases = [
            f'notify_command = ["{self.fake}"]\nlook_seconds = {"1" + "0" * 400}\n'
            '[[disk]]\nname = "a"\npath = "/"\nwarn_used_percent = [80]\nrearm_used_percent = 70\n',
            f'notify_command = ["{self.fake}"]\n'
            '[[disk]]\nname = "bad\\u0000name"\npath = "/"\nwarn_used_percent = [80]\nrearm_used_percent = 70\n',
            f'notify_command = ["{self.fake}"]\n'
            '[[disk]]\nname = "a"\npath = "/tmp\\u0000bad"\nwarn_used_percent = [80]\nrearm_used_percent = 70\n',
            f'notify_command = ["{self.fake}"]\n'
            '[[disk]]\nname = "a"\npath = "/"\nwarn_used_percent = [80]\nrearm_used_percent = 70\n'
            'look_in = ["/tmp/a\\u0000b"]\n',
            'notify_command = ["/bin/echo", "a\\u0000b"]\n'
            '[[disk]]\nname = "a"\npath = "/"\nwarn_used_percent = [80]\nrearm_used_percent = 70\n',
        ]
        for idx, text in enumerate(cases):
            with self.subTest(case=idx):
                self.state = self.base / f"state-bad-{idx}"
                self.report = self.base / f"log-bad-{idx}/report.log"
                self.config.write_text(text)
                with mock.patch.object(self.mod, "NOTIFY", [str(self.fake)]):
                    err = self.run_main(expect=1)
                self.assertIn("<3>settings:", err)
                self.assertIn("PROBLEM with the settings:", self.report.read_text())

    def test_malformed_state_entries_discarded_per_disk(self):
        self.state.mkdir(parents=True)
        good_lines = self.mod.Disk({
            "name": "good_disk", "path": "/", "warn_used_percent": [60], "rearm_used_percent": 50,
        }).lines_key
        bad_disks = {
            "not_a_table": "broken",
            "bad_samples": {"samples": "not-a-list"},
            "null_sample": {"samples": [[time.time() - 60, None]]},
            "bad_level": {"level": "1", "reported": 1},
            "bool_level": {"level": True},
            "bad_reported": {"reported": None},
            "bad_lines": {"level": 1, "reported": 1, "lines": 123},
            "good_disk": {"level": 1, "reported": 1, "where": str(self.report),
                          "lines": good_lines,
                          "samples": [[time.time() - 60, 20 * MIB]]},
        }
        (self.state / "state.json").write_text(json.dumps({"disks": bad_disks}))
        disk_blocks = "\n".join(
            f'[[disk]]\nname = "{name}"\npath = "/"\nwarn_used_percent = [60]\nrearm_used_percent = 50\n'
            for name in bad_disks
        )
        self.config.write_text(f'notify_command = ["{self.fake}"]\n{disk_blocks}')

        def fake_read(disk_self):
            disk_self.free = 20 * MIB
            disk_self.used_percent = 70.0
            disk_self.room = 30.0

        with mock.patch.object(self.mod.Disk, "read", fake_read):
            self.run_main()
        notified = "\n".join(self.notes())
        for name in ("not_a_table", "bad_samples", "null_sample", "bad_level",
                     "bool_level", "bad_reported", "bad_lines"):
            self.assertIn(f"{name} is running out of space", notified)
        self.assertNotIn("good_disk is running out of space", notified)
        self.assertEqual(len(self.notes()), 7)

    def test_full_state_folder_falls_back_notifies_once_and_runs_cause_search(self):
        look_dir = self.base / "watched"
        (look_dir / "big-job").mkdir(parents=True)
        (look_dir / "big-job/data.bin").write_bytes(b"x" * 65536)
        self.config.write_text(
            f'notify_command = ["{self.fake}"]\n'
            f'[[disk]]\nname = "Test disk"\npath = "{look_dir}"\n'
            'warn_used_percent = [60]\nrearm_used_percent = 50\n'
            f'look_in = ["{look_dir}"]\n'
        )
        # Seed a stale pre-ENOSPC state.json in self.state (at level 0).
        self.state.mkdir(parents=True)
        (self.state / "state.json").write_text(json.dumps({
            "boot": "boot-1", "seq": 1, "disks": {"Test disk": {"level": 0}},
        }))

        orig_write = self.mod._write_private_json

        def enospc_on_state(path, payload):
            if path.parent == self.state:
                raise OSError(errno.ENOSPC, "No space left on device")
            return orig_write(path, payload)

        def fake_read(disk_self):
            disk_self.free = 30 * MIB
            disk_self.used_percent = 70.0
            disk_self.room = 30.0

        with mock.patch.object(self.mod.Disk, "read", fake_read), \
             mock.patch.object(self.mod, "boot_id", return_value="boot-1"), \
             mock.patch.object(self.mod, "_write_private_json", side_effect=enospc_on_state):
            self.run_main()
            self.run_main()

        self.assertEqual(len(self.notes()), 1)
        report_text = self.report.read_text()
        self.assertIn("CAUSE Test disk", report_text)
        self.assertIn("big-job", report_text)
        fallback_state = self.report.parent / "disk-space-warning.state.json"
        self.assertTrue(fallback_state.exists())

        # Across a reboot (new boot_id), the persistent fallback state is ignored.
        with mock.patch.object(self.mod.Disk, "read", fake_read), \
             mock.patch.object(self.mod, "boot_id", return_value="boot-2"), \
             mock.patch.object(self.mod, "_write_private_json", side_effect=enospc_on_state):
            self.run_main()
        self.assertEqual(len(self.notes()), 2)

        # If EVERY state location fails with ENOSPC, the cause search still runs
        # and notifications repeat on each run (loud by design).
        self.report.unlink()
        fallback_state.unlink()
        (self.state / "state.json").unlink()
        with mock.patch.object(self.mod.Disk, "read", fake_read), \
             mock.patch.object(self.mod, "_write_private_json",
                               side_effect=OSError(errno.ENOSPC, "No space left on device")):
            err = self.run_main()
            self.run_main()
        self.assertIn("<3>no state file can be written", err)
        self.assertIn("CAUSE Test disk", self.report.read_text())
        self.assertIn("big-job", self.report.read_text())
        self.assertEqual(len(self.notes()), 4)

    def test_no_writable_report_hides_private_paths_and_avoids_details_none(self):
        look_dir = self.base / "watched"
        (look_dir / "secret-client-folder").mkdir(parents=True)
        (look_dir / "secret-client-folder/file").write_bytes(b"x" * 65536)
        self.config.write_text(
            f'notify_command = ["{self.fake}"]\n'
            f'[[disk]]\nname = "Test disk"\npath = "{look_dir}"\n'
            'warn_used_percent = [60]\nrearm_used_percent = 50\n'
            f'look_in = ["{look_dir}"]\n'
        )
        # Point both report paths at regular files used as parent dirs so mkdir fails with OSError.
        blocker = self.base / "not-a-dir"
        blocker.write_text("x")
        self.report = blocker / "report.log"
        # Also block fallback report path via a directory at state/report.log.
        (self.state / "report.log").mkdir(parents=True)

        def fake_read(disk_self):
            disk_self.free = 30 * MIB
            disk_self.used_percent = 70.0
            disk_self.room = 30.0

        with mock.patch.object(self.mod.Disk, "read", fake_read):
            err = self.run_main()

        self.assertEqual(len(self.notes()), 1)
        self.assertNotIn("Details: None", self.notes()[0])
        self.assertIn("No report file could be written.", self.notes()[0])
        self.assertNotIn("secret-client-folder", self.notes()[0])
        self.assertIn("<3>no report file can be written; cause details omitted", err)
        self.assertNotIn("secret-client-folder", err)

        # Also check unreadable disk (with real Disk.read errors containing the mount path)
        # and settings problem never say "Details: None" or put the mount path on stderr.
        secret_mount = self.base / "secret-mount-path"
        secret_mount.mkdir()
        self.config.write_text(
            f'notify_command = ["{self.fake}"]\n'
            f'[[disk]]\nname = "Secret disk"\npath = "{secret_mount}"\n'
            'warn_used_percent = [60]\nrearm_used_percent = 50\n'
        )
        # 1) Real ismount() failure: "{path} isn't mounted"
        err_not_mounted = self.run_main()
        self.assertEqual(len(self.notes()), 2)
        self.assertNotIn("Details: None", self.notes()[1])
        self.assertNotIn("secret-mount-path", self.notes()[1])
        self.assertIn("<3>no report file can be written: PROBLEM Secret disk can't be read", err_not_mounted)
        self.assertNotIn("secret-mount-path", err_not_mounted)

        # 2) Real statvfs() OSError with filename embedded in error text
        (self.state / "state.json").unlink(missing_ok=True)
        with mock.patch.object(os.path, "ismount", return_value=True), \
             mock.patch.object(
                 os, "statvfs",
                 side_effect=PermissionError(errno.EACCES, os.strerror(errno.EACCES), str(secret_mount)),
             ):
            err_statvfs = self.run_main()
        self.assertEqual(len(self.notes()), 3)
        self.assertIn("<3>no report file can be written: PROBLEM Secret disk can't be read", err_statvfs)
        self.assertNotIn("secret-mount-path", err_statvfs)

        # 3) Real Disk.read() TimeoutError: "{path} timed out after ..."
        (self.state / "state.json").unlink(missing_ok=True)
        release = threading.Event()
        hung_threads = []
        self.addCleanup(lambda: (release.set(), [t.join(timeout=2) for t in hung_threads]))

        def slow_statvfs(path):
            hung_threads.append(threading.current_thread())
            release.wait(timeout=5)
            return mock.Mock(f_frsize=4096, f_blocks=10000, f_bfree=2500, f_bavail=2500)

        with mock.patch.object(self.mod, "READ_TIMEOUT", 0.05), \
             mock.patch.object(os.path, "ismount", return_value=True), \
             mock.patch.object(os, "statvfs", side_effect=slow_statvfs):
            err_timeout = self.run_main()
        self.assertEqual(len(self.notes()), 4)
        self.assertIn("<3>no report file can be written: PROBLEM Secret disk can't be read", err_timeout)
        self.assertNotIn("secret-mount-path", err_timeout)

        self.config.write_text(f'notify_command = ["{self.fake}"]\n')
        self.run_main(expect=1)
        self.assertEqual(len(self.notes()), 5)
        self.assertNotIn("Details: None", self.notes()[4])

    def test_filesystem_check_skips_other_mounts_and_keeps_same_disk_btrfs_subvolumes(self):
        fs_root = (self.base / "fs").resolve()
        btrfs_root = fs_root / "btrfs"
        srv_subvol = btrfs_root / "srv"
        nested_subvol = btrfs_root / "var/lib/machines"
        other_btrfs = btrfs_root / "mnt/other-btrfs"
        other_btrfs_nested = other_btrfs / "nested"
        usb_mount = btrfs_root / "mnt/usb"
        run_tmpfs = btrfs_root / "run"
        ext4_disk = fs_root / "ext4"
        ext4_other = ext4_disk / "other"
        for folder in (
            srv_subvol, nested_subvol, other_btrfs_nested, usb_mount,
            run_tmpfs, ext4_other,
        ):
            folder.mkdir(parents=True)
        var_run = btrfs_root / "var/run"
        var_run.symlink_to(run_tmpfs)
        link_to_srv = btrfs_root / "link-srv"
        link_to_srv.symlink_to(srv_subvol)
        link_to_other = btrfs_root / "link-other"
        link_to_other.symlink_to(other_btrfs)

        mountinfo = self.base / "mountinfo"
        mountinfo.write_text(
            f"20 1 0:30 /@ {btrfs_root} rw,noatime shared:1 - btrfs /dev/sda2 rw,subvol=/@\n"
            f"21 20 0:32 /@srv {srv_subvol} rw,noatime shared:2 - btrfs /dev/sda2 rw,subvol=/@srv\n"
            f"22 20 0:33 /@other {other_btrfs} rw,noatime - btrfs /dev/sdb1 rw,subvol=/@other\n"
            f"23 20 0:34 / {usb_mount} rw - ext4 /dev/sdc1 rw\n"
            f"24 20 0:35 / {run_tmpfs} rw - tmpfs tmpfs rw\n"
            f"25 1 8:1 / {ext4_disk} rw - ext4 /dev/sdd1 rw\n"
            f"26 25 0:40 / {ext4_other} rw - tmpfs tmpfs rw\n"
        )

        # Every btrfs subvolume gets its own distinct st_dev AND its own distinct f_fsid,
        # matching a real Linux kernel.
        devs = {
            str(btrfs_root): 30,
            str(nested_subvol): 31,
            str(srv_subvol): 32,
            str(other_btrfs): 33,
            str(usb_mount): 34,
            str(run_tmpfs): 35,
            str(other_btrfs_nested): 36,
            str(ext4_disk): 100,
            str(ext4_other): 200,
        }
        fsids = {
            str(btrfs_root): 0x1001,
            str(nested_subvol): 0x1002,
            str(srv_subvol): 0x1003,
            str(other_btrfs): 0x2001,
            str(other_btrfs_nested): 0x2002,
            str(usb_mount): 0x3001,
            str(run_tmpfs): 0x4001,
            str(link_to_srv): 0x1003,
            str(link_to_other): 0x2001,
            str(var_run): 0x4001,
        }

        # 1. Non-btrfs disk keeps st_dev equality only.
        with mock.patch.object(self.mod, "MOUNTINFO", str(mountinfo)), \
             mock.patch.object(os, "stat", side_effect=lambda p: mock.Mock(st_dev=devs[str(p)])):
            fs_ext4 = self.mod.Filesystem(str(ext4_disk))
            self.assertTrue(fs_ext4.contains(str(ext4_disk / "own"), 100))
            self.assertFalse(fs_ext4.contains(str(ext4_other), 200))

        # 2. Btrfs disk matches enclosing mountinfo (fstype, source) after realpath, without f_fsid.
        with mock.patch.object(self.mod, "MOUNTINFO", str(mountinfo)), \
             mock.patch.object(os, "stat", side_effect=lambda p: mock.Mock(st_dev=devs[str(p)])), \
             mock.patch.object(os, "statvfs", side_effect=lambda p: mock.Mock(f_fsid=fsids[str(p)])):
            fs = self.mod.Filesystem(str(btrfs_root))
            self.assertTrue(fs.contains(str(btrfs_root / "var"), 30))
            self.assertTrue(fs.contains(str(nested_subvol), 31))
            self.assertTrue(fs.contains(str(srv_subvol), 32))
            self.assertTrue(fs.contains(str(link_to_srv), 32))
            self.assertFalse(fs.contains(str(other_btrfs), 33))
            self.assertFalse(fs.contains(str(other_btrfs_nested), 36))
            self.assertFalse(fs.contains(str(link_to_other), 33))
            self.assertFalse(fs.contains(str(usb_mount), 34))
            self.assertFalse(fs.contains(str(var_run), 35))

        # 3. Missing mountinfo (e.g. macOS without /proc) falls back cleanly to st_dev equality.
        with mock.patch.object(self.mod, "MOUNTINFO", str(self.base / "no-such-mountinfo")):
            fs_noproc = self.mod.Filesystem(str(btrfs_root))
            self.assertTrue(fs_noproc.contains(str(btrfs_root), fs_noproc.dev))
            self.assertFalse(fs_noproc.contains(str(srv_subvol), fs_noproc.dev + 1))

        # 4. Direct child mount point inside a look_in folder is skipped by recent_writes.
        root = self.base / "disk"
        (root / "own").mkdir(parents=True)
        (root / "own/file").write_bytes(b"a" * 65536)
        (root / "foreign").mkdir()
        (root / "foreign/big").write_bytes(b"b" * 131072)
        foreign_path = str(root / "foreign")

        class FakeFS:
            def contains(self, path, dev):
                return not (path == foreign_path or path.startswith(foreign_path + os.sep))

        found, unfinished, skipped = self.mod.recent_writes([str(root)], 5.0, time.time(), FakeFS())
        self.assertEqual((unfinished, skipped), (0, 0))
        paths = [path for _, _, path in found]
        self.assertIn(str(root / "own"), paths)
        self.assertNotIn(foreign_path, paths)

    def test_non_utf8_and_nbsp_mountinfo_does_not_crash_cause_search(self):
        root = (self.base / "watched").resolve()
        (root / "recent-dir").mkdir(parents=True)
        (root / "recent-dir/data.bin").write_bytes(b"x" * 65536)
        nbsp_mount = root / "nbsp\u00a0mount"
        nbsp_mount.mkdir()
        cr_mount = root / "cr\rmount"
        cr_mount.mkdir()
        mountinfo = self.base / "mountinfo-raw"
        mountinfo.write_bytes(
            f"20 1 0:30 /@ {root} rw - btrfs /dev/sda2 rw\n".encode("utf-8")
            + b"21 20 0:31 / /mnt/bad\xff\xfe\\040disk rw - ext4 /dev/sdb1 rw\n"
            + f"22 20 0:32 / {nbsp_mount} rw - tmpfs tmpfs rw\n".encode("utf-8")
            + f"23 20 0:33 / {cr_mount} rw - tmpfs tmpfs rw\n".encode("utf-8")
        )
        with mock.patch.object(self.mod, "MOUNTINFO", str(mountinfo)):
            mounts = self.mod._read_mountinfo()
            self.assertEqual(mounts[str(root)], ("btrfs", "/dev/sda2"))
            self.assertEqual(mounts["/mnt/bad\udcff\udcfe disk"], ("ext4", "/dev/sdb1"))
            self.assertEqual(mounts[str(nbsp_mount)], ("tmpfs", "tmpfs"))
            self.assertEqual(mounts[str(cr_mount)], ("tmpfs", "tmpfs"))

            # Space-only splitting and newline="\n" keep NBSP and CR mount paths intact so btrfs rejects them.
            fs = self.mod.Filesystem(str(root))
            self.assertFalse(fs.contains(str(nbsp_mount), fs.dev + 1))
            self.assertFalse(fs.contains(str(cr_mount), fs.dev + 1))

            # End-to-end cause search succeeds despite the non-UTF-8 and CR mount lines.
            self.config.write_text(
                f'notify_command = ["{self.fake}"]\n'
                f'[[disk]]\nname = "Test disk"\npath = "{root}"\n'
                'warn_used_percent = [60]\nrearm_used_percent = 50\n'
                f'look_in = ["{root}"]\n'
            )

            def fake_read(disk_self):
                disk_self.free = 20 * MIB
                disk_self.used_percent = 75.0
                disk_self.room = 25.0

            with mock.patch.object(self.mod.Disk, "read", fake_read):
                self.run_main()
        report_text = self.report.read_text()
        self.assertIn("CAUSE Test disk", report_text)
        self.assertIn("other filesystems, unreadable entries, and unlinked open files not counted", report_text)
        self.assertNotIn("other mounts", report_text)
        self.assertIn("recent-dir", report_text)

    def test_skipped_look_in_folders_reported_in_cause(self):
        root = self.base / "disk-skip"
        root.mkdir()
        missing = root / "missing"
        not_a_dir = root / "regular-file"
        not_a_dir.write_bytes(b"hello")
        other_fs = root / "other-fs"
        other_fs.mkdir()
        look_list = [str(missing), str(not_a_dir), str(other_fs), "~/never-expanded", "~"]
        expected_skipped = 5
        unreadable = root / "no-access"
        if os.geteuid() != 0:
            unreadable.mkdir()
            unreadable.chmod(0o000)
            self.addCleanup(lambda: unreadable.chmod(0o700))
            look_list.append(str(unreadable))
            expected_skipped += 1

        orig_stat = os.stat
        other_fs_str = str(other_fs)
        root_dev = orig_stat(root).st_dev

        def stat_with_foreign(path, *args, **kwargs):
            st = orig_stat(path, *args, **kwargs)
            if str(path) == other_fs_str:
                return mock.Mock(st_dev=root_dev + 999, st_mode=st.st_mode)
            return st

        self.config.write_text(
            f'notify_command = ["{self.fake}"]\n'
            f'[[disk]]\nname = "Test disk"\npath = "{root}"\n'
            'warn_used_percent = [60]\nrearm_used_percent = 50\n'
            f'look_in = {json.dumps(look_list)}\n'
        )

        def fake_read(disk_self):
            disk_self.free = 20 * MIB
            disk_self.used_percent = 75.0
            disk_self.room = 25.0

        with mock.patch.object(self.mod, "MOUNTINFO", str(self.base / "no-mountinfo")), \
             mock.patch.object(self.mod.Disk, "read", fake_read), \
             mock.patch.object(os, "stat", side_effect=stat_with_foreign):
            self.run_main()

        report_text = self.report.read_text()
        self.assertIn("CAUSE Test disk", report_text)
        self.assertIn("nothing found", report_text)
        self.assertIn(f"{expected_skipped} look_in folders skipped", report_text)

        # Singular phrasing when one look_in folder is skipped alongside a valid one.
        valid = root / "valid"
        (valid / "recent").mkdir(parents=True)
        (valid / "recent/file").write_bytes(b"x" * 65536)
        self.state = self.base / "state-one-skip"
        self.report = self.base / "log-one-skip/report.log"
        self.config.write_text(
            f'notify_command = ["{self.fake}"]\n'
            f'[[disk]]\nname = "Test disk"\npath = "{root}"\n'
            'warn_used_percent = [60]\nrearm_used_percent = 50\n'
            f'look_in = {json.dumps([str(valid), str(missing)])}\n'
        )
        with mock.patch.object(self.mod, "MOUNTINFO", str(self.base / "no-mountinfo")), \
             mock.patch.object(self.mod.Disk, "read", fake_read):
            self.run_main()
        text_one = self.report.read_text()
        self.assertIn("1 look_in folder skipped", text_one)
        self.assertIn("recent", text_one)

    def test_report_fallback_never_touches_unrelated_state_or_lock(self):
        shared = self.base / "shared"
        shared.mkdir()
        self.report = shared / "custom.log"
        unrelated_state = shared / "state.json"
        unrelated_lock = shared / "lock"
        unrelated_named = shared / "disk-space-warning.state.json"
        unrelated_state.write_text('{"other_app": true}')
        unrelated_lock.write_text("unrelated lock")
        unrelated_named.write_text('{"not_ours": 1}')

        self.config.write_text(
            f'notify_command = ["{self.fake}"]\n'
            '[[disk]]\nname = "Test disk"\npath = "/"\n'
            'warn_used_percent = [60]\nrearm_used_percent = 50\n'
        )

        def fake_read(disk_self):
            disk_self.free = 20 * MIB
            disk_self.used_percent = 75.0
            disk_self.room = 25.0

        # 1. Primary state succeeds: none of the unrelated files beside --report are removed.
        with mock.patch.object(self.mod.Disk, "read", fake_read), \
             mock.patch.object(self.mod, "boot_id", return_value="boot-1"):
            self.run_main()
        self.assertEqual(unrelated_state.read_text(), '{"other_app": true}')
        self.assertEqual(unrelated_lock.read_text(), "unrelated lock")
        self.assertEqual(unrelated_named.read_text(), '{"not_ours": 1}')

        # 2. Primary state & lock fail: unrelated files (including non-own fallback name) untouched.
        orig_write = self.mod._write_private_json
        orig_open = os.open

        def fail_primary_write(path, payload):
            if path.parent == self.state:
                raise OSError(errno.ENOSPC, "No space left on device")
            return orig_write(path, payload)

        def fail_primary_lock(path, *args, **kwargs):
            if Path(path) == self.state / "lock":
                raise OSError(errno.ENOSPC, "No space left on device")
            return orig_open(path, *args, **kwargs)

        with mock.patch.object(self.mod.Disk, "read", fake_read), \
             mock.patch.object(self.mod, "boot_id", return_value="boot-1"), \
             mock.patch.object(self.mod, "_write_private_json", side_effect=fail_primary_write), \
             mock.patch.object(os, "open", side_effect=fail_primary_lock):
            self.run_main()
        self.assertEqual(unrelated_state.read_text(), '{"other_app": true}')
        self.assertEqual(unrelated_lock.read_text(), "unrelated lock")
        self.assertEqual(unrelated_named.read_text(), '{"not_ours": 1}')
        self.assertTrue((shared / "disk-space-warning.lock").exists())

        # 3. Once the non-own file is gone, our own fallback state is written and later cleaned up.
        unrelated_named.unlink()
        (self.state / "state.json").unlink()
        with mock.patch.object(self.mod.Disk, "read", fake_read), \
             mock.patch.object(self.mod, "boot_id", return_value="boot-1"), \
             mock.patch.object(self.mod, "_write_private_json", side_effect=fail_primary_write):
            self.run_main()
            self.run_main()
        self.assertTrue(unrelated_named.exists())
        self.assertEqual(json.loads(unrelated_named.read_text())["app"], "disk-space-warning")
        with mock.patch.object(self.mod.Disk, "read", fake_read), \
             mock.patch.object(self.mod, "boot_id", return_value="boot-1"):
            self.run_main()
        self.assertFalse(unrelated_named.exists())
        self.assertEqual(unrelated_state.read_text(), '{"other_app": true}')
        self.assertEqual(unrelated_lock.read_text(), "unrelated lock")

        # 4. A dangling symlink at the fallback name is neither overwritten nor deleted.
        target = self.base / "never-create-me"
        unrelated_named.symlink_to(target)
        with mock.patch.object(self.mod.Disk, "read", fake_read), \
             mock.patch.object(self.mod, "boot_id", return_value="boot-1"), \
             mock.patch.object(self.mod, "_write_private_json", side_effect=fail_primary_write):
            self.run_main()
        self.assertFalse(target.exists())
        self.assertTrue(unrelated_named.is_symlink())
        with mock.patch.object(self.mod.Disk, "read", fake_read), \
             mock.patch.object(self.mod, "boot_id", return_value="boot-1"):
            self.run_main()
        self.assertTrue(unrelated_named.is_symlink())

    def test_hung_disk_times_out_checks_later_disks_saves_per_disk_and_exits(self):
        d1, d2, d3 = self.base / "d1", self.base / "d2", self.base / "d3"
        for d in (d1, d2, d3):
            d.mkdir()
        self.config.write_text(
            f'notify_command = ["{self.fake}"]\n'
            f'[[disk]]\nname = "First"\npath = "{d1}"\nwarn_used_percent = [60]\nrearm_used_percent = 50\n'
            f'[[disk]]\nname = "Hung"\npath = "{d2}"\nwarn_used_percent = [60]\nrearm_used_percent = 50\n'
            f'[[disk]]\nname = "Third"\npath = "{d3}"\nwarn_used_percent = [60]\nrearm_used_percent = 50\n'
        )

        # Part A: in-process check that First's state is saved BEFORE Hung finishes,
        # Hung times out as unreadable, Third is checked, and a rerun does not re-notify.
        release = threading.Event()
        hung_threads = []
        saved_before_hung = []

        def cleanup_threads():
            release.set()
            for t in hung_threads:
                t.join(timeout=2)

        self.addCleanup(cleanup_threads)

        def fake_statvfs(path):
            if str(path) == str(d2):
                hung_threads.append(threading.current_thread())
                state_path = self.state / "state.json"
                if state_path.exists():
                    saved_before_hung.append(json.loads(state_path.read_text()))
                release.wait(timeout=5)
            return mock.Mock(f_frsize=4096, f_blocks=10000, f_bfree=2500, f_bavail=2500)

        with mock.patch.object(self.mod, "READ_TIMEOUT", 0.05), \
             mock.patch.object(os.path, "ismount", return_value=True), \
             mock.patch.object(os, "statvfs", side_effect=fake_statvfs):
            self.run_main()
            self.assertEqual(len(saved_before_hung), 1,
                             "First disk state must be saved before Hung finishes")
            self.assertEqual(saved_before_hung[0]["disks"]["First"]["level"], 1)
            self.run_main()

        notes = self.notes()
        self.assertEqual(len(notes), 3, notes)
        joined = "\n".join(notes)
        self.assertIn("First is running out of space", joined)
        self.assertIn("Hung: free space can't be read", joined)
        self.assertIn("Third is running out of space", joined)
        self.assertIn("PROBLEM Hung can't be read:", self.report.read_text())
        self.assertIn("timed out", self.report.read_text())

        # Also bound a hang inside os.path.ismount itself.
        ismount_release = threading.Event()
        ismount_threads = []
        self.addCleanup(lambda: (ismount_release.set(), [t.join(timeout=2) for t in ismount_threads]))

        def hung_ismount(path):
            ismount_threads.append(threading.current_thread())
            ismount_release.wait(timeout=5)
            return True

        disk_ismount = self.mod.Disk({
            "name": "HungIsmount", "path": str(d2),
            "warn_used_percent": [60], "rearm_used_percent": 50,
        })
        with mock.patch.object(self.mod, "READ_TIMEOUT", 0.05), \
             mock.patch.object(os.path, "ismount", side_effect=hung_ismount):
            with self.assertRaises(TimeoutError):
                disk_ismount.read()

        # Part B: real subprocess exits promptly even while the hung read sleeps for 60s.
        sub_state = self.base / "sub-state"
        sub_report = self.base / "sub-log/report.log"
        sub_shown = self.base / "sub-shown"
        sub_fake = self.base / "sub-notify"
        sub_fake.write_text(f'#!/bin/sh\nshift\nprintf "%s|%s\\n" "$1" "$2" >> "{sub_shown}"\n')
        sub_fake.chmod(0o755)
        sub_cfg = self.base / "sub-config.toml"
        sub_cfg.write_text(
            f'notify_command = ["{sub_fake}"]\n'
            f'[[disk]]\nname = "First"\npath = "{d1}"\nwarn_used_percent = [60]\nrearm_used_percent = 50\n'
            f'[[disk]]\nname = "Hung"\npath = "{d2}"\nwarn_used_percent = [60]\nrearm_used_percent = 50\n'
            f'[[disk]]\nname = "Third"\npath = "{d3}"\nwarn_used_percent = [60]\nrearm_used_percent = 50\n'
        )
        driver = self.base / "hung_driver.py"
        driver.write_text(
            "import importlib.machinery, importlib.util, os, sys, time, types\n"
            f"loader = importlib.machinery.SourceFileLoader('dsw', {str(SCRIPT)!r})\n"
            "spec = importlib.util.spec_from_loader(loader.name, loader)\n"
            "mod = importlib.util.module_from_spec(spec)\n"
            "loader.exec_module(mod)\n"
            "mod.READ_TIMEOUT = 0.05\n"
            "os.path.ismount = lambda p: True\n"
            f"hung_path = {str(d2)!r}\n"
            "def slow_statvfs(p):\n"
            "    if str(p) == hung_path:\n"
            "        time.sleep(60)\n"
            "    return types.SimpleNamespace(f_frsize=4096, f_blocks=10000, f_bfree=2500, f_bavail=2500)\n"
            "os.statvfs = slow_statvfs\n"
            f"sys.exit(mod.main(['--config', {str(sub_cfg)!r}, '--state', {str(sub_state)!r}, '--report', {str(sub_report)!r}]))\n"
        )
        t0 = time.monotonic()
        done = subprocess.run([sys.executable, "-I", "-B", str(driver)],
                              capture_output=True, text=True, timeout=5)
        elapsed = time.monotonic() - t0
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertLess(elapsed, 4.0)
        sub_notes = sub_shown.read_text().splitlines()
        self.assertEqual(len(sub_notes), 3, sub_notes)
        self.assertIn("Third is running out of space", "\n".join(sub_notes))

    def test_hung_cause_search_times_out_in_subprocess_and_exits(self):
        for mode in ("scandir", "stat"):
            with self.subTest(blocking_call=mode):
                case_dir = self.base / f"hung-cause-{mode}"
                d1, d2 = case_dir / "d1", case_dir / "d2"
                (d1 / "a_after_fast_dir").mkdir(parents=True)
                (d1 / "a_after_fast_dir/recent.bin").write_bytes(b"a" * 65536)
                (d1 / "a_hung_dir/nested").mkdir(parents=True)
                (d1 / "a_hung_dir/nested/stuck_file").write_bytes(b"s" * 4096)
                (d1 / "z_fast_dir").mkdir(parents=True)
                (d1 / "z_fast_dir/recent.bin").write_bytes(b"f" * 65536)
                (d2 / "healthy_dir").mkdir(parents=True)
                (d2 / "healthy_dir/data.bin").write_bytes(b"h" * 65536)
                # Ensure order is z_fast_dir, a_hung_dir, a_after_fast_dir (ctime and tie-break path).
                os.chmod(d1 / "a_hung_dir", 0o755)
                os.chmod(d1 / "z_fast_dir", 0o755)

                sub_state = case_dir / "state"
                sub_report = case_dir / "log/report.log"
                sub_shown = case_dir / "shown"
                sub_fake = case_dir / "notify"
                sub_fake.write_text(f'#!/bin/sh\nshift\nprintf "%s|%s\\n" "$1" "$2" >> "{sub_shown}"\n')
                sub_fake.chmod(0o755)
                sub_cfg = case_dir / "config.toml"
                sub_cfg.write_text(
                    f'notify_command = ["{sub_fake}"]\n'
                    'look_seconds = 0.2\n'
                    f'[[disk]]\nname = "First"\npath = "{d1}"\n'
                    f'warn_used_percent = [60]\nrearm_used_percent = 50\nlook_in = ["{d1}"]\n'
                    f'[[disk]]\nname = "Second"\npath = "{d2}"\n'
                    f'warn_used_percent = [60]\nrearm_used_percent = 50\nlook_in = ["{d2}"]\n'
                )
                target_path = str(d1 / "a_hung_dir/nested") if mode == "scandir" else str(d1 / "a_hung_dir/nested/stuck_file")
                driver = case_dir / "driver.py"
                driver.write_text(
                    "import importlib.machinery, importlib.util, os, sys, time, types\n"
                    f"loader = importlib.machinery.SourceFileLoader('dsw', {str(SCRIPT)!r})\n"
                    "spec = importlib.util.spec_from_loader(loader.name, loader)\n"
                    "mod = importlib.util.module_from_spec(spec)\n"
                    "loader.exec_module(mod)\n"
                    "os.path.ismount = lambda p: True\n"
                    "os.statvfs = lambda p: types.SimpleNamespace(f_frsize=4096, f_blocks=10000, f_bfree=2500, f_bavail=2500)\n"
                    f"target = {target_path!r}\n"
                    f"mode = {mode!r}\n"
                    "orig_scandir = os.scandir\n"
                    "if mode == 'scandir':\n"
                    "    def blocking_scandir(p):\n"
                    "        if str(p) == target:\n"
                    "            time.sleep(60)\n"
                    "        return orig_scandir(p)\n"
                    "    os.scandir = blocking_scandir\n"
                    "else:\n"
                    "    class BlockingEntry:\n"
                    "        def __init__(self, wrapped):\n"
                    "            self._wrapped = wrapped\n"
                    "            self.path = wrapped.path\n"
                    "            self.name = wrapped.name\n"
                    "        def stat(self, *, follow_symlinks=True):\n"
                    "            if self.path == target:\n"
                    "                time.sleep(60)\n"
                    "            return self._wrapped.stat(follow_symlinks=follow_symlinks)\n"
                    "    class BlockingScandir:\n"
                    "        def __init__(self, p):\n"
                    "            self._cm = orig_scandir(p)\n"
                    "        def __enter__(self):\n"
                    "            return (BlockingEntry(e) for e in self._cm.__enter__())\n"
                    "        def __exit__(self, *exc):\n"
                    "            return self._cm.__exit__(*exc)\n"
                    "    os.scandir = BlockingScandir\n"
                    f"sys.exit(mod.main(['--config', {str(sub_cfg)!r}, '--state', {str(sub_state)!r}, '--report', {str(sub_report)!r}]))\n"
                )
                t0 = time.monotonic()
                done = subprocess.run([sys.executable, "-I", "-B", str(driver)],
                                      capture_output=True, text=True, timeout=10)
                elapsed = time.monotonic() - t0
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertGreaterEqual(elapsed, 0.2)
                self.assertLess(elapsed, 5.0)
                report_text = sub_report.read_text()
                self.assertIn("CAUSE First", report_text)
                self.assertIn("other filesystems, unreadable entries, and unlinked open files not counted", report_text)
                self.assertNotIn("other mounts", report_text)
                self.assertIn("search did not finish (timed out)", report_text)
                self.assertIn("z_fast_dir", report_text)
                self.assertIn("a_after_fast_dir", report_text)
                self.assertIn("CAUSE Second", report_text)
                self.assertIn("healthy_dir", report_text)

    def test_huge_newest_folder_does_not_starve_older_cause(self):
        root = self.base / "breadth"
        older = root / "a_older_cause"
        (older / "nested").mkdir(parents=True)
        (older / "nested/big.bin").write_bytes(b"x" * 131072)

        # More folders than LOOK_WORKERS so workers must keep pulling from the shared queue,
        # and enough recent folders to prove a_older_cause displaces smaller ones in the top 10.
        for i in range(10):
            other = root / f"m_other_{i:02d}"
            other.mkdir()
            (other / "small.bin").write_bytes(b"s" * 4096)

        huge = root / "z_newest_huge"
        huge.mkdir()
        for i in range(250):
            sub = huge / f"sub_{i:03d}"
            sub.mkdir()
            (sub / "empty").write_bytes(b"")
        # Ensure z_newest_huge sorts strictly ahead of every other folder by (ctime, path),
        # and a_older_cause sorts strictly last.
        for i in range(10):
            os.chmod(root / f"m_other_{i:02d}", 0o755)
        os.chmod(huge, 0o755)

        self.config.write_text(
            f'notify_command = ["{self.fake}"]\n'
            'look_seconds = 0.25\n'
            f'[[disk]]\nname = "Test disk"\npath = "{root}"\n'
            'warn_used_percent = [60]\nrearm_used_percent = 50\n'
            f'look_in = ["{root}"]\n'
        )

        orig_scandir = os.scandir
        huge_str = str(huge)

        def slow_huge_scandir(path):
            p = os.fspath(path)
            if p == huge_str or p.startswith(huge_str + os.sep):
                time.sleep(0.005)
            return orig_scandir(path)

        def fake_read(disk_self):
            disk_self.free = 20 * MIB
            disk_self.used_percent = 75.0
            disk_self.room = 25.0

        with mock.patch.object(self.mod.Disk, "read", fake_read), \
             mock.patch.object(os, "scandir", side_effect=slow_huge_scandir):
            self.run_main()

        report_text = self.report.read_text()
        self.assertIn("CAUSE Test disk", report_text)
        self.assertIn("a_older_cause", report_text)
        cause_lines = [line for line in report_text.splitlines() if " changed of " in line]
        self.assertTrue(cause_lines and "a_older_cause" in cause_lines[0], cause_lines)
        self.assertIn("not searched to the end", report_text)
        self.assertNotIn("timed out", report_text)

    def test_unidentifiable_disk_writes_cause_entry_in_report(self):
        missing_fs = self.base / "missing-fs"
        healthy_fs = self.base / "healthy-fs"
        missing_fs.mkdir()
        (healthy_fs / "recent").mkdir(parents=True)
        (healthy_fs / "recent/data.bin").write_bytes(b"x" * 65536)
        self.config.write_text(
            f'notify_command = ["{self.fake}"]\n'
            f'[[disk]]\nname = "GoneFS"\npath = "{missing_fs}"\n'
            f'warn_used_percent = [60]\nrearm_used_percent = 50\nlook_in = ["{missing_fs}"]\n'
            f'[[disk]]\nname = "GoodFS"\npath = "{healthy_fs}"\n'
            f'warn_used_percent = [60]\nrearm_used_percent = 50\nlook_in = ["{healthy_fs}"]\n'
        )
        orig_stat = os.stat
        missing_str = str(missing_fs)

        def fail_missing_stat(path, *args, **kwargs):
            if str(path) == missing_str:
                raise FileNotFoundError(errno.ENOENT, os.strerror(errno.ENOENT), missing_str)
            return orig_stat(path, *args, **kwargs)

        def fake_read(disk_self):
            disk_self.free = 20 * MIB
            disk_self.used_percent = 75.0
            disk_self.room = 25.0

        with mock.patch.object(self.mod.Disk, "read", fake_read), \
             mock.patch.object(os, "stat", side_effect=fail_missing_stat):
            self.run_main()

        report_text = self.report.read_text()
        self.assertIn("CAUSE GoneFS: search did not run (could not identify filesystem:", report_text)
        self.assertIn(os.strerror(errno.ENOENT), report_text)
        self.assertIn("CAUSE GoodFS", report_text)
        self.assertIn("recent", report_text)

        # When no report file can be written, the unidentifiable-disk CAUSE omits details on stderr.
        blocker = self.base / "unwritable-cause-report"
        blocker.write_text("x")
        self.state = self.base / "state-gonefs-unwritable"
        (self.state / "report.log").mkdir(parents=True)
        self.report = blocker / "report.log"
        with mock.patch.object(self.mod.Disk, "read", fake_read), \
             mock.patch.object(os, "stat", side_effect=fail_missing_stat):
            err = self.run_main()
        self.assertIn("<3>no report file can be written; cause details omitted", err)
        self.assertNotIn("missing-fs", err)

    def test_state_without_lines_adopts_current_lines_without_rewarning(self):
        self.state.mkdir(parents=True)
        (self.state / "state.json").write_text(json.dumps({"disks": {
            "Disk A": {"level": 1, "reported": 1, "where": str(self.report)},
            "Disk B": {"level": 1},
            "Disk C": {"reported": 1, "where": str(self.report)},
        }}))
        usage = {"Disk A": 70.0, "Disk B": 70.0, "Disk C": 70.0}

        def fake_read(disk_self):
            used_pct = usage[disk_self.name]
            disk_self.used_percent = used_pct
            disk_self.free = int((100.0 - used_pct) * MIB)
            disk_self.room = 100.0 - used_pct

        def write_cfg(a_lines="warn_used_percent = [60, 80]\nrearm_used_percent = 50"):
            self.config.write_text(
                f'notify_command = ["{self.fake}"]\n'
                f'[[disk]]\nname = "Disk A"\npath = "/"\n{a_lines}\n'
                '[[disk]]\nname = "Disk B"\npath = "/"\nwarn_used_percent = [60, 80]\nrearm_used_percent = 50\n'
                '[[disk]]\nname = "Disk C"\npath = "/"\nwarn_used_percent = [60, 80]\nrearm_used_percent = 50\n'
            )

        write_cfg()
        with mock.patch.object(self.mod.Disk, "read", fake_read):
            # Disk A and Disk B already warned at level 1 without 'lines': adopt lines, do not warn again.
            # Disk C had only 'reported': retry notification without writing a duplicate WARNING.
            self.run_main()
            self.assertEqual(len(self.notes()), 1)
            self.assertIn("Disk C is running out of space", self.notes()[0])
            self.assertFalse(self.report.exists())

            saved = json.loads((self.state / "state.json").read_text())
            expected_lines = self.mod.Disk({
                "name": "Disk A", "path": "/", "warn_used_percent": [60, 80], "rearm_used_percent": 50,
            }).lines_key
            for name in ("Disk A", "Disk B", "Disk C"):
                self.assertEqual(saved["disks"][name]["lines"], expected_lines)
                self.assertEqual(saved["disks"][name]["level"], 1)

            # Crossing level 2 warns Disk A and Disk B once each.
            usage["Disk A"] = usage["Disk B"] = 85.0
            self.run_main()
            self.assertEqual(len(self.notes()), 3)

            # Now that 'lines' was adopted, changing Disk A's lines resets Disk A only.
            write_cfg("warn_used_percent = [70, 90]\nrearm_used_percent = 50")
            self.run_main()
            self.assertEqual(len(self.notes()), 4)
            self.assertIn("Disk A is running out of space", self.notes()[-1])

            # Dropping Disk B below re-arm clears its state and logs OK.
            usage["Disk B"] = 40.0
            self.run_main()
            self.assertIn("OK Disk B:", self.report.read_text())

    def test_changing_warning_lines_while_warned_starts_over(self):
        self.state.mkdir(parents=True)
        # Seed an older sample so we verify samples are preserved when lines change.
        (self.state / "state.json").write_text(json.dumps({"disks": {
            "Disk A": {"samples": [[time.time() - 3600, 90 * MIB]]},
        }}))
        usage = {"Disk A": 85.0, "Disk B": 85.0}

        def fake_read(disk_self):
            used_pct = usage[disk_self.name]
            disk_self.used_percent = used_pct
            disk_self.free = int((100.0 - used_pct) * MIB)
            disk_self.room = 100.0 - used_pct if disk_self.percent else disk_self.free

        def write_cfg(a_lines):
            self.config.write_text(
                f'notify_command = ["{self.fake}"]\n'
                f'[[disk]]\nname = "Disk A"\npath = "/"\n{a_lines}\n'
                '[[disk]]\nname = "Disk B"\npath = "/"\nwarn_used_percent = [60, 80]\nrearm_used_percent = 50\n'
            )

        with mock.patch.object(self.mod.Disk, "read", fake_read):
            # 1. Both disks cross level 2 at 85%.
            write_cfg("warn_used_percent = [60, 80]\nrearm_used_percent = 50")
            self.run_main()
            self.run_main()
            self.assertEqual(len(self.notes()), 2)

            # 2. Change Disk A's lines to [70, 90] while still at 85% (level 1 of new lines):
            # Disk A must warn again and keep its sample history; Disk B must stay quiet.
            write_cfg("warn_used_percent = [70, 90]\nrearm_used_percent = 50")
            self.run_main()
            self.assertEqual(len(self.notes()), 3)
            self.assertIn("Disk A is running out of space", self.notes()[-1])
            warnings_a = [line for line in self.report.read_text().splitlines()
                          if "WARNING Disk A:" in line]
            self.assertIn("in the last hour", warnings_a[-1])

            # 3. Crossing the new 90% line warns again (was silenced before the fix).
            usage["Disk A"] = 92.0
            self.run_main()
            self.assertEqual(len(self.notes()), 4)

            # 4. Raising lines above current usage resets without emitting a bogus OK,
            # and crossing the new first line warns.
            write_cfg("warn_used_percent = [95, 98]\nrearm_used_percent = 50")
            self.run_main()
            self.assertEqual(len(self.notes()), 4)
            self.assertNotIn("OK Disk A:", self.report.read_text())
            usage["Disk A"] = 96.0
            self.run_main()
            self.assertEqual(len(self.notes()), 5)

            # 5. Switching from warn_used_percent to warn_free while warned also starts over.
            usage["Disk A"] = 80.0  # 20 MiB free
            write_cfg('warn_free = ["0.05 GB", "0.01 GB"]\nrearm_free = "0.08 GB"')
            self.run_main()
            self.assertEqual(len(self.notes()), 6)

    def test_renaming_disk_back_to_earlier_name_warns_again(self):
        usage = [70.0]

        def fake_read(disk_self):
            used_pct = usage[0]
            disk_self.used_percent = used_pct
            disk_self.free = int((100.0 - used_pct) * MIB)
            disk_self.room = 100.0 - used_pct

        def write_cfg(name, path="/", rearm=50):
            self.config.write_text(
                f'notify_command = ["{self.fake}"]\n'
                f'[[disk]]\nname = "{name}"\npath = "{path}"\n'
                f'warn_used_percent = [60]\nrearm_used_percent = {rearm}\n'
            )

        with mock.patch.object(self.mod.Disk, "read", fake_read):
            # 1. Disk A warns once.
            write_cfg("Disk A", path="/mnt/a", rearm=50)
            self.run_main()
            self.assertEqual(len(self.notes()), 1)
            self.assertIn("Disk A is running out of space", self.notes()[-1])

            # 2. Changing only path or re-arm line does not start tracking over.
            write_cfg("Disk A", path="/mnt/a-moved", rearm=45)
            self.run_main()
            self.assertEqual(len(self.notes()), 1)

            # 3. Rename A -> B: A is dropped from saved state and B warns.
            write_cfg("Disk B", path="/mnt/a-moved", rearm=50)
            self.run_main()
            self.assertEqual(len(self.notes()), 2)
            self.assertIn("Disk B is running out of space", self.notes()[-1])
            saved = json.loads((self.state / "state.json").read_text())
            self.assertNotIn("Disk A", saved["disks"])
            self.assertIn("Disk B", saved["disks"])

            # 4. B recovers past re-arm.
            usage[0] = 40.0
            self.run_main()
            self.assertEqual(len(self.notes()), 2)
            self.assertIn("OK Disk B:", self.report.read_text())

            # 5. Rename B -> A while low again: A must warn again and B is dropped.
            usage[0] = 70.0
            write_cfg("Disk A", path="/mnt/a", rearm=50)
            self.run_main()
            self.assertEqual(len(self.notes()), 3)
            self.assertIn("Disk A is running out of space", self.notes()[-1])
            saved = json.loads((self.state / "state.json").read_text())
            self.assertNotIn("Disk B", saved["disks"])
            self.assertIn("Disk A", saved["disks"])

            # 6. A broken settings file must not drop saved disk entries.
            self.config.write_text(f'notify_command = ["{self.fake}"]\ndisk = 3\n')
            self.run_main(expect=1)
            write_cfg("Disk A", path="/mnt/a", rearm=50)
            self.run_main()
            disk_a_notes = [n for n in self.notes() if "Disk A is running out of space" in n]
            self.assertEqual(len(disk_a_notes), 2)

    def test_vanishing_entry_mid_listing_does_not_drop_rest_of_folder(self):
        root = self.base / "vanish"
        (root / "a_vanish").mkdir(parents=True)
        (root / "b_keep").mkdir()
        (root / "b_keep/vanish_inside").write_bytes(b"x" * 1024)
        (root / "b_keep/keep_inside").write_bytes(b"y" * 65536)
        vanish_paths = {str(root / "a_vanish"), str(root / "b_keep/vanish_inside")}

        orig_scandir = os.scandir

        class FlakyEntry:
            def __init__(self, wrapped):
                self._wrapped = wrapped
                self.path = wrapped.path
                self.name = wrapped.name

            def stat(self, *, follow_symlinks=True):
                if self.path in vanish_paths:
                    raise FileNotFoundError(errno.ENOENT, "vanished", self.path)
                return self._wrapped.stat(follow_symlinks=follow_symlinks)

        class FlakyScandir:
            def __init__(self, path):
                self._cm = orig_scandir(path)

            def __enter__(self):
                self._it = self._cm.__enter__()
                return (FlakyEntry(e) for e in self._it)

            def __exit__(self, *exc):
                return self._cm.__exit__(*exc)

        same_fs = self.mod.Filesystem(root)
        with mock.patch.object(os, "scandir", side_effect=FlakyScandir):
            found, unfinished, skipped = self.mod.recent_writes([str(root)], 5.0, time.time(), same_fs)
        self.assertEqual((unfinished, skipped), (0, 0))
        self.assertEqual([path for _, _, path in found], [str(root / "b_keep")])

    def test_large_flat_folder_memory_bounds(self):
        root = self.base / "flat"
        root.mkdir()
        for i in range(15):
            sub = root / f"dir_{i:02d}"
            sub.mkdir()
            (sub / "f").write_bytes(b"x" * 4096)
        for i in range(12):
            (root / f"file_{i:02d}").write_bytes(b"y" * (4096 * (i + 1)))

        same_fs = self.mod.Filesystem(root)
        with mock.patch.object(self.mod, "TOP_LIMIT", 5):
            found, unfinished, skipped = self.mod.recent_writes([str(root)], 5.0, time.time(), same_fs)
        self.assertEqual(skipped, 0)
        self.assertGreaterEqual(unfinished, 10)
        self.assertLessEqual(len(found), 10)
        # Direct files bypass dir_heap, so the largest direct file is still found.
        self.assertIn(str(root / "file_11"), [path for _, _, path in found])

        # STACK_LIMIT caps pending subdirectories inside measure().
        deep = self.base / "wide_sub"
        deep.mkdir()
        for i in range(10):
            (deep / f"child_{i}").mkdir()
        with mock.patch.object(self.mod, "STACK_LIMIT", 3):
            _, _, finished = self.mod.measure(
                str(deep), set(), same_fs, time.monotonic() + 5.0, time.time(),
            )
        self.assertFalse(finished)

    def test_time_limit_and_multi_disk_total_budget(self):
        # Verify TOTAL_LOOK_LIMIT + LOOK_MARGIN stays well inside TimeoutStartSec=5min (300s).
        service_text = SERVICE.read_text()
        self.assertIn("TimeoutStartSec=5min", service_text)
        self.assertLessEqual(self.mod.TOTAL_LOOK_LIMIT + self.mod.LOOK_MARGIN, 240)

        # Verify recent_writes cuts short when the deadline passes.
        root = self.base / "timed"
        for i in range(8):
            (root / f"d{i}").mkdir(parents=True)
            (root / f"d{i}/f").write_bytes(b"x" * 4096)
        same_fs = self.mod.Filesystem(root)
        ticks = iter([100.0, 100.0, 100.5, 100.5, 100.5, 100.5, 100.5, 100.5, 100.5, 100.5, 100.5, 100.5])
        with mock.patch.object(time, "monotonic", side_effect=lambda: next(ticks, 200.0)):
            _, unfinished, _ = self.mod.recent_writes([str(root)], 0.1, time.time(), same_fs)
        self.assertGreater(unfinished, 0)

        # Verify multiple disks with huge look_seconds share TOTAL_LOOK_LIMIT fairly.
        self.config.write_text(
            f'notify_command = ["{self.fake}"]\n'
            'look_seconds = 600\n'
            + "".join(
                f'[[disk]]\nname = "Disk {i}"\npath = "{root}"\n'
                f'warn_used_percent = [60]\nrearm_used_percent = 50\nlook_in = ["{root}"]\n'
                for i in range(3)
            )
        )
        budgets = []
        clock = [1000.0]

        def fake_recent(folders, seconds, now, same_fs, partial=None):
            budgets.append(seconds)
            clock[0] += seconds
            return [], 1, 0

        def fake_read(disk_self):
            disk_self.free = 20 * MIB
            disk_self.used_percent = 70.0
            disk_self.room = 30.0

        with mock.patch.object(self.mod, "TOTAL_LOOK_LIMIT", 120.0), \
             mock.patch.object(time, "monotonic", side_effect=lambda: clock[0]), \
             mock.patch.object(self.mod.Disk, "read", fake_read), \
             mock.patch.object(self.mod, "recent_writes", side_effect=fake_recent):
            self.run_main()

        self.assertEqual(len(budgets), 3)
        self.assertAlmostEqual(sum(budgets), 120.0, delta=0.1)
        for budget in budgets:
            self.assertAlmostEqual(budget, 40.0, delta=0.1)

    def test_change_reports_real_age_for_old_samples(self):
        now = 1_700_000_000.0
        hour, day = self.mod.HOUR, self.mod.DAY
        free = 10 * 10**9

        text_8h = self.mod.change([[now - 8 * hour, 20 * 10**9]], free, now, hour)
        self.assertNotIn("in the last hour", text_8h)
        self.assertIn("in the last 8 h", text_8h)

        text_90m = self.mod.change([[now - 90 * 60, 20 * 10**9]], free, now, hour)
        self.assertNotIn("in the last hour", text_90m)
        self.assertIn("in the last 1 h 30 min", text_90m)

        text_1h = self.mod.change([[now - hour, 20 * 10**9]], free, now, hour)
        self.assertIn("in the last hour", text_1h)

        text_3d = self.mod.change([[now - 3 * day, 20 * 10**9]], free, now, day)
        self.assertNotIn("in the last day", text_3d)
        self.assertIn("in the last 3 d", text_3d)

        text_1d = self.mod.change([[now - day, 20 * 10**9]], free, now, day)
        self.assertIn("in the last day", text_1d)

    def test_problem_lines_do_not_repeat_when_notifications_fail(self):
        good_script = self.fake.read_text()
        self.fake.write_text("#!/bin/sh\nexit 1\n")

        # 1. Settings problem with failing notifier writes PROBLEM only once.
        self.config.write_text(f'notify_command = ["{self.fake}"]\n')
        for _ in range(3):
            err = self.run_main(expect=1)
            self.assertIn("<3>notification could not be sent:", err)
        self.assertEqual(self.report.read_text().count("PROBLEM with the settings"), 1)
        self.assertEqual(self.notes(), [])

        # Once notifier works, one notification is sent without duplicating PROBLEM.
        self.fake.write_text(good_script)
        self.run_main(expect=1)
        self.run_main(expect=1)
        self.assertEqual(self.report.read_text().count("PROBLEM with the settings"), 1)
        self.assertEqual(len(self.notes()), 1)

        # Fixing settings logs OK even when earlier notifications failed.
        self.config.write_text(
            f'notify_command = ["{self.fake}"]\n'
            '[[disk]]\nname = "Test disk"\npath = "/"\nwarn_used_percent = [60]\nrearm_used_percent = 50\n'
        )
        with mock.patch.object(self.mod.Disk, "read", lambda d: setattr(d, "free", 80 * MIB)
                               or setattr(d, "used_percent", 20.0) or setattr(d, "room", 80.0)):
            self.run_main()
        self.assertIn("OK the settings can be read again", self.report.read_text())

        # 2. Unreadable disk with failing notifier writes PROBLEM only once.
        self.fake.write_text("#!/bin/sh\nexit 1\n")
        with mock.patch.object(self.mod.Disk, "read", side_effect=OSError("not mounted")):
            for _ in range(3):
                err = self.run_main()
                self.assertIn("<3>notification could not be sent:", err)
        self.assertEqual(self.report.read_text().count("PROBLEM Test disk"), 1)
        # Recovery still logs OK even though notification never succeeded.
        with mock.patch.object(self.mod.Disk, "read", lambda d: setattr(d, "free", 80 * MIB)
                               or setattr(d, "used_percent", 20.0) or setattr(d, "room", 80.0)):
            self.run_main()
        self.assertIn("OK Test disk can be read again", self.report.read_text())

    def test_report_trimming(self):
        self.report.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        line = "2026-01-01T00:00:00Z OLD-LINE-{:06d} " + ("x" * 60) + "\n"
        count = (self.mod.REPORT_LIMIT // len(line.format(0))) + 100
        fd = os.open(self.report, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            os.write(fd, "".join(line.format(i) for i in range(count)).encode())
        finally:
            os.close(fd)
        self.assertGreater(self.report.stat().st_size, self.mod.REPORT_LIMIT)

        where = self.mod.report([self.report], "WARNING freshly appended")
        self.assertEqual(where, self.report)
        size_after = self.report.stat().st_size
        self.assertLess(size_after, self.mod.REPORT_LIMIT)
        self.assertEqual(self.report.stat().st_mode & 0o777, 0o600)
        lines = self.report.read_text().splitlines()
        self.assertNotIn("OLD-LINE-000000", lines[0])
        self.assertTrue(lines[0].startswith("2026-01-01T00:00:00Z OLD-LINE-"), lines[0])
        self.assertIn(f"OLD-LINE-{count - 1:06d}", lines[-2])
        self.assertIn("WARNING freshly appended", lines[-1])


class DiskSpaceWarning(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        status, reason = probe_mount_namespace()
        if status == "unavailable":
            print(f"SKIP: disk-space-warning namespace tests skipped: {reason}", file=sys.stderr, flush=True)
            raise unittest.SkipTest(reason)
        if status == "can_unshare":
            hint = "run via 'unshare -Urm python3 -I -B tests/test_disk_space_warning.py' or 'python3 -B -m unittest tests.test_disk_space_warning'"
            print(f"SKIP: disk-space-warning namespace tests skipped: {hint}", file=sys.stderr, flush=True)
            raise unittest.SkipTest(hint)

    def setUp(self):
        keep = tempfile.TemporaryDirectory(dir="/dev/shm")
        self.addCleanup(keep.cleanup)
        self.base = Path(keep.name)
        self.disk, self.state = self.base / "disk", self.base / "state"
        self.report, self.shown = self.base / "log/report.log", self.base / "shown"
        self.mount(self.disk, "100m")
        self.fake = self.base / "notify"
        self.fake.write_text(f'#!/bin/sh\nshift\nprintf "%s|%s\\n" "$1" "$2" >> {self.shown}\n')
        self.fake.chmod(0o755)
        self.configure()

    def mount(self, path, size):
        path.mkdir(parents=True, exist_ok=True)
        subprocess.run(["mount", "-t", "tmpfs", "-o", f"size={size}", "tmpfs", path], check=True, timeout=10)
        self.addCleanup(subprocess.run, ["umount", "-l", path], check=False, timeout=10)

    def configure(self, lines='warn_used_percent = [60, 80]\nrearm_used_percent = 50',
                  look=True, path=None, name="Test disk", top=""):
        look_in = f'look_in = ["{self.disk}"]' if look else ""
        (self.base / "config.toml").write_text(
            f'notify_command = ["{self.fake}"]\n{top}\n[[disk]]\nname = "{name}"\n'
            f'path = "{path or self.disk}"\n{lines}\n{look_in}\n')

    def fill(self, mib, name="big/file"):
        path = self.disk / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(bytes(mib * MIB))

    def run_it(self, expect=0, script=SCRIPT, **more):
        done = subprocess.run(
            ["/usr/bin/python3", "-I", "-B", script, "--config", self.base / "config.toml",
             "--state", self.state, "--report", self.report],
            capture_output=True, text=True, env={"PATH": "/usr/bin", **more}, timeout=30)
        self.assertEqual(done.returncode, expect, done.stderr)
        return done

    def notes(self):
        return self.shown.read_text().splitlines() if self.shown.exists() else []

    def test_each_line_warns_once_and_only_recovery_rearms(self):
        for mib, expected in ((40, 0), (65, 1), (65, 1), (85, 2), (65, 2), (55, 2),
                              (65, 2), (45, 2), (65, 3)):
            self.fill(mib)
            self.run_it()
            self.assertEqual(len(self.notes()), expected, f"at {mib}%")

    def test_jump_past_both_lines_warns_once(self):
        self.fill(85)
        self.run_it()
        self.run_it()
        self.assertEqual(len(self.notes()), 1)

    def test_free_space_lines(self):
        self.configure('warn_free = ["0.02 GB", "0.01 GB"]\nrearm_free = "0.03 GB"', look=False)
        for mib, expected in ((70, 0), (85, 1), (78, 1), (93, 2), (60, 2), (85, 3)):
            self.fill(mib)
            self.run_it()
            self.assertEqual(len(self.notes()), expected, f"with {mib} MiB used")
        self.assertNotIn("CAUSE", self.report.read_text())

    def test_folder_names_stay_out_of_the_notification(self):
        self.fill(65, "secret-project/file")
        self.run_it()
        self.assertNotIn("secret", "".join(self.notes()))
        self.assertIn("secret-project", self.report.read_text())
        self.assertEqual(self.report.stat().st_mode & 0o777, 0o600)

    def test_large_file_directly_in_a_searched_folder_is_named(self):
        (self.disk / "image.raw").write_bytes(bytes(70 * MIB))
        self.run_it()
        self.assertRegex(self.report.read_text(), r"0\.1 GB changed of 0\.1 GB  '.*/image\.raw'")

    def test_searched_folder_inside_another_is_counted_once(self):
        config = self.base / "config.toml"
        config.write_text(config.read_text().replace(
            "look_in = [", f'look_in = ["{self.disk}/outer/inner/", '))
        (self.disk / "outer/inner/run").mkdir(parents=True)
        self.fill(55, "outer/inner/run/file")
        self.fill(20, "outer/other")
        self.run_it()
        found = {line.split("  ")[-1]: line.split()[0]
                 for line in self.report.read_text().splitlines() if " changed of " in line}
        self.assertEqual(found, {f"'{self.disk}/outer/inner/run'": "0.1",
                                 f"'{self.disk}/outer'": "0.0"})

    def test_second_mount_inside_searched_folder_is_not_counted(self):
        direct_other = self.disk / "other-mount"
        self.mount(direct_other, "100m")
        (direct_other / "huge.bin").write_bytes(bytes(70 * MIB))
        nested_other = self.disk / "sub/nested-mount"
        self.mount(nested_other, "100m")
        (nested_other / "also-huge.bin").write_bytes(bytes(70 * MIB))
        self.fill(65, "own-data/file")
        self.run_it()
        report_text = self.report.read_text()
        self.assertIn("own-data", report_text)
        self.assertNotIn("other-mount", report_text)
        self.assertNotIn("nested-mount", report_text)

    def test_works_while_the_temporary_disk_is_full(self):
        script_copy = self.base / "disk-space-warning"
        shutil.copy2(SCRIPT, script_copy)
        full = self.base / "full"
        self.mount(full, "1m")
        with self.assertRaises(OSError):
            (full / "x").write_bytes(bytes(2 * MIB))
        self.assertEqual(os.statvfs(full).f_bavail, 0)
        for place in ("/tmp", "/var/tmp"):
            subprocess.run(["mount", "--bind", full, place], check=True, timeout=10)
            self.addCleanup(subprocess.run, ["umount", "-l", place], check=False, timeout=10)
        self.fill(65)
        self.run_it(script=script_copy, TMPDIR=str(full))
        self.assertEqual(len(self.notes()), 1)
        self.assertIn("CAUSE", self.report.read_text())

    def test_full_state_folder_notifies_once_and_runs_cause_search(self):
        self.mount(self.state, "1m")
        with self.assertRaises(OSError):
            (self.state / "fill").write_bytes(bytes(2 * MIB))
        self.assertEqual(os.statvfs(self.state).f_bavail, 0)
        self.fill(65, "real-cause/file")
        self.run_it()
        self.run_it()
        self.assertEqual(len(self.notes()), 1)
        report_text = self.report.read_text()
        self.assertIn("CAUSE", report_text)
        self.assertIn("real-cause", report_text)

    def test_full_state_and_report_folders_hide_causes_and_avoid_details_none(self):
        self.mount(self.state, "1m")
        with self.assertRaises(OSError):
            (self.state / "fill").write_bytes(bytes(2 * MIB))
        self.assertEqual(os.statvfs(self.state).f_bavail, 0)
        self.report = self.disk / "log/report.log"
        self.fill(1, "log/x")
        with self.assertRaises(OSError):
            self.fill(200, "secret-folder/fill")
        done = self.run_it()
        self.assertEqual(len(self.notes()), 1)
        self.assertNotIn("Details: None", self.notes()[0])
        self.assertIn("No report file could be written.", self.notes()[0])
        self.assertNotIn("secret-folder", self.notes()[0])
        self.assertIn("<3>no state file can be written", done.stderr)
        self.assertIn("<3>no report file can be written; cause details omitted", done.stderr)
        self.assertNotIn("secret-folder", done.stderr)

    def test_full_report_disk_falls_back(self):
        self.report = self.disk / "log/report.log"
        self.fill(1, "log/x")
        with self.assertRaises(OSError):
            self.fill(200)
        self.run_it()
        self.assertIn(str(self.state / "report.log"), self.notes()[0])
        self.assertIn("WARNING", (self.state / "report.log").read_text())

    def test_missing_disk_is_reported_once(self):
        gone = self.base / "gone"
        gone.mkdir()
        self.configure(path=gone)
        self.run_it()
        self.run_it()
        self.assertEqual(len(self.notes()), 1)
        self.assertIn("can't be read", self.notes()[0])
        self.mount(gone, "10m")
        self.run_it()
        self.assertIn("can be read again", self.report.read_text())

    def test_bad_settings_are_reported_once(self):
        for text in ("[[disk]", "", '[[disk]]\nname = "a"\npath = "/"\nwarn_free = ["1 GB"]',
                     '[[disk]]\nname = "a"\npath = "/"\nwarn_used_percent = [80, 60]\n'
                     'rearm_used_percent = 40',
                     '[[disk]]\nname = "a"\npath = "/"\nwarn_used_percent = [80, 80]\n'
                     'rearm_used_percent = 40',
                     '[[disk]]\nname = "a"\npath = "/"\nwarn_used_percent = [105]\n'
                     'rearm_used_percent = 40',
                     '[[disk]]\nname = "a"\npath = "/"\nwarn_used_percent = [nan]\n'
                     'rearm_used_percent = 40',
                     '[[disk]]\nname = "a"\npath = "/"\nwarn_free = ["5 GB"]\n'
                     'rearm_free = "4 GB"',
                     '[[disk]]\nname = "a"\npath = "/"\nwarn_free = ["5 GB", "5 GB"]\n'
                     'rearm_free = "10 GB"',
                     '[[disk]]\nname = "a"\npath = "/"\nwarn_used_percent = [80]\n'
                     'rearm_used_percent = 40\nlook_in = "/tmp"',
                     f'look_seconds = {"1" + "0" * 400}\n[[disk]]\nname = "a"\npath = "/"\n'
                     'warn_used_percent = [80]\nrearm_used_percent = 40',
                     '[[disk]]\nname = "a\\u0000b"\npath = "/"\n'
                     'warn_used_percent = [80]\nrearm_used_percent = 40',
                     "disk = 3"):
            (self.base / "config.toml").write_text(f'notify_command = ["{self.fake}"]\n{text}')
            self.run_it(expect=1)
        self.assertEqual(len(self.notes()), 1)
        self.assertEqual(self.report.read_text().count("PROBLEM"), 1)
        self.configure()
        self.run_it()
        self.assertIn("settings can be read again", self.report.read_text())

    def test_failed_notification_is_tried_again_and_logs_priority_3(self):
        self.fill(65)
        good = self.fake.read_text()
        self.fake.write_text("#!/bin/sh\nexit 1\n")
        done = self.run_it()
        self.assertIn("<3>notification could not be sent:", done.stderr)
        self.run_it()
        self.assertEqual(self.report.read_text().count("WARNING"), 1)
        self.fake.write_text(good)
        self.run_it()
        self.run_it()
        self.assertEqual(len(self.notes()), 1)

    def test_failed_notification_does_not_repeat_problem_lines(self):
        gone = self.base / "gone"
        gone.mkdir()
        self.configure(path=gone)
        self.fake.write_text("#!/bin/sh\nexit 1\n")
        done = self.run_it()
        self.assertIn("<3>notification could not be sent:", done.stderr)
        self.run_it()
        self.assertEqual(self.report.read_text().count("PROBLEM"), 1)

    def test_only_one_run_at_a_time(self):
        import fcntl
        self.state.mkdir()
        with open(self.state / "lock", "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.fill(65)
            self.run_it()
        self.assertEqual(self.notes(), [])

    def test_changes_over_an_hour_and_a_day(self):
        now = time.time()
        self.state.mkdir()
        free = 100 * MIB
        (self.state / "state.json").write_text(json.dumps({"disks": {"Test disk": {"samples": [
            [now - 86400, free], [now - 3600, 50 * MIB], [now - 60, 20 * MIB]]}}}))
        self.fill(85)
        self.run_it()
        self.assertRegex(self.report.read_text(),
                         r"fell 0\.0 GB in the last hour; fell 0\.1 GB in the last day")

    def test_old_sample_reports_real_age(self):
        now = time.time()
        self.state.mkdir()
        (self.state / "state.json").write_text(json.dumps({"disks": {"Test disk": {"samples": [
            [now - 8 * 3600, 90 * MIB]]}}}))
        self.fill(85)
        self.run_it()
        warning = next(line for line in self.report.read_text().splitlines() if " WARNING " in line)
        self.assertNotIn("in the last hour", warning)
        self.assertIn("in the last 8 h", warning)

    def test_damaged_state_still_warns(self):
        self.state.mkdir()
        (self.state / "state.json").write_text("{")
        self.fill(65)
        self.run_it()
        self.assertEqual(len(self.notes()), 1)

    def test_malformed_state_entries_do_not_silence_warnings(self):
        self.state.mkdir()
        (self.state / "state.json").write_text(json.dumps({"disks": {
            "Test disk": {"samples": [[time.time() - 60, None]]},
        }}))
        self.fill(65)
        self.run_it()
        self.assertEqual(len(self.notes()), 1)

    def test_disk_named_like_internal_state_key(self):
        self.configure(name="settings_problem")
        self.fill(65)
        self.run_it()
        self.run_it()
        self.assertEqual(len(self.notes()), 1)
        self.fill(40)
        self.run_it()
        self.assertNotIn("settings can be read again", self.report.read_text())
        self.assertIn("OK settings_problem:", self.report.read_text())

    def test_time_limit_cuts_search_short(self):
        self.configure(top="look_seconds = 0.000001")
        for i in range(200):
            d = self.disk / f"d{i:03d}"
            d.mkdir()
            (d / "f").write_bytes(b"x" * 1024)
        self.fill(65)
        self.run_it()
        self.assertIn("not searched to the end", self.report.read_text())

    def test_report_trimming(self):
        mod = load_script_module()
        self.report.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        line = "2026-01-01T00:00:00Z OLD-{:06d} " + ("x" * 60) + "\n"
        count = (mod.REPORT_LIMIT // len(line.format(0))) + 100
        fd = os.open(self.report, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            os.write(fd, "".join(line.format(i) for i in range(count)).encode())
        finally:
            os.close(fd)
        self.fill(65)
        self.run_it()
        self.assertLess(self.report.stat().st_size, mod.REPORT_LIMIT)
        self.assertEqual(self.report.stat().st_mode & 0o777, 0o600)
        text = self.report.read_text()
        self.assertNotIn("OLD-000000", text)
        self.assertIn("WARNING Test disk:", text)


def load_tests(loader, standard_tests, pattern):
    status, detail = probe_mount_namespace()
    if status == "can_unshare" and os.environ.get(_IN_USERNS_ENV) != "1":
        class UnsharedRunner(unittest.TestCase):
            def test_run_in_mount_namespace(self):
                done = subprocess.run(
                    [*detail, sys.executable, "-I", "-B", str(Path(__file__).resolve()), "-v"],
                    env={**os.environ, _IN_USERNS_ENV: "1"},
                    timeout=120,
                )
                self.assertEqual(done.returncode, 0, "unshared disk-space-warning test suite failed")

        suite = unittest.TestSuite()
        suite.addTest(UnsharedRunner("test_run_in_mount_namespace"))
        return suite
    return standard_tests


if __name__ == "__main__":
    status, detail = probe_mount_namespace()
    if status == "can_unshare" and os.environ.get(_IN_USERNS_ENV) != "1":
        done = subprocess.run(
            [*detail, sys.executable, "-I", "-B", str(Path(__file__).resolve()), *sys.argv[1:]],
            env={**os.environ, _IN_USERNS_ENV: "1"},
            timeout=120,
        )
        sys.exit(done.returncode)
    unittest.main()
