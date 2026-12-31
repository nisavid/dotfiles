"""claude-helper-transcripts against made-up Claude Code data in scratch folders.

Nothing here reads the real Claude Code data, held-names file or desktop app
records: every run gets a scratch HOME and explicit places. All project names
are made up.
"""

from __future__ import annotations

import contextlib
import ctypes
import datetime
import errno
import importlib.machinery
import importlib.util
import io
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import traceback
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "home/private_dot_local/bin/executable_claude-helper-transcripts"
DAY = 86400
PROJECT = "-made-up-src-plain-widget"
SESSION = "11111111-2222-4333-8444-555555555555"
OTHER_SESSION = "99999999-2222-4333-8444-555555555555"
HELPER = "a0123456789abcdef"
SENTINEL = "fixture-content-must-not-be-printed"


def load_module():
    sys.dont_write_bytecode = True
    loader = importlib.machinery.SourceFileLoader("claude_helper_transcripts", str(SCRIPT))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[loader.name] = module
    loader.exec_module(module)
    return module


tool = load_module()
REAL_FSYNC = os.fsync


def iso(epoch: float) -> str:
    moment = datetime.datetime.fromtimestamp(epoch, datetime.timezone.utc)
    return moment.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def unpack(path: Path) -> bytes | None:
    result = subprocess.run(["zstd", "-dcq"], input=path.read_bytes(), capture_output=True)
    return result.stdout if result.returncode == 0 else None


def fstype_of(path: Path) -> str | None:
    if not sys.platform.startswith("linux"):
        return None
    resolved = os.path.realpath(path)
    best_mount, best_type = "", None
    try:
        with open("/proc/self/mountinfo", encoding="utf-8") as stream:
            for line in stream:
                left, sep, right = line.partition(" - ")
                if not sep:
                    continue
                fields = left.split()
                if len(fields) < 5:
                    continue
                mount = re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), fields[4])
                fstype = right.split()[0]
                if (resolved == mount or resolved.startswith(mount.rstrip("/") + "/")) and len(mount) >= len(best_mount):
                    best_mount, best_type = mount, fstype
    except OSError:
        return None
    return best_type


def find_ext4_base() -> tuple[Path | None, str]:
    candidates = [("HOME", Path.home())]
    tmpdir = os.environ.get("TMPDIR")
    if tmpdir:
        candidates.append(("TMPDIR", Path(tmpdir)))
    reasons = []
    for label, root in candidates:
        if not root.is_dir():
            reasons.append(f"{label} ({root}) is not a directory")
            continue
        fstype = fstype_of(root)
        if fstype != "ext4":
            reasons.append(f"{label} ({root}) is on {fstype or 'unknown'}, not ext4")
            continue
        if not os.access(root, os.W_OK | os.X_OK):
            reasons.append(f"{label} ({root}) is on ext4 but not writable")
            continue
        try:
            probe = tempfile.mkdtemp(prefix=".claude-helper-ext4-probe.", dir=root)
            os.rmdir(probe)
            return root, ""
        except OSError as error:
            reasons.append(f"{label} ({root}) is on ext4 but cannot create a folder ({error.strerror or error})")
    if not tmpdir:
        reasons.append("TMPDIR is not set")
    return None, "; ".join(reasons)


