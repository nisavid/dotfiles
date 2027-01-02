"""Tests for age-admission reviewed-source entries and qualified pass-cli check."""

from __future__ import annotations

import ast
import hashlib
import json
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
ENTRIES_FILE = ROOT / "docs/secret-injection/age-admission-reviewed-source-entries.json"
QUALIFIED_CLI_FILE = ROOT / "docs/secret-injection/age-admission-qualified-pass-cli.json"
PROCEDURE_DOC = ROOT / "docs/secret-injection/PROTON_PASS_AGE_ADMISSION.md"
PROCEDURE_SECTION = "Bind the procedure to reviewed source"
PROVISIONER_SCRIPT = ROOT / "scripts/provision-age-admission-signer"
CHECK_PASS_CLI_SCRIPT = ROOT / "scripts/check-age-admission-pass-cli"

ENTRIES_SCHEMA = "age-admission-reviewed-source-entries/v1"
QUALIFIED_CLI_SCHEMA = "age-admission-qualified-pass-cli/v1"
SHA256_RE = re.compile(r"[0-9a-f]{64}\Z", re.ASCII)
VALID_MODES = {"100644", "100755"}
RELATIVE_PATH_RE = re.compile(r"[A-Za-z0-9._/-]+\Z", re.ASCII)
FAKE_VERSION = "Proton Pass CLI 9.9.9 (deadbeef)\n"
FAKE_DATE = "2026-01-15"
FAKE_URL = "https://github.com/nisavid/dotfiles/pull/999#issuecomment-123456"


def load_check_pass_cli_module() -> types.ModuleType:
    module = types.ModuleType("check_age_admission_pass_cli")
    module.__file__ = os.fspath(CHECK_PASS_CLI_SCRIPT)
    code = compile(
        CHECK_PASS_CLI_SCRIPT.read_text(encoding="utf-8"),
        os.fspath(CHECK_PASS_CLI_SCRIPT),
        "exec",
    )
    exec(code, module.__dict__)
    return module


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key!r}")
        result[key] = value
    return result


def _reject_constant(name: str) -> Any:
    raise ValueError(f"non-standard JSON constant: {name}")


def load_entries_document(path: Path) -> list[dict[str, str]]:
    document = json.loads(
        path.read_text(encoding="utf-8"),
        object_pairs_hook=_unique_object,
        parse_constant=_reject_constant,
    )
    if not isinstance(document, dict) or set(document) != {"entries", "schema"}:
        raise ValueError(
            f"{path.name} must contain only 'entries' and 'schema' (no commit ID)"
        )
    if document["schema"] != ENTRIES_SCHEMA:
        raise ValueError(f"{path.name} schema must be {ENTRIES_SCHEMA!r}")
    raw_entries = document["entries"]
    if not isinstance(raw_entries, list) or not raw_entries:
        raise ValueError(f"{path.name} entries must be a non-empty list")

    entries: list[dict[str, str]] = []
    seen_paths: list[str] = []
    for raw in raw_entries:
        if not isinstance(raw, dict) or set(raw) != {"mode", "path", "sha256"}:
            raise ValueError(f"{path.name} contains a malformed entry: {raw!r}")
        rel_path = raw["path"]
        mode = raw["mode"]
        digest = raw["sha256"]
        if (
            not isinstance(rel_path, str)
            or RELATIVE_PATH_RE.fullmatch(rel_path) is None
            or rel_path.startswith("/")
            or any(part in {"", ".", ".."} for part in rel_path.split("/"))
        ):
            raise ValueError(f"{path.name} contains an invalid path: {rel_path!r}")
        if not isinstance(mode, str) or mode not in VALID_MODES:
            raise ValueError(f"{path.name} contains an invalid mode for {rel_path}: {mode!r}")
        if not isinstance(digest, str) or SHA256_RE.fullmatch(digest) is None:
            raise ValueError(
                f"{path.name} contains an invalid sha256 for {rel_path}: {digest!r}"
            )
        seen_paths.append(rel_path)
        entries.append({"mode": mode, "path": rel_path, "sha256": digest})

    if len(set(seen_paths)) != len(seen_paths) or seen_paths != sorted(seen_paths):
        raise ValueError(f"{path.name} entries must be unique and sorted by path")
    return entries


