from __future__ import annotations

import base64
import json
import os
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import unittest
from collections.abc import Callable
from pathlib import Path

# Import the harness modules, not their TestCase classes, so this module does
# not rerun their tests.
from tests import test_age_admission_provisioning as provisioning
from tests import test_age_admission_recovery_preimage as recovery_preimage

ROOT = Path(__file__).resolve().parents[1]
RUNBOOK = ROOT / "docs/secret-injection/PROTON_PASS_AGE_ADMISSION.md"
BIND_SECTION = "## Bind the procedure to reviewed source"
ENTRY_SECTION = "## Entry conditions for routine signing"
CREATE_SECTION = "## Create a receipt"
PREPARE_PHASE_SECTION = "### Prepare the bounded external phase"
RETRIEVE_SECTION = "### Retrieve, validate, and sign"
QUALIFY_SECTION = "## Qualify provider behavior and provision the signer"
RECOVER_SECTION = "## Recover trust when the current private signer is lost"
STAGE_COLLECTOR_SECTION = "### Stage the reviewed recovery collector"
REVALIDATE_SECTION = "### Revalidate the administrative preimage"
APPLY_SECTION = "### Apply one exception, merge, and restore"
ADAPTER_SOURCE = "home/private_dot_local/bin/executable_proton-pass-age-admission"
ENTRIES_SOURCE = "docs/secret-injection/age-admission-reviewed-source-entries.json"
PROVISIONER_SOURCE = "scripts/provision-age-admission-signer"
COLLECTOR_SOURCE = "scripts/prepare-age-admission-recovery-preimage"
SIGNERS_PATH = ".github/age-admission/allowed_signers"
SIGNERS_PREFIX = b'repository-owner namespaces="nisavid/dotfiles/age-admission/v1" '
DISPOSITION_REJECTED = b"production ready-for-recovery disposition is invalid\n"
BLOCK_COMPLETE = b"procedure block complete\n"
STAGING_TOOLS = ("awk", "chmod", "git", "mkdir", "mv", "stat")
HANDOFF_TOOLS = ("awk", "git", "ssh-keygen", "stat")
LOOKUP_TOOLS = ("git", "jq")
COMMIT_IDENTITY = (
    "-c",
    "user.name=Synthetic Procedure",
    "-c",
    "user.email=fixture@example.invalid",
    "-c",
    "commit.gpgsign=false",
)
ManifestOverrides = dict[str, dict[str, str]]

canonical_json = provisioning.canonical_json
run_git = provisioning.run_git
sha256 = provisioning.sha256


def runbook_zsh_block(section: str, end: str, anchor: str) -> str:
    lines = RUNBOOK.read_text(encoding="utf-8").splitlines()
    start = lines.index(section)
    stop = lines.index(end, start + 1)
    blocks: list[str] = []
    index = start + 1
    while index < stop:
        stripped = lines[index].lstrip(" ")
        indent = lines[index][: len(lines[index]) - len(stripped)]
        if stripped != "```zsh":
            index += 1
            continue
        close = lines.index(indent + "```", index + 1, stop)
        body = [
            line[len(indent) :] if line.startswith(indent) else line
            for line in lines[index + 1 : close]
        ]
        blocks.append("\n".join(body) + "\n")
        index = close + 1
    matches = [block for block in blocks if anchor in block]
    if len(matches) != 1:
        raise AssertionError(f"expected one runbook zsh block with {anchor!r}")
    return matches[0]


def provisioner_staging_script() -> str:
    run_commands = runbook_zsh_block(
        QUALIFY_SECTION, RECOVER_SECTION, f"{PROVISIONER_SOURCE} start"
    )
    start_command = run_commands.split("\n\n", 1)[0]
    if start_command.count("REQUEST.json") != 1 or start_command.count("NEW_DIR") != 1:
        raise AssertionError("the provisioner start command changed shape")
    start_command = start_command.replace(
        "REQUEST.json", '"$PROVISIONING_REQUEST"'
    ).replace("NEW_DIR", '"$PROVISIONING_STATE_DIRECTORY"')
    # The runbook issues the start command from the staging root.
    return (
        runbook_zsh_block(
            QUALIFY_SECTION, RECOVER_SECTION, ': "${PROVISIONING_STAGING_ROOT:?'
        )
        + 'cd -- "$PROVISIONING_STAGING_ROOT"\n'
        + start_command
        + "\n"
    )


def collector_staging_script() -> str:
    return runbook_zsh_block(
        STAGE_COLLECTOR_SECTION,
        REVALIDATE_SECTION,
        ': "${RECOVERY_COLLECTOR_STAGING:?',
    ) + runbook_zsh_block(
        REVALIDATE_SECTION, APPLY_SECTION, ': "${RECOVERY_PREIMAGE_COLLECTOR:?'
    )


def signers_handoff_script() -> str:
    return runbook_zsh_block(
        RECOVER_SECTION, STAGE_COLLECTOR_SECTION, ': "${PROVISIONING_STATE_DIR:?'
    )


def ed25519_public_key(first_byte: int) -> bytes:
    algorithm = b"ssh-ed25519"
    key = bytes((first_byte + offset) % 256 for offset in range(32))
    blob = (
        struct.pack(">I", len(algorithm))
        + algorithm
        + struct.pack(">I", len(key))
        + key
    )
    return b"ssh-ed25519 " + base64.b64encode(blob) + b" issue286-age-admission\n"


def allowed_signers_record(public_key: bytes) -> bytes:
    key_type, key_blob = public_key.split(b" ")[:2]
    return SIGNERS_PREFIX + key_type + b" " + key_blob + b"\n"


def rewrite_committed_checks(state_directory: Path, **checks: bool) -> None:
    """Change marker checks and re-derive every digest that binds them."""
    state_path = state_directory / "state.json"
    marker_path = state_directory / "ready-for-recovery.json"
    record_path = state_directory / "terminal-commit.json"
    state = json.loads(state_path.read_bytes())
    marker = json.loads(marker_path.read_bytes())
    record = json.loads(record_path.read_bytes())
    state["checks"].update(checks)
    marker["checks"] = state["checks"]
    marker_bytes = canonical_json(marker)
    plan = state["terminal_plan"]
    plan["marker"]["sha256"] = sha256(marker_bytes)
    record["marker"] = plan["marker"]
    record_bytes = canonical_json(record)
    plan["commit_record"]["sha256"] = sha256(record_bytes)
    marker_path.write_bytes(marker_bytes)
    record_path.write_bytes(record_bytes)
    state_path.write_bytes(canonical_json(state))