class Case(unittest.TestCase):
    SCRATCH_DIR: Path | None = None

    def setUp(self):
        scratch = tempfile.TemporaryDirectory(
            prefix=".claude-helper-transcripts." if self.SCRATCH_DIR else "claude-helper-transcripts.",
            dir=self.SCRATCH_DIR,
        )
        self.addCleanup(scratch.cleanup)
        self.addCleanup(self.unlock, Path(scratch.name))
        self.scratch = Path(scratch.name).resolve()
        # Waiting for the disk shows nothing here and is slow on a busy one.
        no_wait = mock.patch.object(os, "fsync", lambda descriptor: None)
        no_wait.start()
        self.addCleanup(no_wait.stop)
        self.home = self.scratch / "home"
        self.data = self.home / ".claude"
        self.projects = self.data / "projects"
        self.state = self.home / ".local/state/claude-data/helper-transcripts"
        self.held = self.home / ".config/claude-data/held-projects"
        self.held.parent.mkdir(parents=True)
        self.held.write_text("none\n")
        self.app = self.scratch / "app-sessions"
        self.records = self.scratch / "records"
        self.records.mkdir()
        self.projects.mkdir(parents=True)
        self.app_record("local_1", cwd="/made-up/src/unrelated", cliSessionId=OTHER_SESSION)

    @staticmethod
    def unlock(root: Path):
        for folder, _, _ in os.walk(root):
            os.chmod(folder, 0o700)

    # Fixtures

    def app_record(self, name: str, **fields):
        path = self.app / "account" / "organization" / f"{name}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"sessionId": name, "title": SENTINEL, **fields}))
        return path

    def session(self, project=PROJECT, session=SESSION, cwd="/made-up/src/plain-widget"):
        main = self.projects / project / f"{session}.jsonl"
        main.parent.mkdir(parents=True, exist_ok=True)
        main.write_text(json.dumps({"type": "user", "cwd": cwd, "timestamp": iso(time.time() - 90 * DAY)}) + "\n")
        os.utime(main, (time.time() - 90 * DAY,) * 2)
        return main

    def helper(self, agent=HELPER, project=PROJECT, session=SESSION, days=30.0, mtime_days=None,
               cwd="/made-up/src/plain-widget", lines=200, timestamps=True):
        if not (self.projects / project / f"{session}.jsonl").exists():
            self.session(project, session)
        path = self.projects / project / session / "subagents" / f"agent-{agent}.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        last = time.time() - days * DAY
        entries = []
        for number in range(lines):
            entry = {"type": "assistant", "agentId": agent, "cwd": cwd, "text": f"{SENTINEL} {number}"}
            if timestamps:
                entry["timestamp"] = iso(last - lines + number + 1)
            entries.append(json.dumps(entry) + "\n")
        path.write_text("".join(entries))
        path.chmod(0o640)
        mtime = time.time() - (days if mtime_days is None else mtime_days) * DAY
        # Odd nanoseconds show whether whole times are kept.
        os.utime(path, ns=(int(mtime) * 10**9 + 123456789, int(mtime) * 10**9 + 987654321))
        return path

    def packed(self, path: Path) -> Path:
        return path.with_name(path.name + ".zst")

    def tree(self) -> dict[str, bytes]:
        return {str(path.relative_to(self.projects)): path.read_bytes()
                for path in self.projects.rglob("*") if path.is_file()}

    def manifest(self) -> list[dict]:
        path = self.state / "manifest.jsonl"
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    # Running

    def argv(self, command, *options):
        if command == "restore":
            return [command, *map(str, options)]
        places = [] if "--records" in options else ["--records", str(self.records)]
        return [command, "--app-sessions", str(self.app), *places, *map(str, options)]

    def environment(self, **extra):
        return {"PATH": os.environ["PATH"], "HOME": str(self.home), **extra}

    def run_tool(self, command, *options, code=0, allow_non_linux=False, **environment):
        """Run in this process, so that tests can replace parts of the tool."""
        if command == "compress" and not sys.platform.startswith("linux") and code != 2 and not allow_non_linux:
            self.skipTest("compress requires Linux file leases")
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, self.environment(**environment), clear=True), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                status = tool.main(self.argv(command, *options))
            except SystemExit as error:
                status = error.code
        self.out, self.err = out.getvalue(), err.getvalue()
        self.assertEqual(status, code, f"stdout:\n{self.out}\nstderr:\n{self.err}")
        self.assertNotIn(SENTINEL, self.out + self.err)
        return self.out

    def assert_untouched(self, path: Path, reason: str, *options, code=0):
        before = self.tree()
        self.run_tool("compress", "--verbose", *options, code=code)
        self.assertEqual(self.tree(), before)
        self.assertIn(reason, self.out + self.err)
        self.assertIn(path.name, self.out + self.err)

    def assert_compressed(self, path: Path, content: bytes):
        self.assertFalse(path.exists())
        self.assertEqual(unpack(self.packed(path)), content)

    def spawn_blocking_writer(self, path: Path | str, payload: str = '{"more": 1}\n'):
        """Start a child process that opens path for append (blocking on a write lease) and writes payload."""
        proc = subprocess.Popen(
            [sys.executable, "-c",
             "import os, sys\n"
             "sys.stdout.write('go\\n')\n"
             "sys.stdout.flush()\n"
             "fd = os.open(sys.argv[1], os.O_WRONLY | os.O_APPEND)\n"
             "os.write(fd, sys.argv[2].encode())\n"
             "os.close(fd)\n",
             str(path), payload],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.assertEqual(proc.stdout.readline().strip(), "go")
        # Give the child time to enter os.open() and block on the kernel lease.
        time.sleep(0.05)
        return proc

    def trigger_nonblock_break(self, path: Path | str, flags: int):
        """Trigger a Linux lease break from a separate process without blocking."""
        subprocess.run(
            [sys.executable, "-c",
             "import os, sys\n"
             "try:\n"
             "    os.close(os.open(sys.argv[1], int(sys.argv[2])))\n"
             "except OSError:\n"
             "    pass\n",
             str(path), str(flags)],
            check=True)


class Selection(Case):
    def test_only_helper_transcripts_are_ever_selected(self):
        chosen = self.helper()
        session = chosen.parents[1]
        project = session.parent
        old = time.time() - 400 * DAY
        entry = json.dumps({"timestamp": iso(old), "text": "x" * 4000}) + "\n"
        others = [
            project / f"{SESSION}.jsonl",
            project / f"{SESSION}.orphaned-20260101T000000-ab.jsonl",
            project / f"agent-{HELPER}.jsonl",
            session / f"agent-{HELPER}.jsonl",
            session / "subagents" / f"agent-{HELPER}.meta.json",
            session / "subagents" / f"agent-{HELPER}.prefix.json",
            session / "subagents" / "other.jsonl",
            session / "subagents" / "agent-.jsonl",
            session / "subagents" / f"agent-{HELPER}.jsonl.bak",
            session / "subagents" / f"my-agent-{HELPER}.jsonl",
            session / "subagents" / "workflows" / "wf_1" / f"agent-{HELPER}.jsonl",
            session / "subagents" / "workflows" / "wf_1" / "journal.jsonl",
            session / "subagents" / "model-calls" / "calls.jsonl.record",
            session / "tool-results" / f"agent-{HELPER}.jsonl",
            session / "tool-results" / "result.txt",
            session / "workflows" / f"agent-{HELPER}.jsonl",
            project / "memory" / "MEMORY.md",
            project / "memory" / f"agent-{HELPER}.jsonl",
            project / "memory" / "subagents" / f"agent-{HELPER}.jsonl",
            self.projects / "subagents" / f"agent-{HELPER}.jsonl",
            self.data / "subagents" / f"agent-{HELPER}.jsonl",
        ]
        for path in others:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(entry)
            os.utime(path, (old, old))
        before = {path: (path.read_bytes(), path.stat().st_mtime_ns) for path in others}
        self.assertIn("Would compress 1 file,", self.run_tool("dry-run"))
        self.run_tool("compress")
        self.assertIn("Compressed 1 file,", self.out)
        self.assertEqual({path: (path.read_bytes(), path.stat().st_mtime_ns) for path in others}, before)
        self.assertEqual([path.name for path in self.data.rglob("*.zst")], [f"{chosen.name}.zst"])

    def test_a_helper_without_a_main_transcript_is_skipped(self):
        path = self.helper()
        (self.projects / PROJECT / f"{SESSION}.jsonl").unlink()
        self.assert_untouched(path, "no main transcript")

    def test_links_are_not_followed_and_linked_files_are_skipped(self):
        path = self.helper()
        outside = self.scratch / "outside"
        shutil.move(str(self.projects / PROJECT), outside)
        (self.projects / PROJECT).symlink_to(outside)
        self.assertIn("Would compress 0 files", self.run_tool("dry-run"))
        (self.projects / PROJECT).unlink()
        shutil.move(str(outside), self.projects / PROJECT)
        real = self.scratch / "real.jsonl"
        shutil.move(str(path), real)
        path.symlink_to(real)
        self.assert_untouched(path, "not a plain file")
        path.unlink()
        shutil.move(str(real), path)
        os.link(path, self.scratch / "second-name")
        self.assert_untouched(path, "hard links")

    def test_age_comes_from_the_last_timestamp(self):
        old = self.helper("aold0", days=14.01, mtime_days=0)
        new = self.helper("anew0", days=13.99, mtime_days=300)
        self.run_tool("compress", "--verbose")
        self.assertFalse(old.exists())
        self.assertTrue(new.exists())
        self.assertIn("too recent", self.out)

    def test_age_without_a_timestamp_comes_from_the_file(self):
        old = self.helper("aold0", timestamps=False, days=15)
        new = self.helper("anew0", timestamps=False, days=13)
        nested = self.helper("anested0", timestamps=False, days=13)
        with nested.open("a") as stream:
            stream.write(json.dumps({"message": {"timestamp": iso(time.time() - 300 * DAY)}}) + "\n")
        os.utime(nested, (time.time() - 13 * DAY,) * 2)
        self.run_tool("compress")
        self.assertFalse(old.exists())
        self.assertTrue(new.exists())
        self.assertTrue(nested.exists())

    def test_a_file_that_does_not_parse_counts_from_the_newer_date(self):
        path = self.helper(days=30)
        with path.open("a") as stream:
            stream.write('{"timestamp": "2026-')
        self.assert_untouched(path, "too recent")

    def test_the_age_is_a_setting(self):
        path = self.helper(days=5)
        self.run_tool("dry-run", "--min-age-days", 6)
        self.assertIn("Would compress 0 files", self.out)
        self.run_tool("dry-run", "--min-age-days", 4)
        self.assertIn("Would compress 1 file,", self.out)
        self.run_tool("dry-run", CLAUDE_HELPER_MIN_AGE_DAYS="4")
        self.assertIn("Would compress 1 file,", self.out)
        self.run_tool("compress", "--min-age-days", 0, code=2)
        self.assertTrue(path.exists())

    def test_a_file_swapped_to_directory_or_fifo_before_age_read_is_skipped(self):
        for kind in ("directory", "fifo"):
            for command in ("dry-run", "compress"):
                if command == "compress" and not sys.platform.startswith("linux"):
                    continue
                with self.subTest(kind=kind, command=command):
                    shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
                    shutil.rmtree(self.state, ignore_errors=True)
                    first = self.helper("a1111111", days=40)
                    second = self.helper("a2222222", days=30)
                    second_bytes = second.read_bytes()
                    real_open = tool.open_for_reading
                    swapped = False

                    def swap_before_open(open_path, *args, **kwargs):
                        nonlocal swapped
                        if not swapped and open_path == str(first):
                            swapped = True
                            first.unlink()
                            if kind == "directory":
                                first.mkdir()
                            else:
                                os.mkfifo(first)
                        return real_open(open_path, *args, **kwargs)

                    with mock.patch.object(tool, "open_for_reading", swap_before_open):
                        self.run_tool(command, "--verbose")
                    self.assertTrue(swapped)
                    self.assertIn("not a plain file", self.out)
                    self.assertTrue(first.is_dir() if kind == "directory" else stat.S_ISFIFO(first.lstat().st_mode))
                    if command == "compress":
                        self.assert_compressed(second, second_bytes)
                    else:
                        self.assertIn("Would compress 1 file,", self.out)

    def test_the_data_folder_is_a_setting(self):
        self.helper()
        moved = self.scratch / "moved"
        shutil.move(str(self.data), moved)
        self.run_tool("dry-run", code=3)
        self.run_tool("dry-run", CLAUDE_CONFIG_DIR=str(moved))
        self.assertIn("Would compress 1 file,", self.out)


class DryRun(Case):
    def test_it_lists_and_changes_nothing(self):
        path = self.helper()
        self.helper("anew0", days=1)
        before = self.tree()
        times = {name: (self.projects / name).stat().st_mtime_ns for name in before}
        self.run_tool("dry-run")
        self.assertIn(f"~/.claude/projects/{PROJECT}/{SESSION}/subagents/{path.name}", self.out)
        self.assertNotIn("anew0", self.out)
        self.assertEqual(self.tree(), before)
        self.assertEqual({name: (self.projects / name).stat().st_mtime_ns for name in before}, times)
        self.assertFalse((self.home / ".local").exists())

    def test_it_reports_interrupted_work_without_touching_it(self):
        path = self.helper()
        self.packed(path).with_name(path.name + ".zst.partial").write_bytes(b"half")
        aside = self.helper("aaside0")
        os.rename(aside, str(aside) + ".original")
        before = self.tree()
        self.run_tool("dry-run")
        self.assertEqual(self.tree(), before)
        self.assertEqual(self.out.count("interrupted run"), 2)
        self.assertIn("Would compress 2 files", self.out)


class RoundTrip(Case):
    def test_restore_returns_identical_bytes_times_and_permissions(self):
        path = self.helper()
        path.chmod(0o604)
        content, before = path.read_bytes(), path.stat()
        attributes = hasattr(os, "setxattr")
        if attributes:
            try:
                os.setxattr(path, "user.made-up", b"kept")
            except OSError:
                attributes = False
        self.run_tool("compress")
        self.assert_compressed(path, content)
        packed = self.packed(path).stat()
        self.assertEqual((packed.st_mode, packed.st_mtime_ns, packed.st_uid, packed.st_gid),
                         (before.st_mode, before.st_mtime_ns, before.st_uid, before.st_gid))
        self.assertLess(packed.st_size, before.st_size)
        self.run_tool("restore", HELPER)
        after = path.stat()
        self.assertEqual(
            (after.st_mode, after.st_mtime_ns, after.st_atime_ns, after.st_uid, after.st_gid),
            (before.st_mode, before.st_mtime_ns, before.st_atime_ns, before.st_uid, before.st_gid))
        if attributes:
            self.assertEqual(os.getxattr(path, "user.made-up"), b"kept")
        self.assertEqual(path.read_bytes(), content)
        self.assertEqual([p.name for p in path.parent.iterdir()], [path.name])

    @unittest.skipUnless(sys.platform == "linux" and shutil.which("setfacl"), "needs POSIX access lists")
    def test_access_lists_are_kept_and_not_gained(self):
        listed, bare = self.helper("alisted0"), self.helper("abare0")
        user = str(os.getuid() + 1)
        if subprocess.run(["setfacl", "-m", f"u:{user}:r", str(listed)], capture_output=True).returncode:
            self.skipTest("the scratch file system has no access lists")
        subprocess.run(["setfacl", "-d", "-m", f"u:{user}:rwx", str(bare.parent)], check=True)
        before = [tool.attributes_of(path) for path in (listed, bare)]
        self.run_tool("compress")
        self.assertEqual([tool.attributes_of(self.packed(path)) for path in (listed, bare)], before)
        self.run_tool("restore", listed, bare)
        self.assertEqual([tool.attributes_of(path) for path in (listed, bare)], before)

    def test_the_manifest_records_each_change_privately(self):
        path = self.helper()
        size = path.stat().st_size
        self.run_tool("compress")
        self.run_tool("restore", path)
        first, second = self.manifest()
        self.assertEqual((first["action"], second["action"]), ("compressed", "restored"))
        self.assertEqual((first["path"], first["size"]), (str(path), size))
        self.assertEqual(first["sha256"], second["sha256"])
        self.assertEqual(stat.S_IMODE(self.state.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE((self.state / "manifest.jsonl").stat().st_mode), 0o600)

    def test_a_restored_file_counts_its_days_from_the_restore(self):
        path = self.helper(days=300)
        self.run_tool("compress")
        self.run_tool("restore", HELPER)
        self.assert_untouched(path, "too recent")
        with mock.patch.object(tool.time, "time", return_value=time.time() + 13.9 * DAY):
            self.assert_untouched(path, "too recent")
        content = path.read_bytes()
        with mock.patch.object(tool.time, "time", return_value=time.time() + 14.1 * DAY):
            self.run_tool("compress")
        self.assert_compressed(path, content)

    def test_restore_takes_an_agent_id_or_either_path(self):
        path = self.helper()
        shown = f"~/{path.relative_to(self.home)}"
        for target in (HELPER, f"agent-{HELPER}", path, self.packed(path), shown, f"{shown}.zst"):
            self.run_tool("compress")
            self.assertFalse(path.exists())
            self.run_tool("restore", target)
            self.assertTrue(path.exists())
            shutil.rmtree(self.state)
        # Bare file names (ending in .jsonl or .jsonl.zst) work from inside the subagents folder.
        previous_cwd = os.getcwd()
        try:
            os.chdir(path.parent)
            for bare in (self.packed(path).name, path.name):
                self.run_tool("compress")
                self.assertFalse(path.exists())
                self.run_tool("restore", bare)
                self.assertTrue(path.exists())
                shutil.rmtree(self.state)
        finally:
            os.chdir(previous_cwd)
        self.assertIn("is not compressed", self.run_tool("restore", HELPER))

    def test_restore_changes_nothing_when_a_target_is_unknown_or_ambiguous(self):
        path = self.helper()
        twin = self.helper(session=OTHER_SESSION)
        self.run_tool("compress")
        before = self.tree()
        self.run_tool("restore", path, "anope0", code=2)
        self.run_tool("restore", HELPER, code=2)
        self.assertIn("more than one", self.err)
        self.run_tool("restore", self.projects / PROJECT / f"{SESSION}.jsonl", code=2)
        self.assertEqual(self.tree(), before)
        self.run_tool("restore", twin)
        self.assertTrue(twin.exists())
        self.assertFalse(path.exists())

    def test_restore_works_without_the_manifest_or_the_held_names(self):
        path = self.helper()
        content, before = path.read_bytes(), path.stat()
        self.run_tool("compress")
        shutil.rmtree(self.state)
        self.held.unlink()
        self.run_tool("restore", HELPER)
        self.assertEqual(path.read_bytes(), content)
        self.assertEqual((path.stat().st_mode, path.stat().st_mtime_ns), (before.st_mode, before.st_mtime_ns))

    def test_restore_keeps_a_damaged_or_replaced_compressed_file(self):
        path = self.helper()
        self.run_tool("compress")
        packed = self.packed(path)
        good = packed.read_bytes()
        replaced = subprocess.run(["zstd", "-cq"], input=b"something else\n", capture_output=True).stdout
        for content in (good[:-20], b"", b"not zstd at all", replaced):
            packed.write_bytes(content)
            self.run_tool("restore", HELPER, code=1)
            self.assertEqual({p.name: p.read_bytes() for p in path.parent.iterdir()}, {packed.name: content})
        packed.write_bytes(good)
        self.run_tool("restore", HELPER)
        self.assertTrue(path.exists())

    def test_restore_ignores_stale_prior_cycle_manifest_entry_after_restore(self):
        path = self.helper(days=40)
        self.run_tool("compress")
        self.run_tool("restore", HELPER)
        with path.open("a") as stream:
            stream.write(json.dumps({"timestamp": iso(time.time() - 40 * DAY), "text": "cycle 2"}) + "\n")
        updated = path.read_bytes()
        packed = self.packed(path)
        real_sync = tool.sync_folder
        tripped = False

        def fail_publish_sync(folder):
            nonlocal tripped
            if not tripped and folder == str(path.parent) and packed.exists() and Path(f"{path}.original").exists():
                tripped = True
                raise KeyboardInterrupt
            return real_sync(folder)

        with mock.patch.object(tool.time, "time", return_value=time.time() + 15 * DAY), \
                mock.patch.object(tool, "sync_folder", fail_publish_sync):
            self.run_tool("compress", code=3)
        self.assertTrue(tripped)
        self.assertTrue(path.exists() and packed.exists())
        path.unlink()
        self.run_tool("restore", HELPER, code=0)
        self.assertTrue(path.exists() and not packed.exists())
        self.assertEqual(path.read_bytes(), updated)

    def test_a_file_that_would_not_shrink_is_kept(self):
        path = self.helper(lines=1)
        path.write_bytes(b"{}")
        os.utime(path, (time.time() - 30 * DAY,) * 2)
        self.assert_untouched(path, "would not get smaller")

    def test_a_damaged_manifest_stops_the_run(self):
        path = self.helper()
        self.state.mkdir(parents=True)
        manifest = self.state / "manifest.jsonl"
        for bad in ("not json\n", "[]\n", '{"action": "restored"}\n',
                    json.dumps({"action": "restored", "path": str(path), "time": "soon"}) + "\n",
                    json.dumps({"action": "compressed", "path": str(path), "time": iso(time.time()),
                                "mode": 0o600, "mtime_ns": 0, "atime_ns": 0, "size": 1}) + "\n",
                    '{"damaged": true}\r' + json.dumps({"action": "restored", "path": str(path),
                                                        "time": iso(time.time()), "sha256": "0" * 64}) + "\n"):
            manifest.write_bytes(bad.encode())
            for command, *options in (["dry-run"], ["compress"], ["restore", HELPER]):
                self.run_tool(command, *options, code=3)
                self.assertIn("damaged at line 1", self.err)
                self.assertIn("move it aside", self.err)
                self.assertIn("zstd's checksum", self.err)
            self.assertEqual(manifest.read_bytes(), bad.encode())
            self.assertTrue(path.exists())
        # A run cut off while it wrote its last entry leaves a line without an end.
        manifest.write_text('{"action": "rest')
        self.run_tool("compress")
        self.assertEqual([entry["action"] for entry in self.manifest()], ["compressed"])

    def test_the_manifest_may_not_be_in_the_projects_folder(self):
        self.helper()
        self.run_tool("compress", "--state-dir", self.projects / PROJECT, code=2)

    def test_restore_all_restores_every_compressed_helper_and_leftover(self):
        first = self.helper("afirst0", session=SESSION)
        second = self.helper("asecond0", session=OTHER_SESSION)
        plain = self.helper("aplain0", days=1)
        leftover_helper = self.helper("aleft0", days=1)
        before = {p: (p.read_bytes(), p.stat()) for p in (first, second, plain, leftover_helper)}
        self.run_tool("compress")
        self.assertFalse(first.exists() or second.exists())
        self.assertTrue(plain.exists() and leftover_helper.exists())
        partial = self.packed(leftover_helper).with_name(leftover_helper.name + ".zst.partial")
        partial.write_bytes(b"half")
        self.run_tool("restore", "--all")
        for path in (first, second):
            self.assertTrue(path.exists())
            self.assertFalse(self.packed(path).exists())
            content, stat_before = before[path]
            stat_after = path.stat()
            self.assertEqual(path.read_bytes(), content)
            self.assertEqual(
                (stat_after.st_mode, stat_after.st_mtime_ns, stat_after.st_atime_ns),
                (stat_before.st_mode, stat_before.st_mtime_ns, stat_before.st_atime_ns))
        self.assertFalse(partial.exists())
        self.assertEqual(plain.read_bytes(), before[plain][0])
        self.assertEqual(leftover_helper.read_bytes(), before[leftover_helper][0])
        self.run_tool("restore", "--all")
        self.assertIn("No compressed helper transcripts found.", self.out)

    def test_restore_all_reports_problems_while_restoring_other_helpers(self):
        good = self.helper("agood0", session=SESSION)
        damaged = self.helper("abad0", session=OTHER_SESSION)
        good_bytes = good.read_bytes()
        self.run_tool("compress")
        self.packed(damaged).write_bytes(b"corrupt")
        self.run_tool("restore", "--all", code=1)
        self.assertTrue(good.exists())
        self.assertEqual(good.read_bytes(), good_bytes)
        self.assertFalse(damaged.exists())
        self.assertEqual(self.packed(damaged).read_bytes(), b"corrupt")

        # Unlinking plain between present(plain) and open_for_reading(plain) in both-forms restore
        # reports a per-file problem (exit 1) and still restores other helpers.
        shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
        shutil.rmtree(self.state, ignore_errors=True)
        first = self.helper("a1111111", session=SESSION)
        second = self.helper("a2222222", session=OTHER_SESSION)
        first_bytes, second_bytes = first.read_bytes(), second.read_bytes()
        self.run_tool("compress")
        first.write_bytes(first_bytes)
        real_open = tool.open_for_reading
        unlinked = False

        def unlink_before_open(open_path, *args, **kwargs):
            nonlocal unlinked
            if not unlinked and open_path == str(first):
                unlinked = True
                first.unlink()
            return real_open(open_path, *args, **kwargs)

        with mock.patch.object(tool, "open_for_reading", unlink_before_open):
            self.run_tool("restore", "--all", code=1)
        self.assertTrue(unlinked)
        self.assertIn("changed during restore", self.err)
        self.assertFalse(first.exists())
        self.assertEqual(unpack(self.packed(first)), first_bytes)
        self.assertTrue(second.exists() and not self.packed(second).exists())
        self.assertEqual(second.read_bytes(), second_bytes)

    def test_standalone_zstd_fallback_restores_without_the_tool(self):
        doc = (ROOT / "docs/CLAUDE_CODE_DATA.md").read_text()
        blocks = re.findall(r"```shell\n(.*?)```", doc, flags=re.DOTALL)
        matches = [block.strip() for block in blocks if "zstd -d --rm" in block]
        self.assertEqual(len(matches), 1)
        command = matches[0]

        normal = self.helper("anormal0", session=SESSION)
        normal.chmod(0o604)
        readonly = self.helper("areadonly0", session=SESSION)
        readonly.chmod(0o400)
        later = self.helper("azlater0", session=SESSION)
        later.chmod(0o604)
        saved = {p: (p.read_bytes(), p.stat()) for p in (normal, readonly, later)}
        clash = self.helper("aclash0", session=OTHER_SESSION)
        self.run_tool("compress")
        good_frame = self.packed(normal).read_bytes()
        clash.write_bytes(b'{"new": true}\n')
        clash_packed = self.packed(clash).read_bytes()
        corrupt = normal.parent / "agent-acorrupt0.jsonl.zst"
        corrupt.write_bytes(b"not zstd")
        truncated = normal.parent / "agent-atrunc0.jsonl.zst"
        truncated.write_bytes(good_frame[:-20])
        bad_checksum_bytes = bytearray(good_frame)
        bad_checksum_bytes[-1] ^= 0xFF
        bad_checksum = normal.parent / "agent-abadsum0.jsonl.zst"
        bad_checksum.write_bytes(bytes(bad_checksum_bytes))
        memory_decoy = self.projects / PROJECT / "memory" / "subagents" / "agent-amem0.jsonl.zst"
        memory_decoy.parent.mkdir(parents=True)
        memory_decoy.write_bytes(good_frame)
        nested_decoy = normal.parent / "workflows" / "wf_1" / "agent-anest0.jsonl.zst"
        nested_decoy.parent.mkdir(parents=True)
        nested_decoy.write_bytes(good_frame)

        result = subprocess.run(["sh", "-c", f"umask 077\n{command}"],
                                env=self.environment(), capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        for path, (expected_bytes, expected_stat) in saved.items():
            self.assertTrue(path.exists(), path.name)
            self.assertFalse(self.packed(path).exists(), path.name)
            self.assertEqual(path.read_bytes(), expected_bytes)
            self.assertEqual((path.stat().st_mode, path.stat().st_mtime_ns),
                             (expected_stat.st_mode, expected_stat.st_mtime_ns))
        self.assertEqual(clash.read_bytes(), b'{"new": true}\n')
        self.assertEqual(self.packed(clash).read_bytes(), clash_packed)
        for bad, raw in ((corrupt, b"not zstd"),
                         (truncated, good_frame[:-20]),
                         (bad_checksum, bytes(bad_checksum_bytes))):
            self.assertEqual(bad.read_bytes(), raw)
            self.assertFalse(bad.with_suffix("").exists())
        self.assertTrue(memory_decoy.exists() and not memory_decoy.with_suffix("").exists())
        self.assertTrue(nested_decoy.exists() and not nested_decoy.with_suffix("").exists())

    def test_piped_script_fallback_restores_all_and_leftovers(self):
        doc = (ROOT / "docs/CLAUDE_CODE_DATA.md").read_text()
        self.assertIn("python3 - restore --all", doc)
        compressed = self.helper("apiped0", session=SESSION)
        compressed.chmod(0o604)
        compressed_bytes, compressed_stat = compressed.read_bytes(), compressed.stat()
        self.run_tool("compress")
        aside_only = self.helper("aasideonly0", session=OTHER_SESSION, days=1)
        aside_bytes, aside_stat = aside_only.read_bytes(), aside_only.stat()
        os.rename(aside_only, f"{aside_only}.original")

        result = subprocess.run(
            [sys.executable, "-B", "-", "restore", "--all"],
            input=SCRIPT.read_bytes(), env=self.environment(), capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr.decode(errors="replace"))
        self.assertTrue(compressed.exists() and not self.packed(compressed).exists())
        after = compressed.stat()
        self.assertEqual(
            (after.st_mode, after.st_mtime_ns, after.st_atime_ns),
            (compressed_stat.st_mode, compressed_stat.st_mtime_ns, compressed_stat.st_atime_ns))
        self.assertEqual(compressed.read_bytes(), compressed_bytes)
        self.assertTrue(aside_only.exists() and not Path(f"{aside_only}.original").exists())
        self.assertEqual(aside_only.read_bytes(), aside_bytes)
        self.assertEqual((aside_only.stat().st_mode, aside_only.stat().st_mtime_ns),
                         (aside_stat.st_mode, aside_stat.st_mtime_ns))

    def test_restore_preserves_tightened_permissions_on_compressed_file(self):
        for options in (["--all"], [HELPER]):
            with self.subTest(options=options):
                shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
                shutil.rmtree(self.state, ignore_errors=True)
                path = self.helper()
                path.chmod(0o644)
                content, before = path.read_bytes(), path.stat()
                self.run_tool("compress")
                self.packed(path).chmod(0o600)
                self.run_tool("restore", *options)
                after = path.stat()
                self.assertEqual(stat.S_IMODE(after.st_mode), 0o600)
                self.assertEqual((after.st_mtime_ns, after.st_atime_ns),
                                 (before.st_mtime_ns, before.st_atime_ns))
                self.assertEqual(path.read_bytes(), content)

    def test_restore_checks_restored_file_in_place_and_packed_identity_before_delete(self):
        for kind in ("modified", "tightened", "replaced_plain", "replaced_packed"):
            with self.subTest(kind=kind):
                shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
                shutil.rmtree(self.state, ignore_errors=True)
                path = self.helper()
                path.chmod(0o644)
                content = path.read_bytes()
                self.run_tool("compress")
                packed = self.packed(path)
                packed_bytes = packed.read_bytes()
                real_put = tool.put_in_place

                def tamper(partial, target, folder):
                    real_put(partial, target, folder)
                    if kind == "modified":
                        with path.open("ab") as stream:
                            stream.write(b'{"extra": 1}\n')
                    elif kind == "tightened":
                        path.chmod(0o600)
                    elif kind == "replaced_plain":
                        path.unlink()
                        path.write_bytes(content)
                    else:
                        replacement = packed.with_name("replacement.zst")
                        replacement.write_bytes(packed_bytes)
                        os.replace(replacement, packed)

                with mock.patch.object(tool, "put_in_place", tamper):
                    self.run_tool("restore", HELPER, code=1)
                self.assertTrue(path.exists())
                self.assertTrue(packed.exists())
                self.assertEqual(packed.read_bytes(), packed_bytes)

        # On a pre-publish failure, .partial is deleted only while .zst still matches the held descriptor.
        shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
        shutil.rmtree(self.state, ignore_errors=True)
        path = self.helper()
        self.run_tool("compress")
        packed = self.packed(path)
        packed_bytes = packed.read_bytes()
        real_zstd = tool.run_zstd

        def replace_packed_and_fail(arguments, source, target, check_lease=None):
            real_zstd(arguments, source, target, check_lease=check_lease)
            replacement = packed.with_name("replacement.zst")
            replacement.write_bytes(packed_bytes)
            os.replace(replacement, packed)
            raise tool.Stop("made-up failure")

        with mock.patch.object(tool, "run_zstd", replace_packed_and_fail):
            self.run_tool("restore", HELPER, code=1)
        self.assertTrue(packed.exists())
        self.assertTrue(Path(f"{path}.partial").exists())

    def test_restore_both_forms_same_content_keeps_plain_attributes_and_rechecks(self):
        path = self.helper()
        path.chmod(0o644)
        content = path.read_bytes()
        self.run_tool("compress")
        packed = self.packed(path)
        packed.chmod(0o600)
        path.write_bytes(content)
        path.chmod(0o644)
        plain_mtime_ns = int((time.time() - 2 * DAY) * 10**9) + 13579
        os.utime(path, ns=(plain_mtime_ns, plain_mtime_ns))

        # First confirm a concurrent change before unlink keeps both.
        real_add = tool.Manifest.add

        def mutate_on_add(manifest, action, *args, **kwargs):
            result = real_add(manifest, action, *args, **kwargs)
            if action == "restored":
                with path.open("ab") as stream:
                    stream.write(b'{"race": 1}\n')
            return result

        with mock.patch.object(tool.Manifest, "add", mutate_on_add):
            self.run_tool("restore", HELPER, code=1)
        self.assertTrue(path.exists() and packed.exists())
        self.assertEqual(path.read_bytes(), content + b'{"race": 1}\n')

        # Unlinking and recreating plain while plain_fd is held open is also caught before deleting .zst.
        path.write_bytes(content)
        orig_plain_ino = path.lstat().st_ino
        replaced_bytes = b'{"replaced_during_restore": true}\n'

        def replace_on_add(manifest, action, *args, **kwargs):
            result = real_add(manifest, action, *args, **kwargs)
            if action == "restored":
                path.unlink()
                path.write_bytes(replaced_bytes)
            return result

        with mock.patch.object(tool.Manifest, "add", replace_on_add):
            self.run_tool("restore", HELPER, code=1)
        self.assertIn("changed during restore", self.err)
        self.assertNotEqual(path.lstat().st_ino, orig_plain_ino)
        self.assertEqual(path.read_bytes(), replaced_bytes)
        self.assertEqual(unpack(packed), content)

        # Now restore an exact-match pair with differing attributes: plain's own attributes stay.
        path.write_bytes(content)
        path.chmod(0o644)
        os.utime(path, ns=(plain_mtime_ns, plain_mtime_ns))
        self.run_tool("restore", HELPER)
        self.assertTrue(path.exists() and not packed.exists())
        after = path.stat()
        self.assertEqual(stat.S_IMODE(after.st_mode), 0o644)
        self.assertEqual(after.st_mtime_ns, plain_mtime_ns)
        self.assertEqual(path.read_bytes(), content)
        self.assertEqual(self.manifest()[-1]["action"], "restored")

        # Real kernel os.fsync on an O_RDONLY 0400 fd succeeds in both-forms restore.
        path.chmod(0o640)
        with mock.patch.object(tool.time, "time", return_value=time.time() + 15 * DAY):
            self.run_tool("compress")
        self.assertTrue(packed.exists())
        self.assert_compressed(path, content)
        path.write_bytes(content)
        path.chmod(0o400)
        plain_fsyncs = 0

        def real_fsync_spy(fd):
            nonlocal plain_fsyncs
            REAL_FSYNC(fd)
            if os.path.samestat(os.fstat(fd), path.lstat()):
                plain_fsyncs += 1

        try:
            with mock.patch.object(os, "fsync", real_fsync_spy):
                self.run_tool("restore", HELPER)
            self.assertEqual(plain_fsyncs, 1)
            self.assertIn(f"Restored ~/{path.relative_to(self.home)}", self.out)
            self.assertTrue(path.exists() and not packed.exists())
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o400)
            self.assertEqual(path.read_bytes(), content)
        finally:
            if path.exists():
                path.chmod(0o600)

    def test_restore_flushes_before_deleting_packed(self):
        # 1. Single-file restore: flush partial, record+flush manifest, publish, flush restored file and folder, unlink .zst, sync folder.
        path = self.helper()
        content = path.read_bytes()
        packed = self.packed(path)
        partial = Path(f"{path}.partial")
        manifest_path = self.state / "manifest.jsonl"
        self.run_tool("compress")
        events: list[str] = []
        real_sync = tool.sync_folder
        real_put = tool.put_in_place
        real_add = tool.Manifest.add
        real_unlink = os.unlink

        def spy_fsync(fd):
            st = os.fstat(fd)
            if partial.exists() and os.path.samestat(st, partial.lstat()):
                events.append("fsync_partial")
            elif path.exists() and os.path.samestat(st, path.lstat()):
                events.append("fsync_plain")
            elif manifest_path.exists() and os.path.samestat(st, manifest_path.lstat()):
                events.append("fsync_manifest")

        def spy_sync(folder):
            if folder == str(path.parent):
                events.append("sync_folder")
            return real_sync(folder)

        def spy_put(src, dst, folder):
            events.append("put_in_place")
            return real_put(src, dst, folder)

        def spy_add(manifest, action, *args, **kwargs):
            events.append(f"manifest_{action}")
            return real_add(manifest, action, *args, **kwargs)

        def spy_unlink(target, *args, **kwargs):
            if str(target) == str(packed):
                events.append("unlink_packed")
            return real_unlink(target, *args, **kwargs)

        with mock.patch.object(tool.os, "fsync", spy_fsync), \
                mock.patch.object(tool, "sync_folder", spy_sync), \
                mock.patch.object(tool, "put_in_place", spy_put), \
                mock.patch.object(tool.Manifest, "add", spy_add), \
                mock.patch.object(tool.os, "unlink", spy_unlink):
            self.run_tool("restore", HELPER)
        self.assertEqual(path.read_bytes(), content)
        self.assertEqual(events, [
            "fsync_partial", "manifest_restored", "fsync_manifest",
            "put_in_place", "sync_folder", "fsync_plain", "sync_folder",
            "unlink_packed", "sync_folder",
        ])

        # 2. Both-forms restore: flush plain and folder, record+flush manifest, unlink .zst, sync folder.
        shutil.rmtree(self.state, ignore_errors=True)
        self.run_tool("compress")
        path.write_bytes(content)
        events.clear()
        with mock.patch.object(tool.os, "fsync", spy_fsync), \
                mock.patch.object(tool, "sync_folder", spy_sync), \
                mock.patch.object(tool.Manifest, "add", spy_add), \
                mock.patch.object(tool.os, "unlink", spy_unlink):
            self.run_tool("restore", HELPER)
        self.assertEqual(path.read_bytes(), content)
        self.assertEqual(events, [
            "fsync_plain", "sync_folder", "manifest_restored", "fsync_manifest",
            "unlink_packed", "sync_folder",
        ])

    def test_documented_hand_merge_directions_keep_every_line(self):
        doc = (ROOT / "docs/CLAUDE_CODE_DATA.md").read_text()
        self.assertIn('never** redirect a join onto', doc)
        blocks = [b.strip() for b in re.findall(r"```shell\n(.*?)```", doc, flags=re.DOTALL)]
        zst_blocks = [b for b in blocks if 'zstd -dc "$X.jsonl.zst"' in b]
        orig_blocks = [b for b in blocks if '"$X.jsonl.original"' in b]
        self.assertEqual(len(zst_blocks), 1)
        self.assertEqual(len(orig_blocks), 1)
        zst_cmd, orig_cmd = zst_blocks[0], orig_blocks[0]

        shells = [shell for shell in ("sh", "bash", "zsh") if shutil.which(shell)]
        self.assertIn("sh", shells)

        def pack_bytes(data: bytes) -> bytes:
            return subprocess.run(["zstd", "-cq"], input=data, capture_output=True, check=True).stdout

        def assert_mode_600(file_path: Path):
            self.assertTrue(file_path.exists(), f"missing {file_path.name}")
            st = file_path.lstat()
            self.assertTrue(stat.S_ISREG(st.st_mode), file_path.name)
            self.assertEqual(stat.S_IMODE(st.st_mode), 0o600, f"{file_path.name}: {oct(stat.S_IMODE(st.st_mode))}")

        def run_doc(
            shell: str,
            cmd: str,
            folder: Path,
            base: str,
            extra_path: Path | None = None,
            *,
            setup: str = "",
            trailing: str | None = None,
            via_stdin: bool = False,
            extra_env: dict[str, str] | None = None,
        ):
            env = self.environment(**(extra_env or {}))
            if extra_path is not None:
                env["PATH"] = f"{extra_path}{os.pathsep}{env['PATH']}"
            if trailing is None:
                script = f'umask 022\n{setup}X={base}\n{cmd}\nrc=$?; umask; exit $rc\n'
            else:
                script = f'umask 022\n{setup}X={base}\n{cmd}\n{trailing}\n'
            if via_stdin:
                res = subprocess.run(
                    [shell],
                    input=script, cwd=folder, env=env, capture_output=True, text=True,
                )
            else:
                res = subprocess.run(
                    [shell, "-c", script],
                    cwd=folder, env=env, capture_output=True, text=True,
                )
            if trailing is None:
                self.assertRegex(res.stdout.strip(), r"^0*22$", f"caller umask changed: {res.stdout!r} {res.stderr!r}")
            return res

        early = b'{"line": 1, "text": "early-1"}\n{"line": 2, "text": "early-2"}\n'
        early_no_nl = b'{"line": 1, "text": "early-1"}\n{"line": 2, "text": "early-2"}'
        early_cut = b'{"line": 1, "text": "early-1"}\n{"line": 2, "text": "cut'
        early_nul = b'{"line": 1, "text": "early-1"}\n{"line": 2, "text": "cut\x00'
        late = b'{"line": 3, "text": "late-1"}\n'
        disjoint_early = b'{"alpha": "first"}\n'
        disjoint_early_no_nl = b'{"alpha": "first"}'
        disjoint_late = b'{"omega": "second"}\n'

        for shell in shells:
            with self.subTest(shell=shell):
                # 1. Split merges: earlier with final newline, without final newline (complete entry,
                #    cut off mid-entry, and ending in a NUL byte), and completely disjoint copies,
                #    for both blocks.
                split_cases = [
                    ("with_nl", early, late, early + late, True),
                    ("no_nl_complete", early_no_nl, late, early_no_nl + b"\n" + late, True),
                    ("no_nl_cut", early_cut, late, early_cut + b"\n" + late, False),
                    ("no_nl_nul", early_nul, late, early_nul + b"\n" + late, False),
                    ("disjoint_with_nl", disjoint_early, disjoint_late, disjoint_early + disjoint_late, True),
                    ("disjoint_no_nl", disjoint_early_no_nl, disjoint_late, disjoint_early_no_nl + b"\n" + disjoint_late, True),
                ]
                for label, first_bytes, second_bytes, expected, all_json in split_cases:
                    for kind, cmd in (("zst", zst_cmd), ("orig", orig_cmd)):
                        with self.subTest(case=f"split_{label}_{kind}"):
                            shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
                            path = self.helper("asplit0")
                            base = path.name[:-len(".jsonl")]
                            path.write_bytes(second_bytes)
                            if kind == "zst":
                                self.packed(path).write_bytes(pack_bytes(first_bytes))
                            else:
                                Path(f"{path}.original").write_bytes(first_bytes)
                            res = run_doc(shell, cmd, path.parent, base)
                            self.assertEqual(res.returncode, 0, res.stderr)
                            got = path.read_bytes()
                            self.assertEqual(got, expected)
                            assert_mode_600(path)
                            self.assertEqual([p.name for p in path.parent.iterdir()], [path.name])
                            lines = got.splitlines()
                            if all_json:
                                self.assertEqual(len(lines), len(first_bytes.splitlines()) + len(second_bytes.splitlines()))
                                for raw_line in lines:
                                    json.loads(raw_line)
                            else:
                                # First line and all later lines remain valid JSON; cut-off line stays separate.
                                self.assertEqual(json.loads(lines[0])["line"], 1)
                                self.assertEqual(lines[1], first_bytes.splitlines()[1])
                                self.assertEqual(json.loads(lines[2])["line"], 3)

                # 2. Already complete: does not duplicate earlier lines, including when earlier lacks a final newline.
                complete_cases = [
                    ("with_nl", early, early + late),
                    ("no_nl_appended", early_no_nl, early_no_nl + b"\n" + late),
                    ("no_nl_identical", early_no_nl, early_no_nl),
                    ("no_nl_cut_finished", early_cut, early_cut + b'"}\n' + late),
                ]
                for label, first_bytes, full_bytes in complete_cases:
                    for kind, cmd in (("zst", zst_cmd), ("orig", orig_cmd)):
                        with self.subTest(case=f"complete_{label}_{kind}"):
                            shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
                            path = self.helper("afull0")
                            base = path.name[:-len(".jsonl")]
                            path.write_bytes(full_bytes)
                            if kind == "zst":
                                self.packed(path).write_bytes(pack_bytes(first_bytes))
                            else:
                                Path(f"{path}.original").write_bytes(first_bytes)
                            res = run_doc(shell, cmd, path.parent, base)
                            self.assertEqual(res.returncode, 0, res.stderr)
                            self.assertEqual(path.read_bytes(), full_bytes)
                            self.assertEqual([p.name for p in path.parent.iterdir()], [path.name])

                # 3. All three (.jsonl + .jsonl.original + .jsonl.zst): running both blocks in either order
                #    keeps early + late once with no duplicates or leftovers, with or without a final newline.
                for label, first_bytes, expected in (
                    ("with_nl", early, early + late),
                    ("no_nl", early_no_nl, early_no_nl + b"\n" + late),
                ):
                    for order_name, order in (("orig_first", (orig_cmd, zst_cmd)), ("zst_first", (zst_cmd, orig_cmd))):
                        with self.subTest(case=f"three_{label}_{order_name}"):
                            shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
                            path = self.helper("athree0")
                            base = path.name[:-len(".jsonl")]
                            path.write_bytes(late)
                            Path(f"{path}.original").write_bytes(first_bytes)
                            self.packed(path).write_bytes(pack_bytes(first_bytes))
                            for cmd in order:
                                res = run_doc(shell, cmd, path.parent, base)
                                self.assertEqual(res.returncode, 0, res.stderr)
                            self.assertEqual(path.read_bytes(), expected)
                            assert_mode_600(path)
                            self.assertEqual([p.name for p in path.parent.iterdir()], [path.name])

                # 4. Corrupt .jsonl.zst leaves .jsonl and .jsonl.zst untouched, and any leftover copy 0600.
                with self.subTest(case="corrupt_zst"):
                    shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
                    path = self.helper("acorruptzst")
                    base = path.name[:-len(".jsonl")]
                    path.write_bytes(late)
                    self.packed(path).write_bytes(b"corrupt")
                    res = run_doc(shell, zst_cmd, path.parent, base)
                    self.assertNotEqual(res.returncode, 0)
                    self.assertEqual(path.read_bytes(), late)
                    self.assertEqual(self.packed(path).read_bytes(), b"corrupt")
                    assert_mode_600(path.parent / f"{base}.earlier.jsonl")

                # 5. Empty earlier copy keeps .jsonl intact without calling head -c 0.
                for kind, cmd in (("zst", zst_cmd), ("orig", orig_cmd)):
                    shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
                    path = self.helper("aemptyorig")
                    base = path.name[:-len(".jsonl")]
                    path.write_bytes(late)
                    if kind == "zst":
                        self.packed(path).write_bytes(pack_bytes(b""))
                    else:
                        Path(f"{path}.original").write_bytes(b"")
                    res = run_doc(shell, cmd, path.parent, base)
                    self.assertEqual(res.returncode, 0, res.stderr)
                    self.assertEqual(path.read_bytes(), late)
                    self.assertEqual([p.name for p in path.parent.iterdir()], [path.name])

                # 6. Empty later copy keeps earlier copy intact without calling tail -c 0.
                for label, first_bytes, expected in (("with_nl", early, early), ("no_nl", early_no_nl, early_no_nl + b"\n")):
                    for kind, cmd in (("zst", zst_cmd), ("orig", orig_cmd)):
                        shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
                        path = self.helper("aemptylate")
                        base = path.name[:-len(".jsonl")]
                        path.write_bytes(b"")
                        if kind == "zst":
                            self.packed(path).write_bytes(pack_bytes(first_bytes))
                        else:
                            Path(f"{path}.original").write_bytes(first_bytes)
                        res = run_doc(shell, cmd, path.parent, base)
                        self.assertEqual(res.returncode, 0, res.stderr)
                        self.assertEqual(path.read_bytes(), expected)
                        assert_mode_600(path)
                        self.assertEqual([p.name for p in path.parent.iterdir()], [path.name])

                # 7. Merged-file check failure, mv failure, or rm failure leaves sources intact
                #    and any leftover temporary files mode 0600.
                real_cat = shutil.which("cat")
                real_rm = shutil.which("rm")
                assert real_cat is not None and real_rm is not None
                overlap_early = b'{"x": 1}\n{"y": 2}\n'
                overlap_late = b'{"y": 2}\n'
                failure_cases = [
                    # Same length and intact tail: only the starts-with check catches this.
                    ("bad_start", early, late, "cat",
                     f'#!/bin/sh\ncase "$1" in *.earlier.jsonl|*.original) "{real_cat}" "$1" | tr "{{" "X" ;; *) "{real_cat}" "$1" ;; esac\n'),
                    # Same length and intact head: only the ends-with check catches this.
                    ("bad_end", early, late, "cat",
                     f'#!/bin/sh\ncase "$1" in *.earlier.jsonl|*.original) "{real_cat}" "$1" ;; *) "{real_cat}" "$1" | tr "}}" "X" ;; esac\n'),
                    # Starts with early and ends with late, but shorter than their sum: only the size check catches this.
                    ("too_short_overlap", overlap_early, overlap_late, "cat",
                     f'#!/bin/sh\ncase "$1" in *.earlier.jsonl|*.original) "{real_cat}" "$1" ;; *) ;; esac\n'),
                    # All content checks pass, but mv fails: neither source is removed.
                    ("mv_fails", early, late, "mv", "#!/bin/sh\nexit 1\n"),
                ]
                for label, first_bytes, second_bytes, tool_name, stub_body in failure_cases:
                    stub_dir = self.scratch / f"stub-{shell}-{label}"
                    stub_dir.mkdir(exist_ok=True)
                    stub = stub_dir / tool_name
                    stub.write_text(stub_body)
                    stub.chmod(0o755)
                    for kind, cmd in (("zst", zst_cmd), ("orig", orig_cmd)):
                        with self.subTest(case=f"fail_{label}_{kind}"):
                            shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
                            path = self.helper("afail0")
                            base = path.name[:-len(".jsonl")]
                            path.write_bytes(second_bytes)
                            if kind == "zst":
                                packed_bytes = pack_bytes(first_bytes)
                                self.packed(path).write_bytes(packed_bytes)
                            else:
                                Path(f"{path}.original").write_bytes(first_bytes)
                            res = run_doc(shell, cmd, path.parent, base, extra_path=stub_dir)
                            self.assertNotEqual(res.returncode, 0)
                            self.assertEqual(path.read_bytes(), second_bytes)
                            assert_mode_600(path.parent / f"{base}.merged.jsonl")
                            if kind == "zst":
                                self.assertEqual(self.packed(path).read_bytes(), packed_bytes)
                                assert_mode_600(path.parent / f"{base}.earlier.jsonl")
                            else:
                                self.assertEqual(Path(f"{path}.original").read_bytes(), first_bytes)

                # Failed cleanup on the already-complete .zst branch still leaves .earlier.jsonl mode 0600.
                rm_stub_dir = self.scratch / f"stub-{shell}-rm-fails"
                rm_stub_dir.mkdir(exist_ok=True)
                rm_stub = rm_stub_dir / "rm"
                rm_stub.write_text(f'#!/bin/sh\ncase "$1" in -f) exec "{real_rm}" "$@" ;; *) exit 1 ;; esac\n')
                rm_stub.chmod(0o755)
                with self.subTest(case="fail_rm_complete_zst"):
                    shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
                    path = self.helper("afailrm")
                    base = path.name[:-len(".jsonl")]
                    full_bytes = early + late
                    packed_bytes = pack_bytes(early)
                    path.write_bytes(full_bytes)
                    self.packed(path).write_bytes(packed_bytes)
                    res = run_doc(shell, zst_cmd, path.parent, base, extra_path=rm_stub_dir)
                    self.assertNotEqual(res.returncode, 0)
                    self.assertEqual(path.read_bytes(), full_bytes)
                    self.assertEqual(self.packed(path).read_bytes(), packed_bytes)
                    assert_mode_600(path.parent / f"{base}.earlier.jsonl")

                # 8. Pre-existing 0644 temporary files are replaced with 0600 files even under set -C (noclobber).
                mv_stub_dir = self.scratch / f"stub-{shell}-mv_fails"
                for kind, cmd in (("zst", zst_cmd), ("orig", orig_cmd)):
                    with self.subTest(case=f"preexisting_temp_ok_{kind}"):
                        shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
                        path = self.helper("apreexist0")
                        base = path.name[:-len(".jsonl")]
                        path.write_bytes(late)
                        merged_tmp = path.parent / f"{base}.merged.jsonl"
                        merged_tmp.write_bytes(b"stale\n")
                        merged_tmp.chmod(0o644)
                        if kind == "zst":
                            self.packed(path).write_bytes(pack_bytes(early))
                            earlier_tmp = path.parent / f"{base}.earlier.jsonl"
                            earlier_tmp.write_bytes(b"stale\n")
                            earlier_tmp.chmod(0o644)
                        else:
                            Path(f"{path}.original").write_bytes(early)
                        res = run_doc(shell, cmd, path.parent, base, setup="set -C\n")
                        self.assertEqual(res.returncode, 0, res.stderr)
                        self.assertEqual(path.read_bytes(), early + late)
                        assert_mode_600(path)
                        self.assertEqual([p.name for p in path.parent.iterdir()], [path.name])

                    with self.subTest(case=f"preexisting_temp_fail_{kind}"):
                        shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
                        path = self.helper("apreexist1")
                        base = path.name[:-len(".jsonl")]
                        path.write_bytes(late)
                        merged_tmp = path.parent / f"{base}.merged.jsonl"
                        merged_tmp.write_bytes(b"stale\n")
                        merged_tmp.chmod(0o644)
                        if kind == "zst":
                            self.packed(path).write_bytes(pack_bytes(early))
                            earlier_tmp = path.parent / f"{base}.earlier.jsonl"
                            earlier_tmp.write_bytes(b"stale\n")
                            earlier_tmp.chmod(0o644)
                        else:
                            Path(f"{path}.original").write_bytes(early)
                        res = run_doc(shell, cmd, path.parent, base, extra_path=mv_stub_dir, setup="set -C\n")
                        self.assertNotEqual(res.returncode, 0)
                        assert_mode_600(merged_tmp)
                        if kind == "zst":
                            assert_mode_600(earlier_tmp)

                # 9. Missing either source file fails without creating stray temporary files.
                for kind, cmd in (("zst", zst_cmd), ("orig", orig_cmd)):
                    with self.subTest(case=f"missing_jsonl_{kind}"):
                        shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
                        path = self.helper("amissing0")
                        base = path.name[:-len(".jsonl")]
                        path.unlink()
                        if kind == "zst":
                            other = self.packed(path)
                            other.write_bytes(pack_bytes(early))
                        else:
                            other = Path(f"{path}.original")
                            other.write_bytes(early)
                        res = run_doc(shell, cmd, path.parent, base)
                        self.assertNotEqual(res.returncode, 0)
                        self.assertEqual([p.name for p in path.parent.iterdir()], [other.name])

                    with self.subTest(case=f"missing_earlier_{kind}"):
                        shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
                        path = self.helper("amissing1")
                        base = path.name[:-len(".jsonl")]
                        path.write_bytes(late)
                        res = run_doc(shell, cmd, path.parent, base)
                        self.assertNotEqual(res.returncode, 0)
                        self.assertEqual(path.read_bytes(), late)
                        self.assertEqual([p.name for p in path.parent.iterdir()], [path.name])

                # 10. Under set -e, successes continue and failures abort before later commands.
                for kind, cmd in (("zst", zst_cmd), ("orig", orig_cmd)):
                    for label, first_bytes, second_bytes, expected, expect_600 in (
                        ("split_nl", early, late, early + late, True),
                        ("split_no_nl", early_no_nl, late, early_no_nl + b"\n" + late, True),
                        ("complete", early, early + late, early + late, False),
                    ):
                        with self.subTest(case=f"sete_ok_{label}_{kind}"):
                            shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
                            path = self.helper("asete0")
                            base = path.name[:-len(".jsonl")]
                            path.write_bytes(second_bytes)
                            if kind == "zst":
                                self.packed(path).write_bytes(pack_bytes(first_bytes))
                            else:
                                Path(f"{path}.original").write_bytes(first_bytes)
                            res = run_doc(shell, cmd, path.parent, base, setup="set -e\n", trailing="echo AFTER")
                            self.assertEqual(res.returncode, 0, res.stderr)
                            self.assertEqual(res.stdout.strip(), "AFTER")
                            self.assertEqual(path.read_bytes(), expected)
                            if expect_600:
                                assert_mode_600(path)

                    with self.subTest(case=f"sete_fail_mv_{kind}"):
                        shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
                        path = self.helper("asete1")
                        base = path.name[:-len(".jsonl")]
                        path.write_bytes(late)
                        if kind == "zst":
                            self.packed(path).write_bytes(pack_bytes(early))
                        else:
                            Path(f"{path}.original").write_bytes(early)
                        res = run_doc(
                            shell, cmd, path.parent, base,
                            extra_path=mv_stub_dir, setup="set -e\n", trailing="echo AFTER",
                        )
                        self.assertNotEqual(res.returncode, 0)
                        self.assertNotIn("AFTER", res.stdout)

                    with self.subTest(case=f"sete_fail_missing_{kind}"):
                        shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
                        path = self.helper("asete2")
                        base = path.name[:-len(".jsonl")]
                        path.unlink()
                        if kind == "zst":
                            self.packed(path).write_bytes(pack_bytes(early))
                        else:
                            Path(f"{path}.original").write_bytes(early)
                        res = run_doc(shell, cmd, path.parent, base, setup="set -e\n", trailing="echo AFTER")
                        self.assertNotEqual(res.returncode, 0)
                        self.assertNotIn("AFTER", res.stdout)

                # 11. Both blocks pass -f to mv so a prompting mv (e.g. macOS declining overwrite of
                #     a non-writable target or mv aliased to mv -i) does not exit 0 without moving.
                real_mv = shutil.which("mv")
                assert real_mv is not None
                prompt_mv_dir = self.scratch / f"stub-{shell}-mv-prompt"
                prompt_mv_dir.mkdir(exist_ok=True)
                prompt_mv = prompt_mv_dir / "mv"
                prompt_mv.write_text(
                    "#!/bin/sh\n"
                    'if [ -n "${MV_ARGS_LOG:-}" ]; then\n'
                    '  printf "%s\\n" "$@" > "$MV_ARGS_LOG"\n'
                    "fi\n"
                    "force=0\n"
                    'for arg in "$@"; do\n'
                    '  case "$arg" in\n'
                    "    --) break ;;\n"
                    "    -f) force=1 ;;\n"
                    "    -i) force=0 ;;\n"
                    "    -*) ;;\n"
                    "    *) break ;;\n"
                    "  esac\n"
                    "done\n"
                    'if [ "$force" -eq 1 ]; then\n'
                    f'  exec "{real_mv}" "$@"\n'
                    "fi\n"
                    'printf "overwrite? " >&2\n'
                    "exit 0\n"
                )
                prompt_mv.chmod(0o755)
                for kind, cmd in (("zst", zst_cmd), ("orig", orig_cmd)):
                    for mode_label, target_mode, extra_setup, use_stdin, expect_prefix in (
                        ("readonly", 0o400, "", False, ["-f"]),
                        ("aliased_mvi", 0o600, "shopt -s expand_aliases 2>/dev/null || true\nalias mv='mv -i'\n", True, ["-i", "-f"]),
                    ):
                        with self.subTest(case=f"mv_force_{mode_label}_{kind}"):
                            shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
                            path = self.helper("amvforce0")
                            base = path.name[:-len(".jsonl")]
                            path.write_bytes(late)
                            path.chmod(target_mode)
                            if kind == "zst":
                                self.packed(path).write_bytes(pack_bytes(early))
                            else:
                                Path(f"{path}.original").write_bytes(early)
                            args_log = self.scratch / f"mv-args-{shell}-{mode_label}-{kind}"
                            args_log.unlink(missing_ok=True)
                            res = run_doc(
                                shell, cmd, path.parent, base,
                                extra_path=prompt_mv_dir, setup=extra_setup,
                                via_stdin=use_stdin, extra_env={"MV_ARGS_LOG": str(args_log)},
                            )
                            self.assertEqual(res.returncode, 0, res.stderr)
                            self.assertEqual(path.read_bytes(), early + late)
                            self.assertEqual(res.stderr, "")
                            self.assertEqual(args_log.read_text().splitlines()[:len(expect_prefix)], expect_prefix)
                            assert_mode_600(path)
                            self.assertEqual([p.name for p in path.parent.iterdir()], [path.name])

                # 12. Rerunning after a failure clears or replaces leftover temp files and preserves sources.
                rm_partial_dir = self.scratch / f"stub-{shell}-rm-partial"
                rm_partial_dir.mkdir(exist_ok=True)
                rm_partial = rm_partial_dir / "rm"
                rm_partial.write_text(
                    "#!/bin/sh\n"
                    'case "$1" in\n'
                    f'  -f) exec "{real_rm}" "$@" ;;\n'
                    "esac\n"
                    "rc=0\n"
                    'for arg in "$@"; do\n'
                    '  case "$arg" in\n'
                    "    *.earlier.jsonl) rc=1 ;;\n"
                    f'    *) "{real_rm}" "$arg" || rc=1 ;;\n'
                    "  esac\n"
                    "done\n"
                    'exit "$rc"\n'
                )
                rm_partial.chmod(0o755)

                for kind, cmd in (("zst", zst_cmd), ("orig", orig_cmd)):
                    with self.subTest(case=f"rerun_after_rm_fail_split_{kind}"):
                        shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
                        path = self.helper("arerunrm0")
                        base = path.name[:-len(".jsonl")]
                        path.write_bytes(late)
                        if kind == "zst":
                            packed_bytes = pack_bytes(early)
                            self.packed(path).write_bytes(packed_bytes)
                        else:
                            Path(f"{path}.original").write_bytes(early)
                        res = run_doc(shell, cmd, path.parent, base, extra_path=rm_stub_dir)
                        self.assertNotEqual(res.returncode, 0)
                        self.assertEqual(path.read_bytes(), early + late)
                        assert_mode_600(path)
                        self.assertFalse((path.parent / f"{base}.merged.jsonl").exists())
                        if kind == "zst":
                            self.assertEqual(self.packed(path).read_bytes(), packed_bytes)
                            assert_mode_600(path.parent / f"{base}.earlier.jsonl")
                        else:
                            self.assertEqual(Path(f"{path}.original").read_bytes(), early)
                        res = run_doc(shell, cmd, path.parent, base, setup="set -C\n")
                        self.assertEqual(res.returncode, 0, res.stderr)
                        self.assertEqual(path.read_bytes(), early + late)
                        self.assertEqual([p.name for p in path.parent.iterdir()], [path.name])

                    with self.subTest(case=f"rerun_complete_clears_stale_merged_{kind}"):
                        shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
                        path = self.helper("areruncomplete0")
                        base = path.name[:-len(".jsonl")]
                        full_bytes = early + late
                        path.write_bytes(full_bytes)
                        if kind == "zst":
                            packed_bytes = pack_bytes(early)
                            self.packed(path).write_bytes(packed_bytes)
                        else:
                            Path(f"{path}.original").write_bytes(early)
                        if os.geteuid() != 0:
                            path.chmod(0o000)
                            res = run_doc(shell, cmd, path.parent, base)
                            path.chmod(0o600)
                            self.assertNotEqual(res.returncode, 0)
                            self.assertEqual(path.read_bytes(), full_bytes)
                            assert_mode_600(path.parent / f"{base}.merged.jsonl")
                            if kind == "zst":
                                self.assertEqual(self.packed(path).read_bytes(), packed_bytes)
                                assert_mode_600(path.parent / f"{base}.earlier.jsonl")
                            else:
                                self.assertEqual(Path(f"{path}.original").read_bytes(), early)
                        else:
                            (path.parent / f"{base}.merged.jsonl").write_bytes(b"stale\n")
                            if kind == "zst":
                                (path.parent / f"{base}.earlier.jsonl").write_bytes(b"stale\n")
                        res = run_doc(shell, cmd, path.parent, base, setup="set -C\n")
                        self.assertEqual(res.returncode, 0, res.stderr)
                        self.assertEqual(path.read_bytes(), full_bytes)
                        self.assertEqual([p.name for p in path.parent.iterdir()], [path.name])

                for branch, initial_bytes in (("complete", early + late), ("split", late)):
                    with self.subTest(case=f"rerun_after_partial_rm_fail_zst_{branch}"):
                        shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
                        path = self.helper("arerunpartial0")
                        base = path.name[:-len(".jsonl")]
                        packed_bytes = pack_bytes(early)
                        path.write_bytes(initial_bytes)
                        self.packed(path).write_bytes(packed_bytes)
                        res = run_doc(shell, zst_cmd, path.parent, base, extra_path=rm_partial_dir)
                        self.assertNotEqual(res.returncode, 0)
                        self.assertEqual(path.read_bytes(), early + late)
                        self.assertTrue(self.packed(path).exists())
                        self.assertEqual(self.packed(path).read_bytes(), packed_bytes)
                        assert_mode_600(path.parent / f"{base}.earlier.jsonl")
                        res = run_doc(shell, zst_cmd, path.parent, base, setup="set -C\n")
                        self.assertEqual(res.returncode, 0, res.stderr)
                        self.assertEqual(path.read_bytes(), early + late)
                        self.assertEqual([p.name for p in path.parent.iterdir()], [path.name])

    @unittest.skipUnless(sys.platform.startswith("linux"), "compress requires Linux file leases")
    def test_manifest_removed_or_shortened_mid_run_stops_cleanly(self):
        for kind in ("removed", "shortened"):
            with self.subTest(kind=kind):
                shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
                shutil.rmtree(self.state, ignore_errors=True)
                first = self.helper("a1111111", days=40)
                second = self.helper("a2222222", days=30)
                second.chmod(0o644)
                first_bytes, second_bytes = first.read_bytes(), second.read_bytes()
                manifest_path = self.state / "manifest.jsonl"
                real_add = tool.Manifest.add
                tampered = False

                def tamper_before_second(manifest, action, helper, *args, **kwargs):
                    nonlocal tampered
                    if not tampered and action == "compressed" and helper.plain == str(second):
                        tampered = True
                        if kind == "removed":
                            manifest_path.unlink()
                        else:
                            manifest_path.write_bytes(b"")
                    return real_add(manifest, action, helper, *args, **kwargs)

                with mock.patch.object(tool.Manifest, "add", tamper_before_second):
                    self.run_tool("compress", code=3)
                self.assertTrue(tampered)
                self.assert_compressed(first, first_bytes)
                # Second file's original was put back intact and its published .zst tightened to 0600.
                self.assertEqual(second.read_bytes(), second_bytes)
                self.assertFalse(Path(f"{second}.original").exists())
                self.assertTrue(self.packed(second).exists())
                self.assertEqual(stat.S_IMODE(self.packed(second).stat().st_mode), 0o600)
                if kind == "removed":
                    self.assertFalse(manifest_path.exists())
                else:
                    raw = manifest_path.read_bytes()
                    self.assertNotIn(b"\x00", raw)
                    self.assertEqual(raw, b"")
                # Subsequent restore --all still succeeds (no NUL-damaged manifest).
                self.run_tool("restore", "--all", code=0)
                self.assertEqual(first.read_bytes(), first_bytes)
                self.assertEqual(second.read_bytes(), second_bytes)


class Interrupted(Case):
    """Loss on process death is ruled out by cutting a run off at every file-changing step in the tool."""

    STEPS = ("link", "unlink", "rename", "fsync", "utime", "ftruncate", "write",
             "fchmod", "fchown", "setxattr", "removexattr")

    def cut_off(self, arguments, step, after):
        """Run in a child that dies, as on SIGKILL, at the given change. True when it died."""
        child = os.fork()
        if child == 0:
            status = 1
            try:
                sys.stdout = sys.stderr = open(os.devnull, "w")
                count = 0

                def cut(real):
                    def call(*args, **kwargs):
                        nonlocal count
                        count += 1
                        if count == step and not after:
                            os._exit(9)
                        result = real(*args, **kwargs)
                        if count == step:
                            os._exit(9)
                        return result
                    return call

                for name in self.STEPS:
                    if not hasattr(os, name):
                        continue
                    real_fn = getattr(os, name)
                    if name == "utime" and real_fn in os.supports_fd:
                        real_utime = real_fn

                        def fd_checked_utime(*args, **kwargs):
                            assert isinstance(args[0], int), f"expected fd utime, got {args[0]!r}"
                            return real_utime(*args, **kwargs)

                        wrapped = cut(fd_checked_utime)
                        os.supports_fd.add(wrapped)
                    else:
                        wrapped = cut(real_fn)
                        if real_fn in os.supports_fd:
                            os.supports_fd.add(wrapped)
                    setattr(os, name, wrapped)
                real_open = os.open
                wrapped_open = cut(real_open)

                def cut_open(path, flags, *args, **kwargs):
                    if flags & os.O_CREAT:
                        return wrapped_open(path, flags, *args, **kwargs)
                    return real_open(path, flags, *args, **kwargs)

                os.open = cut_open
                tool.rename_no_replace = cut(tool.rename_no_replace)
                tool.run_zstd = cut(tool.run_zstd)
                environment = self.environment()
                os.environ.clear()
                os.environ.update(environment)
                status = tool.main(arguments)
            except BaseException:
                traceback.print_exc(file=sys.__stderr__)
            finally:
                os._exit(status)
        _, status = os.waitpid(child, 0)
        code = os.waitstatus_to_exitcode(status)
        self.assertIn(code, (0, 9))
        return code == 9

    def assert_nothing_lost(self, path, content, where):
        held = [p.read_bytes() for p in (path, Path(f"{path}.original")) if p.exists()]
        if self.packed(path).exists():
            held.append(unpack(self.packed(path)))
        self.assertIn(content, held, where)

    def every_cut(self, prepare, arguments, finish, min_steps=8):
        seen_pre_aside_partial = False
        for after in (False, True):
            step, more = 0, True
            while more:
                step, more = step + 1, False
                with self.subTest(step=step, after=after):
                    shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
                    shutil.rmtree(self.state, ignore_errors=True)
                    path = self.helper()
                    has_xattr = hasattr(os, "setxattr")
                    if has_xattr:
                        try:
                            os.setxattr(path, "user.made-up", b"kept")
                        except OSError:
                            has_xattr = False
                    content, before = path.read_bytes(), path.stat()
                    prepare(path, content, before, has_xattr)
                    more = self.cut_off(arguments(), step, after)
                    if Path(f"{path}.zst.partial").exists() and path.exists() and not Path(f"{path}.original").exists():
                        seen_pre_aside_partial = True
                    self.assert_nothing_lost(path, content, (step, after))
                    finish(path, content)
                    self.run_tool("restore", HELPER)
                    self.assertEqual(path.read_bytes(), content)
                    self.assertEqual((path.stat().st_mode, path.stat().st_mtime_ns),
                                     (before.st_mode, before.st_mtime_ns))
                    if has_xattr:
                        self.assertEqual(os.getxattr(path, "user.made-up"), b"kept")
                    self.assertEqual([p.name for p in path.parent.iterdir()], [path.name])
            self.assertGreater(step, min_steps)
        return seen_pre_aside_partial

    @unittest.skipUnless(sys.platform.startswith("linux"), "compress requires Linux file leases")
    def test_a_compress_cut_off_anywhere_is_finished_by_the_next(self):
        def finish(path, content):
            if self.packed(path).exists() and (path.exists() or Path(f"{path}.original").exists()):
                # Cut after publishing .zst and before deleting .original: compress puts original back
                # and keeps both for restore to settle.
                self.run_tool("compress", code=1)
                self.assertTrue(path.exists())
                self.assertFalse(Path(f"{path}.original").exists())
                self.assertTrue(self.packed(path).exists())
                self.assertIn("run restore", self.err)
            else:
                self.run_tool("compress")
                self.assert_compressed(path, content)
                self.assertEqual([p.name for p in path.parent.iterdir()], [self.packed(path).name])

        seen_pre_aside = self.every_cut(lambda *_args: None, lambda: self.argv("compress"), finish)
        self.assertTrue(seen_pre_aside)

    @unittest.skipUnless(sys.platform.startswith("linux"), "compress requires Linux file leases")
    def test_a_restore_cut_off_anywhere_loses_nothing(self):
        def finish(path, content):
            # A restored file never exists without its restore date.
            if path.exists():
                self.assertEqual(self.manifest()[-1]["action"], "restored")
            # A compress run in between keeps both if both forms exist and never loses anything.
            expected = 1 if path.exists() and self.packed(path).exists() else 0
            self.run_tool("compress", code=expected)
            self.assert_nothing_lost(path, content, "compress after a cut-off restore")

        self.every_cut(lambda *_args: self.run_tool("compress"), lambda: self.argv("restore", HELPER), finish)

    @unittest.skipUnless(sys.platform.startswith("linux"), "compress requires Linux file leases")
    def test_a_both_forms_restore_cut_off_anywhere_loses_nothing(self):
        def prepare(path, content, before, has_xattr):
            self.run_tool("compress")
            path.write_bytes(content)
            if has_xattr:
                os.setxattr(path, "user.made-up", b"kept")
            path.chmod(stat.S_IMODE(before.st_mode))
            os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))

        def finish(path, content):
            if not self.packed(path).exists():
                self.assertEqual(self.manifest()[-1]["action"], "restored")
            expected = 1 if path.exists() and self.packed(path).exists() else 0
            self.run_tool("compress", code=expected)
            self.assert_nothing_lost(path, content, "compress after a cut-off both-forms restore")

        self.every_cut(prepare, lambda: self.argv("restore", HELPER), finish, min_steps=5)

    def test_both_forms_with_the_same_content_are_settled_by_restore(self):
        path = self.helper()
        path.chmod(0o644)
        content = path.read_bytes()
        self.run_tool("compress")
        packed = self.packed(path)
        packed.chmod(0o600)
        path.write_bytes(content)
        path.chmod(0o644)
        before = self.tree()
        for command in ("dry-run", "compress"):
            self.run_tool(command, code=1)
            self.assertEqual(self.tree(), before)
            self.assertIn("run restore to settle them", self.err)
            self.assertIn(path.name, self.err)
            self.assertIn(packed.name, self.err)
        self.run_tool("restore", HELPER)
        self.assertTrue(path.exists())
        self.assertFalse(packed.exists())
        self.assertEqual(path.read_bytes(), content)
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o644)

    def test_both_forms_that_differ_are_both_kept(self):
        path = self.helper()
        content = path.read_bytes()
        self.run_tool("compress")
        packed = self.packed(path)
        packed_mtime_ns = packed.stat().st_mtime_ns
        # Includes the "starts with .zst plus extra line" case (3(a) dropped: still kept).
        for label, body, delta_ns, expected_newer in (
            ("plain_prefix_newer", content + b'{"continued": true}\n', 60 * 10**9, path.name),
            ("packed_newer", b'{"replaced": true}\n' * 10, -60 * 10**9, packed.name),
            ("same_mtime", b'{"replaced": true}\n' * 10, 0, "same modification time"),
        ):
            with self.subTest(label=label):
                path.write_bytes(body)
                os.utime(path, ns=(packed_mtime_ns + delta_ns, packed_mtime_ns + delta_ns))
                before = self.tree()
                for command in ("dry-run", "compress"):
                    self.run_tool(command, code=1)
                    self.assertEqual(self.tree(), before)
                    self.assertIn("run restore to settle them", self.err)
                self.run_tool("restore", HELPER, code=1)
                self.assertEqual(self.tree(), before)
                self.assertIn("differ", self.err)
                self.assertIn(expected_newer, self.err)
                self.assertIn(path.name, self.err)
                self.assertIn(packed.name, self.err)

    def test_both_forms_are_recognized_before_any_other_rule(self):
        path = self.helper()
        self.run_tool("compress")
        note = self.records / "note.md"
        said = "run restore to settle them"
        for content in (unpack(self.packed(path)), b'{"replaced": true}\n' * 50):
            path.write_bytes(content)
            old = time.time() - 30 * DAY
            os.utime(path, (old, old))
            before = self.tree()

            def check(*options):
                for command in ("dry-run", "compress"):
                    self.run_tool(command, *options, code=1)
                    self.assertEqual(self.tree(), before)
                    self.assertIn(said, self.err)
                    self.assertIn(path.name, self.err)

            with self.subTest(same=(content == unpack(self.packed(path))), rule="age"):
                os.utime(path)
                check("--min-age-days", 60)
                os.utime(path, (old, old))
            with self.subTest(same=(content == unpack(self.packed(path))), rule="citation"):
                note.write_text(path.name)
                check()
                note.unlink()
            with self.subTest(same=(content == unpack(self.packed(path))), rule="open"):
                holder = subprocess.Popen(
                    [sys.executable, "-c", "import sys; f = open(sys.argv[1], 'r'); print(flush=True); input()",
                     str(path)], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
                try:
                    holder.stdout.readline()
                    check()
                finally:
                    holder.communicate(b"\n")
            with self.subTest(same=(content == unpack(self.packed(path))), rule="size"):
                check("--max-size", 1)
            with self.subTest(same=(content == unpack(self.packed(path))), rule="size limit reached by an older file"):
                older = self.helper("aolder0", days=60)
                newer = self.helper("anewer0", days=50)
                self.run_tool("compress", "--max-size", older.stat().st_size, code=1)
                self.assertIn("reached its size limit", self.out)
                self.assertIn(said, self.err)
                self.assertTrue(path.exists() and newer.exists())
                newer.unlink()
                self.packed(older).unlink()
            with self.subTest(same=(content == unpack(self.packed(path))), rule="main transcript"):
                main = self.projects / PROJECT / f"{SESSION}.jsonl"
                kept = main.read_bytes()
                main.unlink()
                before.pop(str(main.relative_to(self.projects)))
                check()
                main.write_bytes(kept)

    def test_a_cut_off_restore_followed_by_compress_is_named(self):
        path = self.helper()
        self.run_tool("compress")
        packed = self.packed(path).read_bytes()
        self.run_tool("restore", HELPER)
        self.packed(path).write_bytes(packed)
        before = self.tree()
        self.run_tool("compress", code=1)
        self.assertEqual(self.tree(), before)
        self.assertIn("run restore to settle them", self.err)
        self.assertIn(path.name, self.err)
        self.assertIn(self.packed(path).name, self.err)

    def test_a_dry_run_reports_what_compress_would(self):
        path = self.helper()
        os.rename(path, f"{path}.original")
        path.write_text("{}\n")
        for command in ("dry-run", "compress"):
            self.run_tool(command, code=1)
            self.assertIn("a new transcript has its name", self.err)

    def test_a_set_aside_transcript_is_put_back_without_a_main_transcript(self):
        path = self.helper()
        os.rename(path, f"{path}.original")
        (self.projects / PROJECT / f"{SESSION}.jsonl").unlink()
        self.run_tool("compress")
        self.assertEqual([p.name for p in path.parent.iterdir()], [path.name])

    def test_a_damaged_compressed_form_never_costs_the_original(self):
        path = self.helper()
        self.packed(path).write_bytes(b"cut off")
        before = self.tree()
        self.run_tool("compress", code=1)
        self.run_tool("restore", HELPER, code=1)
        self.assertEqual(self.tree(), before)

    def test_recover_keeps_lone_partials_and_requires_live_source(self):
        path = self.helper()
        content = path.read_bytes()
        # Lone .partial or .zst.partial with no source is kept.
        for suffix in (".partial", ".zst.partial"):
            leftover = path.with_name(path.name + suffix)
            os.rename(path, leftover)
            before = self.tree()
            self.run_tool("compress", code=1)
            self.assertEqual(self.tree(), before)
            self.assertIn(f"only {leftover.name} is left", self.err)
            os.rename(leftover, path)
        # .partial beside plain (without .zst) has no live .zst source, so it is kept,
        # even when hard-linked to plain; the message notes that plain is present and .partial can be removed.
        plain_partial = Path(f"{path}.partial")
        plain_partial.write_bytes(b"half")
        before = self.tree()
        self.run_tool("compress", code=1)
        self.assertEqual(self.tree(), before)
        self.assertIn(plain_partial.name, self.err)
        self.assertIn(f"beside {path.name}", self.err)
        self.assertIn("can be removed", self.err)
        self.assertNotIn(f"only {plain_partial.name}", self.err)
        plain_partial.unlink()
        os.link(path, plain_partial)
        before = self.tree()
        self.run_tool("compress", code=1)
        self.assertEqual(self.tree(), before)
        self.assertIn(plain_partial.name, self.err)
        self.assertIn(f"beside {path.name}", self.err)
        plain_partial.unlink()
        # .zst.partial hard-linked to plain is NOT deleted.
        packed_partial = Path(f"{path}.zst.partial")
        os.link(path, packed_partial)
        self.run_tool("compress", code=1)
        self.assertTrue(path.exists() and packed_partial.exists())
        self.assertEqual(path.read_bytes(), content)
        packed_partial.unlink()
        # .partial beside .zst (crashed restore) IS cleaned up while holding .zst open,
        # including when hard-linked to plain after a fallback link/unlink crash.
        self.run_tool("compress")
        plain_partial.write_bytes(b"half")
        self.run_tool("compress")
        self.assertFalse(plain_partial.exists())
        self.assertEqual(unpack(self.packed(path)), content)
        path.write_bytes(content)
        os.link(path, plain_partial)
        self.run_tool("compress", code=1)
        self.assertFalse(plain_partial.exists())
        self.assertTrue(path.exists() and self.packed(path).exists())
        self.assertEqual(path.read_bytes(), content)
        self.assertEqual(unpack(self.packed(path)), content)

    def test_put_aside_back_file_exists_toctou_reports_clash(self):
        # 1. In recover(): FileExistsError from rename_no_replace reports clash (exit 1), not exit 3.
        path = self.helper()
        content = path.read_bytes()
        aside = Path(f"{path}.original")
        os.rename(path, aside)
        real_rnr = tool.rename_no_replace

        def race_create(source, target, *args, **kwargs):
            if source == str(aside) and target == str(path):
                path.write_bytes(b'{"new": true}\n')
            return real_rnr(source, target, *args, **kwargs)

        with mock.patch.object(tool, "rename_no_replace", race_create):
            self.run_tool("compress", code=1)
        self.assertIn("a new transcript has its name", self.err)
        self.assertEqual(aside.read_bytes(), content)
        self.assertEqual(path.read_bytes(), b'{"new": true}\n')

        # 2. In compress() post-publish rollback: FileExistsError inside put_aside_back reports clash (exit 1).
        shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
        shutil.rmtree(self.state, ignore_errors=True)
        path = self.helper()
        path.chmod(0o644)
        content = path.read_bytes()
        aside = Path(f"{path}.original")
        real_add = tool.Manifest.add

        def tighten_on_add(manifest, action, *args, **kwargs):
            result = real_add(manifest, action, *args, **kwargs)
            if action == "compressed":
                aside.chmod(0o600)
            return result

        with mock.patch.object(tool.Manifest, "add", tighten_on_add), \
                mock.patch.object(tool, "rename_no_replace", race_create):
            self.run_tool("compress", code=1)
        self.assertIn("while the original was set aside", self.err)
        self.assertEqual(aside.read_bytes(), content)
        self.assertEqual(path.read_bytes(), b'{"new": true}\n')
        self.assertTrue(self.packed(path).exists())
        self.assertEqual(stat.S_IMODE(self.packed(path).stat().st_mode), 0o600)
        # Original was NOT put back, so manifest must NOT record "undone".
        self.assertEqual([e["action"] for e in self.manifest()], ["compressed"])

    def test_late_symlink_clash_is_reported_on_later_runs(self):
        path = self.helper()
        content = path.read_bytes()
        self.run_tool("compress")
        path.symlink_to(self.scratch / "missing-target.jsonl")
        for command, options in (("dry-run", ()), ("compress", ()), ("restore", (HELPER,))):
            self.run_tool(command, *options, code=1)
            self.assertTrue(path.is_symlink())
            self.assertEqual(unpack(self.packed(path)), content)

    def test_an_error_part_way_leaves_the_original_in_place(self):
        for fail_at in (1, 2):
            with self.subTest(fail_at=fail_at):
                shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
                shutil.rmtree(self.state, ignore_errors=True)
                path = self.helper()
                before = self.tree()
                real_rnr = tool.rename_no_replace
                calls = 0

                def fail_rename(source, target, *args, **kwargs):
                    nonlocal calls
                    calls += 1
                    if calls == fail_at:
                        raise OSError(5, "made-up failure")
                    return real_rnr(source, target, *args, **kwargs)

                with mock.patch.object(tool, "rename_no_replace", fail_rename):
                    self.run_tool("compress", code=3)
                self.assertFalse(self.packed(path).exists())
                self.assertEqual(self.tree(), before)

        # An unlink error after publishing puts the original back, tightens .zst, and writes undone.
        shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
        shutil.rmtree(self.state, ignore_errors=True)
        path = self.helper()
        path.chmod(0o644)
        content = path.read_bytes()
        real_unlink = os.unlink

        def fail_aside_unlink(target, *args, **kwargs):
            if str(target) == f"{path}.original":
                raise OSError(5, "made-up failure")
            return real_unlink(target, *args, **kwargs)

        with mock.patch.object(tool.os, "unlink", fail_aside_unlink):
            self.run_tool("compress", code=3)
        self.assertEqual(path.read_bytes(), content)
        self.assertFalse(Path(f"{path}.original").exists())
        self.assertTrue(self.packed(path).exists())
        self.assertEqual(stat.S_IMODE(self.packed(path).stat().st_mode), 0o600)
        self.assertEqual([e["action"] for e in self.manifest()], ["compressed", "undone"])

    def test_an_interrupt_at_the_last_check_puts_the_original_back(self):
        # 1. Pre-publish interrupt (during wait_after_rename): puts original back, deletes partial, no .zst.
        path = self.helper()
        content = path.read_bytes()
        with mock.patch.object(tool, "wait_after_rename", side_effect=KeyboardInterrupt):
            self.run_tool("compress", code=3)
        self.assertIn("interrupted; the next run finishes or reports what was left", self.err)
        self.assertNotIn("nothing was lost", self.err)
        self.assertEqual(path.read_bytes(), content)
        self.assertFalse(Path(f"{path}.original").exists())
        self.assertFalse(self.packed(path).exists())
        self.assertFalse(Path(f"{path}.zst.partial").exists())
        self.assertEqual(self.manifest(), [])

        # 2. Post-publish interrupt before unlink: puts original back, tightens .zst to 0600, writes undone.
        shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
        shutil.rmtree(self.state, ignore_errors=True)
        path = self.helper()
        path.chmod(0o644)
        content = path.read_bytes()
        real_unlink = os.unlink

        def interrupt_before_unlink(target, *args, **kwargs):
            if str(target) == f"{path}.original":
                raise KeyboardInterrupt
            return real_unlink(target, *args, **kwargs)

        with mock.patch.object(tool.os, "unlink", interrupt_before_unlink):
            self.run_tool("compress", code=3)
        self.assertEqual(path.read_bytes(), content)
        self.assertFalse(Path(f"{path}.original").exists())
        self.assertTrue(self.packed(path).exists())
        self.assertEqual(stat.S_IMODE(self.packed(path).stat().st_mode), 0o600)
        self.assertEqual([e["action"] for e in self.manifest()], ["compressed", "undone"])

        # 3. Interrupt AFTER unlink: original is gone, manifest keeps "compressed" with NO "undone".
        shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
        shutil.rmtree(self.state, ignore_errors=True)
        path = self.helper()
        path.chmod(0o644)
        content = path.read_bytes()
        real_sync = tool.sync_folder

        def interrupt_after_unlink(folder):
            if folder == str(path.parent) and not path.exists() and not Path(f"{path}.original").exists() and self.packed(path).exists():
                raise KeyboardInterrupt
            return real_sync(folder)

        with mock.patch.object(tool, "sync_folder", interrupt_after_unlink):
            self.run_tool("compress", code=3)
        self.assertFalse(path.exists())
        self.assertFalse(Path(f"{path}.original").exists())
        self.assertEqual(unpack(self.packed(path)), content)
        self.assertEqual(stat.S_IMODE(self.packed(path).stat().st_mode), 0o644)
        self.assertEqual([e["action"] for e in self.manifest()], ["compressed"])

        # 4. Interrupt or OSError inside put_in_place() after rename_no_replace (in sync_folder):
        #    original is put back at 0644 and the already-published .zst is tightened to 0600 (and ACL stripped).
        acl_user = str(os.getuid() + 1)
        has_acl = bool(sys.platform.startswith("linux") and shutil.which("setfacl"))
        for exc in (KeyboardInterrupt(), OSError(5, "sync failed")):
            with self.subTest(case="sync_folder_in_put_in_place", exc=type(exc).__name__):
                shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
                shutil.rmtree(self.state, ignore_errors=True)
                path = self.helper()
                path.chmod(0o644)
                if has_acl and subprocess.run(["setfacl", "-m", f"u:{acl_user}:r", str(path)], capture_output=True).returncode != 0:
                    has_acl = False
                content = path.read_bytes()
                tripped = False

                def fail_publish_sync(folder):
                    nonlocal tripped
                    if not tripped and folder == str(path.parent) and self.packed(path).exists() and Path(f"{path}.original").exists():
                        tripped = True
                        raise exc
                    return real_sync(folder)

                with mock.patch.object(tool, "sync_folder", fail_publish_sync):
                    self.run_tool("compress", code=3)
                self.assertTrue(tripped)
                self.assertEqual(path.read_bytes(), content)
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o644)
                self.assertFalse(Path(f"{path}.original").exists())
                self.assertTrue(self.packed(path).exists())
                self.assertEqual(stat.S_IMODE(self.packed(path).stat().st_mode), 0o600)
                if has_acl:
                    self.assertNotIn("system.posix_acl_access", tool.attributes_of(self.packed(path)))
                    self.assertIn("system.posix_acl_access", tool.attributes_of(path))
                self.assertEqual(self.manifest(), [])

        # 5. Signal delivered during os.unlink(helper.aside) AFTER the kernel removed .original:
        #    .zst is the only remaining copy, so its 0644 mode and ACL stay intact and no "undone" is written.
        shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
        shutil.rmtree(self.state, ignore_errors=True)
        path = self.helper()
        path.chmod(0o644)
        orig_acl = None
        if has_acl and subprocess.run(["setfacl", "-m", f"u:{acl_user}:r", str(path)], capture_output=True).returncode == 0:
            orig_acl = tool.attributes_of(path).get("system.posix_acl_access")
        content = path.read_bytes()

        def interrupt_after_kernel_unlink(target, *args, **kwargs):
            if str(target) == f"{path}.original":
                real_unlink(target, *args, **kwargs)
                raise KeyboardInterrupt
            return real_unlink(target, *args, **kwargs)

        with mock.patch.object(tool.os, "unlink", interrupt_after_kernel_unlink):
            self.run_tool("compress", code=3)
        self.assertFalse(path.exists())
        self.assertFalse(Path(f"{path}.original").exists())
        self.assertEqual(unpack(self.packed(path)), content)
        self.assertEqual(stat.S_IMODE(self.packed(path).stat().st_mode), 0o644)
        if orig_acl is not None:
            self.assertEqual(tool.attributes_of(self.packed(path)).get("system.posix_acl_access"), orig_acl)
        self.assertEqual([e["action"] for e in self.manifest()], ["compressed"])
        self.assertEqual(self.manifest()[0]["mode"], 0o644)

        # 6. Interrupt in os.fsync inside Manifest.add("compressed") after os.write completes:
        #    original is put back, .zst is tightened to 0600, and manifest records "undone".
        shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
        shutil.rmtree(self.state, ignore_errors=True)
        path = self.helper()
        path.chmod(0o644)
        content = path.read_bytes()
        manifest_path = self.state / "manifest.jsonl"
        tripped = False

        def interrupt_manifest_fsync(fd):
            nonlocal tripped
            if not tripped and manifest_path.exists() and os.path.samestat(os.fstat(fd), manifest_path.stat()):
                tripped = True
                raise KeyboardInterrupt
            return None

        with mock.patch.object(tool.os, "fsync", interrupt_manifest_fsync):
            self.run_tool("compress", code=3)
        self.assertTrue(tripped)
        self.assertEqual(path.read_bytes(), content)
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o644)
        self.assertFalse(Path(f"{path}.original").exists())
        self.assertTrue(self.packed(path).exists())
        self.assertEqual(stat.S_IMODE(self.packed(path).stat().st_mode), 0o600)
        self.assertEqual([e["action"] for e in self.manifest()], ["compressed", "undone"])

    def test_only_one_run_changes_files_at_a_time(self):
        path = self.helper()
        import fcntl
        lock = os.open(self.projects, os.O_RDONLY)
        self.addCleanup(os.close, lock)
        fcntl.flock(lock, fcntl.LOCK_EX)
        for command in ("compress", "dry-run"):
            self.run_tool(command, code=3)
            self.assertIn("another run", self.err)
        self.assertTrue(path.exists())

    def test_two_data_folders_do_not_write_one_manifest_at_a_time(self):
        path = self.helper()
        other = self.scratch / "other/projects"
        other.mkdir(parents=True)
        with tool.only_run(str(other), str(self.state)):
            for command, *options in (["compress"], ["restore", HELPER]):
                self.run_tool(command, *options, code=3)
                self.assertIn("another run", self.err)
        self.assertTrue(path.exists())
        self.run_tool("compress")
        self.assertFalse(path.exists())

    @unittest.skipIf(os.geteuid() == 0, "root ignores folder permission bits")
    @unittest.skipUnless(sys.platform.startswith("linux"), "compress requires Linux file leases")
    def test_unwritable_or_unlistable_folder_and_vanishing_restore_folder_report_problem_and_continue(self):
        # 1 & 2. Oldest file's subagents/ at 0555: dry-run warns (exit 1) and lists the healthy second file;
        #        compress run twice exits 1 both times and compresses the healthy second file on run 1.
        first = self.helper("a1111111", session=SESSION, days=40)
        second = self.helper("a2222222", session=OTHER_SESSION, days=30)
        first_bytes, second_bytes = first.read_bytes(), second.read_bytes()
        first.parent.chmod(0o555)
        try:
            self.run_tool("dry-run", code=1)
            self.assertIn("Would compress 1 file,", self.out)
            self.assertIn(first.name, self.err)
            self.run_tool("compress", code=1)
            self.assertIn("Compressed 1 file,", self.out)
            self.assertIn(first.name, self.err)
            self.assertIn("nothing more was changed", self.err)
            self.assertNotIn("every form is kept", self.err)
            self.assertTrue(first.exists())
            self.assert_compressed(second, second_bytes)
            self.run_tool("compress", code=1)
            self.assertIn("Compressed 0 files,", self.out)
            self.assertIn(first.name, self.err)
            self.assertIn("nothing more was changed", self.err)
            self.assertTrue(first.exists())
        finally:
            first.parent.chmod(0o700)
        self.assertEqual(first.read_bytes(), first_bytes)

        # 3. First file's subagents/ at 0555: restore --all exits 1, restores second, keeps first compressed.
        shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
        shutil.rmtree(self.state, ignore_errors=True)
        first = self.helper("a1111111", session=SESSION, days=40)
        second = self.helper("a2222222", session=OTHER_SESSION, days=30)
        first_bytes, second_bytes = first.read_bytes(), second.read_bytes()
        self.run_tool("compress")
        first.parent.chmod(0o555)
        try:
            self.run_tool("restore", "--all", code=1)
            self.assertIn(first.name, self.err)
            self.assertIn("nothing more was changed", self.err)
            self.assertNotIn("every form is kept", self.err)
            self.assertFalse(first.exists())
            self.assertTrue(self.packed(first).exists())
            self.assertTrue(second.exists() and not self.packed(second).exists())
            self.assertEqual(second.read_bytes(), second_bytes)
        finally:
            first.parent.chmod(0o700)
        self.assertEqual(unpack(self.packed(first)), first_bytes)

        # 4. One subagents/ at 000: compress, restore --all, and restore <ID in another session>
        #    all exit 1 while processing the healthy second file; restore --all with no other files also exits 1.
        shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
        shutil.rmtree(self.state, ignore_errors=True)
        first = self.helper("a1111111", session=SESSION, days=40)
        second = self.helper("a2222222", session=OTHER_SESSION, days=30)
        second_bytes = second.read_bytes()
        first.parent.chmod(0o000)
        try:
            self.run_tool("compress", code=1)
            self.assertIn(str(first.parent.name), self.err)
            self.assert_compressed(second, second_bytes)
            self.run_tool("restore", "--all", code=1)
            self.assertIn(str(first.parent.name), self.err)
            self.assertTrue(second.exists() and not self.packed(second).exists())
            self.assertEqual(second.read_bytes(), second_bytes)
            # Re-compress second, then restore it by ID while first's subagents/ is still 000.
            shutil.rmtree(self.state, ignore_errors=True)
            self.run_tool("compress", code=1)
            self.assert_compressed(second, second_bytes)
            self.run_tool("restore", "a2222222", code=1)
            self.assertIn(str(first.parent.name), self.err)
            self.assertTrue(second.exists() and not self.packed(second).exists())
            # restore --all when no other compressed files remain still exits 1 because a folder was unlistable.
            self.run_tool("restore", "--all", code=1)
            self.assertNotIn("No compressed helper transcripts found.", self.out)
        finally:
            first.parent.chmod(0o700)

        # 5. Folder becomes 0555 during the 0.1 s set-aside wait: compress exits 1 and compresses second,
        #    leaving first intact at .original; a second compress also exits 1 and compresses a third file.
        shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
        shutil.rmtree(self.state, ignore_errors=True)
        first = self.helper("a1111111", session=SESSION, days=40)
        second = self.helper("a2222222", session=OTHER_SESSION, days=30)
        first_bytes, second_bytes = first.read_bytes(), second.read_bytes()
        real_wait = tool.wait_after_rename
        locked = False

        def lock_during_wait():
            nonlocal locked
            real_wait()
            if not locked and Path(f"{first}.original").exists():
                locked = True
                first.parent.chmod(0o555)

        try:
            with mock.patch.object(tool, "wait_after_rename", lock_during_wait):
                self.run_tool("compress", code=1)
            self.assertTrue(locked)
            self.assertIn(first.name, self.err)
            self.assertFalse(first.exists())
            self.assertEqual(Path(f"{first}.original").read_bytes(), first_bytes)
            self.assert_compressed(second, second_bytes)
            # Second run with the folder still 0555 exits 1 and still compresses another healthy file.
            third = self.helper("a3333333", session=OTHER_SESSION, days=25)
            third_bytes = third.read_bytes()
            self.run_tool("compress", code=1)
            self.assertIn(first.name, self.err)
            self.assertIn("nothing more was changed", self.err)
            self.assertNotIn("every form is kept", self.err)
            self.assertEqual(Path(f"{first}.original").read_bytes(), first_bytes)
            self.assert_compressed(third, third_bytes)
        finally:
            first.parent.chmod(0o700)
        self.run_tool("restore", "a1111111", code=0)
        self.assertEqual(first.read_bytes(), first_bytes)

        # 6. Session folder deleted during its restore: restore --all exits 1 and still restores the second file.
        shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
        shutil.rmtree(self.state, ignore_errors=True)
        first = self.helper("a1111111", session=SESSION, days=40)
        second = self.helper("a2222222", session=OTHER_SESSION, days=30)
        second_bytes = second.read_bytes()
        self.run_tool("compress")
        real_create = tool.create
        vanished = False

        def delete_folder_on_create(target):
            nonlocal vanished
            if not vanished and target == f"{first}.partial":
                vanished = True
                shutil.rmtree(first.parents[1])
            return real_create(target)

        with mock.patch.object(tool, "create", delete_folder_on_create):
            self.run_tool("restore", "--all", code=1)
        self.assertTrue(vanished)
        self.assertIn(first.name, self.err)
        self.assertIn("disappeared during restore; nothing more was changed", self.err)
        self.assertNotIn("every form is kept", self.err)
        self.assertTrue(second.exists() and not self.packed(second).exists())
        self.assertEqual(second.read_bytes(), second_bytes)

        # 7. Unenterable project folder (000 or 0444) stops dry-run and compress with exit 3 under default
        #    citation places, while --records, restore, and enterable-only 0311 skip it with exit 1.
        locked_project = "-made-up-src-locked-project"
        for mode in (0o000, 0o444):
            with self.subTest(project_mode=oct(mode)):
                shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
                shutil.rmtree(self.projects / locked_project, ignore_errors=True)
                shutil.rmtree(self.state, ignore_errors=True)
                locked_file = self.helper("alocked0", project=locked_project, session=SESSION, days=40)
                healthy = self.helper("ahealthy0", project=PROJECT, session=OTHER_SESSION, days=30)
                healthy_bytes = healthy.read_bytes()
                (self.projects / locked_project).chmod(mode)
                try:
                    for cmd in ("dry-run", "compress"):
                        out, err = io.StringIO(), io.StringIO()
                        with mock.patch.dict(os.environ, self.environment(), clear=True), \
                                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                            status = tool.main([cmd, "--app-sessions", str(self.app)])
                        self.assertEqual(status, 3, f"{cmd} stdout={out.getvalue()} stderr={err.getvalue()}")
                        self.assertIn("Permission denied", err.getvalue())
                        self.assertTrue(healthy.exists())
                    self.run_tool("compress", code=1)
                    self.assert_compressed(healthy, healthy_bytes)
                    self.run_tool("restore", "--all", code=1)
                    self.assertTrue(healthy.exists() and not self.packed(healthy).exists())
                    self.assertEqual(healthy.read_bytes(), healthy_bytes)
                finally:
                    (self.projects / locked_project).chmod(0o700)
                self.assertTrue(locked_file.exists())

        shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
        shutil.rmtree(self.projects / locked_project, ignore_errors=True)
        shutil.rmtree(self.state, ignore_errors=True)
        locked_file = self.helper("alocked0", project=locked_project, session=SESSION, days=40)
        healthy = self.helper("ahealthy0", project=PROJECT, session=OTHER_SESSION, days=30)
        healthy_bytes = healthy.read_bytes()
        (self.projects / locked_project).chmod(0o311)
        try:
            for cmd in ("dry-run", "compress"):
                out, err = io.StringIO(), io.StringIO()
                with mock.patch.dict(os.environ, self.environment(), clear=True), \
                        contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    status = tool.main([cmd, "--app-sessions", str(self.app)])
                self.assertEqual(status, 1, f"{cmd} stdout={out.getvalue()} stderr={err.getvalue()}")
            self.assert_compressed(healthy, healthy_bytes)
        finally:
            (self.projects / locked_project).chmod(0o700)
        self.assertTrue(locked_file.exists())


