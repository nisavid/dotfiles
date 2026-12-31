"""claude-helper-transcripts against made-up Claude Code data in scratch folders.

Nothing here reads the real Claude Code data, held-names file or desktop app
records: every run gets a scratch HOME and explicit places. All project names
are made up.
"""

from __future__ import annotations

import contextlib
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


def iso(epoch: float) -> str:
    moment = datetime.datetime.fromtimestamp(epoch, datetime.timezone.utc)
    return moment.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def unpack(path: Path) -> bytes | None:
    result = subprocess.run(["zstd", "-dcq"], input=path.read_bytes(), capture_output=True)
    return result.stdout if result.returncode == 0 else None


class Case(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(prefix="claude-helper-transcripts.")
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

    def run_tool(self, command, *options, code=0, **environment):
        """Run in this process, so that tests can replace parts of the tool."""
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
                                "mode": 0o600, "mtime_ns": 0, "atime_ns": 0, "size": 1}) + "\n"):
            manifest.write_text(bad)
            for command, *options in (["dry-run"], ["compress"], ["restore", HELPER]):
                self.run_tool(command, *options, code=3)
                self.assertIn("damaged at line 1", self.err)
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
        self.assertEqual(compressed.read_bytes(), compressed_bytes)
        after = compressed.stat()
        self.assertEqual(
            (after.st_mode, after.st_mtime_ns, after.st_atime_ns),
            (compressed_stat.st_mode, compressed_stat.st_mtime_ns, compressed_stat.st_atime_ns))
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