class ReviewedSource:
    """A disposable reviewed object database and its source manifest."""

    def __init__(
        self,
        root: Path,
        blobs: dict[str, bytes],
        modes: dict[str, str] | None = None,
    ) -> None:
        root.mkdir(mode=0o700)
        self.repository = root / "reviewed-source"
        self.repository.mkdir(mode=0o700)
        self.manifest = root / "reviewed-source-manifest.json"
        self.blobs = {
            relative: blobs.get(
                relative, provisioning.ProvisioningInputs.peer_stub(relative)
            )
            for relative in provisioning.SOURCE_MODES
        }
        requested = {**provisioning.SOURCE_MODES, **(modes or {})}
        run_git(self.repository, "init", "--quiet")
        for relative, data in self.blobs.items():
            destination = self.repository / relative
            destination.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            destination.write_bytes(data)
        run_git(self.repository, "add", "--all")
        for flag, executable in (("+x", True), ("-x", False)):
            selected = [
                relative
                for relative, mode in requested.items()
                if (mode == "100755") is executable
            ]
            run_git(self.repository, "update-index", f"--chmod={flag}", "--", *selected)
        run_git(
            self.repository,
            *COMMIT_IDENTITY,
            "commit",
            "--quiet",
            "-m",
            "synthetic reviewed source",
        )
        self.commit = (
            run_git(self.repository, "rev-parse", "HEAD").stdout.decode().strip()
        )
        tree_modes: dict[str, str] = {}
        listing = run_git(self.repository, "ls-tree", "-r", self.commit).stdout
        for line in listing.decode("ascii").splitlines():
            metadata, relative = line.split("\t", 1)
            tree_modes[relative] = metadata.split(" ", 1)[0]
        self.entries = [
            {
                "mode": tree_modes[relative],
                "path": relative,
                "sha256": sha256(self.blobs[relative]),
            }
            for relative in sorted(self.blobs)
        ]

    def manifest_bytes(self, overrides: ManifestOverrides | None = None) -> bytes:
        changes = overrides or {}
        return canonical_json(
            {
                "commit": self.commit,
                "entries": [
                    {**entry, **changes.get(str(entry["path"]), {})}
                    for entry in self.entries
                ],
                "schema": "issue286-reviewed-source-manifest/v1",
            }
        )

    def write_manifest(self, overrides: ManifestOverrides | None = None) -> str:
        data = self.manifest_bytes(overrides)
        self.manifest.write_bytes(data)
        self.manifest.chmod(0o600)
        return sha256(data)


class RecoveryCandidate:
    """A disposable recovery checkout whose commits vary only the signer file."""

    def __init__(self, path: Path) -> None:
        path.mkdir(mode=0o700)
        self.path = path
        run_git(path, "init", "--quiet")

    def commit(self, content: bytes, mode: str = "100644") -> str:
        target = self.path / SIGNERS_PATH
        target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        target.write_bytes(content)
        run_git(self.path, "add", "--", SIGNERS_PATH)
        flag = "+x" if mode == "100755" else "-x"
        run_git(self.path, "update-index", f"--chmod={flag}", "--", SIGNERS_PATH)
        run_git(
            self.path,
            *COMMIT_IDENTITY,
            "commit",
            "--quiet",
            "--allow-empty",
            "-m",
            "recovery candidate",
        )
        return run_git(self.path, "rev-parse", "HEAD").stdout.decode().strip()


class AgeAdmissionProcedureTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory(prefix="age-admission-procedure.")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve(strict=True)
        self.root.chmod(0o700)
        zsh = shutil.which("zsh")
        if zsh is None:
            self.fail("required tool is unavailable: zsh")
        self.zsh = Path(zsh).resolve(strict=True)

    def install_tools(self, name: str, commands: tuple[str, ...]) -> Path:
        directory = self.root / name
        directory.mkdir(mode=0o700)
        for command in commands:
            located = shutil.which(command)
            if located is None:
                self.fail(f"required tool is unavailable: {command}")
            (directory / command).symlink_to(Path(located).resolve(strict=True))
        for command in ("shasum", "sha256sum"):
            located = shutil.which(command)
            if located is not None:
                (directory / command).symlink_to(Path(located).resolve(strict=True))
                break
        else:
            self.fail("required SHA-256 tool is unavailable")
        (directory / "python3").symlink_to(Path(sys.executable).resolve(strict=True))
        return directory

    def base_environment(self, *search_path: Path) -> dict[str, str]:
        home = self.root / "home"
        home.mkdir(mode=0o700, exist_ok=True)
        return {
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
            "HOME": os.fspath(home),
            "LC_ALL": "C",
            "PATH": os.pathsep.join(os.fspath(directory) for directory in search_path),
        }

    def run_zsh(
        self,
        name: str,
        script: str,
        environment: dict[str, str],
        *,
        cwd: Path | None = None,
    ) -> subprocess.CompletedProcess[bytes]:
        path = self.root / f"{name}.zsh"
        path.write_text(
            script + "print -r -- 'procedure block complete'\n", encoding="utf-8"
        )
        return subprocess.run(
            [os.fspath(self.zsh), "-f", os.fspath(path)],
            capture_output=True,
            check=False,
            cwd=cwd or self.root,
            env=environment,
            timeout=90,
        )

    def recovery_fixture(self) -> recovery_preimage.RecoveryPreimageTests:
        # Reuse the recovery tests' fake GitHub and closed support path.
        fixture = recovery_preimage.RecoveryPreimageTests(
            "test_harness_uses_a_physical_root_and_closed_support_path"
        )
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        return fixture

    def test_staged_provisioner_passes_its_reviewed_self_binding(self) -> None:
        root = self.root / "provisioning"
        root.mkdir(mode=0o700)
        inputs = provisioning.ProvisioningInputs(root)
        staging = root / "provisioning-staging"
        tools = self.install_tools("staging-tools", STAGING_TOOLS)
        environment = inputs.environment()
        environment["PATH"] = os.pathsep.join((environment["PATH"], os.fspath(tools)))
        environment.update(
            {
                "PROVISIONING_REQUEST": os.fspath(inputs.request),
                "PROVISIONING_STAGING_ROOT": os.fspath(staging),
                "PROVISIONING_STATE_DIRECTORY": os.fspath(inputs.state),
                "REVIEWED_SOURCE_COMMIT": inputs.commit,
                "REVIEWED_SOURCE_MANIFEST": os.fspath(inputs.manifest),
                "REVIEWED_SOURCE_MANIFEST_SHA256": sha256(inputs.manifest.read_bytes()),
                "REVIEWED_SOURCE_REPOSITORY": os.fspath(inputs.source),
            }
        )

        result = self.run_zsh(
            "staged-provisioner", provisioner_staging_script(), environment
        )

        self.assertEqual(
            (result.returncode, result.stdout, result.stderr),
            (0, b"qualified-clean\n" + BLOCK_COMPLETE, b""),
        )
        staged = staging / PROVISIONER_SOURCE
        self.assertEqual(os.listdir(staged.parent), [staged.name])
        self.assertEqual(stat.S_IMODE(staged.lstat().st_mode), 0o755)
        self.assertEqual(staged.read_bytes(), provisioning.PROVISIONER.read_bytes())
        state = json.loads((inputs.state / "state.json").read_bytes())
        self.assertEqual(state["outcome"], "qualified-clean")

    def test_staged_collector_runs_under_its_reviewed_manifest_digest(self) -> None:
        fixture = self.recovery_fixture()
        collector = recovery_preimage.COLLECTOR.read_bytes()
        source = ReviewedSource(self.root / "collector", {COLLECTOR_SOURCE: collector})
        manifest_sha256 = source.write_manifest()
        pull = fixture._fixture_value()
        pull["commits"] = [
            {"sha": source.commit},
            {"sha": recovery_preimage.HEAD_COMMIT},
        ]
        fixture.fixture.write_bytes(recovery_preimage._json_bytes(pull))
        staging = self.root / "collector-staging"
        private = self.root / "preimage-private"
        private.mkdir(mode=0o700)
        tools = self.install_tools("staging-tools", STAGING_TOOLS)
        environment = fixture._environment()
        environment.update(
            self.base_environment(fixture.bin, fixture.support_bin, tools)
        )
        environment.update(
            {
                "RECOVERY_BASE": recovery_preimage.BASE_COMMIT,
                "RECOVERY_COLLECTOR_STAGING": os.fspath(staging),
                "RECOVERY_HEAD": recovery_preimage.HEAD_COMMIT,
                "RECOVERY_PR_NUMBER": "286",
                "RECOVERY_PREIMAGE_PRIVATE_PARENT": os.fspath(private),
                "RECOVERY_REVIEWED_SOURCE": source.commit,
                "REVIEWED_SOURCE_MANIFEST": os.fspath(source.manifest),
                "REVIEWED_SOURCE_MANIFEST_SHA256": manifest_sha256,
                "REVIEWED_SOURCE_REPOSITORY": os.fspath(source.repository),
            }
        )

        result = self.run_zsh("staged-collector", collector_staging_script(), environment)

        self.assertEqual(
            (result.returncode, result.stdout, result.stderr),
            (0, BLOCK_COMPLETE, b""),
        )
        staged = staging / Path(COLLECTOR_SOURCE).name
        self.assertEqual(os.listdir(staging), [staged.name])
        self.assertEqual(stat.S_IMODE(staging.lstat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(staged.lstat().st_mode), 0o600)
        ready = json.loads((private / "initial/ready.json").read_bytes())
        self.assertEqual(ready["collector_sha256"], sha256(collector))
        self.assertEqual(ready["binding"]["reviewed_source_commit"], source.commit)
        self.assertEqual(
            ready["binding"]["trusted_reviewers"], recovery_preimage.TRUSTED_REVIEWERS
        )

    def test_unreviewed_staging_input_fails_before_execution(self) -> None:
        reviewed_provisioner = sha256(provisioning.PROVISIONER.read_bytes())
        reviewed_collector = sha256(recovery_preimage.COLLECTOR.read_bytes())
        # Each case: staged path, repository modes, manifest overrides, and the
        # overrides of the manifest whose digest the handoff pins (None: same).
        cases: dict[
            str, tuple[str, dict[str, str], ManifestOverrides, ManifestOverrides | None]
        ] = {
            "provisioner-tampered-blob": (
                PROVISIONER_SOURCE,
                {},
                {PROVISIONER_SOURCE: {"sha256": reviewed_provisioner}},
                None,
            ),
            "collector-tampered-blob": (
                COLLECTOR_SOURCE,
                {},
                {COLLECTOR_SOURCE: {"sha256": reviewed_collector}},
                None,
            ),
            "collector-substituted-manifest": (
                COLLECTOR_SOURCE,
                {},
                {},
                {COLLECTOR_SOURCE: {"sha256": reviewed_collector}},
            ),
            "collector-mode-mismatch": (
                COLLECTOR_SOURCE,
                {COLLECTOR_SOURCE: "100644"},
                {COLLECTOR_SOURCE: {"mode": "100755"}},
                None,
            ),
        }
        tools = self.install_tools("staging-tools", STAGING_TOOLS)
        for name, (target, modes, written, pinned) in cases.items():
            with self.subTest(name):
                case = self.root / name
                marker = case / "unreviewed-bytes-ran"
                unreviewed = (
                    "from pathlib import Path\n"
                    f"Path({os.fspath(marker)!r}).write_bytes(b'ran\\n')\n"
                ).encode("utf-8")
                source = ReviewedSource(case, {target: unreviewed}, modes)
                manifest_sha256 = source.write_manifest(written)
                if pinned is not None:
                    manifest_sha256 = sha256(source.manifest_bytes(pinned))
                staging = case / "staging"
                environment = self.base_environment(tools)
                environment.update(
                    {
                        "REVIEWED_SOURCE_MANIFEST": os.fspath(source.manifest),
                        "REVIEWED_SOURCE_MANIFEST_SHA256": manifest_sha256,
                        "REVIEWED_SOURCE_REPOSITORY": os.fspath(source.repository),
                    }
                )
                if target == PROVISIONER_SOURCE:
                    run_path = staging / PROVISIONER_SOURCE
                    script = provisioner_staging_script()
                    environment.update(
                        {
                            "PROVISIONING_REQUEST": os.fspath(case / "request.json"),
                            "PROVISIONING_STAGING_ROOT": os.fspath(staging),
                            "PROVISIONING_STATE_DIRECTORY": os.fspath(case / "state"),
                            "REVIEWED_SOURCE_COMMIT": source.commit,
                        }
                    )
                else:
                    run_path = staging / Path(COLLECTOR_SOURCE).name
                    script = collector_staging_script()
                    private = case / "private"
                    private.mkdir(mode=0o700)
                    environment.update(
                        {
                            "RECOVERY_BASE": recovery_preimage.BASE_COMMIT,
                            "RECOVERY_COLLECTOR_STAGING": os.fspath(staging),
                            "RECOVERY_HEAD": recovery_preimage.HEAD_COMMIT,
                            "RECOVERY_PR_NUMBER": "286",
                            "RECOVERY_PREIMAGE_PRIVATE_PARENT": os.fspath(private),
                            "RECOVERY_REVIEWED_SOURCE": source.commit,
                        }
                    )

                result = self.run_zsh(name, script, environment)

                self.assertEqual(
                    (result.returncode, result.stdout, result.stderr), (1, b"", b"")
                )
                self.assertFalse(marker.exists())
                self.assertFalse(run_path.exists())

    def test_allowed_signers_handoff_binds_the_committed_production_key(self) -> None:
        root = self.root / "provisioning"
        root.mkdir(mode=0o700)
        inputs = provisioning.ProvisioningInputs(root)
        inputs.request_document["qualification"] = "live-disposable-provider"
        inputs.rewrite_request()
        qualified = inputs.run()
        self.assertEqual(qualified.returncode, 0, qualified.stderr)
        evidence = {
            key: {
                "path": os.fspath(inputs.state / name),
                "sha256": sha256((inputs.state / name).read_bytes()),
            }
            for key, name in (
                ("commit_record", "terminal-commit.json"),
                ("marker", "qualified-clean.json"),
                ("producer_state", "state.json"),
            )
        }
        inputs.state = inputs.private / "production-operation"
        inputs.request = inputs.private / "production-request.json"
        inputs._write_request(
            mode="production", qualification=None, qualified_clean=evidence
        )
        production = inputs.run()
        self.assertEqual(
            (production.returncode, production.stdout, production.stderr),
            (0, b"ready-for-recovery\n", b""),
        )

        public_key = (inputs.state / "private/admission-ed25519.pub").read_bytes()
        replacement_key = ed25519_public_key(0x80)
        record = allowed_signers_record(public_key)
        candidate = RecoveryCandidate(self.root / "recovery-candidate")
        heads = {
            "valid": candidate.commit(record),
            "replacement": candidate.commit(allowed_signers_record(replacement_key)),
            "extra-bytes": candidate.commit(b"# recovery signer\n" + record),
            "executable": candidate.commit(record, "100755"),
        }
        tools = self.install_tools("handoff-tools", HANDOFF_TOOLS)
        copies = self.root / "handoff-states"
        copies.mkdir(mode=0o700)
        public_relative = "private/admission-ed25519.pub"

        def verify(
            name: str,
            head: str,
            signer: bytes,
            mutate: Callable[[Path], None] | None,
        ) -> subprocess.CompletedProcess[bytes]:
            state = copies / name
            shutil.copytree(inputs.state, state, symlinks=True)
            if mutate is not None:
                mutate(state)
            environment = self.base_environment(tools)
            environment.update(
                {
                    "NEW_SIGNER_FINGERPRINT": provisioning.ssh_public_key_fingerprint(
                        signer
                    ),
                    "PROVISIONING_STATE_DIR": os.fspath(state),
                    "RECOVERY_CHECKOUT": os.fspath(candidate.path),
                    "RECOVERY_HEAD": heads[head],
                }
            )
            return self.run_zsh(f"handoff-{name}", signers_handoff_script(), environment)

        def replace_public_key(state: Path) -> None:
            (state / public_relative).write_bytes(replacement_key)

        def loosen_public_key(state: Path) -> None:
            (state / public_relative).chmod(0o644)

        def tamper_marker(state: Path) -> None:
            path = state / "ready-for-recovery.json"
            marker = json.loads(path.read_bytes())
            marker["authority"]["github_mutation_permitted"] = True
            path.write_bytes(canonical_json(marker))

        def fail_primary_readback(state: Path) -> None:
            rewrite_committed_checks(state, primary_readback=False)

        valid = verify("valid", "valid", public_key, None)

        self.assertEqual(
            (valid.returncode, valid.stdout, valid.stderr), (0, BLOCK_COMPLETE, b"")
        )
        # Each case: candidate head, accepted signer, state change, and stderr.
        rejected: dict[
            str, tuple[str, bytes, Callable[[Path], None] | None, bytes]
        ] = {
            "changed-public-key": (
                "replacement",
                replacement_key,
                replace_public_key,
                b"",
            ),
            "public-key-mode": ("valid", public_key, loosen_public_key, b""),
            "candidate-extra-bytes": ("extra-bytes", public_key, None, b""),
            "candidate-executable-mode": ("executable", public_key, None, b""),
            "tampered-marker": (
                "valid",
                public_key,
                tamper_marker,
                DISPOSITION_REJECTED,
            ),
            "false-primary-readback": (
                "valid",
                public_key,
                fail_primary_readback,
                DISPOSITION_REJECTED,
            ),
        }
        for name, (head, signer, mutate, stderr) in rejected.items():
            with self.subTest(name):
                result = verify(name, head, signer, mutate)

                self.assertEqual(
                    (result.returncode, result.stdout, result.stderr), (1, b"", stderr)
                )

    def test_reviewed_source_lookup_reads_origin_main_and_leaves_checkout_clean(
        self,
    ) -> None:
        lookup_block = runbook_zsh_block(
            BIND_SECTION, ENTRY_SECTION, "last_manifest_commit="
        )
        repo = self.root / "lookup-repo"
        repo.mkdir(mode=0o700)
        run_git(repo, "init", "--quiet", "-b", "main")

        def write_and_commit(files: dict[str, bytes | None], message: str) -> str:
            for rel, content in files.items():
                target = repo / rel
                if content is None:
                    if target.exists():
                        target.unlink()
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(content)
            run_git(repo, "add", "--all")
            run_git(repo, *COMMIT_IDENTITY, "commit", "--quiet", "-m", message)
            return run_git(repo, "rev-parse", "HEAD").stdout.decode().strip()

        def entries_json(paths: list[str]) -> bytes:
            return canonical_json(
                {
                    "entries": [
                        {"mode": "100644", "path": p, "sha256": "0" * 64}
                        for p in sorted(paths)
                    ],
                    "schema": "age-admission-reviewed-source-entries/v1",
                }
            )

        write_and_commit(
            {
                ENTRIES_SOURCE: entries_json(["manifest/alpha.txt", "manifest/beta.txt"]),
                "manifest/alpha.txt": b"alpha v1\n",
                "manifest/beta.txt": b"beta v1\n",
                "docs/other.txt": b"other v1\n",
            },
            "initial manifest and non-manifest files",
        )
        expected_manifest_commit = write_and_commit(
            {"manifest/beta.txt": b"beta v2\n"},
            "update manifest path",
        )
        origin_main_commit = write_and_commit(
            {"docs/other.txt": b"other v2\n"},
            "update non-manifest path",
        )
        run_git(repo, "update-ref", "refs/remotes/origin/main", origin_main_commit)

        # Build two branches whose working trees disagree with origin/main's
        # entries file: one points only at docs/other.txt (and drops a manifest
        # path), and one omits the entries file altogether.
        run_git(repo, "checkout", "--quiet", "-b", "stale-entries")
        stale_branch_head = write_and_commit(
            {
                ENTRIES_SOURCE: entries_json(["docs/other.txt"]),
                "manifest/beta.txt": None,
            },
            "stale working-tree entries",
        )
        run_git(repo, "checkout", "--quiet", "-b", "missing-entries", origin_main_commit)
        missing_branch_head = write_and_commit(
            {ENTRIES_SOURCE: None},
            "remove working-tree entries",
        )

        tools = self.install_tools("lookup-tools", LOOKUP_TOOLS)
        fake_bin = self.root / "lookup-fake-bin"
        fake_bin.mkdir(mode=0o700)
        jq_bin = tools / "jq"
        gh_calls = self.root / "gh-calls.log"
        fake_gh = fake_bin / "gh"
        fake_gh.write_text(
            f"#!{sys.executable}\n"
            "import json, subprocess, sys\n"
            f"calls_path = {os.fspath(gh_calls)!r}\n"
            "with open(calls_path, 'a', encoding='utf-8') as handle:\n"
            "    handle.write(json.dumps(sys.argv[1:]) + '\\n')\n"
            "if len(sys.argv) != 5 or sys.argv[1] != 'api' or sys.argv[3] != '--jq':\n"
            "    raise SystemExit(2)\n"
            "endpoint, jq_filter = sys.argv[2], sys.argv[4]\n"
            "prefix = 'repos/nisavid/dotfiles/commits/'\n"
            "suffix = '/pulls'\n"
            "if not (endpoint.startswith(prefix) and endpoint.endswith(suffix)):\n"
            "    raise SystemExit(3)\n"
            "sha = endpoint[len(prefix):-len(suffix)]\n"
            "payload = json.dumps([\n"
            "    {\n"
            "        'number': 584,\n"
            "        'html_url': 'https://github.com/nisavid/dotfiles/pull/584',\n"
            "        'merge_commit_sha': sha,\n"
            "    }\n"
            "]).encode('utf-8')\n"
            f"proc = subprocess.run([{os.fspath(jq_bin)!r}, jq_filter], input=payload, check=False)\n"
            "raise SystemExit(proc.returncode)\n",
            encoding="utf-8",
        )
        fake_gh.chmod(0o755)
        environment = self.base_environment(fake_bin, tools)

        for branch, expected_head in (
            ("stale-entries", stale_branch_head),
            ("missing-entries", missing_branch_head),
        ):
            with self.subTest(branch=branch):
                if gh_calls.exists():
                    gh_calls.unlink()
                run_git(repo, "checkout", "--quiet", branch)
                self.assertEqual(
                    run_git(
                        repo,
                        "status",
                        "--porcelain=v1",
                        "--untracked-files=all",
                        "--ignored=matching",
                    ).stdout,
                    b"",
                )
                result = self.run_zsh(
                    f"lookup-{branch}",
                    "set -euo pipefail\n" + lookup_block,
                    environment,
                    cwd=repo,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stderr, b"")
                self.assertTrue(result.stdout.endswith(BLOCK_COMPLETE))
                parsed = json.loads(
                    result.stdout[: -len(BLOCK_COMPLETE)].decode("utf-8")
                )
                self.assertEqual(
                    parsed,
                    {
                        "number": 584,
                        "html_url": "https://github.com/nisavid/dotfiles/pull/584",
                        "merge_commit_sha": expected_manifest_commit,
                    },
                )
                recorded_calls = [
                    json.loads(line)
                    for line in gh_calls.read_text(encoding="utf-8").splitlines()
                ]
                self.assertEqual(len(recorded_calls), 1)
                self.assertEqual(
                    recorded_calls[0][1],
                    f"repos/nisavid/dotfiles/commits/{expected_manifest_commit}/pulls",
                )
                self.assertEqual(
                    run_git(repo, "rev-parse", "--verify", "HEAD").stdout.decode().strip(),
                    expected_head,
                )
                self.assertEqual(
                    run_git(
                        repo,
                        "status",
                        "--porcelain=v1",
                        "--untracked-files=all",
                        "--ignored=matching",
                    ).stdout,
                    b"",
                )

        # A depth-1 clone of main carries only origin_main_commit as its
        # boundary commit, where git log would blame that unrelated commit for
        # every manifest path. The lookup block must refuse it before calling
        # gh, whether or not set -e is active (including interactive paste).
        shallow_repo = self.root / "lookup-repo-shallow"
        subprocess.run(
            [
                os.fspath(tools / "git"),
                "clone",
                "--quiet",
                "--no-local",
                "--depth",
                "1",
                "--branch",
                "main",
                "--single-branch",
                os.fspath(repo),
                os.fspath(shallow_repo),
            ],
            check=True,
            capture_output=True,
            env=environment,
            timeout=20,
        )
        self.assertEqual(
            run_git(shallow_repo, "rev-parse", "--is-shallow-repository").stdout,
            b"true\n",
        )
        self.assertEqual(
            run_git(shallow_repo, "rev-parse", "--verify", "origin/main")
            .stdout.decode()
            .strip(),
            origin_main_commit,
        )
        self.assertEqual(
            run_git(
                shallow_repo,
                "log",
                "-n",
                "1",
                "--format=%H",
                "origin/main",
                "--",
                "manifest/alpha.txt",
                "manifest/beta.txt",
            )
            .stdout.decode()
            .strip(),
            origin_main_commit,
        )
        self.assertNotEqual(origin_main_commit, expected_manifest_commit)

        for mode, prefix in (
            ("errexit", "set -euo pipefail\n"),
            ("no-errexit", ""),
        ):
            with self.subTest(shallow=mode):
                if gh_calls.exists():
                    gh_calls.unlink()
                result = self.run_zsh(
                    f"lookup-shallow-{mode}",
                    prefix + lookup_block,
                    environment,
                    cwd=shallow_repo,
                )
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, b"")
                self.assertIn(b"shallow", result.stderr.lower())
                self.assertFalse(gh_calls.exists())
                self.assertEqual(
                    run_git(shallow_repo, "rev-parse", "--verify", "HEAD")
                    .stdout.decode()
                    .strip(),
                    origin_main_commit,
                )
                self.assertEqual(
                    run_git(
                        shallow_repo,
                        "status",
                        "--porcelain=v1",
                        "--untracked-files=all",
                        "--ignored=matching",
                    ).stdout,
                    b"",
                )

        with self.subTest(shallow="interactive-no-errexit"):
            if gh_calls.exists():
                gh_calls.unlink()
            interactive = subprocess.run(
                [
                    os.fspath(self.zsh),
                    "-f",
                    "-i",
                    "+o",
                    "zle",
                    "+o",
                    "prompt_sp",
                    "+o",
                    "prompt_cr",
                    "+o",
                    "monitor",
                ],
                input=(
                    lookup_block + 'print -r -- "interactive-status:$?"\n'
                ).encode("utf-8"),
                capture_output=True,
                check=False,
                cwd=shallow_repo,
                env={**environment, "PS1": "", "PS2": ""},
                start_new_session=True,
                timeout=90,
            )
            self.assertEqual(interactive.returncode, 0, interactive.stderr)
            self.assertEqual(interactive.stdout, b"interactive-status:1\n")
            self.assertIn(b"shallow", interactive.stderr.lower())
            self.assertFalse(gh_calls.exists())
            self.assertEqual(
                run_git(shallow_repo, "rev-parse", "--verify", "HEAD")
                .stdout.decode()
                .strip(),
                origin_main_commit,
            )
            self.assertEqual(
                run_git(
                    shallow_repo,
                    "status",
                    "--porcelain=v1",
                    "--untracked-files=all",
                    "--ignored=matching",
                ).stdout,
                b"",
            )

    def test_entry_condition_fetches_reviewed_commit_and_stays_clean(self) -> None:
        runbook_text = RUNBOOK.read_text(encoding="utf-8")
        self.assertNotIn("<record PR>", runbook_text)

        entry_start = runbook_text.index(ENTRY_SECTION)
        create_start = runbook_text.index(CREATE_SECTION, entry_start)
        entry_text = runbook_text[entry_start:create_start]
        item2_pos = entry_text.index("\n2. ")
        item3_pos = entry_text.index("\n3. ", item2_pos)
        fetch_block = runbook_zsh_block(
            ENTRY_SECTION, CREATE_SECTION, "refs/pull/$RECORD_PR_NUMBER/head"
        )
        # The reviewed-commit fetch block lives in entry condition 2, before
        # entry condition 3 and before the preflight.
        self.assertIn(
            'git -C "$TRUSTED_MAIN_CHECKOUT" fetch --no-tags origin',
            entry_text[item2_pos:item3_pos],
        )
        # The standalone candidate clone fetch requirement is stated once.
        self.assertEqual(runbook_text.count("A standalone candidate clone"), 1)
        # The later duplicate fetch block is gone, while the adapter binding
        # keeps its PROCEDURE_REVISION commit check.
        prepare_start = runbook_text.index(PREPARE_PHASE_SECTION)
        retrieve_start = runbook_text.index(RETRIEVE_SECTION, prepare_start)
        prepare_text = runbook_text[prepare_start:retrieve_start]
        self.assertNotIn("fetch --no-tags origin", prepare_text)
        self.assertIn('"${PROCEDURE_REVISION}^{commit}"', prepare_text)

        seed = self.root / "seed"
        seed.mkdir(mode=0o700)
        run_git(seed, "init", "--quiet", "-b", "main")
        adapter_bytes = b"#!/usr/bin/env python3\n# reviewed adapter bytes\n"
        adapter_file = seed / ADAPTER_SOURCE
        adapter_file.parent.mkdir(parents=True, exist_ok=True)
        adapter_file.write_bytes(adapter_bytes)
        run_git(seed, "add", "--all")
        run_git(seed, "update-index", "--chmod=-x", "--", ADAPTER_SOURCE)
        run_git(seed, *COMMIT_IDENTITY, "commit", "--quiet", "-m", "initial base")
        initial_commit = run_git(seed, "rev-parse", "HEAD").stdout.decode().strip()

        # PR #584 branch commit (reviewed source commit, not an ancestor of
        # squash-merged main), plus a descendant tip commit so a remote that
        # refuses unadvertised SHA wants still delivers reviewed_commit via
        # refs/pull/584/head.
        run_git(seed, "checkout", "--quiet", "-b", "pr-584")
        updated_adapter = b"#!/usr/bin/env python3\n# updated reviewed adapter\n"
        adapter_file.write_bytes(updated_adapter)
        run_git(seed, "add", "--", ADAPTER_SOURCE)
        run_git(seed, "update-index", "--chmod=-x", "--", ADAPTER_SOURCE)
        run_git(seed, *COMMIT_IDENTITY, "commit", "--quiet", "-m", "reviewed PR 584 commit")
        reviewed_commit = run_git(seed, "rev-parse", "HEAD").stdout.decode().strip()
        pr_tip_note = seed / "docs/pr-584-tip.txt"
        pr_tip_note.parent.mkdir(parents=True, exist_ok=True)
        pr_tip_note.write_bytes(b"post-review tip note\n")
        run_git(seed, "add", "--", "docs/pr-584-tip.txt")
        run_git(seed, *COMMIT_IDENTITY, "commit", "--quiet", "-m", "PR 584 head tip")
        pr_584_tip = run_git(seed, "rev-parse", "HEAD").stdout.decode().strip()

        # Squash-merged main commit carries the same adapter blob under a
        # different commit ID so reviewed_commit is not part of main.
        run_git(seed, "checkout", "--quiet", "main")
        adapter_file.write_bytes(updated_adapter)
        run_git(seed, "add", "--", ADAPTER_SOURCE)
        run_git(seed, "update-index", "--chmod=-x", "--", ADAPTER_SOURCE)
        run_git(seed, *COMMIT_IDENTITY, "commit", "--quiet", "-m", "squash merge (#584)")
        base_commit = run_git(seed, "rev-parse", "HEAD").stdout.decode().strip()
        self.assertNotEqual(reviewed_commit, base_commit)
        self.assertNotEqual(initial_commit, base_commit)

        # An unrelated commit that does not contain reviewed_commit.
        run_git(seed, "checkout", "--quiet", "-b", "unrelated", base_commit)
        unrelated_note = seed / "docs/unrelated.txt"
        unrelated_note.parent.mkdir(parents=True, exist_ok=True)
        unrelated_note.write_bytes(b"unrelated change\n")
        run_git(seed, "add", "--", "docs/unrelated.txt")
        run_git(seed, *COMMIT_IDENTITY, "commit", "--quiet", "-m", "unrelated PR head")
        unrelated_commit = run_git(seed, "rev-parse", "HEAD").stdout.decode().strip()

        # Candidate PR #999 commit built atop base_commit, reachable only via
        # refs/pull/999/head.
        run_git(seed, "checkout", "--quiet", "-b", "pr-999", base_commit)
        candidate_note = seed / "docs/candidate-note.txt"
        candidate_note.parent.mkdir(parents=True, exist_ok=True)
        candidate_note.write_bytes(b"candidate change\n")
        run_git(seed, "add", "--", "docs/candidate-note.txt")
        run_git(seed, *COMMIT_IDENTITY, "commit", "--quiet", "-m", "candidate PR 999")
        candidate_commit = run_git(seed, "rev-parse", "HEAD").stdout.decode().strip()

        tools = self.install_tools("clone-tools", ("git",))
        environment = self.base_environment(tools)
        git_bin = os.fspath(tools / "git")

        def make_origin(
            name: str,
            refs: tuple[str, ...],
            *,
            allow_id_fetch: bool,
        ) -> Path:
            bare = self.root / f"{name}.git"
            bare.mkdir(mode=0o700)
            run_git(bare, "init", "--bare", "--quiet", "-b", "main")
            value = "true" if allow_id_fetch else "false"
            for key in (
                "uploadpack.allowTipSHA1InWant",
                "uploadpack.allowReachableSHA1InWant",
                "uploadpack.allowAnySHA1InWant",
            ):
                run_git(bare, "config", key, value)
            for refspec in refs:
                subprocess.run(
                    [git_bin, "-C", os.fspath(seed), "push", "--quiet", os.fspath(bare), refspec],
                    check=True,
                    capture_output=True,
                    env=environment,
                    timeout=20,
                )
            return bare

        def clone_origin(bare: Path, name: str) -> Path:
            target = self.root / name
            subprocess.run(
                [git_bin, "clone", "--quiet", "--no-local", os.fspath(bare), os.fspath(target)],
                check=True,
                capture_output=True,
                env=environment,
                timeout=20,
            )
            return target

        def has_commit(checkout: Path, commit: str) -> bool:
            probe = subprocess.run(
                [git_bin, "-C", os.fspath(checkout), "cat-file", "-e", f"{commit}^{{commit}}"],
                check=False,
                capture_output=True,
                env=environment,
                timeout=20,
            )
            return probe.returncode == 0

        def assert_clean_at(checkout: Path, expected_head: str) -> None:
            self.assertEqual(
                run_git(checkout, "rev-parse", "--verify", "HEAD").stdout.decode().strip(),
                expected_head,
            )
            self.assertEqual(
                run_git(
                    checkout,
                    "status",
                    "--porcelain=v1",
                    "--untracked-files=all",
                    "--ignored=matching",
                ).stdout,
                b"",
            )

        # 1. Fetch by full commit ID succeeds in a clone lacking the commit.
        # Point refs/pull/584/head at unrelated_commit so success proves the
        # block fetched by commit ID rather than falling back to the PR head.
        origin_by_id = make_origin(
            "origin-by-id",
            (
                "main:refs/heads/main",
                f"{reviewed_commit}:refs/keep/reviewed",
                f"{unrelated_commit}:refs/pull/584/head",
            ),
            allow_id_fetch=True,
        )
        with self.subTest("fetch-by-id-succeeds"):
            clone = clone_origin(origin_by_id, "clone-by-id")
            self.assertFalse(has_commit(clone, reviewed_commit))
            fetch_env = {
                **environment,
                "TRUSTED_MAIN_CHECKOUT": os.fspath(clone),
                "PROCEDURE_REVISION": reviewed_commit,
                "RECORD_PR_NUMBER": "584",
            }
            result = self.run_zsh("fetch-by-id", fetch_block, fetch_env)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, BLOCK_COMPLETE)
            self.assertTrue(has_commit(clone, reviewed_commit))
            self.assertFalse(has_commit(clone, unrelated_commit))
            reviewed_tree = run_git(
                clone, "ls-tree", reviewed_commit, "--", ADAPTER_SOURCE
            ).stdout
            base_tree = run_git(clone, "ls-tree", base_commit, "--", ADAPTER_SOURCE).stdout
            self.assertEqual(reviewed_tree, base_tree)
            assert_clean_at(clone, base_commit)

        # 2. A linked git worktree whose main repository lacks the commit also
        # fetches it and stays clean (and re-running once present succeeds).
        with self.subTest("linked-worktree-fetches-and-stays-clean"):
            main_repo = clone_origin(origin_by_id, "worktree-main")
            linked = self.root / "linked-trusted-main"
            subprocess.run(
                [
                    git_bin,
                    "-C",
                    os.fspath(main_repo),
                    "worktree",
                    "add",
                    "--quiet",
                    "--detach",
                    os.fspath(linked),
                    base_commit,
                ],
                check=True,
                capture_output=True,
                env=environment,
                timeout=20,
            )
            self.assertFalse(has_commit(linked, reviewed_commit))
            fetch_env = {
                **environment,
                "TRUSTED_MAIN_CHECKOUT": os.fspath(linked),
                "PROCEDURE_REVISION": reviewed_commit,
                "RECORD_PR_NUMBER": "584",
            }
            result = self.run_zsh("worktree-fetch", fetch_block, fetch_env)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, BLOCK_COMPLETE)
            self.assertTrue(has_commit(linked, reviewed_commit))
            assert_clean_at(linked, base_commit)
            assert_clean_at(main_repo, base_commit)
            rerun = self.run_zsh("worktree-rerun", fetch_block, fetch_env)
            self.assertEqual(rerun.returncode, 0, rerun.stderr)
            self.assertEqual(rerun.stdout, BLOCK_COMPLETE)
            assert_clean_at(linked, base_commit)

        # 3. When fetch by ID is refused, the fallback PR head ref succeeds
        # without terminating under set -e, and HEAD/status stay clean.
        origin_refuse_id = make_origin(
            "origin-refuse-id",
            (
                "main:refs/heads/main",
                f"{pr_584_tip}:refs/pull/584/head",
                f"{candidate_commit}:refs/pull/999/head",
            ),
            allow_id_fetch=False,
        )
        with self.subTest("refused-id-falls-back-to-pr-head"):
            clone = clone_origin(origin_refuse_id, "clone-fallback")
            # Force wire protocol v0 on the client so git-upload-pack enforces
            # allowReachableSHA1InWant=false and genuinely refuses the SHA fetch.
            run_git(clone, "config", "protocol.version", "0")
            self.assertFalse(has_commit(clone, reviewed_commit))
            self.assertFalse(has_commit(clone, pr_584_tip))
            direct_attempt = subprocess.run(
                [git_bin, "-C", os.fspath(clone), "fetch", "--no-tags", "origin", reviewed_commit],
                check=False,
                capture_output=True,
                env=environment,
                timeout=20,
            )
            self.assertNotEqual(direct_attempt.returncode, 0)
            self.assertFalse(has_commit(clone, reviewed_commit))

            fetch_env = {
                **environment,
                "TRUSTED_MAIN_CHECKOUT": os.fspath(clone),
                "PROCEDURE_REVISION": reviewed_commit,
                "RECORD_PR_NUMBER": "584",
            }
            result = self.run_zsh("fallback-fetch", fetch_block, fetch_env)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, BLOCK_COMPLETE)
            self.assertTrue(has_commit(clone, reviewed_commit))
            self.assertTrue(has_commit(clone, pr_584_tip))
            reviewed_tree = run_git(
                clone, "ls-tree", reviewed_commit, "--", ADAPTER_SOURCE
            ).stdout
            base_tree = run_git(clone, "ls-tree", base_commit, "--", ADAPTER_SOURCE).stdout
            self.assertEqual(reviewed_tree, base_tree)
            assert_clean_at(clone, base_commit)

        # 4. When fetch by ID is refused and the PR head ref yields a different
        # commit (not containing the record's ID), the check exits non-zero.
        origin_wrong_pr = make_origin(
            "origin-wrong-pr",
            (
                "main:refs/heads/main",
                f"{unrelated_commit}:refs/pull/584/head",
            ),
            allow_id_fetch=False,
        )
        with self.subTest("neither-yields-commit-wrong-pr-head"):
            clone = clone_origin(origin_wrong_pr, "clone-wrong-pr")
            run_git(clone, "config", "protocol.version", "0")
            self.assertFalse(has_commit(clone, reviewed_commit))
            self.assertFalse(has_commit(clone, unrelated_commit))
            fetch_env = {
                **environment,
                "TRUSTED_MAIN_CHECKOUT": os.fspath(clone),
                "PROCEDURE_REVISION": reviewed_commit,
                "RECORD_PR_NUMBER": "584",
            }
            result = self.run_zsh("wrong-pr-fetch", fetch_block, fetch_env)
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn(BLOCK_COMPLETE, result.stdout)
            # The fallback PR ref fetched unrelated_commit, then the final
            # cat-file check failed because reviewed_commit is still missing.
            self.assertTrue(has_commit(clone, unrelated_commit))
            self.assertFalse(has_commit(clone, reviewed_commit))
            assert_clean_at(clone, base_commit)

        # 5. When neither fetch by ID nor the PR head ref exists, exit non-zero.
        origin_missing = make_origin(
            "origin-missing",
            ("main:refs/heads/main",),
            allow_id_fetch=False,
        )
        with self.subTest("neither-yields-commit-missing-pr-ref"):
            clone = clone_origin(origin_missing, "clone-missing")
            self.assertFalse(has_commit(clone, reviewed_commit))
            fetch_env = {
                **environment,
                "TRUSTED_MAIN_CHECKOUT": os.fspath(clone),
                "PROCEDURE_REVISION": reviewed_commit,
                "RECORD_PR_NUMBER": "584",
            }
            result = self.run_zsh("missing-pr-fetch", fetch_block, fetch_env)
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn(BLOCK_COMPLETE, result.stdout)
            self.assertFalse(has_commit(clone, reviewed_commit))
            assert_clean_at(clone, base_commit)

        # 6. A shortened commit ID is rejected even when the commit is already
        # present in the checkout's object database.
        with self.subTest("shortened-commit-id-rejected"):
            clone = self.root / "clone-by-id"
            self.assertTrue(has_commit(clone, reviewed_commit))
            fetch_env = {
                **environment,
                "TRUSTED_MAIN_CHECKOUT": os.fspath(clone),
                "PROCEDURE_REVISION": reviewed_commit[:12],
                "RECORD_PR_NUMBER": "584",
            }
            result = self.run_zsh("short-id-fetch", fetch_block, fetch_env)
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn(BLOCK_COMPLETE, result.stdout)
            assert_clean_at(clone, base_commit)

        # 7. Standalone candidate clone must fetch refs/pull/<PR>/head before
        # detaching to HEAD_COMMIT cleanly.
        with self.subTest("standalone-candidate-clone"):
            candidate_clone = clone_origin(origin_refuse_id, "standalone-candidate")
            self.assertFalse(has_commit(candidate_clone, candidate_commit))
            candidate_env = {
                **environment,
                "CANDIDATE_CHECKOUT": os.fspath(candidate_clone),
                "PR_NUMBER": "999",
                "HEAD_COMMIT": candidate_commit,
            }
            candidate_script = (
                "set -euo pipefail\n"
                'git -C "$CANDIDATE_CHECKOUT" fetch --no-tags origin "refs/pull/$PR_NUMBER/head"\n'
                'git -C "$CANDIDATE_CHECKOUT" checkout --quiet --detach "$HEAD_COMMIT"\n'
            )
            candidate_result = self.run_zsh(
                "standalone-candidate-fetch", candidate_script, candidate_env
            )
            self.assertEqual(candidate_result.returncode, 0, candidate_result.stderr)
            self.assertEqual(candidate_result.stdout, BLOCK_COMPLETE)
            run_git(
                candidate_clone,
                "merge-base",
                "--is-ancestor",
                base_commit,
                candidate_commit,
            )
            assert_clean_at(candidate_clone, candidate_commit)


if __name__ == "__main__":
    unittest.main()