class ChangedMeanwhile(Case):
    def change_at(self, method, action):
        """Do action just before the first call of a method of the tool."""
        real = getattr(tool, method)
        pending = [action]

        def call(*args, **kwargs):
            if pending:
                pending.pop()()
            return real(*args, **kwargs)
        return mock.patch.object(tool, method, call)

    def append(self, path):
        with path.open("a") as stream:
            stream.write('{"more": 1}\n')

    @unittest.skipUnless(sys.platform.startswith("linux"), "compress requires Linux file leases")
    def test_rename_wait_happens_between_rename_and_publish(self):
        path = self.helper()
        content = path.read_bytes()
        stamps = {}
        events = []
        real_set_aside = tool.set_aside
        real_put = tool.put_in_place
        real_copy = tool.copy_attributes
        real_fsync = tool.os.fsync

        def timed_set_aside(helper):
            events.append("set_aside")
            result = real_set_aside(helper)
            stamps["after_rename"] = time.monotonic()
            return result

        def timed_copy(*args, **kwargs):
            events.append("copy_attributes")
            return real_copy(*args, **kwargs)

        def timed_put(partial, target, folder):
            events.append("put_in_place")
            stamps["before_publish"] = time.monotonic()
            return real_put(partial, target, folder)

        def spy_fsync(fd):
            partial = Path(f"{path}.zst.partial")
            if partial.exists() and os.path.samestat(os.fstat(fd), partial.lstat()):
                events.append("fsync_partial")
            return real_fsync(fd)

        with mock.patch.object(tool, "set_aside", timed_set_aside), \
                mock.patch.object(tool, "copy_attributes", timed_copy), \
                mock.patch.object(tool, "put_in_place", timed_put), \
                mock.patch.object(tool.os, "fsync", spy_fsync):
            self.run_tool("compress")
        self.assert_compressed(path, content)
        self.assertGreaterEqual(tool.RENAME_WAIT, 0.1)
        self.assertIn("after_rename", stamps)
        self.assertIn("before_publish", stamps)
        self.assertGreaterEqual(stamps["before_publish"] - stamps["after_rename"], 0.095)
        # Bulk compressed bytes are flushed before set_aside, and metadata again before publish.
        self.assertEqual(events, ["fsync_partial", "set_aside", "copy_attributes", "fsync_partial", "put_in_place"])

    @unittest.skipUnless(sys.platform.startswith("linux"), "compress requires Linux file leases")
    def test_a_file_changed_while_it_is_compressed_is_kept(self):
        # 1. A blocking writer opening the file at any pre-publish step breaks the lease;
        #    compress puts the original back before releasing the lease, and the write lands in the same inode.
        for method in ("scan_leased", "run_zstd", "verify_packed", "set_aside", "wait_after_rename", "copy_attributes"):
            with self.subTest(kind="writer", method=method):
                shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
                shutil.rmtree(self.state, ignore_errors=True)
                path = self.helper()
                orig_ino = path.stat().st_ino
                content = path.read_bytes() + b'{"more": 1}\n'
                writers = []

                def start_writer(path=path, method=method):
                    target = Path(f"{path}.original") if method in ("wait_after_rename", "copy_attributes") else path
                    writers.append(self.spawn_blocking_writer(target, '{"more": 1}\n'))

                try:
                    with self.change_at(method, start_writer):
                        self.run_tool("compress", "--verbose")
                    for proc in writers:
                        _, stderr = proc.communicate(timeout=5)
                        self.assertEqual(proc.returncode, 0, stderr)
                finally:
                    for proc in writers:
                        if proc.poll() is None:
                            proc.kill()
                            proc.wait()
                self.assertIn("open", self.out)
                self.assertEqual(path.stat().st_ino, orig_ino)
                self.assertEqual(path.read_bytes(), content)
                self.assertEqual([p.name for p in path.parent.iterdir()], [path.name])
                self.assertEqual(self.manifest(), [])

        # 2. Replacing plain with a new file under lease before set_aside skips and never deletes the new file.
        for method in ("scan_leased", "run_zstd", "verify_packed", "set_aside"):
            with self.subTest(kind="replaced", method=method):
                shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
                shutil.rmtree(self.state, ignore_errors=True)
                path = self.helper()
                replacement_bytes = b'{"brand_new": true}\n'

                def replace_plain(path=path):
                    tmp = path.with_name("replacement.tmp")
                    tmp.write_bytes(replacement_bytes)
                    os.replace(tmp, path)

                with self.change_at(method, replace_plain):
                    self.run_tool("compress", "--verbose")
                self.assertIn("changed", self.out)
                self.assertEqual(path.read_bytes(), replacement_bytes)
                self.assertEqual([p.name for p in path.parent.iterdir()], [path.name])
                self.assertEqual(self.manifest(), [])

    @unittest.skipUnless(sys.platform.startswith("linux"), "compress requires Linux file leases")
    def test_age_is_rechecked_under_lease(self):
        path = self.helper(days=30)
        entry = json.dumps({"timestamp": iso(time.time()), "text": "follow-up"}) + "\n"
        content = path.read_bytes() + entry.encode()
        real_lease = tool.OpenFiles.lease

        @contextlib.contextmanager
        def append_before_lease(files, name, **kwargs):
            if name == str(path):
                with path.open("a") as stream:
                    stream.write(entry)
            with real_lease(files, name, **kwargs) as held:
                yield held

        with mock.patch.object(tool.OpenFiles, "lease", append_before_lease):
            self.run_tool("compress", "--verbose")
        self.assertIn("too recent", self.out)
        self.assertEqual(path.read_bytes(), content)
        self.assertEqual([p.name for p in path.parent.iterdir()], [path.name])
        self.assertEqual(self.manifest(), [])

    @unittest.skipUnless(sys.platform.startswith("linux"), "compress requires Linux file leases")
    def test_set_aside_never_replaces_existing_original(self):
        for method in ("verify_packed", "set_aside"):
            with self.subTest(method=method):
                shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
                shutil.rmtree(self.state, ignore_errors=True)
                path = self.helper()
                content = path.read_bytes()
                aside = Path(f"{path}.original")
                existing_aside = b'{"existing": true}\n'

                with self.change_at(method, lambda aside=aside: aside.write_bytes(existing_aside)):
                    self.run_tool("compress", code=1)
                self.assertEqual(path.read_bytes(), content)
                self.assertEqual(aside.read_bytes(), existing_aside)
                self.assertFalse(self.packed(path).exists())
                self.assertFalse(Path(f"{path}.zst.partial").exists())
                self.assertEqual(self.manifest(), [])

    @unittest.skipUnless(sys.platform.startswith("linux"), "compress requires Linux file leases")
    def test_entries_written_after_the_original_is_set_aside_are_kept(self):
        for timing in ("wait_after_rename", "after_publish", "after_manifest", "after_unlink", "symlink"):
            with self.subTest(timing=timing):
                shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
                shutil.rmtree(self.state, ignore_errors=True)
                path = self.helper()
                content = path.read_bytes()
                aside = Path(f"{path}.original")

                def create_late():
                    if timing == "symlink":
                        path.symlink_to(self.scratch / "late-target.jsonl")
                    else:
                        self.append(path)

                if timing == "wait_after_rename":
                    real_wait = tool.wait_after_rename

                    def hook_wait():
                        real_wait()
                        create_late()

                    patch = mock.patch.object(tool, "wait_after_rename", hook_wait)
                elif timing == "after_publish":
                    real_put = tool.put_in_place

                    def hook_put(partial, target, folder):
                        real_put(partial, target, folder)
                        create_late()

                    patch = mock.patch.object(tool, "put_in_place", hook_put)
                elif timing == "after_manifest":
                    real_add = tool.Manifest.add

                    def hook_add(manifest, action, *args, **kwargs):
                        result = real_add(manifest, action, *args, **kwargs)
                        if action == "compressed":
                            create_late()
                        return result

                    patch = mock.patch.object(tool.Manifest, "add", hook_add)
                else:
                    real_sync = tool.sync_folder
                    created = False

                    def hook_sync(folder):
                        nonlocal created
                        if not created and folder == str(path.parent) and not path.exists() and not aside.exists() and self.packed(path).exists():
                            created = True
                            create_late()
                        return real_sync(folder)

                    patch = mock.patch.object(tool, "sync_folder", hook_sync)

                with patch:
                    self.run_tool("compress", code=1)
                self.assertIn("Compressed 0 files", self.out)
                self.assertIn(path.name, self.err)
                self.assertIn("another process made a file with its name", self.err)
                if timing == "wait_after_rename":
                    self.assertEqual({p.name for p in path.parent.iterdir()}, {path.name, aside.name})
                    self.assertFalse(self.packed(path).exists())
                    self.assertEqual(aside.read_bytes(), content)
                    self.assertEqual(path.read_bytes(), b'{"more": 1}\n')
                    self.assertEqual(self.manifest(), [])
                elif timing in ("after_publish", "after_manifest"):
                    self.assertEqual({p.name for p in path.parent.iterdir()}, {path.name, aside.name, self.packed(path).name})
                    self.assertEqual(aside.read_bytes(), content)
                    self.assertEqual(path.read_bytes(), b'{"more": 1}\n')
                    self.assertEqual(unpack(self.packed(path)), content)
                    self.assertEqual(stat.S_IMODE(self.packed(path).stat().st_mode), 0o600)
                    expected = ["compressed"] if timing == "after_manifest" else []
                    self.assertEqual([e["action"] for e in self.manifest()], expected)
                else:
                    self.assertEqual({p.name for p in path.parent.iterdir()}, {path.name, self.packed(path).name})
                    self.assertEqual(unpack(self.packed(path)), content)
                    self.assertEqual([e["action"] for e in self.manifest()], ["compressed"])
                    if timing == "symlink":
                        self.assertTrue(path.is_symlink())
                        for cmd, opts in (("dry-run", ()), ("compress", ()), ("restore", (HELPER,))):
                            self.run_tool(cmd, *opts, code=1)
                            self.assertTrue(path.is_symlink())
                    else:
                        self.assertEqual(path.read_bytes(), b'{"more": 1}\n')
                        self.run_tool("dry-run", code=1)
                        self.run_tool("restore", HELPER, code=1)
                        self.assertEqual(path.read_bytes(), b'{"more": 1}\n')

        # Post-unlink clash still counts its original bytes toward --max-size while reporting Compressed 0 files.
        shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
        shutil.rmtree(self.state, ignore_errors=True)
        first = self.helper("a1111111", days=40)
        second = self.helper("a2222222", days=30)
        real_sync = tool.sync_folder
        created = False

        def hook_sync_budget(folder):
            nonlocal created
            if not created and folder == str(first.parent) and not first.exists() and not Path(f"{first}.original").exists() and self.packed(first).exists():
                created = True
                self.append(first)
            return real_sync(folder)

        with mock.patch.object(tool, "sync_folder", hook_sync_budget):
            self.run_tool("compress", "--max-size", first.stat().st_size, code=1)
        self.assertIn("Compressed 0 files", self.out)
        self.assertIn("reached its size limit", self.out)
        self.assertTrue(second.exists())
        self.assertFalse(self.packed(second).exists())

    @unittest.skipUnless(sys.platform.startswith("linux"), "compress requires Linux file leases")
    def test_replaced_or_hardlinked_packed_before_delete_keeps_original(self):
        for kind in ("replaced", "hardlinked"):
            with self.subTest(kind=kind):
                shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
                shutil.rmtree(self.state, ignore_errors=True)
                path = self.helper()
                content = path.read_bytes()
                packed = self.packed(path)
                extra = self.scratch / f"extra-{kind}.zst"
                real_add = tool.Manifest.add

                def tamper_packed(manifest, action, *args, **kwargs):
                    result = real_add(manifest, action, *args, **kwargs)
                    if action == "compressed":
                        if kind == "replaced":
                            tmp = packed.with_name("other.zst")
                            tmp.write_bytes(packed.read_bytes())
                            os.replace(tmp, packed)
                        else:
                            os.link(packed, extra)
                    return result

                try:
                    with mock.patch.object(tool.Manifest, "add", tamper_packed):
                        self.run_tool("compress", code=1)
                    self.assertEqual(path.read_bytes(), content)
                    self.assertFalse(Path(f"{path}.original").exists())
                    self.assertTrue(packed.exists())
                    self.assertEqual([e["action"] for e in self.manifest()], ["compressed", "undone"])
                finally:
                    if extra.exists():
                        extra.unlink()

    @unittest.skipUnless(sys.platform.startswith("linux"), "compress requires Linux file leases")
    def test_permissions_tightened_during_compression_never_loosen_packed(self):
        # 1. Before copy_attributes (attributes are read after rename): tightened 0600 is carried onto .zst.
        for method in ("run_zstd", "set_aside", "wait_after_rename"):
            with self.subTest(stage="before_copy", method=method):
                shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
                shutil.rmtree(self.state, ignore_errors=True)
                path = self.helper()
                path.chmod(0o644)
                content = path.read_bytes()

                def tighten(path=path):
                    target = Path(f"{path}.original") if Path(f"{path}.original").exists() else path
                    target.chmod(0o600)

                with self.change_at(method, tighten):
                    self.run_tool("compress")
                self.assert_compressed(path, content)
                self.assertEqual(stat.S_IMODE(self.packed(path).stat().st_mode), 0o600)
                self.assertEqual(self.manifest()[-1]["mode"], 0o600)
                self.run_tool("restore", HELPER)
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)

        # 2. After copy_attributes and before verify_step/put_in_place: skips as changed, deletes partial, no .zst left.
        shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
        shutil.rmtree(self.state, ignore_errors=True)
        path = self.helper()
        path.chmod(0o644)
        content = path.read_bytes()
        real_copy = tool.copy_attributes

        def copy_then_tighten(*args, **kwargs):
            result = real_copy(*args, **kwargs)
            Path(f"{path}.original").chmod(0o600)
            return result

        with mock.patch.object(tool, "copy_attributes", copy_then_tighten):
            self.run_tool("compress", "--verbose")
        self.assertIn("changed", self.out)
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertEqual(path.read_bytes(), content)
        self.assertEqual([p.name for p in path.parent.iterdir()], [path.name])
        self.assertEqual(self.manifest(), [])

        # 3. After put_in_place (before or after manifest.add): puts original back, tightens .zst to 0600, exits 1.
        for timing in ("before_manifest", "after_manifest"):
            with self.subTest(stage="after_publish", timing=timing):
                shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
                shutil.rmtree(self.state, ignore_errors=True)
                path = self.helper()
                path.chmod(0o644)
                content = path.read_bytes()
                aside = Path(f"{path}.original")
                if timing == "before_manifest":
                    real_put = tool.put_in_place

                    def hook_put(partial, target, folder):
                        real_put(partial, target, folder)
                        aside.chmod(0o600)

                    patch = mock.patch.object(tool, "put_in_place", hook_put)
                else:
                    real_add = tool.Manifest.add

                    def hook_add(manifest, action, *args, **kwargs):
                        result = real_add(manifest, action, *args, **kwargs)
                        if action == "compressed":
                            aside.chmod(0o600)
                        return result

                    patch = mock.patch.object(tool.Manifest, "add", hook_add)

                with patch:
                    self.run_tool("compress", code=1)
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
                self.assertEqual(stat.S_IMODE(self.packed(path).stat().st_mode), 0o600)
                self.assertEqual({p.name for p in path.parent.iterdir()}, {path.name, self.packed(path).name})
                expected_actions = ["compressed", "undone"] if timing == "after_manifest" else []
                self.assertEqual([e["action"] for e in self.manifest()], expected_actions)
                self.run_tool("restore", HELPER)
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
                self.assertEqual(path.read_bytes(), content)

        # 4. Read-only 0400 file with user.* xattr succeeds cleanly (xattrs copied before fchmod).
        shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
        shutil.rmtree(self.state, ignore_errors=True)
        path = self.helper()
        content = path.read_bytes()
        has_xattr = hasattr(os, "setxattr")
        if has_xattr:
            try:
                os.setxattr(path, "user.made-up", b"ro-kept")
            except OSError:
                has_xattr = False
        path.chmod(0o400)
        try:
            self.run_tool("compress")
            self.assert_compressed(path, content)
            self.assertEqual(stat.S_IMODE(self.packed(path).stat().st_mode), 0o400)
            if has_xattr:
                self.assertEqual(os.getxattr(self.packed(path), "user.made-up"), b"ro-kept")
            self.run_tool("restore", HELPER)
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o400)
            if has_xattr:
                self.assertEqual(os.getxattr(path, "user.made-up"), b"ro-kept")
        finally:
            for candidate in (path, self.packed(path)):
                if candidate.exists():
                    candidate.chmod(0o600)

    @unittest.skipIf(os.geteuid() == 0, "root ignores mode 000")
    @unittest.skipUnless(sys.platform.startswith("linux"), "compress requires Linux file leases")
    def test_late_chmod_000_cleans_up_and_does_not_brick_runs(self):
        first = self.helper("a1111111", days=40)
        second = self.helper("a2222222", days=30)
        first.chmod(0o644)
        first_bytes, second_bytes = first.read_bytes(), second.read_bytes()
        real_wait = tool.wait_after_rename
        done_chmod = False

        def chmod_during_wait():
            nonlocal done_chmod
            real_wait()
            aside = Path(f"{first}.original")
            if not done_chmod and aside.exists():
                done_chmod = True
                aside.chmod(0o000)

        try:
            with mock.patch.object(tool, "wait_after_rename", chmod_during_wait):
                self.run_tool("compress", "--verbose")
            self.assertIn("changed", self.out)
            self.assertEqual(stat.S_IMODE(first.stat().st_mode), 0o000)
            self.assertFalse(self.packed(first).exists())
            self.assertFalse(Path(f"{first}.original").exists())
            self.assert_compressed(second, second_bytes)
            self.assertEqual([e["path"] for e in self.manifest()], [str(second)])

            # A subsequent run reports the unreadable 000 file with exit 1 and still compresses others.
            third = self.helper("a3333333", days=25)
            third_bytes = third.read_bytes()
            self.run_tool("compress", code=1)
            self.assertIn(first.name, self.err)
            self.assertEqual(stat.S_IMODE(first.stat().st_mode), 0o000)
            self.assert_compressed(third, third_bytes)

            # Even a pre-existing unreadable pair in settle() reports exit 1 without bricking others.
            self.packed(first).write_bytes(self.packed(second).read_bytes())
            fourth = self.helper("a4444444", days=20)
            fourth_bytes = fourth.read_bytes()
            self.run_tool("compress", code=1)
            self.assertIn(first.name, self.err)
            self.assert_compressed(fourth, fourth_bytes)
        finally:
            first.chmod(0o600)
        self.assertEqual(first.read_bytes(), first_bytes)

        # chmod 000 between the 0400 check and copy_attributes() must NOT publish a 000 .zst.
        shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
        shutil.rmtree(self.state, ignore_errors=True)
        first = self.helper("a1111111", days=40)
        second = self.helper("a2222222", days=30)
        first.chmod(0o644)
        first_bytes, second_bytes = first.read_bytes(), second.read_bytes()
        real_copy = tool.copy_attributes
        tripped = False

        def chmod_before_copy(source_fd, target_fd, *args, **kwargs):
            nonlocal tripped
            aside = Path(f"{first}.original")
            if not tripped and aside.exists() and os.path.samestat(os.fstat(source_fd), aside.lstat()):
                tripped = True
                aside.chmod(0o000)
            return real_copy(source_fd, target_fd, *args, **kwargs)

        try:
            with mock.patch.object(tool, "copy_attributes", chmod_before_copy):
                self.run_tool("compress", "--verbose")
            self.assertTrue(tripped)
            self.assertIn("changed", self.out)
            self.assertTrue(first.exists())
            self.assertEqual(stat.S_IMODE(first.stat().st_mode), 0o000)
            self.assertFalse(self.packed(first).exists())
            self.assertFalse(Path(f"{first}.original").exists())
            self.assert_compressed(second, second_bytes)
        finally:
            first.chmod(0o600)
        self.assertEqual(first.read_bytes(), first_bytes)

        # chmod 000 on a file carrying a user.* xattr skips/reports exit 1 and continues (never exit 3).
        has_xattr = hasattr(os, "setxattr")
        if has_xattr:
            probe = self.scratch / "xattr-probe"
            probe.write_bytes(b"x")
            try:
                os.setxattr(probe, "user.made-up", b"v")
            except OSError:
                has_xattr = False
            probe.unlink()
        if has_xattr:
            for stage in ("before_copy", "after_publish_compress", "after_publish_restore"):
                with self.subTest(xattr_chmod_stage=stage):
                    shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
                    shutil.rmtree(self.state, ignore_errors=True)
                    first = self.helper("a1111111", days=40)
                    second = self.helper("a2222222", days=30)
                    first.chmod(0o644)
                    os.setxattr(first, "user.made-up", b"keep")
                    first_bytes, second_bytes = first.read_bytes(), second.read_bytes()
                    try:
                        if stage == "before_copy":
                            real_attrs = tool.attributes_of
                            tripped = False

                            def chmod_before_attrs(target):
                                nonlocal tripped
                                aside = Path(f"{first}.original")
                                if not tripped and isinstance(target, int) and aside.exists() and os.path.samestat(os.fstat(target), aside.lstat()):
                                    tripped = True
                                    aside.chmod(0o000)
                                return real_attrs(target)

                            with mock.patch.object(tool, "attributes_of", chmod_before_attrs):
                                self.run_tool("compress", "--verbose", code=0)
                            self.assertTrue(tripped)
                            self.assertIn("changed", self.out)
                            self.assertTrue(first.exists() and not self.packed(first).exists())
                            self.assert_compressed(second, second_bytes)
                        elif stage == "after_publish_compress":
                            real_put = tool.put_in_place
                            tripped = False

                            def chmod_after_publish(partial, target, folder):
                                nonlocal tripped
                                real_put(partial, target, folder)
                                aside = Path(f"{first}.original")
                                if not tripped and target == str(self.packed(first)) and aside.exists():
                                    tripped = True
                                    aside.chmod(0o000)

                            with mock.patch.object(tool, "put_in_place", chmod_after_publish):
                                self.run_tool("compress", code=1)
                            self.assertTrue(tripped)
                            self.assertTrue(first.exists() and self.packed(first).exists())
                            self.assertEqual(stat.S_IMODE(self.packed(first).stat().st_mode), 0o600)
                            self.assert_compressed(second, second_bytes)
                        else:
                            self.run_tool("compress")
                            real_put = tool.put_in_place
                            tripped = False

                            def chmod_after_restore_publish(partial, target, folder):
                                nonlocal tripped
                                real_put(partial, target, folder)
                                if not tripped and target == str(first):
                                    tripped = True
                                    first.chmod(0o000)

                            with mock.patch.object(tool, "put_in_place", chmod_after_restore_publish):
                                self.run_tool("restore", "--all", code=1)
                            self.assertTrue(tripped)
                            self.assertTrue(first.exists() and self.packed(first).exists())
                            self.assertTrue(second.exists() and not self.packed(second).exists())
                            self.assertEqual(second.read_bytes(), second_bytes)
                    finally:
                        for candidate in (first, self.packed(first), Path(f"{first}.original")):
                            if candidate.exists():
                                candidate.chmod(0o600)
                    if first.exists():
                        self.assertEqual(first.read_bytes(), first_bytes)

    @unittest.skipUnless(sys.platform.startswith("linux"), "compress requires Linux file leases")
    def test_post_publish_undo_tightens_and_reports_even_if_put_back_plain_changes(self):
        acl_user = str(os.getuid() + 1)
        has_acl = bool(shutil.which("setfacl"))
        for action_after in ("replaced", "unlinked"):
            with self.subTest(action_after=action_after):
                shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
                shutil.rmtree(self.state, ignore_errors=True)
                path = self.helper()
                path.chmod(0o644)
                if has_acl and subprocess.run(["setfacl", "-m", f"u:{acl_user}:r", str(path)], capture_output=True).returncode != 0:
                    has_acl = False
                aside = Path(f"{path}.original")
                real_add = tool.Manifest.add
                real_sync = tool.sync_folder
                tripped = False

                def tighten_after_compressed(manifest, action, *args, **kwargs):
                    result = real_add(manifest, action, *args, **kwargs)
                    if action == "compressed":
                        aside.chmod(0o600)
                    return result

                def mutate_after_put_back(folder):
                    nonlocal tripped
                    if not tripped and folder == str(path.parent) and path.exists() and not aside.exists() and self.packed(path).exists():
                        tripped = True
                        if action_after == "replaced":
                            tmp = path.with_name(path.name + ".tmp")
                            tmp.write_bytes(b'{"replaced": true}\n')
                            os.replace(tmp, path)
                        else:
                            path.unlink()
                    return real_sync(folder)

                with mock.patch.object(tool.Manifest, "add", tighten_after_compressed), \
                        mock.patch.object(tool, "sync_folder", mutate_after_put_back):
                    self.run_tool("compress", code=1)
                self.assertTrue(tripped)
                self.assertIn("could not finish after publishing", self.err)
                self.assertTrue(self.packed(path).exists())
                self.assertEqual(stat.S_IMODE(self.packed(path).stat().st_mode), 0o600)
                if has_acl:
                    self.assertNotIn("system.posix_acl_access", tool.attributes_of(self.packed(path)))
                self.assertEqual([e["action"] for e in self.manifest()], ["compressed", "undone"])
                if action_after == "replaced":
                    self.assertEqual(path.read_bytes(), b'{"replaced": true}\n')
                else:
                    self.assertFalse(path.exists())

    @unittest.skipUnless(sys.platform.startswith("linux"), "compress requires Linux file leases")
    def test_a_compression_that_does_not_round_trip_stops_the_run(self):
        path = self.helper()
        before = self.tree()
        real = tool.run_zstd

        def damage(arguments, source, target, check_lease=None):
            real(arguments, source, target, check_lease=check_lease)
            os.lseek(target, 0, os.SEEK_SET)
            os.write(target, b"damaged!")

        with mock.patch.object(tool, "run_zstd", damage):
            self.run_tool("compress", code=3)
        self.assertEqual(self.tree(), before)
        self.assertTrue(path.exists())