class Interrupted(Case):
    """Loss is ruled out by cutting a run off at every step that changes a file."""

    STEPS = ("link", "unlink", "rename", "fsync", "utime", "ftruncate", "write")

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
                    setattr(os, name, cut(getattr(os, name)))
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

    def every_cut(self, prepare, arguments, finish):
        if not sys.platform.startswith("linux"):
            # Running lsof at each step is slow on a busy host, and nothing has these files open.
            fake = mock.patch.object(tool.OpenFiles, "holds", lambda files, name: False)
            fake.start()
            self.addCleanup(fake.stop)
            fake = mock.patch.object(tool.OpenFiles, "held_at_start", lambda files, name: False)
            fake.start()
            self.addCleanup(fake.stop)
        for after in (False, True):
            step, more = 0, True
            while more:
                step, more = step + 1, False
                with self.subTest(step=step, after=after):
                    shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
                    shutil.rmtree(self.state, ignore_errors=True)
                    path = self.helper()
                    content, before = path.read_bytes(), path.stat()
                    prepare()
                    more = self.cut_off(arguments(), step, after)
                    self.assert_nothing_lost(path, content, (step, after))
                    finish(path, content)
                    self.run_tool("restore", HELPER)
                    self.assertEqual(path.read_bytes(), content)
                    self.assertEqual((path.stat().st_mode, path.stat().st_mtime_ns),
                                     (before.st_mode, before.st_mtime_ns))
                    self.assertEqual([p.name for p in path.parent.iterdir()], [path.name])
            self.assertGreater(step, 8)

    def test_a_compress_cut_off_anywhere_is_finished_by_the_next(self):
        def finish(path, content):
            self.run_tool("compress")
            self.assert_compressed(path, content)
            self.assertEqual([p.name for p in path.parent.iterdir()], [self.packed(path).name])

        self.every_cut(lambda: None, lambda: self.argv("compress"), finish)

    def test_a_restore_cut_off_anywhere_loses_nothing(self):
        def finish(path, content):
            # A restored file never exists without its restore date.
            if path.exists():
                self.assertEqual(self.manifest()[-1]["action"], "restored")
            # A compress run in between must not lose anything either.
            self.run_tool("compress")
            self.assert_nothing_lost(path, content, "compress after a cut-off restore")

        self.every_cut(lambda: self.run_tool("compress"), lambda: self.argv("restore", HELPER), finish)

    def test_both_forms_with_the_same_content_are_finished(self):
        path = self.helper()
        content = path.read_bytes()
        self.run_tool("compress")
        packed = self.packed(path).read_bytes()
        path.write_bytes(content)
        self.run_tool("compress")
        self.assertEqual(self.packed(path).read_bytes(), packed)
        self.assertFalse(path.exists())

    def test_both_forms_that_differ_are_both_kept(self):
        path = self.helper()
        self.run_tool("compress")
        newer = path.with_name(path.name)
        newer.write_text(json.dumps({"timestamp": iso(time.time() - 20 * DAY), "text": "continued " * 50}) + "\n")
        before = self.tree()
        for command, target in (("dry-run", []), ("compress", []), ("restore", [HELPER])):
            self.run_tool(command, *target, code=1)
            self.assertEqual(self.tree(), before)
            self.assertIn("differ", self.err)

    def test_both_forms_are_recognized_before_any_other_rule(self):
        path = self.helper()
        self.run_tool("compress")
        note = self.records / "note.md"
        for content, code, said in ((unpack(self.packed(path)), 0, "in both forms, with the same content"),
                                    (b'{"replaced": true}\n' * 50, 1, "differ")):
            path.write_bytes(content)
            old = time.time() - 30 * DAY
            os.utime(path, (old, old))
            before = self.tree()

            def check(*options):
                for command in ("dry-run", "compress"):
                    self.run_tool(command, *options, code=code)
                    self.assertEqual(self.tree(), before)
                    self.assertIn(said, self.out + self.err)
                    self.assertIn(path.name, self.out + self.err)

            with self.subTest(said=said, rule="age"):
                os.utime(path)
                check("--min-age-days", 60)
                os.utime(path, (old, old))
            with self.subTest(said=said, rule="citation"):
                note.write_text(path.name)
                check()
                note.unlink()
            with self.subTest(said=said, rule="open"), path.open(), \
                    mock.patch.object(tool.OpenFiles, "held_at_start", lambda files, name: True):
                check()
            with self.subTest(said=said, rule="size"):
                check("--max-size", 1)
            with self.subTest(said=said, rule="size limit reached by an older file"):
                older = self.helper("aolder0", days=60)
                newer = self.helper("anewer0", days=50)
                self.run_tool("compress", "--max-size", older.stat().st_size, code=code)
                self.assertIn("reached its size limit", self.out)
                self.assertIn(said, self.out + self.err)
                self.assertTrue(path.exists() and newer.exists())
                newer.unlink()
                self.packed(older).unlink()
            with self.subTest(said=said, rule="main transcript"):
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
        self.run_tool("compress")
        self.assertEqual(self.tree(), before)
        self.assertIn("in both forms, with the same content", self.out)
        self.assertIn(path.name, self.out)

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

    def test_a_lone_leftover_is_kept(self):
        path = self.helper()
        for suffix in (".partial", ".zst.partial"):
            leftover = path.with_name(path.name + suffix)
            os.rename(path, leftover)
            before = self.tree()
            self.run_tool("compress", code=1)
            self.assertEqual(self.tree(), before)
            self.assertIn(leftover.name, self.err)
            os.rename(leftover, path)

    def test_an_error_part_way_leaves_the_original_in_place(self):
        path = self.helper()
        before = self.tree()
        for name in ("link", "rename"):
            with mock.patch.object(tool.os, name, side_effect=OSError(5, "made-up failure")):
                self.run_tool("compress", code=3)
            self.assertFalse(self.packed(path).exists())
            self.assertEqual(self.tree(), before)

    def test_an_interrupt_at_the_last_check_puts_the_original_back(self):
        path = self.helper()
        content = path.read_bytes()
        real = tool.OpenFiles.lease

        @contextlib.contextmanager
        def interrupt(files, name, **kwargs):
            if name.endswith(".original"):
                raise KeyboardInterrupt
            with real(files, name, **kwargs) as held:
                yield held

        with mock.patch.object(tool.OpenFiles, "lease", interrupt):
            self.run_tool("compress", code=3)
        self.assertEqual(path.read_bytes(), content)
        self.assertFalse(Path(f"{path}.original").exists())
        self.assertFalse(self.packed(path).exists())
        self.assertEqual(self.manifest(), [])

    def test_only_one_run_changes_files_at_a_time(self):
        path = self.helper()
        import fcntl
        lock = os.open(self.projects, os.O_RDONLY)
        self.addCleanup(os.close, lock)
        fcntl.flock(lock, fcntl.LOCK_EX)
        self.run_tool("compress", code=3)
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

    def test_a_file_changed_while_it_is_compressed_is_kept(self):
        for method in ("run_zstd", "copy_attributes", "set_aside"):
            with self.subTest(method=method):
                path = self.helper()
                content = path.read_bytes() + b'{"more": 1}\n'
                with self.change_at(method, lambda path=path: self.append(path)):
                    self.run_tool("compress", "--verbose")
                self.assertIn("changed", self.out)
                self.assertEqual(path.read_bytes(), content)
                self.assertEqual([p.name for p in path.parent.iterdir()], [path.name])

    def test_an_entry_written_after_the_age_was_read_keeps_the_file(self):
        entry = json.dumps({"timestamp": iso(time.time()), "text": "follow-up"}) + "\n"
        for method in ("pack", "digest_descriptor"):
            with self.subTest(method=method):
                path = self.helper()
                content = path.read_bytes() + entry.encode()

                def follow_up(path=path):
                    with path.open("a") as stream:
                        stream.write(entry)

                with self.change_at(method, follow_up):
                    self.run_tool("compress", "--verbose")
                self.assertIn("changed", self.out)
                self.assertEqual(path.read_bytes(), content)
                self.assertEqual([p.name for p in path.parent.iterdir()], [path.name])

    def test_a_file_changed_while_an_interrupted_run_is_finished_is_kept(self):
        for method in ("remove_original", "set_aside"):
            path = self.helper()
            content = path.read_bytes()
            self.run_tool("compress")
            path.write_bytes(content)
            with self.change_at(method, lambda path=path: self.append(path)):
                self.run_tool("compress", "--verbose")
            self.assertIn("changed", self.out)
            self.assertEqual(path.read_bytes(), content + b'{"more": 1}\n')
            self.assertEqual(unpack(self.packed(path)), content)
            self.packed(path).unlink()

    def test_entries_written_after_the_original_is_set_aside_are_kept(self):
        for timing in ("lease", "digest", "sync_folder", "symlink", "both"):
            with self.subTest(timing=timing):
                shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
                shutil.rmtree(self.state, ignore_errors=True)
                path = self.helper()
                content = path.read_bytes()

                def create_late():
                    if timing == "symlink":
                        path.symlink_to(self.scratch / "late-target.jsonl")
                    else:
                        self.append(path)

                if timing == "both":
                    self.run_tool("compress")
                    path.write_bytes(content)

                if timing in ("lease", "symlink", "both"):
                    real = tool.OpenFiles.lease

                    @contextlib.contextmanager
                    def hook_lease(files, name, **kwargs):
                        if name.endswith(".original"):
                            create_late()
                        with real(files, name, **kwargs) as held:
                            yield held

                    patch = mock.patch.object(tool.OpenFiles, "lease", hook_lease)
                elif timing == "digest":
                    real = tool.digest_descriptor
                    calls = 0

                    def hook_digest(descriptor):
                        nonlocal calls
                        calls += 1
                        if calls == 2:
                            create_late()
                        return real(descriptor)

                    patch = mock.patch.object(tool, "digest_descriptor", hook_digest)
                else:
                    real = tool.sync_folder
                    created = False

                    def hook_sync(folder):
                        nonlocal created
                        if not created and folder == str(path.parent) and not path.exists() and not Path(f"{path}.original").exists():
                            created = True
                            create_late()
                        return real(folder)

                    patch = mock.patch.object(tool, "sync_folder", hook_sync)

                with patch:
                    self.run_tool("compress", code=1)
                self.assertIn("Compressed 0 files", self.out)
                self.assertIn(path.name, self.err)
                self.assertIn("another process made a file with its name", self.err)
                self.assertEqual({p.name for p in path.parent.iterdir()}, {path.name, self.packed(path).name})
                self.assertEqual(unpack(self.packed(path)), content)
                if timing == "symlink":
                    self.assertTrue(path.is_symlink())
                    self.run_tool("restore", HELPER, code=1)
                    self.assertTrue(path.is_symlink())
                else:
                    self.assertEqual(path.read_bytes(), b'{"more": 1}\n')
                    self.run_tool("dry-run", code=1)
                    self.run_tool("restore", HELPER, code=1)
                    self.assertEqual(path.read_bytes(), b'{"more": 1}\n')
                self.assertEqual(unpack(self.packed(path)), content)

    def test_permissions_tightened_during_compression_keep_the_original(self):
        for method in ("pack", "run_zstd", "copy_attributes", "put_in_place", "set_aside"):
            with self.subTest(method=method):
                shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
                shutil.rmtree(self.state, ignore_errors=True)
                path = self.helper()
                path.chmod(0o644)
                content = path.read_bytes()
                with self.change_at(method, lambda path=path: path.chmod(0o600)):
                    self.run_tool("compress", "--verbose")
                self.assertIn("changed", self.out)
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
                self.assertEqual(path.read_bytes(), content)
                self.assertEqual([p.name for p in path.parent.iterdir()], [path.name])
        if os.geteuid() != 0:
            shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
            shutil.rmtree(self.state, ignore_errors=True)
            path = self.helper()
            path.chmod(0o644)
            content = path.read_bytes()
            try:
                with self.change_at("set_aside", lambda path=path: path.chmod(0o000)):
                    self.run_tool("compress", "--verbose")
                self.assertIn("changed", self.out)
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o000)
                self.assertEqual([p.name for p in path.parent.iterdir()], [path.name])
            finally:
                path.chmod(0o600)
            self.assertEqual(path.read_bytes(), content)

    def test_permissions_tightened_on_both_forms_mid_run_keep_original_and_manifest_consistent(self):
        for timing in ("set_aside", "digest", "after_manifest"):
            with self.subTest(timing=timing):
                shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
                shutil.rmtree(self.state, ignore_errors=True)
                path = self.helper()
                path.chmod(0o644)
                content = path.read_bytes()

                def tighten_both():
                    for candidate in (path, Path(f"{path}.original"), self.packed(path)):
                        if candidate.exists():
                            candidate.chmod(0o600)

                if timing == "set_aside":
                    patch = self.change_at("set_aside", tighten_both)
                elif timing == "digest":
                    real = tool.digest_descriptor
                    calls = 0

                    def hook_digest(descriptor):
                        nonlocal calls
                        calls += 1
                        result = real(descriptor)
                        if calls == 2:
                            tighten_both()
                        return result

                    patch = mock.patch.object(tool, "digest_descriptor", hook_digest)
                else:
                    real_add = tool.Manifest.add

                    def hook_add(manifest, action, *args, **kwargs):
                        result = real_add(manifest, action, *args, **kwargs)
                        if action == "compressed":
                            tighten_both()
                        return result

                    patch = mock.patch.object(tool.Manifest, "add", hook_add)

                with patch:
                    self.run_tool("compress", "--verbose")
                self.assertIn("changed", self.out)
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
                self.assertEqual([p.name for p in path.parent.iterdir()], [path.name])
                expected_actions = ["compressed", "undone"] if timing == "after_manifest" else []
                self.assertEqual([e["action"] for e in self.manifest()], expected_actions)
                self.run_tool("compress")
                self.assertEqual(stat.S_IMODE(self.packed(path).stat().st_mode), 0o600)
                self.assertEqual(self.manifest()[-1]["mode"], 0o600)
                self.run_tool("restore", HELPER)
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
                self.assertEqual(path.read_bytes(), content)

    @unittest.skipIf(os.geteuid() == 0, "root ignores mode 000")
    def test_late_chmod_000_cleans_up_and_does_not_brick_runs(self):
        first = self.helper("a1111111", days=40)
        second = self.helper("a2222222", days=30)
        first.chmod(0o644)
        first_bytes, second_bytes = first.read_bytes(), second.read_bytes()
        real_lease = tool.OpenFiles.lease

        @contextlib.contextmanager
        def chmod_before_lease(files, name, **kwargs):
            if name == f"{first}.original":
                Path(name).chmod(0o000)
            with real_lease(files, name, **kwargs) as held:
                yield held

        try:
            with mock.patch.object(tool.OpenFiles, "lease", chmod_before_lease):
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

    def test_both_forms_mid_run_tightening_never_loosens_packed(self):
        for timing in ("remove_original", "set_aside", "copy_attributes"):
            with self.subTest(timing=timing):
                shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
                shutil.rmtree(self.state, ignore_errors=True)
                path = self.helper()
                path.chmod(0o600)
                content = path.read_bytes()
                self.run_tool("compress")
                self.assertEqual(stat.S_IMODE(self.packed(path).stat().st_mode), 0o600)
                path.write_bytes(content)
                path.chmod(0o644)

                def tighten():
                    target = Path(f"{path}.original") if Path(f"{path}.original").exists() else path
                    target.chmod(0o600)

                with self.change_at(timing, tighten):
                    self.run_tool("compress", "--verbose")
                self.assertIn("changed", self.out)
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
                self.assertEqual(stat.S_IMODE(self.packed(path).stat().st_mode), 0o600)
                self.assertEqual(path.read_bytes(), content)

    def test_late_recreate_with_check_failure_cleans_up_packed_and_reports_clash(self):
        path = self.helper()
        path.chmod(0o644)
        content = path.read_bytes()
        real_set_aside = tool.set_aside

        def tighten_and_recreate(helper):
            real_set_aside(helper)
            Path(helper.aside).chmod(0o600)
            path.write_bytes(b'{"new": true}\n')

        with mock.patch.object(tool, "set_aside", tighten_and_recreate):
            self.run_tool("compress", code=1)
        self.assertIn("while the original was set aside", self.err)
        self.assertNotIn("interrupted run", self.err)
        self.assertEqual({p.name for p in path.parent.iterdir()}, {path.name, f"{path.name}.original"})
        self.assertFalse(self.packed(path).exists())
        self.assertEqual(path.read_bytes(), b'{"new": true}\n')
        aside = Path(f"{path}.original")
        self.assertEqual(aside.read_bytes(), content)
        self.assertEqual(stat.S_IMODE(aside.stat().st_mode), 0o600)
        self.assertEqual(self.manifest(), [])

    def test_skip_does_not_delete_packed_when_original_inode_vanished(self):
        def with_inode(status, st_dev, st_ino):
            return os.stat_result(
                (status.st_mode, st_ino, st_dev, status.st_nlink, status.st_uid, status.st_gid,
                 status.st_size, status.st_atime, status.st_mtime, status.st_ctime),
                {"st_atime_ns": status.st_atime_ns, "st_mtime_ns": status.st_mtime_ns,
                 "st_ctime_ns": status.st_ctime_ns},
            )

        for mode in ("vanished_aside_reused_inode", "replaced_plain_reused_inode", "overwritten_in_place"):
            with self.subTest(mode=mode):
                shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
                shutil.rmtree(self.state, ignore_errors=True)
                path = self.helper()
                content = path.read_bytes()
                original = path.lstat()
                real_set_aside = tool.set_aside
                real_lstat = os.lstat
                replaced = False

                def mutate(helper):
                    nonlocal replaced
                    if mode == "vanished_aside_reused_inode":
                        real_set_aside(helper)
                        Path(helper.aside).unlink()
                        path.write_bytes(b'{"unrelated": true}\n')
                        replaced = True
                    elif mode == "replaced_plain_reused_inode":
                        path.unlink()
                        path.write_bytes(b'{"unrelated": true}\n')
                        replaced = True
                        real_set_aside(helper)
                    else:
                        path.write_bytes(b'{"unrelated": true}\n')
                        real_set_aside(helper)

                def reused_inode_lstat(target, *args, **kwargs):
                    status = real_lstat(target, *args, **kwargs)
                    if replaced and os.fspath(target) in (str(path), f"{path}.original"):
                        return with_inode(status, original.st_dev, original.st_ino)
                    return status

                with mock.patch.object(tool, "set_aside", mutate), \
                        mock.patch.object(tool.os, "lstat", reused_inode_lstat):
                    self.run_tool("compress", "--verbose")
                self.assertIn("changed", self.out)
                self.assertTrue(self.packed(path).exists())
                self.assertEqual(unpack(self.packed(path)), content)
                self.assertEqual(path.read_bytes(), b'{"unrelated": true}\n')

    def test_recover_does_not_trust_stale_inode_numbers_before_unlinking(self):
        path = self.helper()
        content = path.read_bytes()
        aside = Path(f"{path}.original")
        os.rename(path, aside)
        path.write_bytes(b'{"unrelated": true}\n')
        aside_stat = aside.lstat()
        real_lstat = os.lstat

        def reused_inode_lstat(target, *args, **kwargs):
            status = real_lstat(target, *args, **kwargs)
            if os.fspath(target) == str(path):
                return os.stat_result(
                    (status.st_mode, aside_stat.st_ino, aside_stat.st_dev, status.st_nlink,
                     status.st_uid, status.st_gid, status.st_size, status.st_atime,
                     status.st_mtime, status.st_ctime),
                    {"st_atime_ns": status.st_atime_ns, "st_mtime_ns": status.st_mtime_ns,
                     "st_ctime_ns": status.st_ctime_ns},
                )
            return status

        with mock.patch.object(tool.os, "lstat", reused_inode_lstat):
            self.run_tool("compress", code=1)
        self.assertIn("a new transcript has its name", self.err)
        self.assertTrue(aside.exists())
        self.assertEqual(aside.read_bytes(), content)
        self.assertEqual(path.read_bytes(), b'{"unrelated": true}\n')

    def test_permissions_tightened_before_finishing_both_forms_update_packed_and_manifest(self):
        path = self.helper()
        path.chmod(0o644)
        content = path.read_bytes()
        self.run_tool("compress")
        self.assertEqual(stat.S_IMODE(self.packed(path).stat().st_mode), 0o644)
        path.write_bytes(content)
        path.chmod(0o600)
        self.run_tool("compress")
        self.assertFalse(path.exists())
        self.assertEqual(stat.S_IMODE(self.packed(path).stat().st_mode), 0o600)
        self.assertEqual(self.manifest()[-1]["mode"], 0o600)
        self.run_tool("restore", HELPER)
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertEqual(path.read_bytes(), content)

    def test_a_compression_that_does_not_round_trip_stops_the_run(self):
        path = self.helper()
        before = self.tree()
        real = tool.run_zstd

        def damage(arguments, source, target):
            real(arguments, source, target)
            os.lseek(target, 0, os.SEEK_SET)
            os.write(target, b"damaged!")

        with mock.patch.object(tool, "run_zstd", damage):
            self.run_tool("compress", code=3)
        self.assertEqual(self.tree(), before)
        self.assertTrue(path.exists())


