"""Deployment of the Codex worker profile, its converter, and the Claude launcher.

Every case applies to a disposable chezmoi destination and replaces Codex with
a fixture on PATH. No test runs Codex, reads a live Codex home, or applies to
the live home.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import textwrap
import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "home"
PROFILE_SOURCE = SOURCE / "dot_codex/caller-owned-worker.config.toml"
CONVERTER_SOURCE = SOURCE / "private_dot_local/bin/executable_codex-worker-profile.tmpl"
DRIVER_DIRECTORY = SOURCE / "private_dot_local/private_state/dotfiles-orchestrator"
DISPATCH_SOURCE = DRIVER_DIRECTORY / "codex_dispatch.py"
SEND_SOURCE = DRIVER_DIRECTORY / "codex_send.py"
MODIFIER_SOURCE = SOURCE / "dot_codex/modify_private_config.toml.tmpl"
INSTRUCTIONS_DATA = SOURCE / ".chezmoidata/codex-instructions.toml"
TEMP_ROOT = Path(tempfile.gettempdir()).resolve()
NAME = "caller-owned-worker"
BRIDGE_PLUGINS = (
    "impeccable", "artifact-customs", "mergecraft", "proseweaving", "rolecasting",
    "surreal-intercom", "tricritical", "versionkeeping", "real-skills-unleashed",
)

# A stand-in for `codex`: it records its argv and every JSON-RPC line it
# receives, and answers like a minimal app-server.
FAKE_CODEX = textwrap.dedent('''\
    import json, os, sys
    record = os.environ["FAKE_CODEX_RECORD"]
    with open(record, "a", encoding="utf-8") as handle:
        handle.write(json.dumps({"argv": sys.argv[1:]}) + "\\n")
    if sys.argv[1:] == ["--version"]:
        print(os.environ.get("FAKE_CODEX_VERSION", "codex-cli 0.172.0"))
        sys.exit(0)
    if sys.argv[-1:] != ["app-server"]:
        sys.exit(64)
    def reply(message):
        sys.stdout.write(json.dumps(message) + "\\n")
        sys.stdout.flush()
    for line in sys.stdin:
        with open(record, "a", encoding="utf-8") as handle:
            handle.write(json.dumps({"received": line.rstrip("\\n")}) + "\\n")
        message = json.loads(line)
        method = message.get("method")
        if method == "initialize":
            reply({"id": message["id"], "result": {}})
        elif method == "model/list":
            reply({"id": message["id"], "result": {"data": [
                {"model": "fixture-model", "supportedReasoningEfforts": [{"reasoningEffort": "high"}]}]}})
        elif method == "thread/start":
            reply({"id": message["id"], "result": {
                "thread": {"id": "fixture-thread"}, "model": "fixture-model", "reasoningEffort": "high"}})
        elif method == "turn/start":
            reply({"id": message["id"], "result": {}})
            reply({"id": "server-1", "method": "item/commandExecution/requestApproval", "params": {}})
            reply({"method": "item/completed", "params": {"threadId": "fixture-thread"}})
            reply({"method": "turn/completed", "params": {"threadId": "fixture-thread", "turn": {
                "items": [{"type": "agentMessage", "text": "fixture final"}]}}})
''')


def chezmoi_environment(root: Path, destination: Path) -> tuple[dict[str, str], list[str]]:
    runtime = root / "runtime"
    runtime.mkdir()
    config = runtime / "chezmoi.toml"
    environment = os.environ | {
        "HOME": str(destination),
        "XDG_CACHE_HOME": str(runtime / "cache"),
        "XDG_CONFIG_HOME": str(destination / ".config"),
        "XDG_DATA_HOME": str(destination / ".local/share"),
        "XDG_STATE_HOME": str(runtime / "state"),
        "CHEZMOI_CONFIG_FILE": str(config),
    }
    arguments = [
        "-D", str(destination), "-c", str(config), "--cache", str(runtime / "cache"),
        "--persistent-state", str(runtime / "state.boltdb"), "--no-tty",
    ]
    return environment, arguments


@unittest.skipUnless(shutil.which("chezmoi"), "chezmoi is required")
class DeploymentTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory(dir=TEMP_ROOT)
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.destination = self.root / "home"
        self.destination.mkdir()
        self.environment, self.arguments = chezmoi_environment(self.root, self.destination)
        # The orchestrator folder holds other records; apply must keep them.
        self.records = self.destination / ".local/state/dotfiles-orchestrator"
        self.records.mkdir(parents=True)
        self.destination.joinpath(".local").chmod(0o700)
        self.destination.joinpath(".local/state").chmod(0o700)
        (self.records / "unrelated-record.md").write_text("kept\n", encoding="utf-8")
        self.apply()

    def chezmoi(self, *arguments: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["chezmoi", "-S", str(SOURCE), *self.arguments, *arguments],
            env=self.environment, capture_output=True, text=True, check=False, timeout=60,
        )

    def apply(self) -> None:
        applied = self.chezmoi(
            "--source-path", "--refresh-externals=never", "apply", "--parent-dirs",
            str(PROFILE_SOURCE), str(CONVERTER_SOURCE), str(DISPATCH_SOURCE), str(SEND_SOURCE),
        )
        self.assertEqual(applied.returncode, 0, applied.stderr)

    def assert_mode(self, path: Path, mode: int) -> None:
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), mode, path)

    def test_targets_render_to_their_paths_and_modes(self) -> None:
        profile = self.destination / ".codex" / f"{NAME}.config.toml"
        converter = self.destination / ".local/bin/codex-worker-profile"
        dispatch = self.records / "codex_dispatch.py"
        send = self.records / "codex_send.py"
        self.assertEqual(profile.read_bytes(), PROFILE_SOURCE.read_bytes())
        self.assertEqual(dispatch.read_bytes(), DISPATCH_SOURCE.read_bytes())
        self.assertEqual(send.read_bytes(), SEND_SOURCE.read_bytes())
        rendered = self.chezmoi("execute-template", "--file", str(CONVERTER_SOURCE))
        self.assertEqual(rendered.returncode, 0, rendered.stderr)
        self.assertEqual(converter.read_text(encoding="utf-8"), rendered.stdout)
        for path, mode in ((profile, 0o644), (converter, 0o755), (dispatch, 0o644), (send, 0o644),
                           (self.records, 0o755), (self.destination / ".local/state", 0o700),
                           (self.destination / ".local", 0o700)):
            with self.subTest(path=path):
                self.assert_mode(path, mode)
        # Only the two launcher files are managed in the folder; its other
        # records stay, and no main Codex config appears.
        self.assertEqual((self.records / "unrelated-record.md").read_text(encoding="utf-8"), "kept\n")
        managed = self.chezmoi("managed", "--include=files", "--path-style=relative")
        self.assertEqual(managed.returncode, 0, managed.stderr)
        in_records = sorted(line for line in managed.stdout.splitlines()
                            if line.startswith(".local/state/dotfiles-orchestrator/"))
        self.assertEqual(in_records, [".local/state/dotfiles-orchestrator/codex_dispatch.py",
                                      ".local/state/dotfiles-orchestrator/codex_send.py"])
        self.assertFalse((self.destination / ".codex/config.toml").exists())
        self.assertEqual(sorted(p.name for p in (self.destination / ".codex").iterdir()), [f"{NAME}.config.toml"])
        # A second apply changes nothing.
        before = {path: path.read_bytes() for path in (profile, converter, dispatch, send)}
        self.apply()
        self.assertEqual({path: path.read_bytes() for path in before}, before)

    def test_deployed_converter_reads_the_deployed_profile(self) -> None:
        converter = self.destination / ".local/bin/codex-worker-profile"
        environment = {"PATH": os.environ["PATH"], "HOME": str(self.destination)}
        installed = subprocess.run([str(converter), "--profile", NAME], env=environment,
                                   capture_output=True, text=True, timeout=30)
        self.assertEqual(installed.returncode, 0, installed.stderr)
        candidate = subprocess.run(
            [str(converter), "--profile-file", str(PROFILE_SOURCE), "--expected-sha256",
             hashlib.sha256(PROFILE_SOURCE.read_bytes()).hexdigest()],
            env=environment, capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(candidate.stdout, installed.stdout)
        argv = json.loads(installed.stdout)
        self.assertEqual(tomllib.loads(argv[1])["plugins"], tomllib.loads(PROFILE_SOURCE.read_text())["plugins"])

    # The main config modifier ----------------------------------------------

    def run_modifier(self, config: str) -> str:
        data = {
            "chezmoi": {"homeDir": str(self.destination), "os": "linux", "hostname": "test-host"},
            "codexInstructions": tomllib.loads(INSTRUCTIONS_DATA.read_text())["codexInstructions"],
            "gitIdentity": {"publicFixture": True, "selection": {"default": "personal", "byHostname": {}},
                            "identities": {"personal": {"editorTarget": "cursor", "branchPrefix": "nisavid/"}}},
        }
        script = subprocess.run(
            ["chezmoi", "-S", str(SOURCE), "execute-template", "--override-data", json.dumps(data)],
            input=MODIFIER_SOURCE.read_text(), text=True, capture_output=True, check=True, timeout=30,
        ).stdout
        result = subprocess.run(["/bin/bash", "-c", script], input=config, text=True, capture_output=True,
                                env=os.environ | {"HOME": str(self.destination)}, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def test_main_modifier_passes_plugin_state_through_unchanged(self) -> None:
        self.assertNotIn(NAME, MODIFIER_SOURCE.read_text())
        plugins = textwrap.dedent('''\
            [plugins."tricritical@api-bridge-collection"]
            enabled = false

            [plugins."github@openai-curated"]
            enabled = true
        ''')
        once = self.run_modifier('model = "fixture"\n\n# Bridge copies stay off.\n' + plugins)
        self.assertIn(plugins, once)
        document = tomllib.loads(once)
        self.assertEqual(document["plugins"], {
            "tricritical@api-bridge-collection": {"enabled": False},
            "github@openai-curated": {"enabled": True},
        })
        for key in ("profile", "profiles"):
            self.assertNotIn(key, document)
        self.assertEqual(self.run_modifier(once), once)

    # The Claude launcher ---------------------------------------------------

    def launcher_fixture(self, *, converter: bool = True) -> tuple[Path, dict[str, str]]:
        fake_bin = self.root / "fake-bin"
        fake_bin.mkdir(exist_ok=True)
        codex = fake_bin / "codex"
        codex.write_text(f"#!{sys.executable}\n" + FAKE_CODEX, encoding="utf-8")
        codex.chmod(0o755)
        if converter:
            (fake_bin / "codex-worker-profile").symlink_to(self.destination / ".local/bin/codex-worker-profile")
        else:
            trap = fake_bin / "codex-worker-profile"
            trap.write_text(f'#!/bin/sh\necho "$@" >> "{self.root}/converter-calls"\nexit 97\n', encoding="utf-8")
            trap.chmod(0o755)
        work = self.root / "work"
        work.mkdir(exist_ok=True)
        (work / "brief.md").write_text("Fixture brief.\n", encoding="utf-8")
        environment = {
            "PATH": f"{fake_bin}{os.pathsep}{os.environ['PATH']}",
            "HOME": str(self.destination),
            "FAKE_CODEX_RECORD": str(self.root / "codex-record.jsonl"),
            "LANG": "C.UTF-8",
        }
        return work, environment

    def prepare_codex_home(self) -> None:
        home = self.destination / ".codex"
        (home / "config.toml").write_text(
            '[plugins."tricritical@api-bridge-collection"]\nenabled = false\n'
            '[marketplaces.api-bridge-collection]\nsource = "fixture"\n',
            encoding="utf-8",
        )
        for name in BRIDGE_PLUGINS:
            version = home / "plugins/cache/api-bridge-collection" / name / "1.0.0"
            version.mkdir(parents=True)
            (version / "plugin.json").write_text("{}\n", encoding="utf-8")

    def dispatch(self, work: Path, environment: dict[str, str], *options: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(self.records / "codex_dispatch.py"), *options, str(work),
             str(work / "brief.md"), str(work / "log.txt"), "fixture-model", "high"],
            env=environment, capture_output=True, text=True, timeout=60,
        )

    def record(self) -> tuple[list[list[str]], list[str]]:
        path = self.root / "codex-record.jsonl"
        entries = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []
        return [e["argv"] for e in entries if "argv" in e], [e["received"] for e in entries if "received" in e]

    def expected_messages(self, work: Path) -> list[str]:
        # The driver's exact JSON-RPC lines, unchanged from the unversioned
        # driver it replaces.
        return [json.dumps(message) for message in (
            {"jsonrpc": "2.0", "method": "initialize",
             "params": {"clientInfo": {"name": "dotfiles-orchestrator", "version": "1"}}, "id": 1},
            {"jsonrpc": "2.0", "method": "initialized"},
            {"jsonrpc": "2.0", "method": "model/list", "params": {}, "id": 2},
            {"jsonrpc": "2.0", "method": "thread/start", "params": {
                "cwd": str(work), "approvalPolicy": "never", "model": "fixture-model",
                "config": {"model": "fixture-model", "model_reasoning_effort": "high"}}, "id": 3},
            {"jsonrpc": "2.0", "method": "turn/start", "params": {
                "threadId": "fixture-thread", "input": [{"type": "text", "text": "Fixture brief.\n"}]}, "id": 4},
            {"jsonrpc": "2.0", "id": "server-1", "result": {"decision": "denied"}},
        )]

    def expected_log(self) -> list[str]:
        return [
            "SELECTED model=fixture-model effort=high (live catalog)",
            "THREAD fixture-thread model=fixture-model effort=high",
            "TURN started",
            "server-request item/commandExecution/requestApproval",
            "item/completed fixture-thread",
            'TURN completed {"threadId": "fixture-thread", "turn": {"items": [{"type": "agentMessage", '
            '"text": "fixture final"}]}}',
            "FINAL MESSAGE",
            "fixture final",
            "END FINAL MESSAGE",
        ]

    def test_driver_without_the_flag_is_unchanged(self) -> None:
        work, environment = self.launcher_fixture(converter=False)
        result = self.dispatch(work, environment)
        self.assertEqual(result.returncode, 0, result.stderr)
        argvs, received = self.record()
        self.assertEqual(argvs, [["app-server"]])
        self.assertEqual(received, self.expected_messages(work))
        self.assertEqual((work / "log.txt").read_text(encoding="utf-8").splitlines(), self.expected_log())
        self.assertFalse((self.root / "converter-calls").exists())

    def test_driver_argument_counts_are_unchanged(self) -> None:
        work, environment = self.launcher_fixture(converter=False)
        # Five arguments always take the original path; any other count that
        # is not a complete profile option prints the usage.
        for options in ([], ["extra", "extra"], ["--worker-profile", NAME],
                        ["--worker-profile", NAME, "extra", "extra"], ["--worker-profile-file", "file"],
                        ["--worker-profile-file", "file", "digest"]):
            with self.subTest(options=options):
                arguments = [str(work), str(work / "brief.md"), str(work / "log.txt"), "fixture-model"]
                result = subprocess.run([sys.executable, str(self.records / "codex_dispatch.py"), *options,
                                         *arguments], env=environment, capture_output=True, text=True, timeout=30)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("Usage: codex_dispatch.py", result.stderr)
        self.assertEqual(self.record(), ([], []))
        self.assertFalse((self.root / "converter-calls").exists())

    def assert_profiled_run(self, work: Path, result: subprocess.CompletedProcess[str], mode: str) -> None:
        self.assertEqual(result.returncode, 0, result.stderr)
        argvs, received = self.record()
        self.assertEqual(argvs[0], ["--version"])
        self.assertEqual(len(argvs), 2)
        expected_overlay = json.loads(subprocess.run(
            [str(self.destination / ".local/bin/codex-worker-profile"), "--profile", NAME],
            env={"PATH": os.environ["PATH"], "HOME": str(self.destination)},
            capture_output=True, text=True, check=True, timeout=30).stdout)
        self.assertEqual(argvs[1], [*expected_overlay, "app-server"])
        # Exactly one -c pair reaches app-server: the converter's single table.
        self.assertEqual(argvs[1].count("-c"), 1)
        self.assertTrue(argvs[1][1].startswith("plugins="))
        self.assertEqual(argvs[1][1], expected_overlay[1])
        thread_start = json.loads(self.expected_messages(work)[3])
        self.assertEqual(json.loads(received[3]), thread_start)
        self.assertEqual(sorted(thread_start["params"]["config"]), ["model", "model_reasoning_effort"])
        # The flag changes the command line only; the protocol is the same.
        self.assertEqual(received, self.expected_messages(work))
        log = (work / "log.txt").read_text(encoding="utf-8").splitlines()
        self.assertTrue(log[0].startswith("PROFILE "), log[0])
        evidence = json.loads(log[0].removeprefix("PROFILE "))
        self.assertEqual(evidence["mode"], mode)
        self.assertEqual(evidence["file_sha256"], hashlib.sha256(PROFILE_SOURCE.read_bytes()).hexdigest())
        self.assertEqual(evidence["launch_preflight"]["codex_version"], "0.172.0")
        self.assertEqual(sorted(evidence["launch_preflight"]["packages"]),
                         sorted(f"{name}@api-bridge-collection" for name in BRIDGE_PLUGINS))
        self.assertEqual(log[1:], self.expected_log())

    def test_driver_flag_inserts_the_overlay_before_app_server(self) -> None:
        self.prepare_codex_home()
        work, environment = self.launcher_fixture()
        main_config = (self.destination / ".codex/config.toml").read_bytes()
        result = self.dispatch(work, environment, "--worker-profile", NAME)
        self.assert_profiled_run(work, result, "installed-profile")
        self.assertEqual((self.destination / ".codex/config.toml").read_bytes(), main_config)

    def test_driver_flag_accepts_a_reviewed_candidate_file(self) -> None:
        self.prepare_codex_home()
        work, environment = self.launcher_fixture()
        digest = hashlib.sha256(PROFILE_SOURCE.read_bytes()).hexdigest()
        result = self.dispatch(work, environment, "--worker-profile-file", str(PROFILE_SOURCE), digest)
        self.assert_profiled_run(work, result, "candidate-file")

    def test_driver_flag_refuses_before_codex_starts(self) -> None:
        def remove_package() -> None:
            shutil.rmtree(self.destination / ".codex/plugins/cache/api-bridge-collection/tricritical")

        def restrict_default() -> None:
            with (self.destination / ".codex/config.toml").open("a", encoding="utf-8") as config:
                config.write("[plugins._default]\nenabled = false\n")

        digest = "0" * 64
        cases = {
            "missing package": (remove_package, {}, ["--worker-profile", NAME], "no installed package"),
            "restrictive default": (restrict_default, {}, ["--worker-profile", NAME], "restrictive plugins._default"),
            "old runtime": (None, {"FAKE_CODEX_VERSION": "codex-cli 0.171.0"}, ["--worker-profile", NAME],
                            "older than 0.172.0"),
            "unsupported profile": (None, {}, ["--worker-profile", "other"], "is not a supported profile"),
            "wrong candidate digest": (None, {}, ["--worker-profile-file", str(PROFILE_SOURCE), digest],
                                       "does not match --expected-sha256"),
        }
        work, environment = self.launcher_fixture()
        for label, (change, extra_environment, options, message) in cases.items():
            with self.subTest(case=label):
                shutil.rmtree(self.destination / ".codex/plugins", ignore_errors=True)
                (self.destination / ".codex/config.toml").unlink(missing_ok=True)
                (self.root / "codex-record.jsonl").unlink(missing_ok=True)
                (work / "log.txt").unlink(missing_ok=True)
                self.prepare_codex_home()
                if change is not None:
                    change()
                result = self.dispatch(work, environment | extra_environment, *options)
                self.assertEqual(result.returncode, 3, result.stderr)
                argvs, received = self.record()
                self.assertEqual(argvs, [["--version"]])
                self.assertEqual(received, [])
                log = (work / "log.txt").read_text(encoding="utf-8")
                self.assertTrue(log.startswith("REFUSED "), log)
                self.assertIn(message, log)

    def test_deployed_converter_refuses_competing_plugins_keys(self) -> None:
        # A launcher hands its own -c values to --caller-override and its
        # thread/start config to --session-config. This checks only that the
        # deployed converter exits non-zero with empty stdout for each
        # competing key, and accepts an unrelated one. The converter never
        # starts Codex itself. "Refused before Codex starts" holds by
        # composition with test_driver_flag_refuses_before_codex_starts: any
        # non-zero converter exit makes the driver log REFUSED and exit 3
        # before it starts app-server.
        self.prepare_codex_home()
        work, environment = self.launcher_fixture()
        converter = self.destination / ".local/bin/codex-worker-profile"
        session = json.dumps({"model": "fixture-model", "model_reasoning_effort": "high"})
        cases = [
            (["--caller-override", 'plugins={"x@m" = {enabled = true}}'], session),
            (["--caller-override", "plugins.x.enabled=true"], session),
            (["--caller-override", ' "plugins" . x . enabled = true'], session),
            ([], json.dumps({"plugins": {"x@m": {"enabled": True}}})),
            ([], json.dumps({"plugins.x.enabled": True})),
            (["--caller-override", 'profile="other"'], session),
            (["--caller-override", "profiles.other.model=\"x\""], session),
        ]
        for overrides, session_config in cases:
            with self.subTest(overrides=overrides, session_config=session_config):
                result = subprocess.run(
                    [str(converter), "--profile", NAME, "--verify-cwd", str(work), "--codex-version",
                     "codex-cli 0.172.0", "--session-config", session_config, *overrides],
                    env=environment, capture_output=True, text=True, timeout=30,
                )
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertEqual(result.stdout, "")
                self.assertIn("which the profile owns", result.stderr)
        accepted = subprocess.run(
            [str(converter), "--profile", NAME, "--verify-cwd", str(work), "--codex-version", "codex-cli 0.172.0",
             "--session-config", session, "--caller-override", 'model="x"'],
            env=environment, capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(accepted.returncode, 0, accepted.stderr)
        self.assertEqual(json.loads(accepted.stdout)[0], "-c")

    def test_driver_flag_refuses_without_the_converter(self) -> None:
        self.prepare_codex_home()
        work, environment = self.launcher_fixture()
        (self.root / "fake-bin/codex-worker-profile").unlink()
        environment["PATH"] = f"{self.root / 'fake-bin'}{os.pathsep}/usr/bin{os.pathsep}/bin"
        result = self.dispatch(work, environment, "--worker-profile", NAME)
        self.assertEqual(result.returncode, 3, result.stderr)
        self.assertEqual(self.record()[0], [["--version"]])
        self.assertIn("REFUSED worker profile: FileNotFoundError", (work / "log.txt").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