def read_provisioner_source_modes(provisioner: Path) -> dict[str, str]:
    tree = ast.parse(provisioner.read_text(encoding="utf-8"), filename=os.fspath(provisioner))
    matches: list[ast.AST] = []
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "SOURCE_MODES":
                    matches.append(node.value)
        elif (
            isinstance(node, ast.AnnAssign)
            and isinstance(node.target, ast.Name)
            and node.target.id == "SOURCE_MODES"
            and node.value is not None
        ):
            matches.append(node.value)
    if len(matches) != 1:
        raise ValueError(
            f"expected one top-level SOURCE_MODES definition in {provisioner}"
        )
    value = ast.literal_eval(matches[0])
    if (
        not isinstance(value, dict)
        or not value
        or not all(isinstance(k, str) and isinstance(v, str) for k, v in value.items())
    ):
        raise ValueError(f"SOURCE_MODES in {provisioner} must be a dict[str, str]")
    return value


def _working_tree_git_mode(st_mode: int) -> str | None:
    exec_bits = st_mode & 0o111
    if exec_bits == 0:
        return "100644"
    if st_mode & stat.S_IXUSR:
        return "100755"
    return None


def _inspect_working_tree_entry(root: Path, entry: dict[str, str]) -> str | None:
    rel_path = entry["path"]
    current = root
    for part in rel_path.split("/"):
        current = current / part
        try:
            info = current.lstat()
        except FileNotFoundError:
            return f"{rel_path}: missing file"
        except OSError as error:
            return f"{rel_path}: cannot stat path ({error.strerror or error})"
        if stat.S_ISLNK(info.st_mode):
            return f"{rel_path}: symlink is not allowed"

    flags = (
        os.O_RDONLY
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_NONBLOCK", 0)
        | getattr(os, "O_CLOEXEC", 0)
    )
    try:
        fd = os.open(current, flags)
    except OSError as error:
        return f"{rel_path}: cannot open regular file ({error.strerror or error})"
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            return f"{rel_path}: not a regular file"
        actual_mode = _working_tree_git_mode(info.st_mode)
        if actual_mode != entry["mode"]:
            observed = actual_mode if actual_mode is not None else f"0{stat.S_IMODE(info.st_mode):o}"
            return f"{rel_path}: mode differs (expected {entry['mode']}, got {observed})"
        hasher = hashlib.sha256()
        while True:
            chunk = os.read(fd, 64 * 1024)
            if not chunk:
                break
            hasher.update(chunk)
    except OSError as error:
        return f"{rel_path}: cannot read file ({error.strerror or error})"
    finally:
        os.close(fd)

    actual_sha256 = hasher.hexdigest()
    if actual_sha256 != entry["sha256"]:
        return (
            f"{rel_path}: bytes differ "
            f"(expected {entry['sha256']}, got {actual_sha256})"
        )
    return None


def verify_working_tree_entries(
    root: Path,
    entries_path: Path,
    provisioner_path: Path,
) -> list[str]:
    entries = load_entries_document(entries_path)
    provisioner_modes = read_provisioner_source_modes(provisioner_path)

    entry_paths = {entry["path"] for entry in entries}
    provisioner_paths = set(provisioner_modes)
    if entry_paths != provisioner_paths:
        missing = sorted(provisioner_paths - entry_paths)
        extra = sorted(entry_paths - provisioner_paths)
        parts: list[str] = []
        if missing:
            parts.append(f"missing from entries file: {', '.join(missing)}")
        if extra:
            parts.append(f"extra in entries file: {', '.join(extra)}")
        return [
            "Manifest path set differs from scripts/provision-age-admission-signer "
            f"({'; '.join(parts)})."
        ]

    mismatches: list[str] = []
    for entry in entries:
        problem = _inspect_working_tree_entry(root, entry)
        if problem is not None:
            mismatches.append(problem)
    return mismatches