class OpenFile(Case):
    @unittest.skipUnless(sys.platform.startswith("linux"), "compress requires Linux file leases")
    def test_an_open_file_is_skipped(self):
        path = self.helper()
        for mode in ("r", "a"):
            holder = subprocess.Popen(
                [sys.executable, "-c", "import sys; f = open(sys.argv[1], sys.argv[2]); print(flush=True); input()",
                 str(path), mode], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
            try:
                holder.stdout.readline()
                self.assert_untouched(path, "open")
            finally:
                holder.communicate(b"\n")
        self.run_tool("compress")
        self.assertFalse(path.exists())

    @unittest.skipUnless(sys.platform.startswith("linux"), "compress requires Linux file leases")
    def test_a_file_opened_during_the_run_is_put_back_before_lease_release(self):
        # 1. Blocking writer opens the file while zstd is running: zstd is killed promptly and the write lands in plain.
        path = self.helper(lines=500)
        orig_ino = path.stat().st_ino
        content = path.read_bytes()
        writers = []
        real_popen = tool.subprocess.Popen

        def slow_zstd(cmd, *args, **kwargs):
            if os.path.basename(cmd[0]) == "zstd" and "-12" in cmd:
                proc = real_popen([sys.executable, "-c", "import time; time.sleep(10)"],
                                  stdin=kwargs.get("stdin"), stdout=kwargs.get("stdout"), stderr=subprocess.PIPE)
                writers.append(self.spawn_blocking_writer(path, '{"during_zstd": 1}\n'))
                return proc
            return real_popen(cmd, *args, **kwargs)

        t0 = time.monotonic()
        try:
            with mock.patch.object(tool.subprocess, "Popen", slow_zstd):
                self.run_tool("compress", "--verbose")
            for proc in writers:
                _, stderr = proc.communicate(timeout=5)
                self.assertEqual(proc.returncode, 0, stderr)
        finally:
            for proc in writers:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
        self.assertLess(time.monotonic() - t0, 5.0)
        self.assertIn("open", self.out)
        self.assertEqual(path.stat().st_ino, orig_ino)
        self.assertEqual(path.read_bytes(), content + b'{"during_zstd": 1}\n')
        self.assertEqual([p.name for p in path.parent.iterdir()], [path.name])
        self.assertEqual(self.manifest(), [])

        # 2. Lease break after set_aside: original is put back BEFORE F_SETLEASE(F_UNLCK) runs.
        shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
        shutil.rmtree(self.state, ignore_errors=True)
        path = self.helper()
        content = path.read_bytes()
        aside = Path(f"{path}.original")
        state_at_unlock = []
        real_wait = tool.wait_after_rename
        real_fcntl = tool.fcntl.fcntl

        def break_during_wait():
            real_wait()
            self.trigger_nonblock_break(aside, os.O_RDWR | os.O_NONBLOCK)

        def spy_fcntl(fd, cmd, *args):
            if cmd == tool.F_SETLEASE and args == (tool.fcntl.F_UNLCK,):
                state_at_unlock.append((path.exists(), aside.exists()))
            return real_fcntl(fd, cmd, *args)

        with mock.patch.object(tool, "wait_after_rename", break_during_wait), \
                mock.patch.object(tool.fcntl, "fcntl", spy_fcntl):
            self.run_tool("compress", "--verbose")
        self.assertIn("open", self.out)
        self.assertEqual(state_at_unlock, [(True, False)])
        self.assertEqual(path.read_bytes(), content)
        self.assertEqual([p.name for p in path.parent.iterdir()], [path.name])
        self.assertEqual(self.manifest(), [])

    @unittest.skipUnless(sys.platform.startswith("linux"), "compress requires Linux file leases")
    def test_lease_break_during_in_lease_refresh_skips_promptly(self):
        # Opening the file during in-lease citations.refresh or holds.covers must abort that refresh
        # immediately via check_lease (before scanning remaining files) rather than waiting until set_aside.
        for phase in ("citations", "holds"):
            with self.subTest(phase=phase):
                shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
                shutil.rmtree(self.state, ignore_errors=True)
                shutil.rmtree(self.app, ignore_errors=True)
                for p in list(self.records.iterdir()):
                    p.unlink()
                self.held.write_text("quiet harbor\n" if phase == "holds" else "none\n")
                self.app_record("local_1", cwd="/made-up/src/unrelated", cliSessionId=OTHER_SESSION)
                self.app_record("local_2", cwd="/made-up/src/also-unrelated", cliSessionId=OTHER_SESSION)
                (self.records / "rec1.md").write_text("unrelated 1\n")
                (self.records / "rec2.md").write_text("unrelated 2\n")
                path = self.helper()
                orig_ino = path.stat().st_ino
                content = path.read_bytes()
                writers = []
                in_lease_reads = 0
                aborted_inside_refresh = False

                real_verify = tool.verify_packed

                def dirty_before_refresh(*args, **kwargs):
                    result = real_verify(*args, **kwargs)
                    if phase == "citations":
                        (self.records / "rec1.md").write_text("updated 1\n")
                        (self.records / "rec2.md").write_text("updated 2\n")
                    else:
                        self.app_record("local_1", cwd="/made-up/src/unrelated-updated", cliSessionId=OTHER_SESSION)
                        self.app_record("local_2", cwd="/made-up/src/also-unrelated-updated", cliSessionId=OTHER_SESSION)
                    return result

                if phase == "citations":
                    real_refresh = tool.Citations.refresh
                    real_search_file = tool.Citations.search_file

                    def spy_refresh(cit_self, leased=None, check_lease=None):
                        nonlocal aborted_inside_refresh
                        try:
                            return real_refresh(cit_self, leased=leased, check_lease=check_lease)
                        except tool.Skip as reason:
                            if leased is not None and str(reason) == tool.OPEN:
                                aborted_inside_refresh = True
                            raise

                    def spy_search_file(cit_self, file_path, seen, leased=None, check_lease=None):
                        nonlocal in_lease_reads
                        result = real_search_file(cit_self, file_path, seen, leased=leased, check_lease=check_lease)
                        if leased is not None:
                            in_lease_reads += 1
                            if in_lease_reads == 1:
                                writers.append(self.spawn_blocking_writer(path, '{"during_citations": 1}\n'))
                        return result

                    patches = (
                        mock.patch.object(tool, "verify_packed", dirty_before_refresh),
                        mock.patch.object(tool.Citations, "refresh", spy_refresh),
                        mock.patch.object(tool.Citations, "search_file", spy_search_file),
                    )
                else:
                    real_covers = tool.Holds.covers
                    real_read_stable = tool.read_stable
                    in_lease_holds = False

                    def spy_covers(holds_self, helper, leased=None, check_lease=None):
                        nonlocal in_lease_holds, aborted_inside_refresh
                        in_lease_holds = leased is not None
                        try:
                            return real_covers(holds_self, helper, leased=leased, check_lease=check_lease)
                        except tool.Skip as reason:
                            if leased is not None and str(reason) == tool.OPEN:
                                aborted_inside_refresh = True
                            raise
                        finally:
                            in_lease_holds = False

                    def spy_read_stable(target):
                        nonlocal in_lease_reads
                        result = real_read_stable(target)
                        if in_lease_holds and target.startswith(str(self.app)):
                            in_lease_reads += 1
                            if in_lease_reads == 1:
                                writers.append(self.spawn_blocking_writer(path, '{"during_holds": 1}\n'))
                        return result

                    patches = (
                        mock.patch.object(tool, "verify_packed", dirty_before_refresh),
                        mock.patch.object(tool.Holds, "covers", spy_covers),
                        mock.patch.object(tool, "read_stable", spy_read_stable),
                    )

                try:
                    with contextlib.ExitStack() as stack:
                        for p in patches:
                            stack.enter_context(p)
                        self.run_tool("compress", "--verbose")
                    for proc in writers:
                        _, stderr = proc.communicate(timeout=5)
                        self.assertEqual(proc.returncode, 0, stderr)
                finally:
                    for proc in writers:
                        if proc.poll() is None:
                            proc.kill()
                            proc.wait()
                self.assertTrue(aborted_inside_refresh)
                self.assertEqual(in_lease_reads, 1)
                self.assertIn("open", self.out)
                self.assertEqual(path.stat().st_ino, orig_ino)
                expected_line = b'{"during_citations": 1}\n' if phase == "citations" else b'{"during_holds": 1}\n'
                self.assertEqual(path.read_bytes(), content + expected_line)
                self.assertEqual([p.name for p in path.parent.iterdir()], [path.name])
                self.assertEqual(self.manifest(), [])

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux file leases")
    def test_an_uninspectable_process_holding_a_file_is_skipped(self):
        child_script = (
            "import ctypes, mmap, os, sys\n"
            "ctypes.CDLL('libc.so.6').prctl(4, 0, 0, 0, 0)\n"
            "path, kind = sys.argv[1], sys.argv[2]\n"
            "if kind == 'mmap':\n"
            "    fd = os.open(path, os.O_RDWR)\n"
            "    mm = mmap.mmap(fd, 0)\n"
            "    os.close(fd)\n"
            "    print(os.getpid(), flush=True)\n"
            "    sys.stdin.readline()\n"
            "    mm[0:4] = b'LATE'\n"
            "    mm.flush()\n"
            "    mm.close()\n"
            "elif kind == 'fork':\n"
            "    f = open(path, 'a')\n"
            "    pid = os.fork()\n"
            "    if pid == 0:\n"
            "        print(os.getpid(), flush=True)\n"
            "        sys.stdin.readline()\n"
            "        f.write('{\"late\": true}\\n')\n"
            "        f.flush()\n"
            "        os._exit(0)\n"
            "    f.close()\n"
            "    os.waitpid(pid, 0)\n"
            "else:\n"
            "    f = open(path, kind)\n"
            "    print(os.getpid(), flush=True)\n"
            "    sys.stdin.readline()\n"
            "    if kind != 'r':\n"
            "        f.seek(0, os.SEEK_END)\n"
            "        f.write('{\"late\": true}\\n')\n"
            "        f.flush()\n"
            "    f.close()\n"
        )
        for kind in ("a", "r+", "r", "fork", "mmap"):
            with self.subTest(kind=kind):
                shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
                shutil.rmtree(self.state, ignore_errors=True)
                path = self.helper()
                holder = subprocess.Popen(
                    [sys.executable, "-c", child_script, str(path), kind],
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
                try:
                    pid = int(holder.stdout.readline().strip())
                    if os.geteuid() != 0:
                        with self.assertRaises(PermissionError):
                            os.listdir(f"/proc/{pid}/fd")
                    self.run_tool("dry-run", "--verbose")
                    self.assertIn("open", self.out)
                    self.assertIn("Would compress 0 files", self.out)
                    self.assert_untouched(path, "open")
                    self.assertFalse(self.packed(path).exists())
                finally:
                    holder.communicate("\n")
                self.assertEqual(holder.returncode, 0)
                if kind == "mmap":
                    self.assertTrue(path.read_bytes().startswith(b"LATE"))
                elif kind != "r":
                    self.assertIn(b'{"late": true}\n', path.read_bytes())

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux file leases")
    def test_an_unrelated_uninspectable_process_does_not_block_compression(self):
        path = self.helper()
        content = path.read_bytes()
        bystander = subprocess.Popen(
            [sys.executable, "-c",
             "import ctypes, os, sys; ctypes.CDLL('libc.so.6').prctl(4, 0, 0, 0, 0); "
             "print(os.getpid(), flush=True); sys.stdin.readline()"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        try:
            pid = int(bystander.stdout.readline().strip())
            if os.geteuid() != 0:
                with self.assertRaises(PermissionError):
                    os.listdir(f"/proc/{pid}/fd")
            self.run_tool("compress")
            self.assert_compressed(path, content)
        finally:
            bystander.communicate("\n")

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux file leases")
    def test_a_concurrent_lease_break_before_unlink_keeps_the_original(self):
        for timing in ("verify_packed", "after_manifest"):
            for flags in (os.O_RDWR | os.O_NONBLOCK, os.O_RDONLY | os.O_NONBLOCK):
                with self.subTest(timing=timing, flags=flags):
                    shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
                    shutil.rmtree(self.state, ignore_errors=True)
                    path = self.helper()
                    path.chmod(0o644)
                    content = path.read_bytes()
                    aside = f"{path}.original"

                    if timing == "verify_packed":
                        real_verify = tool.verify_packed

                        def break_on_verify(source_fd, packed_fd, expected_size, check_lease):
                            result = real_verify(source_fd, packed_fd, expected_size, check_lease)
                            self.trigger_nonblock_break(path, flags)
                            return result

                        patch = mock.patch.object(tool, "verify_packed", break_on_verify)
                    else:
                        real_add = tool.Manifest.add

                        def break_after_manifest(manifest, action, *args, **kwargs):
                            result = real_add(manifest, action, *args, **kwargs)
                            if action == "compressed":
                                self.trigger_nonblock_break(aside, flags)
                            return result

                        patch = mock.patch.object(tool.Manifest, "add", break_after_manifest)

                    with patch:
                        self.run_tool("compress", "--verbose", code=0 if timing == "verify_packed" else 1)
                    self.assertIn("open", self.out + self.err)
                    self.assertEqual(path.read_bytes(), content)
                    if timing == "verify_packed":
                        self.assertEqual([p.name for p in path.parent.iterdir()], [path.name])
                        self.assertEqual(self.manifest(), [])
                    else:
                        self.assertEqual({p.name for p in path.parent.iterdir()}, {path.name, self.packed(path).name})
                        self.assertEqual(stat.S_IMODE(self.packed(path).stat().st_mode), 0o600)
                        self.assertEqual([entry["action"] for entry in self.manifest()], ["compressed", "undone"])

        # Double lease check catches a waiter even if F_GETLEASE still returns F_WRLCK.
        shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
        shutil.rmtree(self.state, ignore_errors=True)
        path = self.helper()
        content = path.read_bytes()
        real_fcntl = tool.fcntl.fcntl
        setlease_calls = 0

        def breaking_on_reconfirm(fd, cmd, *args):
            nonlocal setlease_calls
            if cmd == tool.F_SETLEASE and args == (tool.fcntl.F_WRLCK,):
                setlease_calls += 1
                if setlease_calls == 3:
                    raise BlockingIOError(errno.EAGAIN, "lease breaking")
            return real_fcntl(fd, cmd, *args)

        with mock.patch.object(tool.fcntl, "fcntl", breaking_on_reconfirm):
            self.run_tool("compress", "--verbose")
        self.assertIn("open", self.out)
        self.assertEqual(path.read_bytes(), content)
        self.assertEqual([p.name for p in path.parent.iterdir()], [path.name])

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux file leases")
    def test_post_delete_lease_break_reports_loud_problem(self):
        first = self.helper("a1111111", days=40)
        second = self.helper("a2222222", days=30)
        first_content = first.read_bytes()
        real_fcntl = tool.fcntl.fcntl
        post_delete = False

        real_sync = tool.sync_folder

        def mark_after_unlink(folder):
            nonlocal post_delete
            if folder == str(first.parent) and not first.exists() and not Path(f"{first}.original").exists() and self.packed(first).exists():
                post_delete = True
            return real_sync(folder)

        def fail_post_delete_lease(fd, cmd, *args):
            if post_delete and cmd == tool.F_SETLEASE and args == (tool.fcntl.F_WRLCK,):
                raise BlockingIOError(errno.EAGAIN, "waiter arrived at delete")
            return real_fcntl(fd, cmd, *args)

        with mock.patch.object(tool, "sync_folder", mark_after_unlink), \
                mock.patch.object(tool.fcntl, "fcntl", fail_post_delete_lease):
            self.run_tool("compress", "--max-size", first.stat().st_size, code=1)
        self.assertIn("Compressed 0 files", self.out)
        self.assertIn("reached its size limit", self.out)
        self.assertIn("another process opened the transcript just as it was deleted", self.err)
        self.assertIn("lines written at removal may be lost", self.err)
        self.assert_compressed(first, first_content)
        self.assertTrue(second.exists())
        self.assertEqual([e["action"] for e in self.manifest()], ["compressed"])

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux file leases")
    def test_external_write_lease_skips_cleanly_instead_of_crashing(self):
        lease_script = (
            "import fcntl, os, signal, sys\n"
            "signal.signal(signal.SIGIO, signal.SIG_IGN)\n"
            "fd = os.open(sys.argv[1], os.O_RDONLY)\n"
            "fcntl.fcntl(fd, 1024, fcntl.F_WRLCK)\n"
            "print('leased', flush=True)\n"
            "sys.stdin.readline()\n"
            "fcntl.fcntl(fd, 1024, fcntl.F_UNLCK)\n"
            "os.close(fd)\n"
        )
        path = self.helper()
        content = path.read_bytes()
        for command in ("dry-run", "compress"):
            with self.subTest(command=command):
                holder = subprocess.Popen(
                    [sys.executable, "-c", lease_script, str(path)],
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
                try:
                    self.assertEqual(holder.stdout.readline().strip(), "leased")
                    self.run_tool(command, "--verbose", code=0)
                    self.assertIn("open", self.out)
                    self.assertTrue(path.exists())
                    self.assertFalse(self.packed(path).exists())
                finally:
                    holder.communicate("\n")
        self.assertEqual(path.read_bytes(), content)
        # External write lease on .zst during restore reports a Problem (exit 1), not exit 3.
        self.run_tool("compress")
        packed = self.packed(path)
        holder = subprocess.Popen(
            [sys.executable, "-c", lease_script, str(packed)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        try:
            self.assertEqual(holder.stdout.readline().strip(), "leased")
            self.run_tool("restore", HELPER, code=1)
            self.assertIn("open in another process", self.err)
            self.assertTrue(packed.exists())
            self.assertFalse(path.exists())
        finally:
            holder.communicate("\n")

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux file leases")
    def test_lease_failures_and_late_hard_links_fail_closed(self):
        path = self.helper()
        content = path.read_bytes()
        real_fcntl = tool.fcntl.fcntl

        def unsupported(fd, cmd, *args):
            if cmd == tool.F_SETLEASE:
                raise OSError(errno.EOPNOTSUPP, "not supported")
            return real_fcntl(fd, cmd, *args)

        # compress stops with exit 3 when leases are unsupported; dry-run still works with a note.
        with mock.patch.object(tool.fcntl, "fcntl", unsupported):
            self.run_tool("dry-run", code=0)
            self.assertIn("open files are not checked without Linux write leases", self.out)
            self.assertIn("Would compress 1 file,", self.out)
            self.run_tool("compress", code=3)
        self.assertEqual(path.read_bytes(), content)
        self.assertFalse(self.packed(path).exists())

        # dry-run and compress agree when .original is hard-linked to plain, with or without a 3rd link.
        aside = Path(f"{path}.original")
        extra_link = self.scratch / "third-link"
        os.link(path, aside)
        os.link(path, extra_link)
        try:
            self.run_tool("dry-run", "--verbose", code=0)
            self.assertIn("Would compress 0 files,", self.out)
            self.assertIn("with hard links", self.out)
            self.run_tool("compress", "--verbose", code=0)
            self.assertIn("Compressed 0 files,", self.out)
            self.assertIn("with hard links", self.out)
            self.assertFalse(aside.exists())
            self.assertTrue(path.exists())
        finally:
            for link_path in (aside, extra_link):
                if link_path.exists():
                    link_path.unlink()
        os.link(path, aside)
        try:
            self.run_tool("dry-run", code=0)
            self.assertIn("Would compress 1 file,", self.out)
            self.run_tool("compress", code=0)
            self.assert_compressed(path, content)
            self.run_tool("restore", HELPER, code=0)
            shutil.rmtree(self.state, ignore_errors=True)
        finally:
            if aside.exists():
                aside.unlink()

        def foreign_owner(fd, cmd, *args):
            if cmd == tool.F_SETLEASE:
                raise PermissionError(errno.EACCES, "denied")
            return real_fcntl(fd, cmd, *args)

        with mock.patch.object(tool.fcntl, "fcntl", foreign_owner):
            self.run_tool("compress", code=1)
        self.assertIn("cannot check whether a process has it open", self.err)
        self.assertEqual(path.read_bytes(), content)
        self.assertFalse(self.packed(path).exists())

        with mock.patch("builtins.open", return_value=io.StringIO("0\n")):
            with self.assertRaises(tool.Stop):
                tool.OpenFiles("linux", required=True)
            self.assertFalse(tool.OpenFiles("linux", required=False).available)

        before = path.stat()
        self.run_tool("dry-run")
        after = path.stat()
        self.assertEqual((after.st_atime_ns, after.st_mtime_ns, after.st_ctime_ns),
                         (before.st_atime_ns, before.st_mtime_ns, before.st_ctime_ns))

        extra_link = self.scratch / "late-link"
        for stage in ("set_aside", "after_manifest"):
            with self.subTest(stage=stage):
                shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
                shutil.rmtree(self.state, ignore_errors=True)
                path = self.helper()
                path.chmod(0o644)
                content = path.read_bytes()
                if stage == "set_aside":
                    real_set_aside = tool.set_aside

                    def add_hard_link(helper):
                        os.link(path, extra_link)
                        return real_set_aside(helper)

                    patch = mock.patch.object(tool, "set_aside", add_hard_link)
                else:
                    real_add = tool.Manifest.add

                    def add_hard_link_after_manifest(manifest, action, *args, **kwargs):
                        result = real_add(manifest, action, *args, **kwargs)
                        if action == "compressed":
                            os.link(f"{path}.original", extra_link)
                        return result

                    patch = mock.patch.object(tool.Manifest, "add", add_hard_link_after_manifest)

                try:
                    with patch:
                        self.run_tool("compress", "--verbose", code=0 if stage == "set_aside" else 1)
                    self.assertIn("changed", self.out + self.err)
                    self.assertEqual(path.read_bytes(), content)
                    if stage == "set_aside":
                        self.assertFalse(self.packed(path).exists())
                        self.assertEqual(self.manifest(), [])
                    else:
                        self.assertTrue(self.packed(path).exists())
                        self.assertEqual(stat.S_IMODE(self.packed(path).stat().st_mode), 0o600)
                        self.assertEqual([e["action"] for e in self.manifest()], ["compressed", "undone"])
                finally:
                    if extra_link.exists():
                        extra_link.unlink()

    def test_compress_requires_linux_while_dry_run_and_restore_work_elsewhere(self):
        path = self.helper()
        content = path.read_bytes()
        real_open_files = tool.OpenFiles
        with self.assertRaises(tool.Stop):
            real_open_files("darwin", required=True)
        non_linux = real_open_files("darwin", required=False)
        self.assertFalse(non_linux.available)
        self.assertFalse(non_linux.held_at_start(str(path)))
        with mock.patch.object(tool, "OpenFiles", lambda required=True: real_open_files("darwin", required=required)):
            self.run_tool("compress", code=3, allow_non_linux=True)
            self.assertIn("Linux", self.err)
            self.run_tool("dry-run", code=0)
            self.assertIn("open files are not checked without Linux write leases", self.out)
            self.assertIn("Would compress 1 file,", self.out)
        # restore works on any platform without Linux write leases (single, --all, and both-forms).
        packed = self.packed(path)
        packed.write_bytes(subprocess.run(["zstd", "-cq"], input=content, capture_output=True, check=True).stdout)
        path.unlink()
        with mock.patch.object(tool, "OpenFiles", side_effect=AssertionError("restore must not need OpenFiles")):
            self.run_tool("restore", HELPER, code=0)
        self.assertEqual(path.read_bytes(), content)
        self.assertFalse(packed.exists())
        packed.write_bytes(subprocess.run(["zstd", "-cq"], input=content, capture_output=True, check=True).stdout)
        with mock.patch.object(tool, "OpenFiles", side_effect=AssertionError("restore must not need OpenFiles")):
            self.run_tool("restore", "--all", code=0)
        self.assertEqual(path.read_bytes(), content)
        self.assertFalse(packed.exists())

    def test_compress_stops_without_no_replace_rename_while_restore_keeps_working(self):
        # 1. Missing renameat2 symbol (_RENAMEAT2 is None): compress stops before changing anything
        #    (even leftovers), set_aside never falls back to link/unlink, dry-run and restore keep working.
        path = self.helper()
        content = path.read_bytes()
        leftover_helper = self.helper("aleft0", days=40)
        leftover_bytes = leftover_helper.read_bytes()
        aside = Path(f"{leftover_helper}.original")
        os.rename(leftover_helper, aside)
        before = self.tree()
        with mock.patch.object(tool, "_RENAMEAT2", None), \
                mock.patch.object(tool.os, "link", side_effect=AssertionError("must not fall back to os.link")), \
                mock.patch.object(tool.os, "unlink", side_effect=AssertionError("must not fall back to os.unlink")):
            if sys.platform.startswith("linux"):
                self.run_tool("compress", code=3)
                self.assertIn("renameat2", self.err)
                self.assertEqual(self.tree(), before)
                self.assertEqual(self.manifest(), [])
            helper_obj = tool.find_helpers(str(self.projects))[str(path)]
            with self.assertRaises(tool.Stop):
                tool.set_aside(helper_obj)
            self.run_tool("dry-run", code=0)
            self.assertIn("Would compress 2 files,", self.out)

        # restore still recovers .original leftovers and restores .zst files without renameat2.
        packed = self.packed(path)
        packed.write_bytes(subprocess.run(["zstd", "-cq"], input=content, capture_output=True, check=True).stdout)
        path.unlink()
        with mock.patch.object(tool, "_RENAMEAT2", None):
            self.run_tool("restore", "--all", code=0)
        self.assertEqual(path.read_bytes(), content)
        self.assertFalse(packed.exists())
        self.assertEqual(leftover_helper.read_bytes(), leftover_bytes)
        self.assertFalse(aside.exists())

        # 2. Kernel or filesystem returns ENOSYS / EINVAL / EOPNOTSUPP from renameat2:
        #    compress stops without falling back to link/unlink or changing transcripts, and restore keeps working.
        if sys.platform.startswith("linux"):
            for err_code in (errno.ENOSYS, errno.EINVAL, errno.EOPNOTSUPP):
                with self.subTest(err_code=errno.errorcode[err_code]):
                    shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
                    shutil.rmtree(self.state, ignore_errors=True)
                    path = self.helper()
                    content = path.read_bytes()
                    before = self.tree()

                    def unsupported_renameat2(*_args):
                        ctypes.set_errno(err_code)
                        return -1

                    with mock.patch.object(tool, "_RENAMEAT2", unsupported_renameat2), \
                            mock.patch.object(tool.os, "link", side_effect=AssertionError("set_aside must not link")):
                        self.run_tool("compress", code=3)
                    self.assertIn("renameat2", self.err)
                    self.assertEqual(self.tree(), before)
                    self.assertFalse(Path(f"{path}.zst.partial").exists())
                    self.assertEqual(self.manifest(), [])

                    # restore still works on the same filesystem via link + unlink fallback.
                    packed = self.packed(path)
                    packed.write_bytes(subprocess.run(["zstd", "-cq"], input=content, capture_output=True, check=True).stdout)
                    path.unlink()
                    with mock.patch.object(tool, "_RENAMEAT2", unsupported_renameat2):
                        self.run_tool("restore", HELPER, code=0)
                    self.assertEqual(path.read_bytes(), content)
                    self.assertFalse(packed.exists())


class Cited(Case):
    def test_a_file_that_a_record_cites_is_skipped(self):
        path = self.helper()
        note = self.records / "deep" / "report.md"
        note.parent.mkdir()
        short = f"projects/{PROJECT}/{SESSION}/subagents/{path.name}"
        for text in (str(path), f"~/.claude/{short}", f"`$HOME/.claude/{short}`:12", f"_{path.name}_",
                     f"{path}\n{path.parent}/agent-another.jsonl\n", "x" * (2**20 - 5) + str(path),
                     "\0\xff" + str(path), f"sub{path.name}", f"agent-another-{path.name}", f"agent-{path.name}",
                     "x" * (2**20 - 9) + path.name, "x" * (2**20 - 20) + f"agent-another-{path.name}"):
            note.write_text(text, encoding="latin-1")
            self.assert_untouched(path, "cited")
        note.write_text(f"{path.parent}/agent-a0123456789abcde.jsonl and agent {HELPER}\n")
        self.run_tool("compress")
        self.assertFalse(path.exists())

    def test_the_default_places(self):
        path = self.helper()
        for place in (self.projects / PROJECT / "memory", self.data / "plans", self.home / "Documents/reports"):
            place.mkdir(parents=True)
            note = place / "note.md"
            note.write_text(f"see {path}\n")
            with mock.patch.object(self, "argv", lambda command, *options: [
                    command, "--app-sessions", str(self.app), *options]):
                self.assert_untouched(path, "cited")
            note.unlink()
        with mock.patch.object(self, "argv", lambda command: [command, "--app-sessions", str(self.app)]):
            self.run_tool("dry-run")
        self.assertIn("Would compress 1 file,", self.out)
        for place in ("~/.claude/projects/*/memory", "~/.claude/plans", "~/Documents"):
            self.assertIn(place, self.out)

    def test_the_places_are_a_setting(self):
        path = self.helper()
        first, second = self.scratch / "first", self.scratch / "second.md"
        first.mkdir()
        second.write_text(str(path))
        self.assert_untouched(path, "cited", "--records", first, "--records", second)
        with mock.patch.object(self, "argv", lambda command: [command, "--app-sessions", str(self.app)]):
            self.run_tool("dry-run", CLAUDE_HELPER_RECORDS=f"{first}:{second}")
        self.assertIn("Would compress 0 files", self.out)

    def test_a_place_that_cannot_be_read_stops_the_run(self):
        path = self.helper()
        self.run_tool("compress", "--records", self.scratch / "missing", code=3)
        if os.geteuid() != 0:
            for locked in (self.records / "locked", self.records / "locked.md"):
                locked.mkdir() if locked.suffix == "" else locked.touch()
                locked.chmod(0)
                self.run_tool("compress", code=3)
                locked.chmod(0o700)
        self.assertTrue(path.exists())

    def test_the_manifest_is_not_a_citation(self):
        inside, manifest = self.records / "state", self.state / "manifest.jsonl"
        for state, place in ((inside, self.records), (self.records, self.records), (self.state, manifest)):
            with self.subTest(state=state, place=place):
                path = self.helper()
                self.run_tool("compress", "--state-dir", state)
                self.run_tool("restore", HELPER, "--state-dir", state)
                with mock.patch.object(tool.time, "time", return_value=time.time() + 15 * DAY):
                    self.run_tool("compress", "--state-dir", state, "--records", place)
                self.assertFalse(path.exists())
                self.packed(path).unlink()
                (state / "manifest.jsonl").unlink()

    def test_a_record_beside_the_manifest_is_a_citation(self):
        path = self.helper()
        for state in (self.records, self.records / "state"):
            with self.subTest(state=state):
                state.mkdir(exist_ok=True)
                note = state / "note.md"
                note.write_text(path.name)
                self.assert_untouched(path, "cited", "--state-dir", state)
                note.unlink()

    def test_a_citation_written_mid_run_protects_later_helpers(self):
        first = self.helper("a1111111", days=40)
        second = self.helper("a2222222", days=30)
        first_bytes, second_bytes = first.read_bytes(), second.read_bytes()
        real_compress = tool.compress

        def cite_second(helper, *args, **kwargs):
            result = real_compress(helper, *args, **kwargs)
            if helper.plain == str(first):
                (self.records / "new-report.md").write_text(f"see {second.name}\n")
            return result

        with mock.patch.object(tool, "compress", cite_second):
            self.run_tool("compress", "--verbose")
        self.assert_compressed(first, first_bytes)
        self.assertTrue(second.exists())
        self.assertEqual(second.read_bytes(), second_bytes)
        self.assertFalse(self.packed(second).exists())
        self.assertIn("cited", self.out)

        # A later compress run does not auto-restore an already compressed helper.
        (self.records / "cite-first.md").write_text(f"see {first.name}\n")
        self.run_tool("compress", "--verbose")
        self.assertFalse(first.exists())
        self.assertIn("already compressed", self.out)
        self.run_tool("restore", "a1111111")
        self.assertEqual(first.read_bytes(), first_bytes)

    @unittest.skipUnless(sys.platform.startswith("linux"), "compress requires Linux file leases")
    def test_a_citation_written_under_lease_keeps_the_original(self):
        for method in ("scan_leased", "run_zstd", "verify_packed"):
            with self.subTest(method=method):
                shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
                shutil.rmtree(self.state, ignore_errors=True)
                for p in list(self.records.iterdir()):
                    p.unlink()
                path = self.helper()
                content = path.read_bytes()
                real = getattr(tool, method)
                cited = False

                def write_citation(*args, **kwargs):
                    nonlocal cited
                    result = real(*args, **kwargs)
                    if not cited:
                        cited = True
                        (self.records / "late-report.md").write_text(f"see {path.name}\n")
                    return result

                with mock.patch.object(tool, method, write_citation):
                    self.run_tool("compress", "--verbose")
                self.assertIn("cited", self.out)
                self.assertEqual(path.read_bytes(), content)
                self.assertFalse(self.packed(path).exists())
                self.assertFalse(Path(f"{path}.zst.partial").exists())
                self.assertEqual(self.manifest(), [])

    @unittest.skipUnless(sys.platform.startswith("linux"), "compress requires Linux file leases")
    def test_records_containing_projects_does_not_break_own_lease(self):
        first = self.helper("a1111111", days=40)
        second = self.helper("a2222222", days=30)
        with first.open("a") as stream:
            stream.write(json.dumps({"timestamp": iso(time.time() - 40 * DAY), "text": f"see {second.name}"}) + "\n")
        first_bytes, second_bytes = first.read_bytes(), second.read_bytes()
        # With --records outside projects, mentions inside first do NOT count as citations for second.
        self.run_tool("compress")
        self.assert_compressed(first, first_bytes)
        self.assert_compressed(second, second_bytes)

        # With --records containing projects, modifying first between select() and lease()
        # invalidates its citation stat cache; under the lease, Citations.search_file() must use
        # leased mentions to protect first itself without reopening first by path (which would deadlock).
        shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
        shutil.rmtree(self.state, ignore_errors=True)
        first = self.helper("a1111111", days=40)
        first_bytes = b""
        real_lease = tool.OpenFiles.lease
        real_open = open
        appended = False
        leased_active = False

        @contextlib.contextmanager
        def append_then_guard_lease(files, name, **kwargs):
            nonlocal appended, leased_active, first_bytes
            if name == str(first) and not appended:
                appended = True
                with real_open(first, "a") as stream:
                    stream.write(json.dumps({"timestamp": iso(time.time() - 40 * DAY), "text": f"see {first.name}"}) + "\n")
                first_bytes = first.read_bytes()
            with real_lease(files, name, **kwargs) as held:
                if name == str(first):
                    leased_active = True
                try:
                    yield held
                finally:
                    if name == str(first):
                        leased_active = False

        def guarded_open(file, *args, **kwargs):
            if leased_active and isinstance(file, (str, bytes, os.PathLike)) and os.path.abspath(os.fsdecode(file)) == str(first):
                raise AssertionError(f"reopened leased file {file}")
            return real_open(file, *args, **kwargs)

        with mock.patch.object(tool.OpenFiles, "lease", append_then_guard_lease), \
                mock.patch("builtins.open", side_effect=guarded_open):
            self.run_tool("compress", "--records", self.projects, "--verbose")
        self.assertTrue(appended)
        self.assertTrue(first.exists())
        self.assertEqual(first.read_bytes(), first_bytes)
        self.assertFalse(self.packed(first).exists())
        self.assertFalse(Path(f"{first}.zst.partial").exists())
        self.assertIn("cited", self.out)
        self.assertEqual(self.manifest(), [])

    def test_concurrent_record_rewrite_does_not_poison_citation_cache(self):
        path = self.helper()
        note = self.records / "report.md"
        citation = f"see {path.name}\n".encode()
        note.write_bytes(citation)
        real_open = open
        calls = 0

        class ShortRead:
            def __init__(self, wrapped):
                self._wrapped = wrapped
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return self._wrapped.__exit__(*args)
            def fileno(self):
                return self._wrapped.fileno()
            def read(self, size=-1):
                return b""

        def short_first_open(file, mode="r", *args, **kwargs):
            nonlocal calls
            stream = real_open(file, mode, *args, **kwargs)
            if str(file) == str(note) and "b" in mode:
                calls += 1
                if calls == 1:
                    # Same real file descriptor and unchanged stat signature, but truncated read (0 bytes).
                    return ShortRead(stream)
            return stream

        # Part A: short read on the SAME inode forces retry because total != before.st_size.
        with mock.patch("builtins.open", side_effect=short_first_open):
            citations = tool.Citations([str(self.records)], str(self.state / "manifest.jsonl"))
        helper = next(iter(tool.find_helpers(str(self.projects)).values()))
        self.assertTrue(citations.include(helper))
        self.assertEqual(calls, 2)

        # Part B: 3 consecutive unstable reads during refresh() preserve the previously cached citation
        # and keep the cache signature None so a later stable refresh re-reads the file.
        note.write_bytes(b"rewriting\n")
        unstable_calls = 0

        def always_unstable_open(file, mode="r", *args, **kwargs):
            nonlocal unstable_calls
            stream = real_open(file, mode, *args, **kwargs)
            if str(file) == str(note) and "b" in mode:
                unstable_calls += 1
                # Bump mtime so after_sig != signature on every attempt.
                now_ns = time.time_ns() + unstable_calls * 10**6
                os.utime(note, ns=(now_ns, now_ns))
                return ShortRead(stream)
            return stream

        with mock.patch("builtins.open", side_effect=always_unstable_open), \
                mock.patch.object(tool.time, "sleep", lambda _s: None):
            citations.refresh()
        self.assertEqual(unstable_calls, 3)
        self.assertTrue(citations.include(helper))
        self.assertIsNone(citations.cache[str(note)][0])
        # Once the rewrite settles without the citation, a later refresh drops it.
        note.write_bytes(b"no citation now\n")
        citations.refresh()
        self.assertFalse(citations.include(helper))

    def test_a_default_place_created_mid_run_protects_later_helpers(self):
        first = self.helper("a1111111", days=40)
        second = self.helper("a2222222", days=30)
        first_bytes, second_bytes = first.read_bytes(), second.read_bytes()
        self.assertFalse((self.data / "plans").exists())
        real_compress = tool.compress

        def create_plan(helper, *args, **kwargs):
            result = real_compress(helper, *args, **kwargs)
            if helper.plain == str(first):
                plan = self.data / "plans" / "new.md"
                plan.parent.mkdir(parents=True, exist_ok=True)
                plan.write_text(f"see {second.name}\n")
            return result

        with mock.patch.object(self, "argv", lambda command, *options: [
                command, "--app-sessions", str(self.app), *options]), \
                mock.patch.object(tool, "compress", create_plan):
            self.run_tool("compress", "--verbose")
        self.assert_compressed(first, first_bytes)
        self.assertTrue(second.exists())
        self.assertEqual(second.read_bytes(), second_bytes)
        self.assertFalse(self.packed(second).exists())
        self.assertIn("cited", self.out)


class Held(Case):
    def test_a_project_folder_name_is_matched(self):
        for number, (name, project) in enumerate((
            ("Quiet Harbor", "-made-up-src-quiet-harbor"),
            ("  **quiet_HARBOR**  ", "-made-up-src-quiet--harbor-tools"),
            ("harbor", "-made-up-src-QuietHarbor"),
            ("caf\u00e9 lune", "-made-up-src-caf--lune"),
        )):
            with self.subTest(name=name):
                self.held.write_text(f"# made-up names\n\nabsent project\n{name}\n", encoding="utf-8")
                path = self.helper(f"a{number}", project=project, session=f"{number}{SESSION[1:]}")
                self.assert_untouched(path, "hold")
                shutil.rmtree(self.projects / project)

    def test_other_projects_are_not_held(self):
        path = self.helper()
        self.held.write_text("quietharbor\nplainwidget\n")
        self.run_tool("compress")
        self.assertFalse(path.exists())

    def test_the_names_are_matched_against_cwd_in_every_transcript_of_the_session(self):
        self.held.write_text("quiet harbor\n")
        path = self.helper()
        main = self.projects / PROJECT / f"{SESSION}.jsonl"
        plain = main.read_text()
        entry = json.dumps({"cwd": "/made-up/Quiet Harbor/app"}) + "\n"
        main.write_text(plain + entry)
        self.assert_untouched(path, "hold")
        main.write_text(plain + json.dumps({"worktree": {"originCwd": "/made-up/quiet.harbor"}}) + "\n")
        self.assert_untouched(path, "hold")
        main.write_text(plain + '{"cut off", "cwd":"/made-up/quiet\\u002dharbor"')
        self.assert_untouched(path, "hold")
        main.write_text(plain)
        for other in (path.parent / "agent-asecond0.jsonl", path.parent / "workflows/wf_1/agent-athird0.jsonl"):
            other.parent.mkdir(parents=True, exist_ok=True)
            other.write_text(entry)
            self.assert_untouched(path, "hold")
            other.unlink()
        self.run_tool("compress")
        self.assertFalse(path.exists())

    def test_cwd_in_a_compressed_transcript_still_counts(self):
        first = self.helper("afirst0", cwd="/made-up/quiet-harbor", days=40)
        self.run_tool("compress")
        self.assertFalse(first.exists())
        self.held.write_text("quiet harbor\n")
        second = self.helper("asecond0")
        self.assert_untouched(second, "hold")

    def test_the_names_are_matched_against_the_app_records(self):
        self.held.write_text("quiet harbor\n")
        path = self.helper(cwd="/made-up/worktrees/brave-lamp")
        for fields in ({"cwd": "/made-up/quiet-harbor", "cliSessionId": SESSION},
                       {"cwd": "/x", "originCwd": "/made-up/Quiet_Harbor", "cliSessionId": SESSION},
                       {"cwd": "/made-up/worktrees/brave-lamp", "originCwd": "/made-up/quiet harbor"}):
            record = self.app_record("local_2", **fields)
            self.assert_untouched(path, "hold")
            record.unlink()
        self.app_record("local_2", cwd="/made-up/quiet-harbor", cliSessionId=OTHER_SESSION)
        self.run_tool("compress")
        self.assertFalse(path.exists())

    def test_app_records_that_cannot_be_read_stop_the_run(self):
        path = self.helper()
        self.run_tool("compress", "--app-sessions", self.scratch / "missing", code=3)
        empty = self.scratch / "empty"
        empty.mkdir()
        self.run_tool("compress", "--app-sessions", empty, code=3)
        (empty / "local_1.json").write_text('{"folder": "/x"}')
        self.run_tool("compress", "--app-sessions", empty, code=3)
        if os.geteuid() != 0:
            self.app.chmod(0)
            self.run_tool("compress", code=3)
            self.app.chmod(0o700)
        self.assertTrue(path.exists())

    @unittest.skipUnless(sys.platform.startswith("linux"), "compress requires Linux file leases")
    def test_vanishing_app_session_subfolder_does_not_stop_run(self):
        path = self.helper()
        content = path.read_bytes()
        vanishing = self.app / "account" / "org-vanishing"
        vanishing.mkdir(parents=True)
        real_scandir = os.scandir
        removed = False

        def remove_before_scan(target, *args, **kwargs):
            nonlocal removed
            if not removed and str(target) == str(vanishing):
                removed = True
                vanishing.rmdir()
            return real_scandir(target, *args, **kwargs)

        with mock.patch.object(os, "scandir", remove_before_scan):
            self.run_tool("compress")
        self.assertTrue(removed)
        self.assert_compressed(path, content)

    @unittest.skipUnless(sys.platform.startswith("linux"), "compress requires Linux file leases")
    def test_half_written_app_record_retries_and_skips_dependent_transcripts(self):
        # 1. Transient half-written record that completes on retry succeeds without stopping or skipping.
        path = self.helper()
        content = path.read_bytes()
        record = self.app_record("local_2", cwd="/x")
        record.write_text('{"cwd": "/x"')
        real_read = tool.read_stable
        attempts = 0

        def finish_on_retry(target):
            nonlocal attempts
            if target == str(record):
                attempts += 1
                if attempts == 2:
                    record.write_text(json.dumps({"sessionId": "local_2", "cwd": "/made-up/src/other",
                                                  "cliSessionId": OTHER_SESSION}))
            return real_read(target)

        with mock.patch.object(tool, "read_stable", finish_on_retry), \
                mock.patch.object(tool.time, "sleep", lambda _s: None):
            self.run_tool("compress")
        self.assertEqual(attempts, 2)
        self.assert_compressed(path, content)

        # 2. Persistent unreadable app record never stops with exit 3 and never treats files as unheld:
        #    already-held files report "hold"; dependent files are skipped naming the record.
        for bad in ("", "[]", '{"cwd": "/x"'):
            with self.subTest(bad=bad):
                shutil.rmtree(self.projects, ignore_errors=True)
                shutil.rmtree(self.state, ignore_errors=True)
                self.projects.mkdir(parents=True)
                self.held.write_text("quiet harbor\n")
                held_file = self.helper("aheld0", project="-made-up-src-quiet-harbor", session=SESSION)
                other_file = self.helper("aother0", project=PROJECT, session=OTHER_SESSION)
                record.write_text(bad)
                before = self.tree()
                with mock.patch.object(tool.time, "sleep", lambda _s: None):
                    self.run_tool("compress", "--verbose", code=0)
                self.assertEqual(self.tree(), before)
                self.assertIn("Compressed 0 files", self.out)
                self.assertIn("of a project on hold", self.out)
                self.assertIn("local_2.json", self.out)
                self.assertIn("could not be read", self.out)
                self.assertTrue(held_file.exists() and other_file.exists())

        # 3. Even when the only app record is half-written, compress compresses nothing and names it (not exit 3).
        shutil.rmtree(self.projects, ignore_errors=True)
        shutil.rmtree(self.state, ignore_errors=True)
        shutil.rmtree(self.app, ignore_errors=True)
        self.projects.mkdir(parents=True)
        self.held.write_text("quiet harbor\n")
        only_bad = self.app_record("local_1", cwd="/x")
        only_bad.write_text('{"cwd": "/x"')
        path = self.helper()
        with mock.patch.object(tool.time, "sleep", lambda _s: None):
            self.run_tool("compress", "--verbose", code=0)
        self.assertTrue(path.exists())
        self.assertIn("Compressed 0 files", self.out)
        self.assertIn("local_1.json", self.out)

        # 4. If a half-written record finishes mid-run, later helpers in the same run can compress.
        shutil.rmtree(self.projects, ignore_errors=True)
        shutil.rmtree(self.state, ignore_errors=True)
        shutil.rmtree(self.app, ignore_errors=True)
        self.projects.mkdir(parents=True)
        self.held.write_text("quiet harbor\n")
        self.app_record("local_1", cwd="/made-up/src/unrelated", cliSessionId=OTHER_SESSION)
        flaky = self.app_record("local_2", cwd="/x")
        flaky.write_text('{"cwd": "/x"')
        first = self.helper("a1111111", days=40)
        second = self.helper("a2222222", days=30)
        second_bytes = second.read_bytes()
        real_select = tool.select
        seen_selects = 0

        def fix_before_second(helper, *args, **kwargs):
            nonlocal seen_selects
            seen_selects += 1
            if seen_selects == 2:
                flaky.write_text(json.dumps({"sessionId": "local_2", "cwd": "/made-up/src/unrelated",
                                             "cliSessionId": OTHER_SESSION}))
            return real_select(helper, *args, **kwargs)

        with mock.patch.object(tool, "select", fix_before_second), \
                mock.patch.object(tool.time, "sleep", lambda _s: None):
            self.run_tool("compress", "--verbose", code=0)
        self.assertTrue(first.exists())
        self.assert_compressed(second, second_bytes)

        # 5. When held-projects is "none", no transcript depends on app records, so unreadable records
        #    do not block dry-run, compress, or settle() crash recovery.
        shutil.rmtree(self.projects, ignore_errors=True)
        shutil.rmtree(self.state, ignore_errors=True)
        shutil.rmtree(self.app, ignore_errors=True)
        self.projects.mkdir(parents=True)
        self.held.write_text("none\n")
        self.app_record("local_1", cwd="/made-up/src/unrelated", cliSessionId=OTHER_SESSION)
        bad_none = self.app_record("local_2", cwd="/x")
        bad_none.write_text('{"cwd": "/x"')
        path = self.helper()
        content = path.read_bytes()
        leftover_partial = Path(f"{path}.zst.partial")
        leftover_partial.write_bytes(b"half")
        with mock.patch.object(tool.time, "sleep", lambda _s: None):
            self.run_tool("dry-run", code=0)
            self.assertIn("Would compress 1 file,", self.out)
            self.run_tool("compress", code=0)
        self.assertFalse(leftover_partial.exists())
        self.assert_compressed(path, content)

        # 6. Multiple unreadable app records are all named when projects are on hold.
        shutil.rmtree(self.projects, ignore_errors=True)
        shutil.rmtree(self.state, ignore_errors=True)
        self.projects.mkdir(parents=True)
        self.held.write_text("quiet harbor\n")
        bad_two = self.app_record("local_3", cwd="/x")
        bad_two.write_text('{"cwd": "/x"')
        path = self.helper()
        with mock.patch.object(tool.time, "sleep", lambda _s: None):
            self.run_tool("compress", "--verbose", code=0)
        self.assertTrue(path.exists())
        self.assertIn("local_2.json", self.out)
        self.assertIn("local_3.json", self.out)

    @unittest.skipUnless(sys.platform.startswith("linux"), "compress requires Linux file leases")
    def test_atomic_replace_of_session_transcript_between_lstat_and_open_still_holds(self):
        held_line = (json.dumps({"type": "user", "cwd": "/made-up/quiet-harbor"}) + "\n").encode()
        for kind in ("main_jsonl", "main_jsonl_after_cache", "sibling_zst"):
            with self.subTest(kind=kind):
                shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
                shutil.rmtree(self.state, ignore_errors=True)
                self.held.write_text("quiet harbor\n")
                path = self.helper("a1111111", days=40)
                content = path.read_bytes()
                main = self.projects / PROJECT / f"{SESSION}.jsonl"
                if kind == "sibling_zst":
                    target = self.projects / PROJECT / SESSION / "subagents" / "agent-asibling.jsonl.zst"
                    clean_zst = subprocess.run(["zstd", "-cq"], input=b'{"cwd": "/made-up/plain"}\n',
                                               capture_output=True, check=True).stdout
                    held_payload = subprocess.run(["zstd", "-cq"], input=held_line,
                                                  capture_output=True, check=True).stdout
                    target.write_bytes(clean_zst)
                else:
                    target = main
                    held_payload = held_line + b'{"type": "user", "cwd": "/made-up/plain"}\n' * 10
                if kind == "main_jsonl_after_cache":
                    # Warm the clean cache on a first helper, then change main and atomically replace it mid-scan.
                    other = self.helper("a0000000", days=50)
                    other.write_bytes(other.read_bytes())
                real_open = tool.open_for_reading
                replaced = False

                def replace_before_open(open_path, *args, **kwargs):
                    nonlocal replaced
                    if not replaced and open_path == str(target):
                        # Wait for the in-lease check on main_jsonl_after_cache, or replace immediately otherwise.
                        if kind != "main_jsonl_after_cache" or Path(f"{path}.zst.partial").exists():
                            replaced = True
                            tmp = target.with_name(target.name + ".tmp")
                            tmp.write_bytes(held_payload)
                            os.replace(tmp, target)
                    return real_open(open_path, *args, **kwargs)

                if kind == "main_jsonl_after_cache":
                    real_zstd = tool.run_zstd

                    def dirty_main_during_zstd(*args, **kwargs):
                        result = real_zstd(*args, **kwargs)
                        if Path(f"{path}.zst.partial").exists():
                            with main.open("ab") as stream:
                                stream.write(b'{"type": "user", "cwd": "/made-up/still-plain"}\n')
                        return result

                    with mock.patch.object(tool, "run_zstd", dirty_main_during_zstd), \
                            mock.patch.object(tool, "open_for_reading", replace_before_open):
                        self.run_tool("compress", "--verbose")
                else:
                    with mock.patch.object(tool, "open_for_reading", replace_before_open):
                        self.run_tool("compress", "--verbose")
                self.assertTrue(replaced)
                self.assertIn("hold", self.out)
                self.assertTrue(path.exists())
                self.assertEqual(path.read_bytes(), content)
                self.assertFalse(self.packed(path).exists())
                self.assertFalse(Path(f"{path}.zst.partial").exists())

    def test_growing_main_transcript_reads_only_added_tail(self):
        self.held.write_text("quiet harbor\n")
        first = self.helper("a1111111", days=40)
        second = self.helper("a2222222", days=30)
        third = self.helper("a3333333", days=20)
        main = self.projects / PROJECT / f"{SESSION}.jsonl"
        # Grow main so it has more than TAIL_CHECK bytes to verify tail-only read.
        filler = (json.dumps({"type": "user", "cwd": "/made-up/src/plain-widget", "text": "x" * 200}) + "\n") * 30
        main.write_text(filler)
        old_size = main.stat().st_size

        holds = tool.Holds(str(self.held), str(self.app))
        helpers = tool.find_helpers(str(self.projects))
        h1, h2, h3 = helpers[str(first)], helpers[str(second)], helpers[str(third)]
        self.assertFalse(holds.covers(h1))

        # Append an unrelated line: incremental scan uses os.pread on the old tail and seeks to old_size.
        with main.open("a") as stream:
            stream.write(json.dumps({"type": "user", "cwd": "/made-up/src/still-plain"}) + "\n")
        seeks = []
        preads = []
        real_lseek = os.lseek
        real_pread = os.pread

        def spy_lseek(fd, pos, how):
            if os.fstat(fd).st_ino == main.stat().st_ino:
                seeks.append((pos, how))
            return real_lseek(fd, pos, how)

        def spy_pread(fd, length, offset):
            if os.fstat(fd).st_ino == main.stat().st_ino:
                preads.append((length, offset))
            return real_pread(fd, length, offset)

        with mock.patch.object(tool.os, "lseek", spy_lseek), mock.patch.object(tool.os, "pread", spy_pread):
            self.assertFalse(holds.covers(h2))
        self.assertTrue(preads)
        self.assertIn((old_size, os.SEEK_SET), seeks)

        # Appending a held cwd in the added tail IS detected by incremental scan.
        with main.open("a") as stream:
            stream.write(json.dumps({"cwd": "/made-up/quiet-harbor"}) + "\n")
        self.assertTrue(holds.covers(h3))

        # Rewriting the file in place (same inode, larger size, changed tail before old_size) falls back to full scan.
        holds2 = tool.Holds(str(self.held), str(self.app))
        main.write_text(filler)
        self.assertFalse(holds2.covers(h1))
        rewritten = json.dumps({"cwd": "/made-up/quiet-harbor"}) + "\n" + filler.replace("plain-widget", "other-widget") + '{"more": 1}\n'
        with main.open("r+b") as stream:
            stream.write(rewritten.encode())
            stream.truncate()
        self.assertTrue(holds2.covers(h2))

    @unittest.skipIf(os.geteuid() == 0, "root ignores mode 000")
    @unittest.skipUnless(sys.platform.startswith("linux"), "compress requires Linux file leases")
    def test_unreadable_session_subdirectory_reports_problem_without_stopping_run(self):
        self.held.write_text("quiet harbor\n")
        first = self.helper("a1111111", session=SESSION, days=40)
        second = self.helper("a2222222", session=OTHER_SESSION, days=30)
        second_bytes = second.read_bytes()
        locked = self.projects / PROJECT / SESSION / "tool-results" / "locked"
        locked.mkdir(parents=True)
        locked.chmod(0)
        try:
            self.run_tool("compress", code=1)
        finally:
            locked.chmod(0o700)
        self.assertIn("a transcript of its session cannot be read", self.err)
        self.assertTrue(first.exists())
        self.assert_compressed(second, second_bytes)

    def test_non_regular_replace_of_session_transcript_between_lstat_and_open_reports_problem(self):
        self.held.write_text("quiet harbor\n")
        for kind in ("symlink", "directory", "fifo"):
            for command in ("dry-run", "compress"):
                if command == "compress" and not sys.platform.startswith("linux"):
                    continue
                with self.subTest(kind=kind, command=command):
                    shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
                    shutil.rmtree(self.state, ignore_errors=True)
                    first = self.helper("a1111111", session=SESSION, days=40)
                    second = self.helper("a2222222", session=OTHER_SESSION, days=30)
                    first_bytes, second_bytes = first.read_bytes(), second.read_bytes()
                    main = self.projects / PROJECT / f"{SESSION}.jsonl"
                    target = self.scratch / f"symlink-target-{kind}-{command}.jsonl"
                    target.write_text('{"cwd": "/made-up/quiet-harbor"}\n')
                    real_open = tool.open_for_reading
                    replaced = False

                    def swap_main(open_path, *args, **kwargs):
                        nonlocal replaced
                        if not replaced and open_path == str(main):
                            replaced = True
                            if kind == "symlink":
                                tmp = main.with_name(main.name + ".link")
                                tmp.symlink_to(target)
                                os.replace(tmp, main)
                            else:
                                main.unlink()
                                if kind == "directory":
                                    main.mkdir()
                                else:
                                    os.mkfifo(main)
                        return real_open(open_path, *args, **kwargs)

                    with mock.patch.object(tool, "open_for_reading", swap_main):
                        self.run_tool(command, code=1)
                    self.assertTrue(replaced)
                    self.assertIn("a transcript of its session cannot be read", self.err)
                    self.assertTrue(first.exists())
                    self.assertEqual(first.read_bytes(), first_bytes)
                    if command == "compress":
                        self.assert_compressed(second, second_bytes)
                    else:
                        self.assertIn("Would compress 1 file", self.out)

    def test_a_missing_empty_or_unreadable_names_file_stops_the_run(self):
        path = self.helper()
        for content in (b"", b"\n  \n", b"# only a comment\n",
                        b"\n# a comment\n\n  \n# quiet harbor\n\n", b"---\n", b"quiet harbor\n---\n",
                        b"none\n***\n", b"\xff\xfe\x00bad"):
            with self.subTest(content=content):
                self.held.write_bytes(content)
                for command in ("dry-run", "compress"):
                    self.run_tool(command, code=3)
        if os.geteuid() != 0:
            self.held.write_text("none\n")
            self.held.chmod(0)
            self.run_tool("compress", code=3)
            self.held.chmod(0o600)
        self.held.unlink()
        self.run_tool("compress", code=3)
        self.held.mkdir()
        self.run_tool("compress", code=3)
        self.assertTrue(path.exists())

    def test_none_is_a_name_beside_other_names(self):
        path = self.helper(project="-made-up-src-nonesuch")
        self.held.write_text("quiet harbor\nnone\n")
        self.assert_untouched(path, "hold")

    def test_the_names_file_is_a_setting_and_is_read_on_every_run(self):
        path = self.helper()
        names = self.scratch / "names"
        names.write_text("plain widget\n")
        self.assert_untouched(path, "hold", "--held-names", names)
        self.run_tool("dry-run", CLAUDE_HELPER_HELD_NAMES=str(names))
        self.assertIn("Would compress 0 files", self.out)
        names.write_text("another\n")
        self.run_tool("compress", "--held-names", names)
        self.assertFalse(path.exists())

    def test_interrupted_work_in_a_held_project_is_left_alone(self):
        path = self.helper()
        content = path.read_bytes()
        aside = Path(f"{path}.original")
        os.rename(path, aside)
        self.held.write_text("plain widget\n")
        # Without --verbose, a set-aside transcript in a held project is counted separately without naming it.
        self.run_tool("dry-run")
        self.assertNotIn("widget", self.out + self.err)
        self.assertIn("1 of a project on hold, set aside by an interrupted run; run restore", self.out)
        self.assertTrue(aside.exists() and not path.exists())
        self.assert_untouched(path, "of a project on hold, set aside by an interrupted run; run restore")

        # An unreadable desktop app record while any hold name is set also flags the set-aside transcript.
        self.held.write_text("quiet harbor\n")
        bad = self.app_record("local_2", cwd="/x")
        bad.write_text('{"cwd": "/x"')
        try:
            with mock.patch.object(tool.time, "sleep", lambda _s: None):
                self.run_tool("dry-run")
            self.assertNotIn("widget", self.out + self.err)
            self.assertIn("set aside by an interrupted run; run restore", self.out)
            self.assertTrue(aside.exists() and not path.exists())
        finally:
            bad.unlink()

        # restore does not check holds and puts the set-aside transcript back.
        self.held.write_text("plain widget\n")
        self.run_tool("restore", "--all")
        self.assertTrue(path.exists() and not aside.exists())
        self.assertEqual(path.read_bytes(), content)

    def test_held_files_are_only_counted_unless_asked(self):
        self.helper()
        self.held.write_text("plain widget\n")
        self.run_tool("dry-run")
        self.assertNotIn("widget", self.out + self.err)
        self.assertIn("1 of a project on hold", self.out)
        if os.geteuid() != 0:
            locked = self.helper("alocked0")
            locked.chmod(0)
            try:
                for command in ("dry-run", "compress"):
                    if command == "compress" and not sys.platform.startswith("linux"):
                        continue
                    self.run_tool(command)
                    self.assertNotIn("widget", self.out + self.err)
                    self.assertIn("2 of a project on hold", self.out)
            finally:
                locked.chmod(0o600)

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux file leases")
    def test_dry_run_checks_holds_and_citations_before_leasing(self):
        held_file = self.helper("aheld0", days=40)
        self.held.write_text("plain widget\n")
        with mock.patch.object(tool.OpenFiles, "lease", side_effect=AssertionError("dry-run must not lease held file")):
            self.run_tool("dry-run", "--verbose")
        self.assertIn("of a project on hold", self.out)

        # Even while another process holds the file open, dry-run and compress agree it is held.
        holder = subprocess.Popen(
            [sys.executable, "-c", "import sys; f = open(sys.argv[1], 'r'); print(flush=True); input()",
             str(held_file)], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        try:
            holder.stdout.readline()
            for command in ("dry-run", "compress"):
                self.run_tool(command, "--verbose")
                self.assertIn("of a project on hold", self.out)
                self.assertNotIn("open in a process", self.out)
        finally:
            holder.communicate(b"\n")

        # Cited files are also skipped before leasing in dry-run (including a citation added mid-run).
        self.held.write_text("none\n")
        cited_file = self.helper("acited0", days=30)
        real_covers = tool.Holds.covers
        wrote_citation = False

        def add_citation_before_refresh(holds_self, helper, *args, **kwargs):
            nonlocal wrote_citation
            if not wrote_citation and helper.plain == str(cited_file):
                wrote_citation = True
                (self.records / "late.md").write_text(f"see {cited_file.name}\n")
            return real_covers(holds_self, helper, *args, **kwargs)

        leased_paths = []
        real_lease = tool.OpenFiles.lease

        @contextlib.contextmanager
        def spy_lease(files, path, **kwargs):
            leased_paths.append(path)
            with real_lease(files, path, **kwargs) as held:
                yield held

        with mock.patch.object(tool.Holds, "covers", add_citation_before_refresh), \
                mock.patch.object(tool.OpenFiles, "lease", spy_lease):
            self.run_tool("dry-run", "--verbose")
        self.assertTrue(wrote_citation)
        self.assertIn("cited in a record", self.out)
        self.assertNotIn(str(cited_file), leased_paths)

    @unittest.skipUnless(sys.platform.startswith("linux"), "compress requires Linux file leases")
    def test_a_held_cwd_written_mid_run_protects_later_helpers(self):
        held_line = json.dumps({"cwd": "/made-up/quiet-harbor"}) + "\n"
        for mode in ("append_main", "new_sibling", "after_settle", "under_lease"):
            with self.subTest(mode=mode):
                shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
                shutil.rmtree(self.state, ignore_errors=True)
                self.held.write_text("quiet harbor\n")
                main = self.projects / PROJECT / f"{SESSION}.jsonl"
                if mode in ("append_main", "new_sibling"):
                    first = self.helper("a1111111", days=40)
                    second = self.helper("a2222222", days=30)
                    first_bytes, second_bytes = first.read_bytes(), second.read_bytes()
                    real_compress = tool.compress

                    def write_held(helper, *args, **kwargs):
                        result = real_compress(helper, *args, **kwargs)
                        if helper.plain == str(first):
                            if mode == "append_main":
                                with main.open("a") as stream:
                                    stream.write(held_line)
                            else:
                                (first.parent / "agent-asibling0.jsonl").write_text(held_line)
                        return result

                    with mock.patch.object(tool, "compress", write_held):
                        self.run_tool("compress", "--verbose")
                    self.assert_compressed(first, first_bytes)
                    self.assertTrue(second.exists())
                    self.assertEqual(second.read_bytes(), second_bytes)
                    self.assertFalse(self.packed(second).exists())
                    self.assertIn("hold", self.out)
                elif mode == "after_settle":
                    path = self.helper("a1111111", days=40)
                    content = path.read_bytes()
                    (path.parent / f"{path.name}.zst.partial").write_bytes(b"half")
                    real_select = tool.select

                    def write_before_select(*args, **kwargs):
                        with main.open("a") as stream:
                            stream.write(held_line)
                        return real_select(*args, **kwargs)

                    with mock.patch.object(tool, "select", write_before_select):
                        self.run_tool("compress", "--verbose")
                    self.assertTrue(path.exists())
                    self.assertEqual(path.read_bytes(), content)
                    self.assertFalse(self.packed(path).exists())
                    self.assertIn("hold", self.out)
                else:
                    path = self.helper("a1111111", days=40)
                    content = path.read_bytes()
                    real_verify = tool.verify_packed

                    def write_during_verify(*args, **kwargs):
                        with main.open("a") as stream:
                            stream.write(held_line)
                        return real_verify(*args, **kwargs)

                    with mock.patch.object(tool, "verify_packed", write_during_verify):
                        self.run_tool("compress", "--verbose")
                    self.assertTrue(path.exists())
                    self.assertEqual(path.read_bytes(), content)
                    self.assertFalse(self.packed(path).exists())
                    self.assertFalse(Path(f"{path}.zst.partial").exists())
                    self.assertIn("hold", self.out)
                    self.assertEqual(self.manifest(), [])

    def test_held_names_and_app_records_added_mid_run_protect_later_helpers(self):
        for mode in ("held_names_from_none", "held_names_appended",
                     "new_app_record_session", "new_app_record_cwd", "modified_app_record"):
            with self.subTest(mode=mode):
                shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
                shutil.rmtree(self.state, ignore_errors=True)
                shutil.rmtree(self.app, ignore_errors=True)
                app1 = self.app_record("local_1", cwd="/made-up/src/unrelated", cliSessionId=OTHER_SESSION)
                self.held.write_text("none\n" if mode == "held_names_from_none" else "quiet harbor\n")
                first = self.helper("a1111111", days=40)
                second = self.helper("a2222222", days=30)
                first_bytes, second_bytes = first.read_bytes(), second.read_bytes()
                real_compress = tool.compress

                def add_hold(helper, *args, **kwargs):
                    result = real_compress(helper, *args, **kwargs)
                    if helper.plain == str(first):
                        if mode == "held_names_from_none":
                            self.held.write_text("plain widget\n")
                        elif mode == "held_names_appended":
                            self.held.write_text("quiet harbor\nplain widget\n")
                        elif mode == "new_app_record_session":
                            self.app_record("local_2", cwd="/x", originCwd="/made-up/quiet-harbor",
                                            cliSessionId=SESSION)
                        elif mode == "new_app_record_cwd":
                            self.app_record("local_2", cwd="/made-up/src/plain-widget",
                                            originCwd="/made-up/quiet-harbor", cliSessionId=OTHER_SESSION)
                        else:
                            app1.write_text(json.dumps({
                                "sessionId": "local_1", "cwd": "/x",
                                "originCwd": "/made-up/quiet-harbor", "cliSessionId": SESSION,
                            }))
                    return result

                with mock.patch.object(tool, "compress", add_hold):
                    self.run_tool("compress", "--verbose")
                self.assert_compressed(first, first_bytes)
                self.assertTrue(second.exists())
                self.assertEqual(second.read_bytes(), second_bytes)
                self.assertFalse(self.packed(second).exists())
                self.assertIn("hold", self.out)

    @unittest.skipUnless(sys.platform.startswith("linux"), "compress requires Linux file leases")
    def test_a_hold_recorded_under_lease_keeps_the_original(self):
        held_line = json.dumps({"cwd": "/made-up/quiet-harbor"}) + "\n"
        for source in ("main_transcript", "held_names", "held_names_matching_leased_cwd", "app_record"):
            with self.subTest(source=source):
                shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
                shutil.rmtree(self.state, ignore_errors=True)
                shutil.rmtree(self.app, ignore_errors=True)
                self.app_record("local_1", cwd="/made-up/src/unrelated", cliSessionId=OTHER_SESSION)
                self.held.write_text("none\n" if source.startswith("held_names") else "quiet harbor\n")
                cwd = "/made-up/quiet-harbor" if source == "held_names_matching_leased_cwd" else "/made-up/src/plain-widget"
                path = self.helper("a1111111", days=40, cwd=cwd)
                content = path.read_bytes()
                main = self.projects / PROJECT / f"{SESSION}.jsonl"
                real_zstd = tool.run_zstd

                def hold_during_zstd(arguments, src, dst, check_lease=None):
                    result = real_zstd(arguments, src, dst, check_lease=check_lease)
                    if source == "main_transcript":
                        with main.open("a") as stream:
                            stream.write(held_line)
                    elif source == "held_names":
                        self.held.write_text("plain widget\n")
                    elif source == "held_names_matching_leased_cwd":
                        # Only the leased helper itself has cwd=/made-up/quiet-harbor; caught from in-memory cwds.
                        self.held.write_text("quiet harbor\n")
                    else:
                        self.app_record("local_2", cwd="/x", originCwd="/made-up/quiet-harbor",
                                        cliSessionId=SESSION)
                    return result

                with mock.patch.object(tool, "run_zstd", hold_during_zstd):
                    self.run_tool("compress", "--verbose")
                self.assertIn("hold", self.out)
                self.assertEqual(path.read_bytes(), content)
                self.assertFalse(self.packed(path).exists())
                self.assertFalse(Path(f"{path}.zst.partial").exists())
                self.assertEqual(self.manifest(), [])


class Limit(Case):
    def test_a_run_stays_within_the_limit(self):
        paths = [self.helper(f"a{number}", days=30 - number) for number in range(4)]
        size = paths[0].stat().st_size
        options = ("--max-size", size * 2 + size // 2)
        self.run_tool("dry-run", *options)
        self.assertIn("Would compress 2 files", self.out)
        self.assertIn("size limit", self.out)
        self.run_tool("compress", *options)
        self.assertEqual([path.exists() for path in paths], [False, False, True, True])
        self.run_tool("compress", *options)
        self.assertEqual([path.exists() for path in paths], [False] * 4)
        self.assertNotIn("reached", self.out)

    def test_a_file_larger_than_the_whole_limit_does_not_block_the_rest(self):
        large = self.helper("alarge0", days=60, lines=2000)
        small = self.helper("asmall0", days=30)
        self.run_tool("compress", "--verbose", "--max-size", small.stat().st_size)
        self.assertTrue(large.exists())
        self.assertFalse(small.exists())
        self.assertIn("larger than", self.out)

    def test_a_file_that_is_not_compressed_does_not_count(self):
        incompressible = self.helper("aincompressible0", days=60)
        small = self.helper("asmall0", days=30)
        size = small.stat().st_size
        incompressible.write_bytes(os.urandom(size))
        os.utime(incompressible, (time.time() - 60 * DAY,) * 2)
        self.run_tool("compress", "--verbose", "--max-size", size)
        self.assertIn("would not get smaller", self.out)
        self.assertTrue(incompressible.exists())
        self.assertFalse(small.exists())

    def test_sizes(self):
        self.assertEqual(tool.parse_size("2K"), 2048)
        self.assertEqual(tool.parse_size("1g"), 2**30)
        for bad in ("", "0", "-1", "1.5G", "1GB", "G"):
            self.run_tool("compress", f"--max-size={bad}", code=2)


class Command(Case):
    def test_it_runs_as_installed(self):
        path = self.helper()
        content = path.read_bytes()
        commands = (["dry-run"], ["compress"], ["restore", HELPER]) if sys.platform.startswith("linux") else (["dry-run"],)
        for command, *options in commands:
            result = subprocess.run([sys.executable, "-B", str(SCRIPT), *self.argv(command, *options)],
                                    env=self.environment(), capture_output=True, text=True)
            self.assertEqual((result.returncode, result.stderr), (0, ""))
        if not sys.platform.startswith("linux"):
            self.packed(path).write_bytes(subprocess.run(["zstd", "-cq"], input=content, capture_output=True, check=True).stdout)
            path.unlink()
            result = subprocess.run([sys.executable, "-B", str(SCRIPT), *self.argv("restore", HELPER)],
                                    env=self.environment(), capture_output=True, text=True)
            self.assertEqual((result.returncode, result.stderr), (0, ""))
        self.assertTrue(path.exists())
        self.assertEqual(path.read_bytes(), content)
        self.assertTrue(os.access(SCRIPT, os.X_OK))

    def test_usage_errors(self):
        self.run_tool("restore", code=2)
        self.run_tool("restore", "--all", HELPER, code=2)
        self.run_tool("compress", "surplus", code=2)
        with mock.patch.object(self, "argv", lambda command: []):
            self.run_tool("", code=2)

    def test_a_missing_zstd_stops_the_run(self):
        path = self.helper()
        with mock.patch.object(tool.shutil, "which", return_value=None):
            self.run_tool("compress", code=3)
        self.assertIn("zstd", self.err)
        self.assertTrue(path.exists())


class Ext4InodeReuse(Case):
    """Live inode-reuse tests on ext4 at places where no descriptor is held."""

    _EXT4_CHECK: tuple[Path | None, str] | None = None

    def setUp(self):
        if Ext4InodeReuse._EXT4_CHECK is None:
            Ext4InodeReuse._EXT4_CHECK = find_ext4_base()
        base, reason = Ext4InodeReuse._EXT4_CHECK
        if base is None:
            self.skipTest(f"needs writable ext4 for live inode-reuse tests ({reason})")
        self.SCRATCH_DIR = base
        super().setUp()

    def reuse_inode(self, target: Path, new_bytes: bytes) -> int:
        """Delete target and create a new file at target on ext4 with the same inode number."""
        old_ino = target.lstat().st_ino
        target.unlink()
        junk: list[Path] = []
        try:
            for attempt in range(200):
                candidate = target.parent / f".reuse-{attempt}.tmp"
                candidate.write_bytes(new_bytes)
                if candidate.lstat().st_ino == old_ino:
                    os.rename(candidate, target)
                    return old_ino
                junk.append(candidate)
        finally:
            for extra in junk:
                with contextlib.suppress(FileNotFoundError):
                    extra.unlink()
        self.skipTest("ext4 did not reuse the freed inode within 200 creates")

    def test_ext4_inode_reuse_between_select_and_lease_open(self):
        path = self.helper(days=30)
        old_ino = path.lstat().st_ino
        fresh = json.dumps({"timestamp": iso(time.time()), "text": "brand-new file on reused inode"}) + "\n"
        real_lease = tool.OpenFiles.lease

        @contextlib.contextmanager
        def swap_before_lease(files, name, **kwargs):
            if name == str(path):
                reused = self.reuse_inode(path, fresh.encode())
                self.assertEqual(reused, old_ino)
            with real_lease(files, name, **kwargs) as held:
                yield held

        with mock.patch.object(tool.OpenFiles, "lease", swap_before_lease):
            self.run_tool("compress", "--verbose")
        self.assertIn("too recent", self.out)
        self.assertEqual(path.lstat().st_ino, old_ino)
        self.assertEqual(path.read_bytes(), fresh.encode())
        self.assertFalse(self.packed(path).exists())
        self.assertEqual(self.manifest(), [])

    def test_ext4_inode_reuse_in_holds_cache(self):
        self.held.write_text("quiet harbor\n")
        first = self.helper("a1111111", days=40)
        second = self.helper("a2222222", days=30)
        main = self.projects / PROJECT / f"{SESSION}.jsonl"
        filler = (json.dumps({"type": "user", "cwd": "/made-up/src/plain-widget", "text": "x" * 200}) + "\n") * 30
        main.write_text(filler)
        old_ino = main.lstat().st_ino
        holds = tool.Holds(str(self.held), str(self.app))
        helpers = tool.find_helpers(str(self.projects))
        self.assertFalse(holds.covers(helpers[str(first)]))

        # Replace main on the SAME inode with a larger file carrying a held cwd before old_size:
        # tail verification must reject incremental seek and scan from byte 0.
        replaced = (json.dumps({"type": "user", "cwd": "/made-up/quiet-harbor"}) + "\n"
                    + (json.dumps({"type": "user", "cwd": "/made-up/src/other", "text": "y" * 200}) + "\n") * 35)
        reused = self.reuse_inode(main, replaced.encode())
        self.assertEqual(reused, old_ino)
        self.assertTrue(holds.covers(helpers[str(second)]))

    def test_ext4_inode_reuse_with_leftovers_between_runs(self):
        # 1. Leftover .zst.partial beside plain: between find_helpers() (which cached mtime without
        #    holding an fd) and recover() opening plain, plain is replaced on the SAME inode with recent bytes.
        path = self.helper(days=30)
        old_ino = path.lstat().st_ino
        partial = Path(f"{path}.zst.partial")
        partial.write_bytes(b"half")
        fresh = (json.dumps({"timestamp": iso(time.time()), "text": "fresh on reused inode"}) + "\n").encode()
        real_open = tool.open_for_reading
        swapped = False

        def swap_before_recover_open(open_path, *args, **kwargs):
            nonlocal swapped
            if not swapped and open_path == str(path):
                swapped = True
                self.assertEqual(self.reuse_inode(path, fresh), old_ino)
            return real_open(open_path, *args, **kwargs)

        with mock.patch.object(tool, "open_for_reading", swap_before_recover_open):
            self.run_tool("compress", "--verbose")
        self.assertTrue(swapped)
        self.assertIn("too recent", self.out)
        self.assertEqual(path.lstat().st_ino, old_ino)
        self.assertEqual(path.read_bytes(), fresh)
        self.assertFalse(partial.exists())
        self.assertFalse(self.packed(path).exists())
        self.assertEqual(self.manifest(), [])

        # 2. Between runs: .zst is deleted and a new plain file reuses its inode while .partial remains.
        shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
        shutil.rmtree(self.state, ignore_errors=True)
        path = self.helper(days=30)
        self.run_tool("compress")
        packed = self.packed(path)
        old_zst_ino = packed.lstat().st_ino
        plain_partial = Path(f"{path}.partial")
        plain_partial.write_bytes(b"half-restored")
        new_plain = b'{"reused_zst_inode": true}\n'
        self.assertEqual(self.reuse_inode(packed, new_plain), old_zst_ino)
        os.rename(packed, path)
        self.assertEqual(path.lstat().st_ino, old_zst_ino)
        self.run_tool("compress", code=1)
        self.assertTrue(plain_partial.exists())
        self.assertEqual(path.read_bytes(), new_plain)

    def test_ext4_inode_reuse_during_restore_with_both_forms(self):
        # 1. Between present(plain) and open_for_reading(plain) (no fd held on plain yet),
        #    plain is replaced on the SAME inode with different bytes.
        path = self.helper(days=30)
        orig_bytes = path.read_bytes()
        self.run_tool("compress")
        packed = self.packed(path)
        path.write_bytes(orig_bytes)
        old_plain_ino = path.lstat().st_ino
        replaced_bytes = b'{"different_same_inode": true}\n'
        real_open = tool.open_for_reading
        swapped = False

        def swap_plain_before_open(open_path, *args, **kwargs):
            nonlocal swapped
            if not swapped and open_path == str(path):
                swapped = True
                self.assertEqual(self.reuse_inode(path, replaced_bytes), old_plain_ino)
            return real_open(open_path, *args, **kwargs)

        with mock.patch.object(tool, "open_for_reading", swap_plain_before_open):
            self.run_tool("restore", HELPER, code=1)
        self.assertTrue(swapped)
        self.assertIn("differ", self.err)
        self.assertEqual(path.lstat().st_ino, old_plain_ino)
        self.assertEqual(path.read_bytes(), replaced_bytes)
        self.assertEqual(unpack(packed), orig_bytes)

        # 2. Between find_helpers() and open_for_reading(packed) (no fd held on packed yet),
        #    packed is replaced on the SAME inode with different compressed bytes.
        path.write_bytes(orig_bytes)
        old_zst_ino = packed.lstat().st_ino
        other_zst = subprocess.run(["zstd", "-cq"], input=b'{"other_zst": true}\n', capture_output=True, check=True).stdout
        swapped = False

        def swap_packed_before_open(open_path, *args, **kwargs):
            nonlocal swapped
            if not swapped and open_path == str(packed):
                swapped = True
                self.assertEqual(self.reuse_inode(packed, other_zst), old_zst_ino)
            return real_open(open_path, *args, **kwargs)

        with mock.patch.object(tool, "open_for_reading", swap_packed_before_open):
            self.run_tool("restore", HELPER, code=1)
        self.assertTrue(swapped)
        self.assertIn("differ", self.err)
        self.assertEqual(packed.lstat().st_ino, old_zst_ino)
        self.assertEqual(path.read_bytes(), orig_bytes)
        self.assertEqual(packed.read_bytes(), other_zst)


if __name__ == "__main__":
    unittest.main()