class OpenFile(Case):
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

    def test_a_file_opened_during_the_run_is_put_back(self):
        path = self.helper()
        content = path.read_bytes()
        real = tool.set_aside
        holder = []

        def open_then_set_aside(helper):
            proc = subprocess.Popen(
                [sys.executable, "-c", "import sys; f = open(sys.argv[1], 'a'); print(flush=True); input()",
                 str(path)], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
            proc.stdout.readline()
            holder.append(proc)
            return real(helper)

        try:
            with mock.patch.object(tool, "set_aside", open_then_set_aside):
                self.run_tool("compress", "--verbose")
        finally:
            for proc in holder:
                proc.communicate(b"\n")
        self.assertIn("open", self.out)
        self.assertEqual(path.read_bytes(), content)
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
        for timing in ("digest", "after_manifest"):
            for flags in (os.O_RDWR | os.O_NONBLOCK, os.O_RDONLY | os.O_NONBLOCK):
                with self.subTest(timing=timing, flags=flags):
                    shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
                    shutil.rmtree(self.state, ignore_errors=True)
                    path = self.helper()
                    content = path.read_bytes()
                    aside = f"{path}.original"

                    def trigger_break():
                        subprocess.run(
                            [sys.executable, "-c",
                             "import os, sys\n"
                             "try:\n"
                             "    os.close(os.open(sys.argv[1], int(sys.argv[2])))\n"
                             "except OSError:\n"
                             "    pass\n",
                             aside, str(flags)],
                            check=True)

                    if timing == "digest":
                        real = tool.digest_descriptor
                        calls = 0

                        def break_lease(descriptor):
                            nonlocal calls
                            calls += 1
                            result = real(descriptor)
                            if calls == 2:
                                trigger_break()
                            return result

                        patch = mock.patch.object(tool, "digest_descriptor", break_lease)
                    else:
                        real_add = tool.Manifest.add

                        def break_after_manifest(manifest, action, *args, **kwargs):
                            result = real_add(manifest, action, *args, **kwargs)
                            if action == "compressed":
                                trigger_break()
                            return result

                        patch = mock.patch.object(tool.Manifest, "add", break_after_manifest)

                    with patch:
                        self.run_tool("compress", "--verbose")
                    self.assertIn("open", self.out)
                    self.assertEqual(path.read_bytes(), content)
                    self.assertEqual([p.name for p in path.parent.iterdir()], [path.name])
                    expected = ["compressed", "undone"] if timing == "after_manifest" else []
                    self.assertEqual([entry["action"] for entry in self.manifest()], expected)

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux file leases")
    def test_lease_failures_and_late_hard_links_fail_closed(self):
        path = self.helper()
        content = path.read_bytes()
        real_fcntl = tool.fcntl.fcntl

        def unsupported(fd, cmd, *args):
            if cmd == tool.F_SETLEASE:
                raise OSError(errno.EOPNOTSUPP, "not supported")
            return real_fcntl(fd, cmd, *args)

        with mock.patch.object(tool.fcntl, "fcntl", unsupported):
            self.run_tool("dry-run", code=3)
            self.run_tool("compress", code=3)
        self.assertEqual(path.read_bytes(), content)
        self.assertFalse(self.packed(path).exists())

        calls = 0

        def unsupported_late(fd, cmd, *args):
            nonlocal calls
            if cmd == tool.F_SETLEASE and args == (tool.fcntl.F_WRLCK,):
                calls += 1
                if calls == 2:
                    raise OSError(errno.EOPNOTSUPP, "not supported")
            return real_fcntl(fd, cmd, *args)

        with mock.patch.object(tool.fcntl, "fcntl", unsupported_late):
            self.run_tool("compress", code=3)
        self.assertEqual(path.read_bytes(), content)
        self.assertFalse(Path(f"{path}.original").exists())
        self.assertFalse(self.packed(path).exists())
        self.assertEqual(self.manifest(), [])

        def foreign_owner(fd, cmd, *args):
            if cmd == tool.F_SETLEASE:
                raise PermissionError(errno.EACCES, "denied")
            return real_fcntl(fd, cmd, *args)

        with mock.patch.object(tool.fcntl, "fcntl", foreign_owner):
            self.run_tool("compress", code=1)
        self.assertIn("cannot check whether a process has it open", self.err)
        self.assertEqual(path.read_bytes(), content)
        self.assertFalse(self.packed(path).exists())

        late_calls = 0

        def foreign_owner_late(fd, cmd, *args):
            nonlocal late_calls
            if cmd == tool.F_SETLEASE and args == (tool.fcntl.F_WRLCK,):
                late_calls += 1
                if late_calls == 2:
                    raise PermissionError(errno.EACCES, "denied")
            return real_fcntl(fd, cmd, *args)

        with mock.patch.object(tool.fcntl, "fcntl", foreign_owner_late):
            self.run_tool("compress", code=1)
        self.assertIn("cannot check whether a process has it open", self.err)
        self.assertEqual(path.read_bytes(), content)
        self.assertFalse(Path(f"{path}.original").exists())
        self.assertFalse(self.packed(path).exists())
        self.assertEqual(self.manifest(), [])

        with mock.patch("builtins.open", return_value=io.StringIO("0\n")):
            with self.assertRaises(tool.Stop):
                tool.OpenFiles("linux")

        before = path.stat()
        self.run_tool("dry-run")
        after = path.stat()
        self.assertEqual((after.st_atime_ns, after.st_mtime_ns, after.st_ctime_ns),
                         (before.st_atime_ns, before.st_mtime_ns, before.st_ctime_ns))

        extra_link = self.scratch / "late-link"
        for stage in ("set_aside", "under_lease"):
            with self.subTest(stage=stage):
                if stage == "set_aside":
                    real_set_aside = tool.set_aside

                    def add_hard_link(helper):
                        os.link(path, extra_link)
                        return real_set_aside(helper)

                    patch = mock.patch.object(tool, "set_aside", add_hard_link)
                else:
                    real_digest = tool.digest_descriptor
                    digest_calls = 0

                    def add_hard_link_under_lease(descriptor):
                        nonlocal digest_calls
                        digest_calls += 1
                        result = real_digest(descriptor)
                        if digest_calls == 2:
                            os.link(f"{path}.original", extra_link)
                        return result

                    patch = mock.patch.object(tool, "digest_descriptor", add_hard_link_under_lease)

                with patch:
                    self.run_tool("compress", "--verbose")
                self.assertIn("changed", self.out)
                self.assertEqual(path.read_bytes(), content)
                self.assertFalse(self.packed(path).exists())
                self.assertEqual(self.manifest(), [])
                extra_link.unlink()

    @unittest.skipUnless(shutil.which("lsof"), "lsof is not installed")
    def test_lsof_finds_open_files_where_there_is_no_proc(self):
        path = self.helper()
        files = tool.OpenFiles("darwin")
        self.assertFalse(files.holds(str(path)))
        with path.open():
            self.assertTrue(files.holds(str(path)))
        fd = tool.open_for_reading(str(path))
        try:
            with files.lease(str(path), descriptor=fd) as (leased_fd, _):
                self.assertEqual(leased_fd, fd)
            with path.open(), self.assertRaises(tool.Skip) as raised:
                with files.lease(str(path), descriptor=fd):
                    pass
            self.assertEqual(str(raised.exception), tool.OPEN)
            # Caller still owns fd after lease exits.
            self.assertEqual(os.fstat(fd).st_ino, path.stat().st_ino)
        finally:
            os.close(fd)
        with self.assertRaises(tool.Stop):
            files.holds(str(path) + "-missing")

    def test_a_missing_lsof_stops_the_run(self):
        with mock.patch.object(tool.shutil, "which", return_value=None), self.assertRaises(tool.Stop):
            tool.OpenFiles("darwin")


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

    def test_a_citation_written_before_set_aside_keeps_the_original(self):
        path = self.helper()
        content = path.read_bytes()
        real_set_aside = tool.set_aside

        def cite_late(helper):
            (self.records / "late-report.md").write_text(f"see {path.name}\n")
            return real_set_aside(helper)

        with mock.patch.object(tool, "set_aside", cite_late):
            self.run_tool("compress", "--verbose")
        self.assertIn("cited", self.out)
        self.assertEqual(path.read_bytes(), content)
        self.assertFalse(self.packed(path).exists())
        self.assertEqual(self.manifest(), [])

    def test_a_citation_written_during_final_hash_keeps_the_original(self):
        path = self.helper()
        content = path.read_bytes()
        real_digest = tool.digest_descriptor
        calls = 0

        def cite_during_hash(descriptor):
            nonlocal calls
            calls += 1
            result = real_digest(descriptor)
            if calls == 2:
                (self.records / "during-hash.md").write_text(f"see {path.name}\n")
            return result

        with mock.patch.object(tool, "digest_descriptor", cite_during_hash):
            self.run_tool("compress", "--verbose")
        self.assertIn("cited", self.out)
        self.assertEqual(path.read_bytes(), content)
        self.assertFalse(self.packed(path).exists())
        self.assertEqual(self.manifest(), [])

    def test_records_containing_projects_does_not_break_own_lease(self):
        path = self.helper()
        content = path.read_bytes()
        self.run_tool("compress", "--records", self.projects)
        self.assert_compressed(path, content)

    def test_concurrent_record_rewrite_does_not_poison_citation_cache(self):
        path = self.helper()
        note = self.records / "report.md"
        citation = f"see {path.name}\n".encode()
        note.write_bytes(citation)
        real_open = open
        calls = 0

        def truncated_first_open(file, mode="r", *args, **kwargs):
            nonlocal calls
            if str(file) == str(note) and "b" in mode and calls == 0:
                calls += 1
                # Simulate a truncated read with the same coarse stat signature before and after.
                empty = self.scratch / "empty-note"
                empty.write_bytes(b"")
                return real_open(empty, mode, *args, **kwargs)
            return real_open(file, mode, *args, **kwargs)

        with mock.patch("builtins.open", side_effect=truncated_first_open):
            citations = tool.Citations([str(self.records)], str(self.state / "manifest.jsonl"))
        helper = next(iter(tool.find_helpers(str(self.projects)).values()))
        self.assertTrue(citations.include(helper))
        self.assertEqual(calls, 1)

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
        record = self.app_record("local_2", cwd="/x")
        for content in ("", "[]", '{"cwd": "/x"'):
            record.write_text(content)
            self.run_tool("compress", code=3)
        record.unlink()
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
        os.rename(path, f"{path}.original")
        self.held.write_text("plain widget\n")
        self.assert_untouched(path, "hold")

    def test_held_files_are_only_counted_unless_asked(self):
        self.helper()
        self.held.write_text("plain widget\n")
        self.run_tool("dry-run")
        self.assertNotIn("widget", self.out + self.err)
        self.assertIn("1 of a project on hold", self.out)

    def test_a_held_cwd_written_mid_run_protects_later_helpers(self):
        held_line = json.dumps({"cwd": "/made-up/quiet-harbor"}) + "\n"
        for mode in ("append_main", "new_sibling", "after_settle", "before_set_aside"):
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
                    real_set_aside = tool.set_aside

                    def write_before_set_aside(helper):
                        with main.open("a") as stream:
                            stream.write(held_line)
                        return real_set_aside(helper)

                    with mock.patch.object(tool, "set_aside", write_before_set_aside):
                        self.run_tool("compress", "--verbose")
                    self.assertTrue(path.exists())
                    self.assertEqual(path.read_bytes(), content)
                    self.assertFalse(self.packed(path).exists())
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

    def test_a_hold_recorded_during_final_hash_keeps_the_original(self):
        held_line = json.dumps({"cwd": "/made-up/quiet-harbor"}) + "\n"
        for source in ("main_transcript", "held_names", "app_record"):
            with self.subTest(source=source):
                shutil.rmtree(self.projects / PROJECT, ignore_errors=True)
                shutil.rmtree(self.state, ignore_errors=True)
                shutil.rmtree(self.app, ignore_errors=True)
                self.app_record("local_1", cwd="/made-up/src/unrelated", cliSessionId=OTHER_SESSION)
                self.held.write_text("none\n" if source == "held_names" else "quiet harbor\n")
                path = self.helper("a1111111", days=40)
                content = path.read_bytes()
                main = self.projects / PROJECT / f"{SESSION}.jsonl"
                real_digest = tool.digest_descriptor
                calls = 0

                def hold_during_hash(descriptor):
                    nonlocal calls
                    calls += 1
                    result = real_digest(descriptor)
                    if calls == 2:
                        if source == "main_transcript":
                            with main.open("a") as stream:
                                stream.write(held_line)
                        elif source == "held_names":
                            self.held.write_text("plain widget\n")
                        else:
                            self.app_record("local_2", cwd="/x", originCwd="/made-up/quiet-harbor",
                                            cliSessionId=SESSION)
                    return result

                with mock.patch.object(tool, "digest_descriptor", hold_during_hash):
                    self.run_tool("compress", "--verbose")
                self.assertIn("hold", self.out)
                self.assertEqual(path.read_bytes(), content)
                self.assertFalse(self.packed(path).exists())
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
        for command, *options in (["dry-run"], ["compress"], ["restore", HELPER]):
            result = subprocess.run([sys.executable, "-B", str(SCRIPT), *self.argv(command, *options)],
                                    env=self.environment(), capture_output=True, text=True)
            self.assertEqual((result.returncode, result.stderr), (0, ""))
        self.assertTrue(path.exists())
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


if __name__ == "__main__":
    unittest.main()