def format_record_owed_message(problems: list[str]) -> str:
    details = "\n".join(f"  - {item}" for item in problems)
    return (
        "Working tree differs from "
        "docs/secret-injection/age-admission-reviewed-source-entries.json:\n"
        f"{details}\n"
        "A fresh reviewed-source record is owed; see "
        f'"{PROCEDURE_SECTION}" in docs/secret-injection/PROTON_PASS_AGE_ADMISSION.md.'
    )


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class ReviewedSourceEntriesTests(unittest.TestCase):
    def test_repository_tree_matches_committed_reviewed_source_entries(self) -> None:
        problems = verify_working_tree_entries(ROOT, ENTRIES_FILE, PROVISIONER_SCRIPT)
        if problems:
            self.fail(format_record_owed_message(problems))

    def test_committed_entries_match_provisioner_modes_and_omit_commit(self) -> None:
        document = json.loads(ENTRIES_FILE.read_text(encoding="utf-8"))
        self.assertNotIn("commit", document)
        entries = load_entries_document(ENTRIES_FILE)
        provisioner_modes = read_provisioner_source_modes(PROVISIONER_SCRIPT)
        self.assertEqual(len(entries), 14)
        self.assertEqual(
            {entry["path"]: entry["mode"] for entry in entries},
            provisioner_modes,
        )
        self.assertNotIn("scripts/check-age-admission-pass-cli", provisioner_modes)

    def test_procedure_doc_binds_rule_entries_and_pass_cli_check(self) -> None:
        text = PROCEDURE_DOC.read_text(encoding="utf-8")
        check_module = load_check_pass_cli_module()
        heading = f"## {PROCEDURE_SECTION}"
        self.assertIn(heading, text)
        section_start = text.index(heading)
        next_heading = text.find("\n## ", section_start + len(heading))
        bind_section = text[section_start:] if next_heading == -1 else text[section_start:next_heading]
        self.assertIn("docs/secret-injection/age-admission-reviewed-source-entries.json", bind_section)
        self.assertIn("docs/secret-injection/age-admission-qualified-pass-cli.json", bind_section)
        self.assertIn("## Reviewed source for routine owner admission", bind_section)
        self.assertIn("repos/nisavid/dotfiles/commits/$last_manifest_commit/pulls", bind_section)
        lookup_blocks = re.findall(r"```zsh\n(.*?)\n```", bind_section, flags=re.DOTALL)
        matching_blocks = [block for block in lookup_blocks if "last_manifest_commit=" in block]
        self.assertEqual(len(matching_blocks), 1, "Bind section must have one lookup zsh block")
        lookup_block = matching_blocks[0]
        self.assertIn(
            "origin/main:docs/secret-injection/age-admission-reviewed-source-entries.json",
            lookup_block,
        )
        self.assertIn(
            'git log -n 1 --format=%H origin/main -- "${manifest_paths[@]}"',
            lookup_block,
        )
        self.assertNotRegex(
            lookup_block,
            r"jq[^\n]*docs/secret-injection/age-admission-reviewed-source-entries\.json",
        )
        record_urls = [
            url
            for url in re.findall(r"\[[^\]]+\]\(([^)]+)\)", bind_section)
            if check_module.COMMENT_URL_RE.fullmatch(url) is not None
        ]
        self.assertTrue(
            record_urls,
            "Bind section must link a dotfiles PR/issue comment URL matching the record URL format",
        )
        self.assertIn('python3 -I -B -S \\\n  "$TRUSTED_MAIN_CHECKOUT/scripts/check-age-admission-pass-cli"', text)
        self.assertNotIn("--data", text)

    def _build_synthetic_tree(
        self,
        root: Path,
        *,
        file_mode_644: int = 0o644,
        file_mode_755: int = 0o755,
    ) -> tuple[Path, Path]:
        files = {
            "a/nonexec.py": (b"print('ok')\n", "100644", file_mode_644),
            "b/exec-tool": (b"#!/bin/sh\nexit 0\n", "100755", file_mode_755),
        }
        entries = []
        source_modes: dict[str, str] = {}
        for rel_path, (content, git_mode, fs_mode) in sorted(files.items()):
            target = root / rel_path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
            target.chmod(fs_mode)
            entries.append(
                {
                    "mode": git_mode,
                    "path": rel_path,
                    "sha256": hashlib.sha256(content).hexdigest(),
                }
            )
            source_modes[rel_path] = git_mode

        entries_path = root / "entries.json"
        entries_path.write_text(
            json.dumps({"entries": entries, "schema": ENTRIES_SCHEMA}, indent=2, sort_keys=True)
            + "\n",
            encoding="utf-8",
        )
        provisioner_path = root / "provisioner.py"
        provisioner_path.write_text(
            f"SOURCE_MODES = {source_modes!r}\n",
            encoding="utf-8",
        )
        return entries_path, provisioner_path

    def test_synthetic_tree_accepts_ordinary_and_umask_modes(self) -> None:
        for mode_644, mode_755 in ((0o644, 0o755), (0o664, 0o775), (0o600, 0o700)):
            with self.subTest(mode_644=oct(mode_644), mode_755=oct(mode_755)):
                with tempfile.TemporaryDirectory() as directory:
                    root = Path(directory)
                    entries_path, provisioner_path = self._build_synthetic_tree(
                        root, file_mode_644=mode_644, file_mode_755=mode_755
                    )
                    self.assertEqual(
                        verify_working_tree_entries(root, entries_path, provisioner_path),
                        [],
                    )

    def test_synthetic_tree_failures_report_fresh_record_owed(self) -> None:
        def mutate_bytes(root: Path) -> None:
            target = root / "a/nonexec.py"
            target.write_bytes(target.read_bytes() + b" ")

        def mutate_644_to_755(root: Path) -> None:
            (root / "a/nonexec.py").chmod(0o755)

        def mutate_755_to_644(root: Path) -> None:
            (root / "b/exec-tool").chmod(0o644)

        def mutate_group_exec_only(root: Path) -> None:
            (root / "a/nonexec.py").chmod(0o655)

        def mutate_missing(root: Path) -> None:
            (root / "a/nonexec.py").unlink()

        def mutate_symlink(root: Path) -> None:
            target = root / "a/nonexec.py"
            real = root / "elsewhere.py"
            real.write_bytes(target.read_bytes())
            real.chmod(0o644)
            target.unlink()
            target.symlink_to(real)

        def mutate_parent_symlink(root: Path) -> None:
            real_dir = root / "real_a"
            shutil.move(str(root / "a"), str(real_dir))
            (root / "a").symlink_to(real_dir)

        def mutate_directory(root: Path) -> None:
            target = root / "a/nonexec.py"
            target.unlink()
            target.mkdir()

        cases = [
            ("changed-byte", mutate_bytes, "bytes differ"),
            ("mode-644-to-755", mutate_644_to_755, "mode differs"),
            ("mode-755-to-644", mutate_755_to_644, "mode differs"),
            ("mode-group-exec-only", mutate_group_exec_only, "mode differs"),
            ("missing-file", mutate_missing, "missing file"),
            ("symlink-file", mutate_symlink, "symlink is not allowed"),
            ("symlink-parent", mutate_parent_symlink, "symlink is not allowed"),
            ("directory-entry", mutate_directory, "not a regular file"),
        ]
        for name, mutate, expected_reason in cases:
            with self.subTest(name):
                with tempfile.TemporaryDirectory() as directory:
                    root = Path(directory)
                    entries_path, provisioner_path = self._build_synthetic_tree(root)
                    mutate(root)
                    problems = verify_working_tree_entries(root, entries_path, provisioner_path)
                    self.assertTrue(problems)
                    message = format_record_owed_message(problems)
                    self.assertIn(expected_reason, message)
                    self.assertIn("fresh reviewed-source record is owed", message)
                    self.assertIn(PROCEDURE_SECTION, message)
                    self.assertIn("docs/secret-injection/PROTON_PASS_AGE_ADMISSION.md", message)

    def test_path_set_mismatch_with_provisioner_fails(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            entries_path, provisioner_path = self._build_synthetic_tree(root)
            provisioner_path.write_text(
                "SOURCE_MODES = {'a/nonexec.py': '100644', 'b/exec-tool': '100755', 'c/new': '100644'}\n",
                encoding="utf-8",
            )
            problems = verify_working_tree_entries(root, entries_path, provisioner_path)
            self.assertEqual(len(problems), 1)
            self.assertIn("c/new", problems[0])
            self.assertIn("scripts/provision-age-admission-signer", problems[0])

    def test_entries_file_with_commit_key_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            entries_path, _ = self._build_synthetic_tree(root)
            document = json.loads(entries_path.read_text(encoding="utf-8"))
            document["commit"] = "0" * 40
            entries_path.write_text(json.dumps(document), encoding="utf-8")
            with self.assertRaises(ValueError):
                load_entries_document(entries_path)


class QualifiedPassCliCheckTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory(prefix="age-admission-pass-cli.")
        self.addCleanup(directory.cleanup)
        self.scratch = Path(directory.name).resolve(strict=True)
        self.bin_dir = self.scratch / "bin"
        self.bin_dir.mkdir()
        self.real_dir = self.scratch / "real"
        self.real_dir.mkdir()
        self.calls_file = self.scratch / "calls.jsonl"
        self.data_file = self.scratch / "qualified-pass-cli.json"

    def _write_fake_pass_cli(
        self,
        *,
        stdout: str = FAKE_VERSION,
        stderr: str = "",
        exit_code: int = 0,
        sleep_seconds: float = 0.0,
        symlink_hops: int = 0,
        extra_comment: str = "",
        forbid_env: tuple[str, ...] = (),
    ) -> Path:
        body = (
            f"#!{sys.executable}\n"
            "import json, os, sys, time\n"
            f"# {extra_comment}\n"
            "pid_path = os.environ.get('FAKE_PASS_CLI_PID_FILE')\n"
            "if pid_path:\n"
            "    tmp_path = pid_path + '.tmp'\n"
            "    with open(tmp_path, 'w', encoding='utf-8') as handle:\n"
            "        handle.write(f'{os.getpid()}\\n')\n"
            "    os.replace(tmp_path, pid_path)\n"
            "calls_path = os.environ.get('FAKE_PASS_CLI_CALLS')\n"
            "if calls_path:\n"
            "    with open(calls_path, 'a', encoding='utf-8') as handle:\n"
            "        handle.write(json.dumps(sys.argv[1:]) + '\\n')\n"
            f"for forbidden in {forbid_env!r}:\n"
            "    if forbidden in os.environ:\n"
            "        sys.stderr.write(f'unexpected env var: {forbidden}\\n')\n"
            "        raise SystemExit(91)\n"
            f"if {sleep_seconds!r} > 0:\n"
            f"    time.sleep({sleep_seconds!r})\n"
            f"sys.stdout.write({stdout!r})\n"
            f"sys.stderr.write({stderr!r})\n"
            f"raise SystemExit({exit_code!r})\n"
        )
        real_exe = self.real_dir / "pass-cli-target"
        real_exe.write_text(body, encoding="utf-8")
        real_exe.chmod(0o755)

        entry = self.bin_dir / "pass-cli"
        if entry.exists() or entry.is_symlink():
            entry.unlink()
        if symlink_hops <= 0:
            shutil.copy2(real_exe, entry)
            return entry

        target = real_exe
        for hop in range(symlink_hops - 1):
            hop_link = self.real_dir / f"link-{hop}"
            if hop_link.exists() or hop_link.is_symlink():
                hop_link.unlink()
            hop_link.symlink_to(target)
            target = hop_link
        entry.symlink_to(target)
        return real_exe

    def _write_data(
        self,
        *,
        sha256: str,
        version_stdout: str = FAKE_VERSION,
        date: str = FAKE_DATE,
        qualification_url: str = FAKE_URL,
        schema: str = QUALIFIED_CLI_SCHEMA,
        extra_top: dict[str, Any] | None = None,
    ) -> Path:
        doc: dict[str, Any] = {
            "routine": {
                "date": date,
                "executable_sha256": sha256,
                "qualification_url": qualification_url,
                "version_stdout": version_stdout,
            },
            "schema": schema,
        }
        if extra_top:
            doc.update(extra_top)
        self.data_file.write_text(
            json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        return self.data_file

    def _run_check(
        self,
        *extra_args: str,
        path_env: str | None = None,
        script_path: Path = CHECK_PASS_CLI_SCRIPT,
        use_default_data: bool = False,
        cwd: Path | None = None,
        extra_env: dict[str, str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        env = {
            "PATH": os.fspath(self.bin_dir) if path_env is None else path_env,
            "FAKE_PASS_CLI_CALLS": os.fspath(self.calls_file),
            "LC_ALL": "C",
        }
        if extra_env:
            env.update(extra_env)
        cmd = [sys.executable, "-I", "-B", "-S", os.fspath(script_path)]
        if not use_default_data:
            cmd.extend(["--data", os.fspath(self.data_file)])
        cmd.extend(extra_args)
        return subprocess.run(
            cmd,
            env=env,
            cwd=cwd or self.scratch,
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )

    def _calls(self) -> list[list[str]]:
        if not self.calls_file.exists():
            return []
        return [
            json.loads(line)
            for line in self.calls_file.read_text(encoding="utf-8").splitlines()
        ]

    @staticmethod
    def _kill_pid_if_alive(pid: int) -> None:
        if pid <= 0:
            return
        for kill_fn in (os.killpg, os.kill):
            try:
                kill_fn(pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass

    def test_committed_qualified_data_file_shape(self) -> None:
        self.assertTrue(os.access(CHECK_PASS_CLI_SCRIPT, os.X_OK))
        check_module = load_check_pass_cli_module()
        self.assertEqual(check_module.DEFAULT_DATA_PATH, QUALIFIED_CLI_FILE.resolve())
        record = check_module.load_routine_record(QUALIFIED_CLI_FILE)
        self.assertEqual(
            set(record),
            {"date", "executable_sha256", "qualification_url", "version_stdout"},
        )
        self.assertTrue(record["version_stdout"].strip())

    def test_loader_accepts_valid_changed_data_and_rejects_malformed(self) -> None:
        check_module = load_check_pass_cli_module()
        changed_path = self.scratch / "changed-qualified-pass-cli.json"
        changed_record = {
            "date": "2027-02-03",
            "executable_sha256": "b" * 64,
            "qualification_url": "https://github.com/nisavid/dotfiles/pull/1234#issuecomment-987654",
            "version_stdout": "Proton Pass CLI 3.0.0 (1234abc)\n",
        }
        changed_path.write_text(
            json.dumps(
                {"routine": changed_record, "schema": QUALIFIED_CLI_SCHEMA},
                indent=2,
                sort_keys=True,
            )
            + "\n",
            encoding="utf-8",
        )
        self.assertEqual(check_module.load_routine_record(changed_path), changed_record)

        malformed_payloads = [
            "{",
            "[" * 60_000,
            "1" * 6_000,
            json.dumps(
                {
                    "extra": True,
                    "routine": changed_record,
                    "schema": QUALIFIED_CLI_SCHEMA,
                }
            ),
            json.dumps(
                {
                    "routine": {**changed_record, "date": "2027-13-01"},
                    "schema": QUALIFIED_CLI_SCHEMA,
                }
            ),
            json.dumps(
                {
                    "routine": {**changed_record, "executable_sha256": "B" * 64},
                    "schema": QUALIFIED_CLI_SCHEMA,
                }
            ),
            json.dumps(
                {
                    "routine": {**changed_record, "qualification_url": "https://github.com/nisavid/dotfiles/pull/1234"},
                    "schema": QUALIFIED_CLI_SCHEMA,
                }
            ),
            json.dumps(
                {
                    "routine": {**changed_record, "version_stdout": "\n"},
                    "schema": QUALIFIED_CLI_SCHEMA,
                }
            ),
        ]
        for idx, payload in enumerate(malformed_payloads):
            with self.subTest(case=idx):
                bad_path = self.scratch / f"loader-bad-{idx}.json"
                bad_path.write_text(payload, encoding="utf-8")
                with self.assertRaises(check_module.CheckError):
                    check_module.load_routine_record(bad_path)

    def test_matching_pass_cli_through_symlinks_succeeds_and_only_runs_version(self) -> None:
        real_exe = self._write_fake_pass_cli(symlink_hops=2)
        self._write_data(sha256=sha256_file(real_exe))

        result = self._run_check()

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        self.assertIn(FAKE_DATE, result.stdout)
        self.assertIn(FAKE_URL, result.stdout)
        self.assertEqual(self._calls(), [["--version"]])

    def test_running_from_trusted_checkout_leaves_checkout_clean(self) -> None:
        checkout = self.scratch / "trusted-base"
        (checkout / "scripts").mkdir(parents=True)
        (checkout / "docs/secret-injection").mkdir(parents=True)
        copied_script = checkout / "scripts/check-age-admission-pass-cli"
        shutil.copy2(CHECK_PASS_CLI_SCRIPT, copied_script)
        real_exe = self._write_fake_pass_cli(symlink_hops=1)
        data_copy = checkout / "docs/secret-injection/age-admission-qualified-pass-cli.json"
        data_copy.write_text(
            json.dumps(
                {
                    "routine": {
                        "date": FAKE_DATE,
                        "executable_sha256": sha256_file(real_exe),
                        "qualification_url": FAKE_URL,
                        "version_stdout": FAKE_VERSION,
                    },
                    "schema": QUALIFIED_CLI_SCHEMA,
                },
                indent=2,
                sort_keys=True,
            )
            + "\n",
            encoding="utf-8",
        )
        before = sorted(p.relative_to(checkout) for p in checkout.rglob("*"))

        result = self._run_check(
            script_path=copied_script,
            use_default_data=True,
            cwd=self.scratch,
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        after = sorted(p.relative_to(checkout) for p in checkout.rglob("*"))
        self.assertEqual(before, after)
        self.assertEqual(list(checkout.rglob("__pycache__")), [])

    def test_sha256_mismatch_blocks_and_reports_difference(self) -> None:
        real_exe = self._write_fake_pass_cli()
        self._write_data(sha256="0" * 64)

        result = self._run_check()

        self.assertEqual(result.returncode, 1)
        self.assertIn("routine signing is blocked until a new live qualification", result.stderr)
        self.assertIn(
            "docs/secret-injection/age-admission-qualified-pass-cli.json is updated on main",
            result.stderr,
        )
        self.assertNotIn("--data", result.stderr)
        self.assertIn("executable SHA-256 differed", result.stderr)
        self.assertIn(sha256_file(real_exe), result.stderr)
        self.assertEqual(self._calls(), [["--version"]])

    def test_version_output_mismatch_blocks_and_reports_difference(self) -> None:
        stripped = FAKE_VERSION.rstrip("\n")
        for bad_output in (
            "Proton Pass CLI 9.10.0 (1111111)\n",
            stripped,
            stripped + "\r\n",
        ):
            with self.subTest(bad_output=bad_output):
                if self.calls_file.exists():
                    self.calls_file.unlink()
                real_exe = self._write_fake_pass_cli(stdout=bad_output)
                self._write_data(sha256=sha256_file(real_exe))

                result = self._run_check()

                self.assertEqual(result.returncode, 1)
                self.assertIn(
                    "routine signing is blocked until a new live qualification",
                    result.stderr,
                )
                self.assertIn(
                    "docs/secret-injection/age-admission-qualified-pass-cli.json is updated on main",
                    result.stderr,
                )
                self.assertNotIn("--data", result.stderr)
                self.assertIn("pass-cli --version output differed", result.stderr)
                self.assertEqual(self._calls(), [["--version"]])

    def test_both_sha256_and_version_differ_reports_both(self) -> None:
        self._write_fake_pass_cli(stdout="Proton Pass CLI 2.9.0 (deadbee)\n")
        self._write_data(sha256="a" * 64)

        result = self._run_check()

        self.assertEqual(result.returncode, 1)
        self.assertIn("executable SHA-256 differed", result.stderr)
        self.assertIn("pass-cli --version output differed", result.stderr)

    def test_version_nonzero_exit_or_stderr_blocks(self) -> None:
        for exit_code, stderr, expected in (
            (1, "", "exited with status 1"),
            (0, "warning\n", "unexpected stderr"),
        ):
            with self.subTest(exit_code=exit_code, stderr=stderr):
                real_exe = self._write_fake_pass_cli(exit_code=exit_code, stderr=stderr)
                self._write_data(sha256=sha256_file(real_exe))

                result = self._run_check()

                self.assertEqual(result.returncode, 1)
                self.assertIn("routine signing is blocked", result.stderr)
                self.assertIn(expected, result.stderr)

    def test_missing_client_and_dangling_symlink_block(self) -> None:
        self._write_data(sha256="0" * 64)
        empty_bin = self.scratch / "empty-bin"
        empty_bin.mkdir()

        missing = self._run_check(path_env=os.fspath(empty_bin))
        self.assertNotEqual(missing.returncode, 0)
        self.assertIn("routine signing is blocked", missing.stderr)
        self.assertIn("not found on PATH", missing.stderr)

        dangling = empty_bin / "pass-cli"
        dangling.symlink_to(self.scratch / "does-not-exist")
        dangling_res = self._run_check(path_env=os.fspath(empty_bin))
        self.assertNotEqual(dangling_res.returncode, 0)
        self.assertIn("routine signing is blocked", dangling_res.stderr)

    def test_unreadable_or_invalid_data_file_blocks_before_running_client(self) -> None:
        self._write_fake_pass_cli()

        # Missing data file
        missing_path = self.scratch / "missing.json"
        res = self._run_check("--data", os.fspath(missing_path))
        self.assertEqual(res.returncode, 2)
        self.assertIn("routine signing is blocked", res.stderr)
        self.assertNotIn("Traceback", res.stderr)
        self.assertEqual(self._calls(), [])

        # Malformed or schema-invalid data files
        bad_payloads = [
            "{",
            "[" * 60_000,
            "1" * 6_000,
            '{"schema": "age-admission-qualified-pass-cli/v1", "schema": "age-admission-qualified-pass-cli/v1"}',
            '{"routine": NaN, "schema": "age-admission-qualified-pass-cli/v1"}',
            json.dumps({"routine": {}, "schema": QUALIFIED_CLI_SCHEMA}),
            json.dumps(
                {
                    "routine": {
                        "date": "2026-02-30",
                        "executable_sha256": "0" * 64,
                        "qualification_url": FAKE_URL,
                        "version_stdout": FAKE_VERSION,
                    },
                    "schema": QUALIFIED_CLI_SCHEMA,
                }
            ),
            json.dumps(
                {
                    "routine": {
                        "date": FAKE_DATE,
                        "executable_sha256": "not-hex",
                        "qualification_url": FAKE_URL,
                        "version_stdout": FAKE_VERSION,
                    },
                    "schema": QUALIFIED_CLI_SCHEMA,
                }
            ),
            json.dumps(
                {
                    "routine": {
                        "date": FAKE_DATE,
                        "executable_sha256": "0" * 64,
                        "qualification_url": "https://example.invalid/not-dotfiles",
                        "version_stdout": FAKE_VERSION,
                    },
                    "schema": QUALIFIED_CLI_SCHEMA,
                }
            ),
            json.dumps(
                {
                    "routine": {
                        "date": FAKE_DATE,
                        "executable_sha256": "0" * 64,
                        "qualification_url": FAKE_URL,
                        "version_stdout": "no trailing newline",
                    },
                    "schema": QUALIFIED_CLI_SCHEMA,
                }
            ),
        ]
        for idx, payload in enumerate(bad_payloads):
            with self.subTest(case=idx):
                bad_file = self.scratch / f"bad-{idx}.json"
                bad_file.write_text(payload, encoding="utf-8")
                res = self._run_check("--data", os.fspath(bad_file))
                self.assertEqual(res.returncode, 2)
                self.assertIn("routine signing is blocked", res.stderr)
                self.assertNotIn("Traceback", res.stderr)
                self.assertEqual(self._calls(), [])

    def test_timeout_blocks_and_retires_child(self) -> None:
        pid_file = self.scratch / "child.pid"
        real_exe = self._write_fake_pass_cli(sleep_seconds=30.0)
        self._write_data(sha256=sha256_file(real_exe))

        result = self._run_check(
            "--timeout",
            "3",
            extra_env={"FAKE_PASS_CLI_PID_FILE": os.fspath(pid_file)},
        )

        self.assertEqual(result.returncode, 2)
        self.assertIn("routine signing is blocked", result.stderr)
        self.assertIn("timed out", result.stderr)
        self.assertTrue(
            pid_file.exists(),
            "stand-in did not record its PID before timing out",
        )
        pid = int(pid_file.read_text(encoding="utf-8").strip())
        self.assertGreater(pid, 0)
        self.addCleanup(self._kill_pid_if_alive, pid)
        with self.assertRaises(ProcessLookupError):
            os.kill(pid, 0)

    def test_strips_personal_access_token_from_child_environment(self) -> None:
        token_var = "PROTON_PASS_PERSONAL_ACCESS" + "_TOKEN"
        real_exe = self._write_fake_pass_cli(forbid_env=(token_var,))
        self._write_data(sha256=sha256_file(real_exe))

        for dummy_value in ("dummy-personal-access-token", ""):
            with self.subTest(dummy_value=dummy_value):
                if self.calls_file.exists():
                    self.calls_file.unlink()
                result = self._run_check(extra_env={token_var: dummy_value})

                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stderr, "")
                self.assertEqual(self._calls(), [["--version"]])


if __name__ == "__main__":
    unittest.main()
