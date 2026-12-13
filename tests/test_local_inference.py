"""The local-inference go-to (dotfiles#646): its data, its record, the Codex
profile file, and the OpenCode hook that read it. That the Codex config
modifier leaves providers and profiles alone is covered in
tests/test_modify_private_config.py."""
from __future__ import annotations

import json
import subprocess
import tempfile
import tomllib
import unittest
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).parents[1]
DATA = ROOT / "home/.chezmoidata/local-inference.toml"
RECORD = ROOT / "docs/local-inference/README.md"
HOOK = ROOT / "home/run_after_update-opencode-local-inference.sh.tmpl"
CODEX_PROFILE = ROOT / "home/dot_codex/private_local-inference.config.toml.tmpl"
IGNORE = ROOT / "home/.chezmoiignore"
CODEX_PROFILE_TARGET = ".codex/local-inference.config.toml"


def local_inference() -> dict:
    return tomllib.loads(DATA.read_text())["localInference"]


def render(template: Path, home: Path, hostname: str) -> str:
    data = {"chezmoi": {"homeDir": str(home), "os": "linux", "hostname": hostname}}
    return subprocess.run(
        ["chezmoi", "-S", str(ROOT / "home"), "execute-template", "--override-data", json.dumps(data)],
        input=template.read_text(), text=True, capture_output=True, check=True, timeout=10,
    ).stdout


def rendered_hook(home: Path, hostname: str) -> str:
    return render(HOOK, home, hostname)


class DataAndRecordTests(unittest.TestCase):
    def test_go_to_is_a_loopback_endpoint(self) -> None:
        url = urlsplit(local_inference()["goTo"]["baseUrl"])
        self.assertEqual(url.scheme, "http")
        self.assertEqual(url.hostname, "127.0.0.1")
        self.assertTrue(url.path.endswith("/v1"))

    def test_record_names_every_runtime_and_the_go_to(self) -> None:
        record = RECORD.read_text()
        go_to = local_inference()["goTo"]
        for runtime in ("Gufo", "HRX Loom", "Radiance", "Lemonade", "Ollama"):
            self.assertIn(runtime, record)
        for follow_up in ("#685", "#686"):
            self.assertIn(follow_up, record)
        self.assertIn(go_to["baseUrl"], record)
        self.assertIn(go_to["model"], record)
        self.assertIn(f"Reviewed {local_inference()['reviewed']}", record)

    def test_record_names_every_harness_left_out(self) -> None:
        record = RECORD.read_text()
        for harness in ("Codex", "OpenCode", "Claude Code", "shell_gpt", "Pi", "Open WebUI",
                        "Gemini CLI", "Antigravity", "Cursor", "Crush", "Goose", "Hermes",
                        "Continue", "Zed"):
            self.assertIn(harness, record)

    def test_record_serves_the_context_the_harnesses_expect(self) -> None:
        self.assertIn(f"--context {local_inference()['goTo']['contextTokens']}", RECORD.read_text())

    def test_record_names_no_host_paths(self) -> None:
        self.assertNotIn("/srv/", RECORD.read_text())


class CodexProfileTests(unittest.TestCase):
    def test_profile_carries_the_go_to_and_its_window(self) -> None:
        local = local_inference()
        go_to = local["goTo"]
        with tempfile.TemporaryDirectory() as home:
            profile = tomllib.loads(render(CODEX_PROFILE, Path(home), local["hosts"][0]))
        self.assertEqual(profile["model"], go_to["model"])
        self.assertEqual(profile["model_provider"], go_to["providerId"])
        self.assertEqual(profile["model_context_window"], go_to["contextTokens"])
        self.assertLess(profile["model_auto_compact_token_limit"] + go_to["outputTokens"],
                        go_to["contextTokens"])
        self.assertEqual(
            profile["model_providers"],
            {go_to["providerId"]: {"name": go_to["name"], "base_url": go_to["baseUrl"],
                                   "wire_api": go_to["wireApi"]}},
        )

    def test_profile_deploys_to_listed_hosts_only(self) -> None:
        with tempfile.TemporaryDirectory() as home:
            listed = render(IGNORE, Path(home), local_inference()["hosts"][0]).splitlines()
            unlisted = render(IGNORE, Path(home), "test-host").splitlines()
        self.assertNotIn(CODEX_PROFILE_TARGET, listed)
        self.assertIn(CODEX_PROFILE_TARGET, unlisted)


class OpenCodeHookTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.home = Path(directory.name)
        self.config = self.home / ".config/opencode/opencode.json"
        self.config.parent.mkdir(parents=True)

    def run_hook(self, hostname: str) -> None:
        script = rendered_hook(self.home, hostname)
        subprocess.run(["bash", "-c", script], check=True, timeout=10)

    def test_listed_host_gets_the_go_to_provider_and_keeps_the_rest(self) -> None:
        original = {
            "$schema": "https://opencode.ai/config.json",
            "model": "other/model",
            "mcp": {"context7": {"type": "remote"}},
            "providers": {
                "other": {"name": "Other"},
                "local-inference": {"name": "stale", "settings": {"apiKey": "x"}},
            },
        }
        self.config.write_text(json.dumps(original))
        local = local_inference()
        go_to = local["goTo"]
        self.run_hook(local["hosts"][0])
        once = self.config.read_text()
        parsed = json.loads(once)
        self.assertEqual(parsed["model"], "other/model")
        self.assertEqual(parsed["mcp"], original["mcp"])
        self.assertEqual(parsed["providers"]["other"], {"name": "Other"})
        provider = parsed["providers"][go_to["providerId"]]
        self.assertEqual(provider["settings"], {"baseURL": go_to["baseUrl"]})
        self.assertEqual(provider["package"], "@opencode/ai/providers/openai-compatible")
        model = provider["models"][go_to["model"]]
        self.assertEqual(model["modelID"], go_to["model"])
        self.assertEqual(model["limit"], {"context": go_to["contextTokens"], "output": go_to["outputTokens"]})
        self.assertEqual(self.config.stat().st_mode & 0o777, 0o600)
        self.run_hook(local["hosts"][0])
        self.assertEqual(self.config.read_text(), once)

    def test_unlisted_host_missing_file_and_symlink_are_left_alone(self) -> None:
        original = '{"mcp": {}}'
        self.config.write_text(original)
        self.run_hook("test-host")
        self.assertEqual(self.config.read_text(), original)

        host = local_inference()["hosts"][0]
        self.config.unlink()
        self.run_hook(host)
        self.assertFalse(self.config.exists())

        target = self.home / "elsewhere.json"
        target.write_text(original)
        self.config.symlink_to(target)
        self.run_hook(host)
        self.assertEqual(target.read_text(), original)
        self.assertTrue(self.config.is_symlink())


if __name__ == "__main__":
    unittest.main()
