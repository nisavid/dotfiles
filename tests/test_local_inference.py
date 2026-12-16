"""The local-inference go-to (dotfiles#646): its data, its record, the Codex
profile file, and the OpenCode hook that read it. That the Codex config
modifier leaves providers and profiles alone is covered in
tests/test_modify_private_config.py."""
from __future__ import annotations

import json
import re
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
RULE_PARTIAL = "local-models.tmpl"
CLAUDE_RULE = ROOT / "home/dot_claude/rules/local-models.md.tmpl"
GEMINI_RULES = ROOT / "home/.chezmoitemplates/antigravity-gemini-md.tmpl"
CODEX_AGENTS = ROOT / "home/dot_codex/private_AGENTS.md.tmpl"
GUARD = ': "${GUFO_MODELS_DIR:?set GUFO_MODELS_DIR to a folder outside /home first}"'


def local_inference() -> dict:
    return tomllib.loads(DATA.read_text())["localInference"]


def render(template: Path, home: Path, hostname: str) -> str:
    data = {"chezmoi": {"homeDir": str(home), "os": "linux", "hostname": hostname}}
    return subprocess.run(
        ["chezmoi", "-S", str(ROOT / "home"), "execute-template", "--override-data", json.dumps(data)],
        input=template.read_text(), text=True, capture_output=True, check=True, timeout=10,
    ).stdout


def shell_blocks() -> list[str]:
    return re.findall(r"```sh\n(.*?)```", RECORD.read_text(), re.S)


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

    def test_record_names_every_harness_wired_or_left_out(self) -> None:
        record = RECORD.read_text()
        for harness in ("Codex", "OpenCode", "Claude Code", "shell_gpt", "Pi", "Open WebUI",
                        "Gemini CLI", "Antigravity", "Cursor", "Crush", "Goose", "Hermes",
                        "Continue", "Zed"):
            self.assertIn(harness, record)
        # The source for how Codex finds the profile file.
        self.assertIn("https://developers.openai.com/codex/config-advanced#profiles", record)

    def test_record_serves_the_context_the_harnesses_expect(self) -> None:
        self.assertIn(f"--context {local_inference()['goTo']['contextTokens']}", RECORD.read_text())

    def test_record_names_no_host_paths(self) -> None:
        self.assertNotIn("/srv/", RECORD.read_text())

    # Static checks only: never execute the blocks, which run sudo.
    def test_run_steps_require_and_pass_on_gufo_models_dir(self) -> None:
        blocks = [block for block in shell_blocks() if "GUFO_MODELS_DIR" in block]
        self.assertTrue(blocks)
        for block in blocks:
            lines = block.splitlines()
            # A subshell, so an unset variable stops the whole block even when it
            # is pasted into an interactive shell.
            self.assertEqual(lines[:2], ["(", GUARD], block)
            self.assertEqual(lines[-1], ")", block)
        install = " ".join(block for block in blocks if "gufo model install" in block)
        self.assertIn('GUFO_MODELS_DIR="$GUFO_MODELS_DIR"', install)

    def test_serve_block_leaves_the_server_running(self) -> None:
        serve = [block for block in shell_blocks() if "systemd-run" in block]
        self.assertEqual(len(serve), 1)
        self.assertNotIn("systemctl --user stop", serve[0])
        self.assertTrue(any("systemctl --user stop" in block for block in shell_blocks()))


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


class GlobalRuleTests(unittest.TestCase):
    def rule(self, template: Path, hostname: str) -> str:
        with tempfile.TemporaryDirectory() as home:
            return render(template, Path(home), hostname)

    def test_listed_host_is_told_the_go_to_its_record_and_what_is_not_a_route(self) -> None:
        local = local_inference()
        rule = self.rule(CLAUDE_RULE, local["hosts"][0])
        self.assertTrue(rule.startswith("# Local Models\n\n"))
        for text in (local["goTo"]["runtime"].title(), local["goTo"]["model"],
                     str(RECORD.relative_to(ROOT)), "nisavid/dotfiles", "Ollama"):
            self.assertIn(text, rule)

    def test_antigravity_and_gemini_cli_get_the_same_words_in_the_inlined_file(self) -> None:
        host = local_inference()["hosts"][0]
        body = self.rule(CLAUDE_RULE, host).removeprefix("# Local Models\n\n").strip()
        self.assertIn(f"## Local Models\n\n{body}\n", self.rule(GEMINI_RULES, host))

    def test_codex_includes_the_same_section(self) -> None:
        # The whole Codex template needs the private envelopes, so compare the
        # block that includes the rule with the one Antigravity renders.
        block = re.compile(r'\{\{- with includeTemplate "' + re.escape(RULE_PARTIAL) + r'".*?\{\{- end \}\}', re.S)
        codex = block.findall(CODEX_AGENTS.read_text())
        self.assertEqual(len(codex), 1)
        self.assertEqual(codex, block.findall(GEMINI_RULES.read_text()))

    def test_unlisted_host_is_told_nothing(self) -> None:
        self.assertEqual(self.rule(CLAUDE_RULE, "test-host"), "")
        self.assertNotIn("Local Models", self.rule(GEMINI_RULES, "test-host"))

    def test_record_says_ollama_is_not_a_route_for_agents(self) -> None:
        self.assertIn("Ollama is not a route for agents", " ".join(RECORD.read_text().split()))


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
                "local-inference": {"name": "stale", "settings": {"apiKey": "__STALE_API_KEY__"}},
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
