"""Behavior of the codex-worker-profile converter, with public fixtures only.

No test runs Codex or reads a live Codex home. The policy model below follows
the pinned Codex 0.172.0 plugin loader; it is source-bound fixture evidence,
not runtime evidence.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import subprocess
import tempfile
import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "home"
CONVERTER_TEMPLATE = SOURCE / "private_dot_local/bin/executable_codex-worker-profile.tmpl"
PROFILE = SOURCE / "dot_codex/caller-owned-worker.config.toml"
NAME = "caller-owned-worker"
BRIDGE_PLUGINS = (
    "impeccable",
    "artifact-customs",
    "mergecraft",
    "proseweaving",
    "rolecasting",
    "surreal-intercom",
    "tricritical",
    "versionkeeping",
    "real-skills-unleashed",
)
LOCAL = tuple(f"{name}@api-bridge-collection" for name in BRIDGE_PLUGINS)
PERSONAL_REMOTE = tuple(f"{name}@created-by-me-remote" for name in BRIDGE_PLUGINS)
CURATED_REMOTE = "impeccable@openai-curated-remote"
PREFLIGHT_SESSION = json.dumps({"model": "fixture-model", "model_reasoning_effort": "high"})


def render_converter(destination: Path, source: Path = SOURCE) -> Path:
    rendered = subprocess.run(
        ["chezmoi", "-S", str(source), "execute-template"],
        input=CONVERTER_TEMPLATE.read_text(encoding="utf-8"),
        text=True, capture_output=True, check=True, timeout=30,
    ).stdout
    destination.write_text(rendered, encoding="utf-8")
    destination.chmod(0o755)
    return destination


def tree_snapshot(directory: Path) -> dict[str, tuple[int, bytes | None, int]]:
    snapshot = {}
    for path in sorted(directory.rglob("*")):
        metadata = path.lstat()
        contents = path.read_bytes() if path.is_file() else None
        snapshot[str(path.relative_to(directory))] = (stat.S_IFMT(metadata.st_mode), contents, metadata.st_mtime_ns)
    return snapshot


def selected_providers(
    plugins: dict[str, dict[str, bool]],
    installed: set[str],
    remote_metadata: dict[str, bool],
    unconfigured_sources: dict[str, bool] | None = None,
) -> set[str]:
    """Model the Codex 0.172.0 plugin selection for one effective plugins table.

    core-plugins/src/loader.rs:343-356 replaces a configured entry with
    remote-installed metadata of the same key. loader.rs:182-190 then ANDs the
    source enablement with PluginsConfigToml::allows_plugin, which
    config/src/types.rs:1182-1192 resolves from an explicit entry, or from
    _default, only while _default exists; without _default it allows all.
    """
    sources: dict[str, bool] = dict(unconfigured_sources or {})
    for key, entry in plugins.items():
        # A configured entry is a source only when its package is installed; a
        # remote identity becomes one only through its metadata.
        if key != "_default":
            sources[key] = entry["enabled"] and key in installed
    sources.update(remote_metadata)

    def allows(key: str) -> bool:
        if "_default" not in plugins:
            return True
        return plugins.get(key, plugins["_default"])["enabled"]

    return {key for key, enabled in sources.items() if enabled and allows(key)}


def merged(base: dict[str, dict[str, bool]], overlay: dict[str, dict[str, bool]]) -> dict[str, dict[str, bool]]:
    # A session override sits above the base layer, key by key.
    return base | overlay


@unittest.skipUnless(shutil.which("chezmoi"), "chezmoi is required")
class ConverterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.class_directory = tempfile.TemporaryDirectory()
        cls.converter = render_converter(Path(cls.class_directory.name) / "codex-worker-profile")

    @classmethod
    def tearDownClass(cls) -> None:
        cls.class_directory.cleanup()

    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.home = self.root / "home"
        self.codex_home = self.home / ".codex"
        self.codex_home.mkdir(parents=True)
        self.work = self.root / "work"
        self.work.mkdir()

    def run_converter(self, *arguments: str, codex_home: Path | None = None,
                      unset_codex_home: bool = False) -> subprocess.CompletedProcess[str]:
        environment = {"PATH": os.environ["PATH"], "HOME": str(self.home), "LANG": "C.UTF-8"}
        if not unset_codex_home:
            environment["CODEX_HOME"] = str(codex_home or self.codex_home)
        return subprocess.run(
            [str(self.converter), *arguments], cwd=self.work, env=environment,
            capture_output=True, text=True, timeout=30,
        )

    def install_profile(self, text: str | None = None) -> Path:
        path = self.codex_home / f"{NAME}.config.toml"
        if text is None:
            shutil.copyfile(PROFILE, path)
        else:
            path.write_text(text, encoding="utf-8")
        return path

    def candidate(self, text: str | bytes) -> tuple[Path, str]:
        path = self.work / "candidate.config.toml"
        data = text.encode("utf-8") if isinstance(text, str) else text
        path.write_bytes(data)
        return path, hashlib.sha256(data).hexdigest()

    def assert_fails(self, result: subprocess.CompletedProcess[str], message: str, status: int = 1) -> None:
        self.assertEqual(result.returncode, status, result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertIn(message, result.stderr)

    def overlay(self, result: subprocess.CompletedProcess[str]) -> dict[str, dict[str, bool]]:
        self.assertEqual(result.returncode, 0, result.stderr)
        argv = json.loads(result.stdout)
        self.assertEqual(len(argv), 2)
        self.assertEqual(argv[0], "-c")
        self.assertTrue(argv[1].startswith("plugins="))
        self.assertNotIn("\n", argv[1])
        # The value is the TOML document `plugins = <inline table>`.
        return tomllib.loads(argv[1])["plugins"]

    def test_shipped_profile_holds_exactly_the_reviewed_policy(self) -> None:
        document = tomllib.loads(PROFILE.read_text(encoding="utf-8"))
        self.assertEqual(set(document), {"plugins"})
        expected = {"_default": {"enabled": True}}
        expected |= {key: {"enabled": True} for key in LOCAL}
        expected |= {key: {"enabled": False} for key in PERSONAL_REMOTE}
        expected[CURATED_REMOTE] = {"enabled": False}
        self.assertEqual(document["plugins"], expected)

    def test_plugins_table_matches_the_design_candidate_and_first_line_is_reworded(self) -> None:
        # This pins two things only: the parsed plugins table is unchanged
        # versus the reviewed design candidate (file SHA-256
        # 52a2f8254d81db8214d55664f88063bc91d683ef5f64f688d816347195f36570),
        # through the SHA-256 of that table as compact JSON in document order
        # and with sorted keys; and the text of the reworded first line. Other
        # comment lines are not checked. The candidate is not in this
        # repository.
        candidate_ordered = "eced95339af5ea5e3d22910644186518322e00c182a0af3bb0406acb10d9723e"
        candidate_sorted = "b2cc2befbec690acf45ae7812c6fd3e0a23d55b60641ba9fb2eff683d02380d2"
        plugins = tomllib.loads(PROFILE.read_text(encoding="utf-8"))["plugins"]
        ordered = json.dumps(plugins, separators=(",", ":"))
        canonical = json.dumps(plugins, sort_keys=True, separators=(",", ":"))
        self.assertEqual(hashlib.sha256(ordered.encode()).hexdigest(), candidate_ordered)
        self.assertEqual(hashlib.sha256(canonical.encode()).hexdigest(), candidate_sorted)
        # The first line, a comment, is the reworded one.
        first, _, _ = PROFILE.read_text(encoding="utf-8").partition("\n")
        self.assertEqual(
            first,
            "# Opt-in profile for caller-owned Codex workers. Plugin selection only;"
            " see docs/agent-equipment/codex-worker-profile.md.",
        )

    def test_installed_profile_becomes_one_plugins_override(self) -> None:
        self.install_profile()
        plugins = self.overlay(self.run_converter("--profile", NAME))
        self.assertEqual(plugins, tomllib.loads(PROFILE.read_text(encoding="utf-8"))["plugins"])
        default_format = self.run_converter("--profile", NAME, "--format", "argv-json")
        self.assertEqual(default_format.stdout, self.run_converter("--profile", NAME).stdout)

    def test_codex_home_defaults_to_the_home_directory(self) -> None:
        self.install_profile()
        expected = self.run_converter("--profile", NAME).stdout
        self.assertEqual(self.run_converter("--profile", NAME, unset_codex_home=True).stdout, expected)
        relative = self.run_converter("--profile", NAME, codex_home=Path("relative"))
        self.assert_fails(relative, "CODEX_HOME is not an absolute path")

    def test_candidate_file_needs_its_reviewed_digest(self) -> None:
        self.install_profile()
        installed = self.run_converter("--profile", NAME)
        path, digest = self.candidate(PROFILE.read_bytes())
        candidate = self.run_converter("--profile-file", str(path), "--expected-sha256", digest)
        self.assertEqual(candidate.stdout, installed.stdout)
        upper = self.run_converter("--profile-file", str(path), "--expected-sha256", digest.upper())
        self.assertEqual(upper.stdout, installed.stdout)
        self.assert_fails(
            self.run_converter("--profile-file", str(path), "--expected-sha256", "0" * 64),
            "does not match --expected-sha256",
        )
        self.assert_fails(
            self.run_converter("--profile-file", str(path), "--expected-sha256", "not-a-digest"),
            "is not a SHA-256 hex digest",
        )
        self.assert_fails(self.run_converter("--profile-file", str(path)), "requires --expected-sha256", 2)
        self.assert_fails(
            self.run_converter("--profile", NAME, "--profile-file", str(path), "--expected-sha256", digest),
            "not allowed with argument", 2,
        )
        self.assert_fails(
            self.run_converter("--profile", NAME, "--expected-sha256", digest),
            "applies only to --profile-file", 2,
        )
        self.assert_fails(self.run_converter(), "one of the arguments", 2)

    def test_evidence_records_the_profile_and_converter_digests(self) -> None:
        installed = self.install_profile()
        argv = json.loads(self.run_converter("--profile", NAME).stdout)
        result = self.run_converter("--profile", NAME, "--format", "evidence-json")
        self.assertEqual(result.returncode, 0, result.stderr)
        evidence = json.loads(result.stdout)
        self.assertEqual(evidence["schema"], "codex-worker-profile-evidence-v1")
        self.assertEqual(evidence["mode"], "installed-profile")
        self.assertEqual(evidence["profile"], NAME)
        self.assertEqual(evidence["file"], str(installed))
        self.assertEqual(evidence["file_sha256"], hashlib.sha256(PROFILE.read_bytes()).hexdigest())
        self.assertEqual(evidence["converter_sha256"], hashlib.sha256(self.converter.read_bytes()).hexdigest())
        self.assertEqual(evidence["argv"], argv)
        self.assertEqual(evidence["plugins"], tomllib.loads(PROFILE.read_text(encoding="utf-8"))["plugins"])
        self.assertIsNone(evidence["launch_preflight"])

        path, digest = self.candidate(PROFILE.read_bytes())
        candidate = json.loads(self.run_converter(
            "--profile-file", str(path), "--expected-sha256", digest, "--format", "evidence-json").stdout)
        self.assertEqual(candidate["mode"], "candidate-file")
        self.assertIsNone(candidate["profile"])
        self.assertEqual(candidate["file"], str(path))
        self.assertEqual(candidate["argv"], argv)

    def test_rejects_missing_or_malformed_profiles(self) -> None:
        installed = self.codex_home / f"{NAME}.config.toml"
        self.assert_fails(self.run_converter("--profile", NAME), "does not exist or is not a regular file")
        installed.mkdir()
        self.assert_fails(self.run_converter("--profile", NAME), "does not exist or is not a regular file")
        installed.rmdir()

        valid_default = '[plugins._default]\nenabled = true\n'
        cases = {
            b"": "the profile has no plugins table",
            b"\xff\xfe": "is not UTF-8",
            b"[plugins\n": "is not valid TOML",
            b'[plugins."a@m"]\nenabled = true\n[plugins.\'a@m\']\nenabled = true\n': "is not valid TOML",
            (valid_default + 'model = "gpt"\n').encode(): "plugins.'_default' must hold exactly one key",
            ('model = "gpt"\n' + valid_default).encode(): "unsupported keys: ['model']",
            (valid_default + '[skills]\nx = 1\n').encode(): "unsupported keys: ['skills']",
            b"plugins = 1\n": "plugins is not a table",
            (valid_default + '[plugins."a@m"]\nenabled = true\nversion = "1"\n').encode(): "exactly one key, enabled",
            (valid_default + '[plugins."a@m"]\n').encode(): "exactly one key, enabled",
            (valid_default + '[plugins."a@m"]\nenabled = 1\n').encode(): "is not a boolean",
            (valid_default + '[plugins."a@m"]\nenabled = "true"\n').encode(): "is not a boolean",
            (valid_default + '[plugins]\n"a@m" = true\n').encode(): "exactly one key, enabled",
            b'[plugins."a@m"]\nenabled = true\n': "must set plugins._default.enabled = true",
            b'[plugins._default]\nenabled = false\n': "must set plugins._default.enabled = true",
            (valid_default + '[plugins.plain]\nenabled = true\n').encode(): "is not one plugin@marketplace ID",
            (valid_default + '[plugins."@m"]\nenabled = true\n').encode(): "is not one plugin@marketplace ID",
            (valid_default + '[plugins."a@"]\nenabled = true\n').encode(): "is not one plugin@marketplace ID",
            (valid_default + '[plugins."a@b@c"]\nenabled = true\n').encode(): "is not one plugin@marketplace ID",
            (valid_default + '[plugins."a\\u0007b@m"]\nenabled = true\n').encode(): "holds a control character",
            (valid_default + '[plugins."a\\tb@m"]\nenabled = true\n').encode(): "holds a control character",
            (valid_default + '[plugins."t@one"]\nenabled = true\n[plugins."t@two"]\nenabled = true\n').encode():
                "enables 't' from more than one marketplace",
        }
        for data, message in cases.items():
            with self.subTest(data=data):
                installed.write_bytes(data)
                self.assert_fails(self.run_converter("--profile", NAME), message)
                path, digest = self.candidate(data)
                self.assert_fails(self.run_converter("--profile-file", str(path), "--expected-sha256", digest), message)

    def test_rejects_invalid_and_unsupported_names(self) -> None:
        self.install_profile()
        for name in ("", "a b", "../caller-owned-worker", "caller-owned-worker.config", "café", "a/b"):
            with self.subTest(name=name):
                self.assert_fails(self.run_converter("--profile", name), "a profile name holds only ASCII")
        for name in ("other", "CALLER-OWNED-WORKER", "caller_owned_worker"):
            with self.subTest(name=name):
                self.assert_fails(self.run_converter("--profile", name), "is not a supported profile")

    def test_special_characters_round_trip_as_data(self) -> None:
        marker = self.work / "PWNED"
        keys = {
            'quote"d@market': True,
            "back\\slash@market": False,
            "single'quote@market": False,
            f"$(touch {marker})@market": True,
            f"`touch {marker}`@market;rm -rf x": False,
            "spaces and.dots@market place": True,
            "ünïcödé@märket": False,
            "#hash=eq[]{}@market": True,
        }
        text = "[plugins._default]\nenabled = true\n" + "".join(
            f"[plugins.{json.dumps(key)}]\nenabled = {str(value).lower()}\n" for key, value in keys.items()
        )
        path, digest = self.candidate(text)
        result = self.run_converter("--profile-file", str(path), "--expected-sha256", digest)
        plugins = self.overlay(result)
        self.assertEqual(plugins, {"_default": {"enabled": True}} | {k: {"enabled": v} for k, v in keys.items()})
        self.assertEqual(list(plugins), ["_default", *keys])
        # The element reaches a program as one argument, byte for byte, and
        # nothing in it runs.
        argv = json.loads(result.stdout)
        echoed = subprocess.run(
            ["python3", "-c", "import json, sys; print(json.dumps(sys.argv[1:]))", *argv],
            cwd=self.work, capture_output=True, text=True, check=True,
        )
        self.assertEqual(json.loads(echoed.stdout), argv)
        self.assertFalse(marker.exists())

    def test_never_writes_or_falls_back_to_the_main_config(self) -> None:
        main = self.codex_home / "config.toml"
        main.write_text(
            'model = "main-model"\n[plugins._default]\nenabled = true\n'
            '[plugins."tricritical@api-bridge-collection"]\nenabled = false\n'
            '[marketplaces.api-bridge-collection]\nsource = "fixture"\n',
            encoding="utf-8",
        )
        before = tree_snapshot(self.codex_home)
        missing = self.run_converter("--profile", NAME)
        self.assert_fails(missing, "does not exist")
        self.assertNotIn("main-model", missing.stderr)
        self.assertEqual(tree_snapshot(self.codex_home), before)

        self.install_profile()
        self.make_packages()
        before = tree_snapshot(self.codex_home)
        for arguments in (
            ("--profile", NAME),
            ("--profile", NAME, "--format", "evidence-json"),
            ("--profile", NAME, *self.preflight()),
        ):
            with self.subTest(arguments=arguments):
                result = self.run_converter(*arguments)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertNotIn("main-model", result.stdout)
                self.assertEqual(tree_snapshot(self.codex_home), before)
        self.assertEqual(self.overlay(self.run_converter("--profile", NAME)),
                         tomllib.loads(PROFILE.read_text(encoding="utf-8"))["plugins"])

    def test_rejects_modified_or_missing_tomlkit(self) -> None:
        source = self.root / "source"
        vendor = source / ".chezmoitemplates/vendor/tomlkit-0.15.2.whl.b64"
        vendor.parent.mkdir(parents=True)
        self.install_profile()
        for replacement in ("", "c3Vic3RpdHV0ZWQgd2hlZWw=", '"); print("leak"); raise SystemExit(0); #'):
            with self.subTest(replacement=replacement):
                vendor.write_text(replacement, encoding="utf-8")
                converter = render_converter(self.root / "substituted", source=source)
                result = subprocess.run(
                    [str(converter), "--profile", NAME], cwd=self.work, capture_output=True, text=True,
                    env={"PATH": os.environ["PATH"], "HOME": str(self.home), "CODEX_HOME": str(self.codex_home)},
                    timeout=30,
                )
                self.assert_fails(result, "bundled TOMLKit integrity check failed")

    def test_runs_isolated_from_python_environment_overrides(self) -> None:
        self.install_profile()
        shadow = self.root / "shadow"
        shadow.mkdir()
        (shadow / "tomlkit.py").write_text("raise SystemExit('shadow tomlkit imported')\n", encoding="utf-8")
        (self.work / "tomlkit.py").write_text("raise SystemExit('cwd tomlkit imported')\n", encoding="utf-8")
        result = subprocess.run(
            [str(self.converter), "--profile", NAME], cwd=self.work, capture_output=True, text=True,
            env={"PATH": os.environ["PATH"], "HOME": str(self.home), "CODEX_HOME": str(self.codex_home),
                 "PYTHONPATH": str(shadow)},
            timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.overlay(result), tomllib.loads(PROFILE.read_text(encoding="utf-8"))["plugins"])

    # Launch preflight -------------------------------------------------------

    def preflight(self, version: str = "codex-cli 0.172.0", session: str = PREFLIGHT_SESSION,
                  cwd: Path | None = None) -> tuple[str, ...]:
        return ("--verify-cwd", str(cwd or self.work), "--codex-version", version, "--session-config", session)

    def make_packages(self, skip: str | None = None, manifest: str = "plugin.json") -> None:
        for name in BRIDGE_PLUGINS:
            if name == skip:
                continue
            version = self.codex_home / "plugins/cache/api-bridge-collection" / name / "1.0.0"
            (version / Path(manifest).parent).mkdir(parents=True, exist_ok=True)
            (version / manifest).write_text("{}\n", encoding="utf-8")

    def write_main(self, extra: str = "") -> None:
        # Top-level keys in extra must come before the first table.
        top = extra if extra.startswith("profile") else ""
        extra = "" if top else extra
        (self.codex_home / "config.toml").write_text(
            top + '[plugins."tricritical@api-bridge-collection"]\nenabled = false\n'
            '[plugins."github@openai-curated"]\nenabled = true\n'
            '[marketplaces.api-bridge-collection]\nsource = "fixture"\n' + extra,
            encoding="utf-8",
        )

    def test_preflight_passes_on_a_prepared_host(self) -> None:
        self.install_profile()
        self.write_main()
        # Accept either manifest layout; rolecasting has only the nested one.
        self.make_packages(skip="rolecasting")
        self.make_packages(manifest=".codex-plugin/plugin.json")
        project = self.work / "repo/sub"
        (self.work / "repo/.codex").mkdir(parents=True)
        project.mkdir()
        (self.work / "repo/.codex/config.toml").write_text(
            '[plugins."tricritical@api-bridge-collection"]\nenabled = true\n', encoding="utf-8")
        result = self.run_converter("--profile", NAME, "--format", "evidence-json", *self.preflight(cwd=project))
        self.assertEqual(result.returncode, 0, result.stderr)
        preflight = json.loads(result.stdout)["launch_preflight"]
        self.assertEqual(preflight["codex_version"], "0.172.0")
        self.assertEqual(preflight["session_config_keys"], ["model", "model_reasoning_effort"])
        self.assertEqual(preflight["cwd"], str(project.resolve()))
        self.assertEqual(preflight["main_config_sha256"],
                         hashlib.sha256((self.codex_home / "config.toml").read_bytes()).hexdigest())
        self.assertEqual(len(preflight["project_configs"]), 1)
        self.assertEqual(preflight["packages"], {key: ["1.0.0"] for key in LOCAL})
        for version in ("0.172.0", "codex-cli 0.173.1", "codex-cli 1.0.0-alpha.1", "0.172.0+build.5"):
            with self.subTest(version=version):
                ok = self.run_converter("--profile", NAME, *self.preflight(version=version))
                self.assertEqual(ok.returncode, 0, ok.stderr)

    # Codex 0.172.0 builds one session layer by inserting each override in
    # turn, so a later whole-table plugins value would replace the profile's
    # table. This is a source-reading conclusion, not an executed result.
    REFUSED_CALLER_OVERRIDES = {
        'plugins={"x@m" = {enabled = true}}': "a caller override sets 'plugins'",
        "plugins.x.enabled=true": "a caller override sets 'plugins.x.enabled'",
        ' "plugins" . "x@m" . enabled = true': "which the profile owns",
        "plugins . x=1": "which the profile owns",
        "'plugins'.x=1": "which the profile owns",
        'profile="other"': "a caller override sets 'profile'",
        "profiles.other.model=\"x\"": "a caller override sets 'profiles.other.model'",
        "no-equals-sign": "is not one KEY=VALUE",
        "=1": "is not one KEY=VALUE",
        "x=1\nplugins={}": "is not one KEY=VALUE",
        'a"b=1': "is not a TOML dotted key",
    }
    REFUSED_SESSION_CONFIGS = {
        '{"plugins": {"x@m": {"enabled": true}}}': "sets 'plugins', which the profile owns",
        '{"plugins.x.enabled": true}': "sets 'plugins.x.enabled', which the profile owns",
        '{" plugins .x": true}': "which the profile owns",
        '{"\\"plugins\\".x": true}': "which the profile owns",
        '{"profiles.other.model": "x"}': "which the profile owns",
    }

    def test_preflight_refuses_competing_plugins_overrides(self) -> None:
        self.install_profile()
        self.write_main()
        self.make_packages()
        for override, message in self.REFUSED_CALLER_OVERRIDES.items():
            with self.subTest(caller_override=override):
                result = self.run_converter("--profile", NAME, *self.preflight(), "--caller-override", "model=\"x\"",
                                            "--caller-override", override)
                self.assert_fails(result, message)
        for session, message in self.REFUSED_SESSION_CONFIGS.items():
            with self.subTest(session_config=session):
                self.assert_fails(self.run_converter("--profile", NAME, *self.preflight(session=session)), message)

    def test_each_key_reading_catches_spellings_the_other_misses(self) -> None:
        # key_roots reads a key two ways: as written (split on ".", then
        # stripped and unquoted) and as a TOML dotted key. Each case below is
        # caught by exactly one reading, so removing either reading fails it.
        #
        # Literal reading only: the TOML reading sees the one quoted segment
        # "plugins.x", or cannot parse a key with a space inside a segment.
        # Caller overrides have no literal-only case beyond the quoted one: a
        # key TOML cannot parse is refused as malformed either way.
        # TOML reading only: a quoted segment with an escape that TOML decodes
        # to "plugins".
        self.install_profile()
        self.write_main()
        self.make_packages()
        cases = {
            "literal": (
                ['"plugins.x"=1'],
                ['{"\\"plugins.x\\"": 1}', '{"plugins.a b": 1}'],
            ),
            "toml": (
                ['"\\u0070lugins".x=1'],
                ['{"\\"\\\\u0070lugins\\".x": 1}'],
            ),
        }
        for reading, (overrides, sessions) in cases.items():
            for override in overrides:
                with self.subTest(reading=reading, caller_override=override):
                    self.assert_fails(
                        self.run_converter("--profile", NAME, *self.preflight(), "--caller-override", override),
                        "a caller override sets",
                    )
            for session in sessions:
                with self.subTest(reading=reading, session_config=session):
                    self.assert_fails(self.run_converter("--profile", NAME, *self.preflight(session=session)),
                                      "which the profile owns")
        # Spellings that both readings catch stay covered too.
        for session in ('{" plugins": 1}', '{"plugins ": 1}', '{"\\"plugins\\".x": 1}'):
            with self.subTest(both_readings=session):
                self.assert_fails(self.run_converter("--profile", NAME, *self.preflight(session=session)),
                                  "which the profile owns")

    def test_preflight_accepts_unrelated_overrides_and_emits_one_table(self) -> None:
        self.install_profile()
        self.write_main()
        self.make_packages()
        plain = self.run_converter("--profile", NAME)
        overrides = ('model="x"', "model_reasoning_effort=high", "pluginsx.enabled=true", "tui.theme='dark'")
        result = self.run_converter("--profile", NAME, "--format", "evidence-json", *self.preflight(),
                                    *[part for override in overrides for part in ("--caller-override", override)])
        self.assertEqual(result.returncode, 0, result.stderr)
        evidence = json.loads(result.stdout)
        self.assertEqual(evidence["argv"], json.loads(plain.stdout))
        self.assertEqual(evidence["argv"][0], "-c")
        self.assertEqual(sum(part == "-c" for part in evidence["argv"]), 1)
        self.assertEqual(evidence["launch_preflight"]["caller_override_keys"],
                         ["model", "model_reasoning_effort", "pluginsx.enabled", "tui.theme"])
        self.assert_fails(self.run_converter("--profile", NAME, "--caller-override", 'model="x"'),
                          "--caller-override requires the launch preflight options", 2)

    def test_preflight_options_go_together(self) -> None:
        self.install_profile()
        options = self.preflight()
        for index in range(0, len(options), 2):
            with self.subTest(option=options[index]):
                partial = options[:index] + options[index + 2:]
                self.assert_fails(self.run_converter("--profile", NAME, *partial), "go together", 2)

    def test_preflight_fails_before_any_dependent_work(self) -> None:
        cases = {
            "old runtime": ({"version": "codex-cli 0.171.9"}, "", "older than 0.172.0"),
            "prerelease of the minimum": ({"version": "0.172.0-alpha.3"}, "", "older than 0.172.0"),
            "unparsable runtime": ({"version": "codex nightly"}, "", "is not a release version"),
            "session plugins": ({"session": '{"plugins": {}}'}, "", "sets 'plugins', which the profile owns"),
            "session plugin path": ({"session": '{"plugins.x.enabled": true}'}, "", "which the profile owns"),
            "session profile": ({"session": '{"profile": "x"}'}, "", "which the profile owns"),
            "session not an object": ({"session": "[]"}, "", "is not a JSON object"),
            "session not JSON": ({"session": "{"}, "", "is not JSON"),
            "legacy selector": ({}, f'profile = "{NAME}"\n', "selects a legacy profile"),
            "legacy table": ({}, f'[profiles.{NAME}]\nmodel = "x"\n', "defines a legacy"),
            "restrictive default": ({}, "[plugins._default]\nenabled = false\n", "restrictive plugins._default"),
            "duplicate in main": ({}, '[plugins."tricritical@provingkit-local"]\nenabled = true\n',
                                  "enables 'tricritical@provingkit-local', a second copy"),
            "unregistered marketplace": ({"main": "[marketplaces.other]\n"}, "", "is not registered"),
        }
        for label, (options, extra, message) in cases.items():
            with self.subTest(case=label):
                self.install_profile()
                if "main" in options:
                    (self.codex_home / "config.toml").write_text(options["main"], encoding="utf-8")
                else:
                    self.write_main(extra)
                self.make_packages()
                preflight = self.preflight(**{k: v for k, v in options.items() if k != "main"})
                self.assert_fails(self.run_converter("--profile", NAME, *preflight), message)

    def test_preflight_rejects_project_conflicts_and_missing_packages(self) -> None:
        self.install_profile()
        self.write_main()
        self.make_packages()
        layer = self.work / ".codex"
        layer.mkdir()
        for text, message in (
            ('[plugins."tricritical@api-bridge-collection"]\nenabled = false\n', "conflicts with the profile"),
            ('[plugins."tricritical@created-by-me-remote"]\nenabled = true\n', "conflicts with the profile"),
            ("[plugins._default]\nenabled = false\n", "conflicts with the profile"),
            ('[plugins."tricritical@elsewhere"]\nenabled = true\n', "a second copy of a plugin"),
            ("[plugins\n", "is not valid TOML"),
        ):
            with self.subTest(project=text):
                (layer / "config.toml").write_text(text, encoding="utf-8")
                self.assert_fails(self.run_converter("--profile", NAME, *self.preflight()), message)
        (layer / "config.toml").unlink()
        self.assertEqual(self.run_converter("--profile", NAME, *self.preflight()).returncode, 0)

        shutil.rmtree(self.codex_home / "plugins/cache/api-bridge-collection/tricritical")
        self.assert_fails(self.run_converter("--profile", NAME, *self.preflight()),
                          "no installed package was found for 'tricritical@api-bridge-collection'")
        (self.codex_home / "plugins/cache/api-bridge-collection/tricritical/1.0.0").mkdir(parents=True)
        self.assert_fails(self.run_converter("--profile", NAME, *self.preflight()), "no installed package")
        missing_cwd = self.preflight(cwd=self.work / "missing")
        self.assert_fails(self.run_converter("--profile", NAME, *missing_cwd), "not an existing absolute directory")

    def test_the_main_codex_home_is_not_read_as_a_project_layer(self) -> None:
        # The main config deliberately disables the bridge copies; a worker
        # started under the Codex home's parent must not see that as a conflict.
        self.install_profile()
        self.write_main()
        self.make_packages()
        result = self.run_converter("--profile", NAME, "--format", "evidence-json", *self.preflight(cwd=self.home))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["launch_preflight"]["project_configs"], [])

    # Plugin policy at the pinned loader boundary ----------------------------

    def test_selection_does_not_depend_on_remote_metadata(self) -> None:
        self.install_profile()
        overlay = self.overlay(self.run_converter("--profile", NAME))
        # The main config as found: bridge copies off, no _default.
        base = {key: {"enabled": False} for key in LOCAL} | {"github@openai-curated": {"enabled": True}}
        effective = merged(base, overlay)
        installed = set(LOCAL) | {"github@openai-curated"}
        cold: dict[str, bool] = {}
        populated = {key: True for key in PERSONAL_REMOTE} | {CURATED_REMOTE: True}
        selected_cold = selected_providers(effective, installed, cold)
        selected_populated = selected_providers(effective, installed, populated)
        self.assertEqual(selected_cold, selected_populated)
        self.assertEqual(selected_cold, set(LOCAL) | {"github@openai-curated"})
        for plugin in BRIDGE_PLUGINS:
            self.assertEqual(sum(key.startswith(plugin + "@") for key in selected_populated), 1, plugin)

    def test_removing_default_lets_remote_metadata_win(self) -> None:
        self.install_profile()
        overlay = self.overlay(self.run_converter("--profile", NAME))
        without_default = {key: value for key, value in overlay.items() if key != "_default"}
        populated = {key: True for key in PERSONAL_REMOTE} | {CURATED_REMOTE: True}
        selected = selected_providers(without_default, set(LOCAL), populated)
        self.assertTrue(set(PERSONAL_REMOTE) <= selected)
        self.assertIn(CURATED_REMOTE, selected)
        self.assertNotEqual(selected, selected_providers(without_default, set(LOCAL), {}))
        # The converter refuses such a profile rather than emitting it.
        text = PROFILE.read_text(encoding="utf-8").replace("[plugins._default]\nenabled = true\n", "")
        path, digest = self.candidate(text)
        self.assert_fails(self.run_converter("--profile-file", str(path), "--expected-sha256", digest),
                          "must set plugins._default.enabled = true")

    def test_unrelated_policy_and_source_restrictions_keep_their_effect(self) -> None:
        self.install_profile()
        overlay = self.overlay(self.run_converter("--profile", NAME))
        base = {"inherited@market": {"enabled": False}}
        unconfigured = {"unrelated@remote-market": True}
        effective = merged(base, overlay)
        installed = set(LOCAL) - {"rolecasting@api-bridge-collection"}
        selected = selected_providers(effective, installed, {}, unconfigured)
        # An unspecified source keeps its own enablement.
        self.assertIn("unrelated@remote-market", selected)
        # _default makes an inherited explicit false effective.
        self.assertNotIn("inherited@market", selected)
        # The profile cannot enable a package that is not available as a source.
        self.assertNotIn("rolecasting@api-bridge-collection", selected)


if __name__ == "__main__":
    unittest.main()
