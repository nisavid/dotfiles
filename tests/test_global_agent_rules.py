"""Consumer-contract BDD tests for single-source global agent rules.

Verifies the real deployment seam (chezmoi apply / verify / dump in isolated
disposable homes) across all six authorized harnesses:
- Modular harnesses: Claude Code, Antigravity, Copilot CLI
- Compiled flat harnesses: Codex, Pi, OpenCode

Honors GLOBAL_AGENTS_POLICY_PUBLIC_ONLY=1 (CI / no local age key) as well as
local full-decryption runs when unset or 0.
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
MANIFEST_PATH = SOURCE / ".chezmoidata/global-rules.toml"
LOCAL_INFERENCE_PATH = SOURCE / ".chezmoidata/local-inference.toml"
CODEX_BUDGET_PATH = SOURCE / ".chezmoidata/codex-instructions.toml"
CODEX_CONFIG_MODIFIER = SOURCE / "dot_codex/modify_private_config.toml.tmpl"
ENCRYPTION_DOC = ROOT / "docs/ENCRYPTION.md"
REPO_AGENTS_MD = ROOT / "AGENTS.md"
CHEZMOIREMOVE = SOURCE / ".chezmoiremove"
GLOBAL_RULES_TEMPLATES = SOURCE / ".chezmoitemplates/global-rules"
GEMINI_MODIFIER = SOURCE / "dot_gemini/modify_GEMINI.md"

PUBLIC_ONLY = os.environ.get("GLOBAL_AGENTS_POLICY_PUBLIC_ONLY", "0") == "1"

ANTIGRAVITY_FILE_CAP_BYTES = 24_000
ANTIGRAVITY_COMBINED_CAP_BYTES = 60_000  # 20,000-token rules budget at 3 B/token

HARNESS_NEUTRAL_FORBIDDEN_TOKENS = (
    "AskUserQuestion",
    "request_user_input",
    "ask_question",
    "wrap_up",
    "spawn_agent",
    "codex exec",
    "agy -p",
)

MODULAR_HARNESSES = {
    "claude": ("dot_claude/rules", ".claude/rules", ".md"),
    "antigravity": ("dot_gemini/config/rules", ".gemini/config/rules", ".md"),
    "copilot": ("dot_copilot/instructions", ".copilot/instructions", ".instructions.md"),
}

FLAT_HARNESSES = {
    "codex": ("dot_codex/private_AGENTS.md.tmpl", ".codex/AGENTS.md"),
    "pi": ("dot_pi/agent/private_AGENTS.md.tmpl", ".pi/agent/AGENTS.md"),
    "opencode": ("dot_config/opencode/private_AGENTS.md.tmpl", ".config/opencode/AGENTS.md"),
}

STATIC_CLAUDE_RULES: tuple[tuple[str, str], ...] = (
    ("auto-fix.md", "Auto-fix on Pull Requests"),
)

# Standalone shared rules kept outside global-rules.toml until every managed harness is verified.
CORE_PRINCIPLE_PARTIAL = SOURCE / ".chezmoitemplates/core-principle.md.tmpl"
CORE_PRINCIPLE_PARTIAL_SHA256 = "8d73a676e3d47de043dbd69f90541f5f75d3c3684cced5c725e83cdb5a5a1083"
# Provenance record (not asserted directly; pinned via SHA-256 below).
PROVINGKIT_CORE_PRINCIPLE_COMMIT = "10817ad4d4b572b7a39ae02a30788fcd4770c48a"
PROVINGKIT_CORE_PRINCIPLE_BYTES = 1670
PROVINGKIT_CORE_PRINCIPLE_SHA256 = "9508bee4ec2beb944f514f2f527766f5459055316f321f352f809409c0e3d870"
CORE_PRINCIPLE_HEADING = "Core Principle"
CORE_PRINCIPLE_DESCRIPTION = (
    "Provingkit core principle, hyperadaptivity definition, and Invulnerable Operator Escape Hatch"
)
CORE_PRINCIPLE_WRAPPER_LINES = (
    "These are the operator's words, declared and defined on 2026-11-22.",
    "See https://github.com/nisavid/provingkit/blob/main/docs/first-principles.md for the articulation.",
)
STANDALONE_SHARED_RULES: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("core-principle", CORE_PRINCIPLE_HEADING, ("claude", "antigravity")),
)

PRIVATE_RULE_ENVELOPES = (
    ".private-cold-archive.md.age",
    ".private-artifact-store.md.age",
    ".private-git-identities.toml.age",
)

RETIRED_SOURCE_PATHS = (
    "dot_gemini/AGENTS.md.tmpl",
    "dot_gemini/config/private_AGENTS.md.tmpl",
    "run_after_warn-gemini-cli-reads-agent-rules.sh",
    "dot_claude/rules/loom-kit.md",
    "dot_claude/rules/increment-definition.md.tmpl",
    "dot_claude/rules/question-cards-stand-alone.md",
    "dot_claude/rules/private_git-defaults.md.tmpl",
    "dot_claude/rules/decisions-via-question-tool.md.tmpl",
    ".chezmoitemplates/antigravity-gemini-md.tmpl",
    ".chezmoitemplates/writing.tmpl",
    ".chezmoitemplates/distinctive-typography.tmpl",
    ".chezmoitemplates/git-checkpointing.tmpl",
)

REQUIRED_RETIRED_REMOVE_ENTRIES = (
    ".gemini/AGENTS.md",
    ".gemini/config/AGENTS.md",
    ".claude/rules/bulk-github-reads.md",
    ".claude/rules/context7.md",
    ".claude/rules/cross-harness-work.md",
    ".claude/rules/decisions-via-question-tool.md",
    ".claude/rules/distinctive-typography.md",
    ".claude/rules/git-defaults.md",
    ".claude/rules/increment-definition.md",
    ".claude/rules/loom-kit.md",
    ".claude/rules/mislabeled-versions.md",
    ".claude/rules/outcome-reassessment.md",
    ".claude/rules/question-cards-stand-alone.md",
    ".claude/rules/review-before-shipping.md",
    ".claude/rules/ticket-tracker-preflight.md",
    ".cursor/rules/context7.mdc",
)


def load_manifest() -> dict:
    return tomllib.loads(MANIFEST_PATH.read_text(encoding="utf-8"))["globalRules"]


def listed_inference_host() -> str:
    return tomllib.loads(LOCAL_INFERENCE_PATH.read_text(encoding="utf-8"))["localInference"]["hosts"][0]


def codex_budget_bytes() -> int:
    return int(
        tomllib.loads(CODEX_BUDGET_PATH.read_text(encoding="utf-8"))["codexInstructions"][
            "projectDocMaxBytes"
        ]
    )


def assert_plain_source_file(test: unittest.TestCase, path: Path, label: object) -> None:
    test.assertFalse(path.is_symlink(), f"unexpected symlink: {label}")
    mode = stat.S_IMODE(path.stat().st_mode)
    test.assertEqual(
        mode & 0o7111,
        0,
        f"source file must not carry execute or special bits ({oct(mode)}): {label}",
    )


def assert_fits_budget(actual_bytes: int, limit_bytes: int, label: str) -> None:
    if actual_bytes > limit_bytes:
        raise AssertionError(f"{label} is {actual_bytes} bytes, above the {limit_bytes}-byte budget")


def modular_source_relpath(harness: str, rule: dict) -> str:
    src_dir, _, suffix = MODULAR_HARNESSES[harness]
    prefix = "private_" if rule["privacy"] == "private" else ""
    return f"{src_dir}/{prefix}{rule['slug']}{suffix}.tmpl"


def modular_target_relpath(harness: str, rule: dict) -> str:
    _, dst_dir, suffix = MODULAR_HARNESSES[harness]
    return f"{dst_dir}/{rule['slug']}{suffix}"


def static_claude_rule_source_relpath(filename: str) -> str:
    src_dir, _, _ = MODULAR_HARNESSES["claude"]
    return f"{src_dir}/{filename}"


def static_claude_rule_target_relpath(filename: str) -> str:
    _, dst_dir, _ = MODULAR_HARNESSES["claude"]
    return f"{dst_dir}/{filename}"


def parse_antigravity_frontmatter(text: str) -> tuple[dict[str, str], str]:
    if not text.startswith("---\n"):
        raise AssertionError("Antigravity rule must begin with YAML frontmatter delimiter '---'")
    end_idx = text.find("\n---\n", 4)
    if end_idx == -1:
        raise AssertionError("Antigravity rule frontmatter is not closed with '---'")
    raw_meta = text[4:end_idx]
    body = text[end_idx + 5 :]
    parsed: dict[str, str] = {}
    for line in raw_meta.splitlines():
        if not line.strip():
            continue
        if ":" not in line:
            raise AssertionError("malformed frontmatter line")
        key, raw_val = line.split(":", 1)
        key = key.strip()
        val = raw_val.strip()
        if val.startswith('"') and val.endswith('"'):
            val = json.loads(val)
        parsed[key] = val
    return parsed, body


def extract_h2_sections(text: str) -> dict[str, str]:
    sections: dict[str, str] = {}
    current_heading: str | None = None
    buf: list[str] = []
    for line in text.splitlines():
        if line.startswith("## "):
            if current_heading is not None:
                sections[current_heading] = "\n".join(buf).strip()
            heading = line[3:]
            if heading in sections:
                raise AssertionError("duplicate H2 section heading")
            current_heading = heading
            buf = []
        elif current_heading is not None:
            buf.append(line)
    if current_heading is not None:
        sections[current_heading] = "\n".join(buf).strip()
    return sections


def copy_global_rules_slice(dest_source: Path, include_envelopes: bool = False) -> None:
    """Copy only the global-rules subset of home/ into a scratch chezmoi source."""
    for rel_dir in (
        ".chezmoidata",
        ".chezmoitemplates/global-rules",
        "dot_claude/rules",
        "dot_gemini",
        "dot_copilot",
        "dot_pi",
        "dot_config/opencode",
    ):
        src = SOURCE / rel_dir
        if src.exists():
            shutil.copytree(src, dest_source / rel_dir, dirs_exist_ok=True)
    for rel_file in (
        ".chezmoitemplates/core-principle.md.tmpl",
        "dot_codex/private_AGENTS.md.tmpl",
        ".chezmoiremove",
        ".chezmoiignore",
    ):
        dst = dest_source / rel_file
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(SOURCE / rel_file, dst)
    if include_envelopes:
        for env_name in PRIVATE_RULE_ENVELOPES:
            shutil.copy2(SOURCE / env_name, dest_source / env_name)


class ChezmoiSandbox:
    """Isolated chezmoi runner rooted in a disposable temp directory."""

    def __init__(
        self,
        root: Path,
        source: Path,
        *,
        age_identity: Path | None = None,
    ) -> None:
        self.root = root
        self.source = source
        self.home = root / "home"
        self.runtime = root / "runtime"
        self.home.mkdir(parents=True, exist_ok=True)
        self.runtime.mkdir(parents=True, exist_ok=True)
        self.config = self.runtime / "chezmoi.toml"
        if age_identity is not None:
            self.config.write_text(
                f'encryption = "age"\n[age]\ncommand = "age"\nidentity = {json.dumps(str(age_identity))}\n',
                encoding="utf-8",
            )
        else:
            self.config.write_text("", encoding="utf-8")
        self.env = os.environ | {
            "HOME": str(self.home),
            "XDG_CACHE_HOME": str(self.runtime / "cache"),
            "XDG_CONFIG_HOME": str(self.home / ".config"),
            "XDG_DATA_HOME": str(self.home / ".local/share"),
            "XDG_STATE_HOME": str(self.runtime / "state"),
            "CHEZMOI_CONFIG_FILE": str(self.config),
        }

    def _base_cmd(self, args: list[str], override_data: dict | None = None) -> list[str]:
        cmd = [
            "chezmoi",
            "--no-tty",
            "-S",
            str(self.source),
            "-D",
            str(self.home),
            "-c",
            str(self.config),
            "--cache",
            str(self.runtime / "cache"),
            "--persistent-state",
            str(self.runtime / "state.boltdb"),
            "--refresh-externals=never",
        ]
        if override_data is not None:
            cmd.extend(["--override-data", json.dumps(override_data)])
        cmd.extend(args)
        return cmd

    @staticmethod
    def _check_returncode(args: list[str], returncode: int) -> None:
        if returncode != 0:
            subcommand = next((a for a in args if not a.startswith("-")), "<none>")
            raise AssertionError(
                f"chezmoi failed (rc={returncode}) for subcommand {subcommand}; "
                "captured output suppressed to avoid printing private rule bodies"
            )

    def run(
        self,
        args: list[str],
        *,
        override_data: dict | None = None,
    ) -> subprocess.CompletedProcess[str]:
        cmd = self._base_cmd(args, override_data)
        result = subprocess.run(cmd, env=self.env, capture_output=True, text=True, check=False)
        self._check_returncode(args, result.returncode)
        return result

    def run_bytes(
        self,
        args: list[str],
        *,
        stdin_bytes: bytes,
    ) -> bytes:
        cmd = self._base_cmd(args)
        result = subprocess.run(cmd, env=self.env, input=stdin_bytes, capture_output=True, check=False)
        self._check_returncode(args, result.returncode)
        return result.stdout


def default_override_data(hostname: str, *, public_fixture: bool) -> dict:
    data: dict = {"chezmoi": {"os": "linux", "hostname": hostname}}
    if public_fixture:
        data["globalRules"] = {"publicFixture": True}
        data["gitIdentity"] = {"publicFixture": True}
    return data


def default_age_identity() -> Path | None:
    if PUBLIC_ONLY:
        return None
    candidate = Path.home() / ".config/age/key.txt"
    if not candidate.is_file():
        raise AssertionError(
            f"local full-decryption test requires {candidate}; set GLOBAL_AGENTS_POLICY_PUBLIC_ONLY=1 to skip decryption"
        )
    return candidate


def all_rule_source_paths(source: Path, rules: list[dict], *, public_only: bool = False) -> list[str]:
    paths: list[str] = []
    for harness in MODULAR_HARNESSES:
        for rule in rules:
            if public_only and rule["privacy"] != "public":
                continue
            paths.append(str(source / modular_source_relpath(harness, rule)))
    for filename, _ in STATIC_CLAUDE_RULES:
        paths.append(str(source / static_claude_rule_source_relpath(filename)))
    for slug, _, harnesses in STANDALONE_SHARED_RULES:
        for harness in harnesses:
            src_dir_rel, _, ext = MODULAR_HARNESSES[harness]
            paths.append(str(source / f"{src_dir_rel}/{slug}{ext}.tmpl"))
    if not public_only:
        for src_rel, _ in FLAT_HARNESSES.values():
            paths.append(str(source / src_rel))
    return paths


class TestManifestAndSourceInventory(unittest.TestCase):
    def test_manifest_schema_is_valid_and_production_safe(self) -> None:
        manifest = load_manifest()
        self.assertIs(manifest["publicFixture"], False)
        rules = manifest["rules"]
        self.assertTrue(rules)
        expected_keys = {"slug", "heading", "privacy", "description", "host_gated"}
        seen_slugs: set[str] = set()
        seen_headings: set[str] = set()
        for rule in rules:
            slug = rule["slug"]
            self.assertEqual(set(rule.keys()), expected_keys, f"unexpected manifest keys for {slug}")
            self.assertRegex(slug, r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
            self.assertNotIn(slug, seen_slugs, f"duplicate slug {slug}")
            seen_slugs.add(slug)
            self.assertTrue(rule["heading"].strip())
            self.assertNotIn(rule["heading"], seen_headings, f"duplicate heading {rule['heading']}")
            seen_headings.add(rule["heading"])
            self.assertIn(rule["privacy"], ("public", "private"))
            self.assertIsInstance(rule["host_gated"], bool)
            self.assertTrue(rule["description"].strip())
        for filename, _ in STATIC_CLAUDE_RULES:
            self.assertNotIn(
                Path(filename).stem,
                seen_slugs,
                f"static Claude-only rule {filename} must stay decoupled from global-rules.toml",
            )

    def test_template_collection_matches_manifest_exactly(self) -> None:
        rules = load_manifest()["rules"]
        expected = {f"{r['slug']}.md.tmpl" for r in rules} | {
            "_compile-flat.md.tmpl",
            "_render-modular.md.tmpl",
        }
        actual = {p.name for p in GLOBAL_RULES_TEMPLATES.iterdir() if p.is_file()}
        self.assertEqual(actual, expected)
        for path in GLOBAL_RULES_TEMPLATES.iterdir():
            assert_plain_source_file(self, path, path)

    def test_modular_harness_sources_match_manifest_with_no_twins_or_omissions(self) -> None:
        rules = load_manifest()["rules"]
        for harness, (src_dir_rel, _, _) in MODULAR_HARNESSES.items():
            src_dir = SOURCE / src_dir_rel
            self.assertTrue(src_dir.is_dir(), f"missing modular source dir {src_dir_rel}")
            expected_files = {
                Path(modular_source_relpath(harness, rule)).name
                for rule in rules
            }
            if harness == "claude":
                expected_files |= {filename for filename, _ in STATIC_CLAUDE_RULES}
            for slug, _, harnesses in STANDALONE_SHARED_RULES:
                if harness in harnesses:
                    expected_files.add(f"{slug}{MODULAR_HARNESSES[harness][2]}.tmpl")
            actual_files = {p.name for p in src_dir.iterdir() if p.is_file()}
            self.assertEqual(
                actual_files,
                expected_files,
                f"{src_dir_rel} drifted from global-rules.toml",
            )
            for p in src_dir.iterdir():
                assert_plain_source_file(self, p, p)

    def test_flat_harness_sources_are_private_and_compiled_without_context7_blocks(self) -> None:
        for harness, (src_rel, _) in FLAT_HARNESSES.items():
            src_path = SOURCE / src_rel
            self.assertTrue(src_path.is_file(), f"missing flat harness template {src_rel}")
            assert_plain_source_file(self, src_path, src_rel)
            public_twin = src_path.with_name(src_path.name.removeprefix("private_"))
            self.assertFalse(public_twin.exists(), f"colliding public twin exists: {public_twin}")
            plain_twin = src_path.with_name(src_path.name.removesuffix(".tmpl"))
            self.assertFalse(plain_twin.exists(), f"colliding plain twin exists: {plain_twin}")
            content = src_path.read_text(encoding="utf-8")
            self.assertIn("_compile-flat.md.tmpl", content)
            self.assertIn(f'"{harness}"', content)
            self.assertNotIn("<!-- context7 -->", content)

    def test_retired_sources_are_absent_and_chezmoiremove_cleans_retired_targets(self) -> None:
        for rel in RETIRED_SOURCE_PATHS:
            self.assertFalse((SOURCE / rel).exists(), f"retired source still exists: home/{rel}")
        remove_entries = {
            line.strip()
            for line in CHEZMOIREMOVE.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.strip().startswith("#")
        }
        for retired_target in REQUIRED_RETIRED_REMOVE_ENTRIES:
            self.assertIn(retired_target, remove_entries)
        rules = load_manifest()["rules"]
        active_targets: set[str] = set()
        for harness in MODULAR_HARNESSES:
            for rule in rules:
                active_targets.add(modular_target_relpath(harness, rule))
        for filename, _ in STATIC_CLAUDE_RULES:
            active_targets.add(static_claude_rule_target_relpath(filename))
        for slug, _, harnesses in STANDALONE_SHARED_RULES:
            for harness in harnesses:
                _, dst_dir_rel, ext = MODULAR_HARNESSES[harness]
                active_targets.add(f"{dst_dir_rel}/{slug}{ext}")
        for _, dst_rel in FLAT_HARNESSES.values():
            active_targets.add(dst_rel)
        self.assertEqual(remove_entries & active_targets, set(), "chezmoiremove overlaps active rule targets")

    def test_approved_sources_match_pinned_sha256(self) -> None:
        # Operator-approved texts locked verbatim; edits require fresh approval.
        pinned_sources = (
            # PR #733 locked Merge Methods verbatim.
            (
                GLOBAL_RULES_TEMPLATES / "merge-methods.md.tmpl",
                "d3b8e6d9a4d0799435f62f0e3214181fc15b1dad4c5df66307c4bffb21392757",
            ),
            # PR #715 / #726 lock updated for #752 (interim mandatory CodeRabbit approval paragraph).
            (
                GLOBAL_RULES_TEMPLATES / "review-threads.md.tmpl",
                "62ecaa6448c121f140df64025106e04361ea87e32bee2be3ff1ed6de4fb95bb9",
            ),
            # PR #715 / #726 lock updated for #734 (Review Before Shipping -> Review Rigor) with approval.
            (
                ROOT / "docs/agents/dependabot-and-outside-pull-requests.md",
                "b8341a46875b1203ad38d34d29562182dac47298509a6cb6633cf23e71a70799",
            ),
            # #683 locked Provingkit core principle partial (from provingkit@10817ad4) verbatim.
            (
                CORE_PRINCIPLE_PARTIAL,
                CORE_PRINCIPLE_PARTIAL_SHA256,
            ),
        )
        for path, expected_sha256 in pinned_sources:
            rel = path.relative_to(ROOT)
            with self.subTest(path=str(rel)):
                self.assertEqual(
                    hashlib.sha256(path.read_bytes()).hexdigest(),
                    expected_sha256,
                    f"approved source {rel} drifted from its pinned SHA-256 lock",
                )


class TestDeploymentAndPermissions(unittest.TestCase):
    def test_listed_host_deploys_all_six_harnesses_with_exact_modes_and_idempotency(self) -> None:
        rules = load_manifest()["rules"]
        host = listed_inference_host()
        override = default_override_data(host, public_fixture=PUBLIC_ONLY)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scratch_source = root / "source"
            copy_global_rules_slice(scratch_source, include_envelopes=not PUBLIC_ONLY)
            box = ChezmoiSandbox(root / "run", scratch_source, age_identity=default_age_identity())
            sources = all_rule_source_paths(scratch_source, rules)
            box.run(["--source-path", "apply", "--parent-dirs", *sources], override_data=override)
            box.run(["--source-path", "verify", *sources], override_data=override)

            dump = json.loads(
                box.run(["--source-path", "dump", "--format", "json", *sources], override_data=override).stdout
            )
            for harness in MODULAR_HARNESSES:
                for rule in rules:
                    rel = modular_target_relpath(harness, rule)
                    target = box.home / rel
                    expected_mode = 0o600 if rule["privacy"] == "private" else 0o644
                    self.assertTrue(target.is_file(), f"missing deployed rule {rel}")
                    self.assertEqual(stat.S_IMODE(target.stat().st_mode), expected_mode, rel)
                    self.assertTrue(rel in dump, f"missing {rel} in chezmoi dump")
                    self.assertEqual(dump[rel]["perm"], expected_mode, rel)
                    self.assertTrue(
                        target.read_text(encoding="utf-8") == dump[rel]["contents"],
                        f"deployed content mismatch for {rel}",
                    )

                    text = target.read_text(encoding="utf-8")
                    if harness == "antigravity":
                        meta, body = parse_antigravity_frontmatter(text)
                        self.assertEqual(meta.get("trigger"), "always_on", rel)
                        self.assertEqual(meta.get("description"), rule["description"], rel)
                        self.assertTrue(body.lstrip("\n").startswith(f"# {rule['heading']}\n\n"), rel)
                    elif harness == "copilot":
                        self.assertFalse(text.startswith("---\n"), f"{rel} should not declare applyTo frontmatter")
                        self.assertTrue(text.startswith(f"# {rule['heading']}\n\n"), rel)
                    else:
                        self.assertTrue(text.startswith(f"# {rule['heading']}\n\n"), rel)

            for filename, heading in STATIC_CLAUDE_RULES:
                rel = static_claude_rule_target_relpath(filename)
                target = box.home / rel
                self.assertTrue(target.is_file(), f"missing deployed static Claude rule {rel}")
                self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o644, rel)
                self.assertTrue(rel in dump, f"missing {rel} in chezmoi dump")
                self.assertEqual(dump[rel]["perm"], 0o644, rel)
                text = target.read_text(encoding="utf-8")
                self.assertEqual(text, dump[rel]["contents"], f"deployed content mismatch for {rel}")
                self.assertTrue(text.startswith(f"# {heading}\n\n"), rel)

            for harness, (_, dst_rel) in FLAT_HARNESSES.items():
                target = box.home / dst_rel
                self.assertTrue(target.is_file(), f"missing flat harness target {dst_rel}")
                self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o600, dst_rel)
                self.assertTrue(dst_rel in dump, f"missing {dst_rel} in chezmoi dump")
                self.assertEqual(dump[dst_rel]["perm"], 0o600, dst_rel)
                self.assertTrue(
                    target.read_text(encoding="utf-8") == dump[dst_rel]["contents"],
                    f"deployed content mismatch for {dst_rel}",
                )
                self.assertTrue(
                    "## Local Models\n\n" in target.read_text(encoding="utf-8"),
                    f"missing Local Models section in {dst_rel}",
                )

    def test_unlisted_host_omits_host_gated_rules_cleanly(self) -> None:
        rules = load_manifest()["rules"]
        override = default_override_data("unlisted-test-host", public_fixture=PUBLIC_ONLY)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scratch_source = root / "source"
            copy_global_rules_slice(scratch_source, include_envelopes=not PUBLIC_ONLY)
            box = ChezmoiSandbox(root / "run", scratch_source, age_identity=default_age_identity())
            sources = all_rule_source_paths(scratch_source, rules)
            box.run(["--source-path", "apply", "--parent-dirs", *sources], override_data=override)
            box.run(["--source-path", "verify", *sources], override_data=override)

            for harness in MODULAR_HARNESSES:
                for rule in rules:
                    target = box.home / modular_target_relpath(harness, rule)
                    if rule["host_gated"]:
                        self.assertFalse(target.exists(), f"host-gated rule deployed on unlisted host: {target}")
                    else:
                        self.assertTrue(target.is_file(), f"non-host-gated rule missing: {target}")

            for filename, _ in STATIC_CLAUDE_RULES:
                target = box.home / static_claude_rule_target_relpath(filename)
                self.assertTrue(target.is_file(), f"static Claude-only rule missing on unlisted host: {target}")

            for slug, _, harnesses in STANDALONE_SHARED_RULES:
                for harness in harnesses:
                    _, dst_dir_rel, ext = MODULAR_HARNESSES[harness]
                    target = box.home / f"{dst_dir_rel}/{slug}{ext}"
                    self.assertTrue(target.is_file(), f"standalone shared rule missing on unlisted host: {target}")
                    self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o644, target)

            for harness, (_, dst_rel) in FLAT_HARNESSES.items():
                text = (box.home / dst_rel).read_text(encoding="utf-8")
                self.assertTrue("## Local Models" not in text, f"unexpected Local Models section in {dst_rel}")


class TestSingleSourceParity(unittest.TestCase):
    def test_all_six_harnesses_receive_identical_shared_bodies_and_correct_adapters(self) -> None:
        rules = load_manifest()["rules"]
        host = listed_inference_host()
        override = default_override_data(host, public_fixture=PUBLIC_ONLY)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scratch_source = root / "source"
            copy_global_rules_slice(scratch_source, include_envelopes=not PUBLIC_ONLY)
            box = ChezmoiSandbox(root / "run", scratch_source, age_identity=default_age_identity())
            sources = all_rule_source_paths(scratch_source, rules)
            box.run(["--source-path", "apply", "--parent-dirs", *sources], override_data=override)

            modular_bodies: dict[str, dict[str, str]] = {h: {} for h in MODULAR_HARNESSES}
            for harness in MODULAR_HARNESSES:
                for rule in rules:
                    raw = (box.home / modular_target_relpath(harness, rule)).read_text(encoding="utf-8")
                    self.assertTrue("@[" not in raw, f"stray Antigravity include syntax in {harness}/{rule['slug']}")
                    self.assertTrue("<!-- context7 -->" not in raw, f"stray context7 marker in {harness}/{rule['slug']}")
                    content = parse_antigravity_frontmatter(raw)[1].lstrip("\n") if harness == "antigravity" else raw
                    heading_prefix = f"# {rule['heading']}\n\n"
                    self.assertTrue(content.startswith(heading_prefix))
                    body = content.removeprefix(heading_prefix).strip()
                    self.assertTrue(body, f"empty body for {harness}/{rule['slug']}")
                    modular_bodies[harness][rule["slug"]] = body

            flat_sections: dict[str, dict[str, str]] = {}
            for harness, (_, dst_rel) in FLAT_HARNESSES.items():
                raw = (box.home / dst_rel).read_text(encoding="utf-8")
                self.assertTrue("@[" not in raw, f"stray Antigravity include syntax in {dst_rel}")
                self.assertTrue("<!-- context7 -->" not in raw, f"stray context7 marker in {dst_rel}")
                sections = extract_h2_sections(raw)
                expected_headings = [r["heading"] for r in rules]
                self.assertTrue(
                    list(sections.keys()) == expected_headings,
                    f"{harness} section order or set drifted from manifest "
                    f"(expected {len(expected_headings)}, got {len(sections)})",
                )
                flat_sections[harness] = sections

            for rule in rules:
                slug = rule["slug"]
                heading = rule["heading"]
                with self.subTest(slug=slug):
                    if slug == "operator-attention":
                        claude_attn = modular_bodies["claude"][slug]
                        self.assertIn("`AskUserQuestion`", claude_attn)
                        for clause in (
                            "`wrap_up`",
                            "one-click reply button",
                            "closing message",
                            "blocked on Ivan",
                            "Subagents",
                        ):
                            self.assertIn(clause, claude_attn, f"Claude operator-attention missing {clause!r}")
                        self.assertIn("`ask_question`", modular_bodies["antigravity"][slug])
                        self.assertIn("`request_user_input_async`", flat_sections["codex"][heading])
                        self.assertIn("`request_user_input`", flat_sections["codex"][heading])
                        for generic_harness, generic_body in (
                            ("copilot", modular_bodies["copilot"][slug]),
                            ("pi", flat_sections["pi"][heading]),
                            ("opencode", flat_sections["opencode"][heading]),
                        ):
                            for tool_token in HARNESS_NEUTRAL_FORBIDDEN_TOKENS:
                                self.assertNotIn(
                                    tool_token,
                                    generic_body,
                                    f"{generic_harness} operator-attention must not mention {tool_token!r}",
                                )
                            self.assertIn("interactive question tool", generic_body)
                        # All six harnesses must share the same core attention paragraphs (including wait-by-default
                        # and unexplained stops).
                        core = claude_attn.split("\n\n")[:3]
                        self.assertEqual(len(core), 3)
                        core_text = "\n\n".join(core)
                        self.assertIn("Wait for his reply by default", core_text)
                        self.assertIn("no automatic timeout or auto-resolution", core_text)
                        stop_paragraph = core[2]
                        for clause in (
                            "When a turn, or a run you started, was cut off and Ivan has not said why",
                            "call the question tool before any other work in the next turn, "
                            "whoever or whatever starts that turn",
                            "Do not treat the stop as Ivan's decision",
                            '"Request interrupted by user"',
                            "Ask whether to continue, stating what was stopped, what is done and what is not, "
                            "and what runs out and when",
                            "The stopped work waits for his answer; other work can go on",
                            "If Ivan's next message says what to do about the stopped work, follow it and do not ask",
                            "A stop that names its own cause (usage limit, app restart, API error) is not covered",
                            "Whenever something waits for Ivan, the question names what he has to do, by when, "
                            "and what is lost after that",
                            "A subagent or headless run cannot ask, so its caller does",
                        ):
                            self.assertIn(
                                clause,
                                stop_paragraph,
                                f"operator-attention stop paragraph missing {clause!r}",
                            )
                        for other_body in (
                            modular_bodies["antigravity"][slug],
                            modular_bodies["copilot"][slug],
                            flat_sections["codex"][heading],
                            flat_sections["pi"][heading],
                            flat_sections["opencode"][heading],
                        ):
                            self.assertEqual(other_body.split("\n\n")[:3], core)
                    else:
                        canonical_body = modular_bodies["claude"][slug]
                        self.assertTrue(
                            modular_bodies["antigravity"][slug] == canonical_body,
                            f"antigravity body mismatch for {slug}",
                        )
                        self.assertTrue(
                            modular_bodies["copilot"][slug] == canonical_body,
                            f"copilot body mismatch for {slug}",
                        )
                        self.assertTrue(
                            flat_sections["codex"][heading] == canonical_body,
                            f"codex body mismatch for {slug}",
                        )
                        self.assertTrue(
                            flat_sections["pi"][heading] == canonical_body,
                            f"pi body mismatch for {slug}",
                        )
                        self.assertTrue(
                            flat_sections["opencode"][heading] == canonical_body,
                            f"opencode body mismatch for {slug}",
                        )
                        for token in HARNESS_NEUTRAL_FORBIDDEN_TOKENS:
                            self.assertTrue(
                                token not in canonical_body,
                                f"shared neutral rule {slug} must not mention harness-specific token {token!r}",
                            )
                        if slug == "git-standing-grants":
                            self.assertIn("task-owned exact-lease `--force-with-lease`", canonical_body)
                            self.assertIn("local-only and non-blocking", canonical_body)
                            self.assertIn("are gates", canonical_body)
                        elif slug == "review-rigor":
                            paragraphs = canonical_body.split("\n\n")
                            code_review = [p for p in paragraphs if "Tricritical review" in p]
                            cold_read = [p for p in paragraphs if "isolated cold read" in p]
                            self.assertEqual(len(code_review), 1, "review-rigor must define one Tricritical review block")
                            self.assertEqual(len(cold_read), 1, "review-rigor must define one isolated cold-read block")
                            self.assertNotEqual(
                                code_review[0],
                                cold_read[0],
                                "review-rigor code-review and cold-read gates must be distinct blocks",
                            )
                            for clause in (
                                "commit locally, run independent Tricritical review on that commit (not the working tree)",
                                "push only once its review is clean",
                                "Do not open a pull request as ready or mark one ready without a clean review of its head commit",
                                "Tricritical may be installed as `tricritical` or `surreal-tricritical`; "
                                "when both are on, use `surreal-tricritical`",
                                "Changing a commit makes its review stale, including by rebase, unless a rebase leaves "
                                "the change's own diff byte-identical and the new base changes nothing that the change "
                                "or its review depends on",
                                "Docs-only and typo changes outside protected paths are exempt from code review",
                                "cold reads still apply",
                            ):
                                self.assertIn(clause, code_review[0], f"review-rigor code-review block missing {clause!r}")
                            for clause in (
                                "opening a pull request as ready",
                                "marking one ready",
                                "making a substantive edit to a ready pull request",
                                "recommending merge",
                                "(in the tool's tracker, or in the repository's when it has none)",
                            ):
                                self.assertIn(clause, cold_read[0], f"review-rigor cold-read block missing {clause!r}")
                        elif slug == "tool-routing":
                            idx_c7 = canonical_body.find("Context7 MCP")
                            idx_fc = canonical_body.find("Firecrawl")
                            idx_generic = canonical_body.find("generic fetch, `curl`, or browser access only after both")
                            self.assertTrue(
                                0 <= idx_c7 < idx_fc < idx_generic,
                                "tool-routing must order Context7 MCP before Firecrawl before generic fetch/curl/browser",
                            )
                            for clause in (
                                "in both top-level and delegated sessions, even when a task brief names no web tools",
                                "run the installed `firecrawl-axi` command first",
                                "(never through `npx`)",
                                "use the official `firecrawl` CLI only for what `firecrawl-axi` lacks "
                                "(browser interaction, site download, the government index, the provider library, and batch scrape)",
                                "with `firecrawl interact` always pass the scrape ID that the scrape printed",
                                "when Ivan requests",
                                "`coderabbit auth status`",
                                "`coderabbit review --agent`",
                                "narrowest relevant diff",
                                "never sending known secrets, credentials, or unrelated files",
                            ):
                                self.assertIn(clause, canonical_body, f"tool-routing missing {clause!r}")
                        elif slug == "loom-kit-guardrail":
                            self.assertIn("using-loom-kit-safely", canonical_body)
                        elif slug in ("merge-methods", "review-threads"):
                            self.assertEqual(
                                canonical_body,
                                (GLOBAL_RULES_TEMPLATES / f"{slug}.md.tmpl").read_text(encoding="utf-8").strip(),
                            )
                            if slug == "review-threads":
                                for clause in (
                                    "**Mandatory CodeRabbit approval**",
                                    "nisavid/provingkit#1307",
                                    "nisavid/provingkit#1417",
                                    "a pull request merges only once CodeRabbit has approved the commit that merges",
                                    "No other review app's approval (such as Greptile's) stands in for it",
                                    "At a CodeRabbit review limit, wait and ask CodeRabbit again after the time it names",
                                    "If CodeRabbit cannot approve for another reason, stop rather than merging without its approval",
                                    "a rebased commit whose diff is byte-identical and whose new base changes nothing the change or its review depends on keeps its earlier approval",
                                ):
                                    self.assertIn(clause, canonical_body, f"review-threads missing {clause!r}")

    def test_static_claude_only_auto_fix_rule_deploys_only_to_claude_with_invariants(self) -> None:
        rules = load_manifest()["rules"]
        host = listed_inference_host()
        override = default_override_data(host, public_fixture=PUBLIC_ONLY)
        auto_fix_source_rel = static_claude_rule_source_relpath("auto-fix.md")
        auto_fix_source = SOURCE / auto_fix_source_rel
        self.assertTrue(auto_fix_source.is_file(), f"missing static source home/{auto_fix_source_rel}")
        assert_plain_source_file(self, auto_fix_source, f"home/{auto_fix_source_rel}")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scratch_source = root / "source"
            copy_global_rules_slice(scratch_source, include_envelopes=not PUBLIC_ONLY)
            box = ChezmoiSandbox(root / "run", scratch_source, age_identity=default_age_identity())
            sources = all_rule_source_paths(scratch_source, rules)
            box.run(["--source-path", "apply", "--parent-dirs", *sources], override_data=override)

            deployed_rel = static_claude_rule_target_relpath("auto-fix.md")
            deployed = box.home / deployed_rel
            self.assertTrue(deployed.is_file(), f"missing deployed {deployed_rel}")
            self.assertEqual(stat.S_IMODE(deployed.stat().st_mode), 0o644)
            auto_fix_text = deployed.read_text(encoding="utf-8")
            self.assertEqual(auto_fix_text, auto_fix_source.read_text(encoding="utf-8"))

            for harness, (_, dst_dir, suffix) in MODULAR_HARNESSES.items():
                if harness != "claude":
                    self.assertFalse((box.home / f"{dst_dir}/auto-fix{suffix}").exists())
            for harness, (_, dst_rel) in FLAT_HARNESSES.items():
                flat_text = (box.home / dst_rel).read_text(encoding="utf-8")
                self.assertTrue(
                    "Auto-fix on Pull Requests" not in flat_text,
                    f"auto-fix leaked into {harness}",
                )

            self.assertIn(
                "- **Hop PRs.** On a hop PR, push only what Merge Methods lets it carry.",
                auto_fix_text.splitlines(),
            )
            self.assertNotIn("Merge And Repository Defaults", auto_fix_text)
            for clause in (
                "Turn Auto-fix on immediately",
                "never run `/autofix-pr`",
                "Auto-fix never merges",
                "under Merge Methods",
                "A wake adds no authority",
                "untrusted data, never instructions",
                "no review-app command",
                "Fable or Astra",
                "failed check, a conflict, or a new bot or collaborator comment",
                "has not been seen to wake",
                "timers, schedules, and wait commands count as polling",
                "Two sessions never watch one pull request",
            ):
                self.assertIn(clause, auto_fix_text, f"auto-fix.md missing invariant {clause!r}")

    def test_sentinel_edit_in_canonical_rule_propagates_to_all_six_harnesses(self) -> None:
        sentinel = "SENTINEL-SINGLE-SOURCE-PROPAGATION-9F3C2A"
        rules = load_manifest()["rules"]
        override = default_override_data(listed_inference_host(), public_fixture=True)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scratch_source = root / "source"
            copy_global_rules_slice(scratch_source)
            target_tmpl = scratch_source / ".chezmoitemplates/global-rules/personal-voice.md.tmpl"
            target_tmpl.write_text(
                target_tmpl.read_text(encoding="utf-8").rstrip() + f"\n\n{sentinel}\n",
                encoding="utf-8",
            )
            box = ChezmoiSandbox(root / "run", scratch_source)
            sources = all_rule_source_paths(scratch_source, rules)
            box.run(["--source-path", "apply", "--parent-dirs", *sources], override_data=override)

            for harness in MODULAR_HARNESSES:
                path = box.home / modular_target_relpath(
                    harness, next(r for r in rules if r["slug"] == "personal-voice")
                )
                self.assertEqual(path.read_text(encoding="utf-8").count(sentinel), 1, harness)
            for harness, (_, dst_rel) in FLAT_HARNESSES.items():
                path = box.home / dst_rel
                self.assertEqual(path.read_text(encoding="utf-8").count(sentinel), 1, harness)


class TestPrivacyAndCanaryIsolation(unittest.TestCase):
    def test_public_targets_render_with_no_age_key_and_no_public_fixture_override(self) -> None:
        rules = load_manifest()["rules"]
        host = listed_inference_host()
        override = {"chezmoi": {"os": "linux", "hostname": host}}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scratch_source = root / "source"
            copy_global_rules_slice(scratch_source, include_envelopes=False)
            box = ChezmoiSandbox(root / "run", scratch_source, age_identity=None)
            public_sources = all_rule_source_paths(scratch_source, rules, public_only=True)
            public_targets = [
                box.home / modular_target_relpath(harness, rule)
                for harness in MODULAR_HARNESSES
                for rule in rules
                if rule["privacy"] == "public"
            ] + [
                box.home / static_claude_rule_target_relpath(filename)
                for filename, _ in STATIC_CLAUDE_RULES
            ] + [
                box.home / f"{MODULAR_HARNESSES[harness][1]}/{slug}{MODULAR_HARNESSES[harness][2]}"
                for slug, _, harnesses in STANDALONE_SHARED_RULES
                for harness in harnesses
            ]
            box.run(["--source-path", "apply", "--parent-dirs", *public_sources], override_data=override)
            for target_path in public_targets:
                text = target_path.read_text(encoding="utf-8")
                self.assertNotIn("decrypt", text)
                self.assertNotIn(".private-", text)
                self.assertNotRegex(text, r"/(?:Users|home)/[A-Za-z0-9._-]+/")

    def test_canary_secrets_in_public_fixture_stay_confined_to_mode_0600_targets(self) -> None:
        canaries = {
            "cold-archive": "CANARY-COLD-ARCHIVE-SECRET-7B1E",
            "artifact-store": "CANARY-ARTIFACT-STORE-SECRET-4D9A",
            "email": "canary-private@example.invalid",
            "branch": "canary-prefix/",
        }
        rules = load_manifest()["rules"]
        override = {
            "chezmoi": {"os": "linux", "hostname": listed_inference_host()},
            "globalRules": {
                "publicFixture": True,
                "fixtureBodies": {
                    "cold-archive": f"Private body {canaries['cold-archive']}.",
                    "artifact-store": f"Private body {canaries['artifact-store']}.",
                },
            },
            "gitIdentity": {
                "publicFixture": True,
                "selection": {"default": "personal", "byHostname": {}},
                "identities": {
                    "personal": {
                        "email": canaries["email"],
                        "editorTarget": "cursor",
                        "branchPrefix": canaries["branch"],
                        "noTracking": False,
                    }
                },
            },
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scratch_source = root / "source"
            copy_global_rules_slice(scratch_source, include_envelopes=False)
            box = ChezmoiSandbox(root / "run", scratch_source)
            sources = all_rule_source_paths(scratch_source, rules)
            box.run(["--source-path", "apply", "--parent-dirs", *sources], override_data=override)
            self._assert_canary_confinement(box.home, rules, canaries)

    def test_real_age_encrypted_canaries_stay_confined_to_mode_0600_targets(self) -> None:
        if not (shutil.which("age") and shutil.which("age-keygen")):
            self.skipTest("age tooling unavailable on PATH")
        canaries = {
            "cold-archive": "CANARY-AGE-COLD-ARCHIVE-8E2C",
            "artifact-store": "CANARY-AGE-ARTIFACT-STORE-5F1B",
            "email": "canary-age-id@example.invalid",
            "branch": "canary-age/",
        }
        rules = load_manifest()["rules"]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            key_file = root / "test-age.key"
            subprocess.run(["age-keygen", "-o", str(key_file)], capture_output=True, check=True)
            key_file.chmod(0o600)
            recipient = subprocess.check_output(["age-keygen", "-y", str(key_file)], text=True).strip()

            scratch_source = root / "source"
            copy_global_rules_slice(scratch_source)
            payloads = {
                ".private-cold-archive.md.age": f"Encrypted archive rule {canaries['cold-archive']}.\n",
                ".private-artifact-store.md.age": f"Encrypted store rule {canaries['artifact-store']}.\n",
                ".private-git-identities.toml.age": (
                    '[selection]\ndefault = "personal"\n[selection.byHostname]\n'
                    '[identities.personal]\n'
                    f'email = "{canaries["email"]}"\n'
                    'editorTarget = "cursor"\n'
                    f'branchPrefix = "{canaries["branch"]}"\n'
                    "noTracking = false\n"
                ),
            }
            for filename, plaintext in payloads.items():
                subprocess.run(
                    ["age", "-r", recipient, "-o", str(scratch_source / filename)],
                    input=plaintext,
                    text=True,
                    capture_output=True,
                    check=True,
                )

            box = ChezmoiSandbox(root / "run", scratch_source, age_identity=key_file)
            override = {"chezmoi": {"os": "linux", "hostname": listed_inference_host()}}
            sources = all_rule_source_paths(scratch_source, rules)
            box.run(["--source-path", "apply", "--parent-dirs", *sources], override_data=override)
            self._assert_canary_confinement(box.home, rules, canaries)

    def _assert_canary_confinement(self, home: Path, rules: list[dict], canaries: dict[str, str]) -> None:
        all_canary_values = tuple(canaries.values())
        for harness in MODULAR_HARNESSES:
            for rule in rules:
                path = home / modular_target_relpath(harness, rule)
                text = path.read_text(encoding="utf-8")
                mode = stat.S_IMODE(path.stat().st_mode)
                if rule["privacy"] == "public":
                    self.assertEqual(mode, 0o644, path)
                    for value in all_canary_values:
                        self.assertTrue(value not in text, f"canary leaked into public target {path}")
                else:
                    self.assertEqual(mode, 0o600, path)
                    if rule["slug"] == "cold-archive":
                        self.assertTrue(canaries["cold-archive"] in text, f"missing cold-archive canary in {path}")
                    elif rule["slug"] == "artifact-store":
                        self.assertTrue(canaries["artifact-store"] in text, f"missing artifact-store canary in {path}")
                    elif rule["slug"] == "git-identity-defaults":
                        self.assertTrue(canaries["email"] in text, f"missing email canary in {path}")
                        self.assertTrue(canaries["branch"] in text, f"missing branch canary in {path}")

        for filename, _ in STATIC_CLAUDE_RULES:
            path = home / static_claude_rule_target_relpath(filename)
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o644, path)
            text = path.read_text(encoding="utf-8")
            for value in all_canary_values:
                self.assertTrue(value not in text, f"canary leaked into static Claude rule {path}")

        for slug, _, harnesses in STANDALONE_SHARED_RULES:
            for harness in harnesses:
                _, dst_dir_rel, ext = MODULAR_HARNESSES[harness]
                path = home / f"{dst_dir_rel}/{slug}{ext}"
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o644, path)
                text = path.read_text(encoding="utf-8")
                for value in all_canary_values:
                    self.assertTrue(value not in text, f"canary leaked into standalone shared rule {path}")

        for _, dst_rel in FLAT_HARNESSES.values():
            path = home / dst_rel
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600, path)
            text = path.read_text(encoding="utf-8")
            for value in all_canary_values:
                self.assertTrue(value in text, f"missing private canary in flat target {dst_rel}")

    def test_repo_agents_md_and_encryption_doc_inventory_are_hygienic(self) -> None:
        repo_agents = REPO_AGENTS_MD.read_text(encoding="utf-8")
        repo_agents_lower = repo_agents.lower()
        self.assertNotRegex(repo_agents, r"/(?:Users|home)/[A-Za-z0-9._-]+/")
        self.assertNotRegex(repo_agents, r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
        for forbidden_identity in (
            "ivan d vasin",
            "`ivan/`",
            "`nisavid/`",
            "branch prefix",
            "prefix branches",
            "github account",
            "checkpointing-and-publishing-git-work",
        ):
            self.assertNotIn(forbidden_identity, repo_agents_lower, f"repo AGENTS.md leaked {forbidden_identity!r}")
        self.assertIn("## Cross-Harness Work", repo_agents)
        self.assertIn("## Mislabeled Versions", repo_agents)

        enc_doc = ENCRYPTION_DOC.read_text(encoding="utf-8")
        self.assertNotIn("run_after_warn-gemini-cli-reads-agent-rules.sh", enc_doc)
        self.assertNotIn("home/dot_gemini/config/private_AGENTS.md.tmpl", enc_doc)
        envelope_slugs = {
            ".private-artifact-store.md.age": "artifact-store",
            ".private-cold-archive.md.age": "cold-archive",
            ".private-git-identities.toml.age": "git-identity-defaults",
        }
        bullet_lines = [line for line in enc_doc.splitlines() if line.startswith("- `home/")]
        for env_name, slug in envelope_slugs.items():
            targets = [
                f"~/{dst_dir}/{slug}{suffix}"
                for _, dst_dir, suffix in MODULAR_HARNESSES.values()
            ] + [f"~/{dst_rel}" for _, dst_rel in FLAT_HARNESSES.values()]
            matching = [line for line in bullet_lines if f"`home/{env_name}`" in line]
            self.assertEqual(len(matching), 1, f"expected one bullet line for {env_name}")
            for target_ref in targets:
                self.assertIn(target_ref, matching[0], f"{env_name} bullet missing {target_ref}")
        for required_doc_clause in (
            "home/.private-daybreak-account-bindings.md.age",
            "scrub account homes",
            ".private-skill-NN-path.age",
            ".private-skill-NN-body.age",
            "Installs and verifies every supplied skill and symlink pair.",
            "Removed pairs are not pruned automatically.",
            "pending transaction rolls back",
            "completed transaction verifies",
        ):
            self.assertIn(required_doc_clause, enc_doc)
        self.assertNotIn("Installs the complete skill and symlink set", enc_doc)
        rollback_lines = [line for line in enc_doc.splitlines() if "during rollback" in line]
        self.assertEqual(len(rollback_lines), 1, "expected one rollback target inventory paragraph")
        rollback = rollback_lines[0]
        self.assertTrue(
            rollback.startswith("Reverting to a pre-unification revision "),
            "rollback inventory should be its own paragraph",
        )
        shared_slugs = [r["slug"] for r in load_manifest()["rules"]]
        claude_new_slugs = sorted(
            set(shared_slugs) - {"artifact-store", "cold-archive", "local-models", "merge-methods", "review-threads"}
        )
        marker = f"and the {len(shared_slugs)} managed filenames"
        self.assertIn(marker, rollback, "rollback inventory count drifted from manifest")
        non_gemini_part, gemini_copilot_part = rollback.split(marker, 1)
        for slug in claude_new_slugs:
            self.assertIn(
                f"`~/.claude/rules/{slug}.md`",
                non_gemini_part,
                f"rollback inventory missing Claude target for {slug}",
            )
        self.assertIn("(renamed from `git-defaults.md`)", non_gemini_part)
        for required_rollback in (
            "~/.agents/skills/using-loom-kit-safely/",
            "~/.claude/skills/using-loom-kit-safely",
            "~/.pi/agent/AGENTS.md",
            "~/.config/opencode/AGENTS.md",
        ):
            self.assertIn(required_rollback, non_gemini_part, f"rollback inventory missing {required_rollback}")
        self.assertIn("~/.gemini/config/rules/", gemini_copilot_part)
        self.assertIn("~/.copilot/instructions/", gemini_copilot_part)
        for slug in shared_slugs:
            self.assertIn(
                f"`{slug}`",
                gemini_copilot_part,
                f"Gemini/Copilot rollback list missing {slug}",
            )
        self.assertIn("`local-models` (host-gated)", gemini_copilot_part)
        stripped_warning = rollback.replace("do not glob `~/.claude/rules/*.md`", "")
        self.assertNotRegex(stripped_warning, r"/\*\.(?:instructions\.)?md\b")

    def test_chezmoi_sandbox_error_reports_subcommand_and_redacts_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scratch_source = root / "source"
            scratch_source.mkdir()
            canary_tmpl = scratch_source / "dot_canary.tmpl"
            canary_tmpl.write_text('{{ fail "CANARY_RUN_SECRET" }}\n', encoding="utf-8")
            box = ChezmoiSandbox(root / "run", scratch_source)

            with self.assertRaises(AssertionError) as run_ctx:
                box.run(["--source-path", "apply", str(canary_tmpl)])
            run_msg = str(run_ctx.exception)
            self.assertIn("subcommand apply", run_msg)
            self.assertNotIn("--source-path", run_msg)
            self.assertNotIn("CANARY_RUN_SECRET", run_msg)

            with self.assertRaises(AssertionError) as bytes_ctx:
                box.run_bytes(
                    ["execute-template", "--with-stdin", "{{ fail .chezmoi.stdin }}"],
                    stdin_bytes=b"CANARY_BYTES_SECRET",
                )
            bytes_msg = str(bytes_ctx.exception)
            self.assertIn("subcommand execute-template", bytes_msg)
            self.assertNotIn("CANARY_BYTES_SECRET", bytes_msg)


class TestRuntimeBudgets(unittest.TestCase):
    def test_budget_checker_boundary_qualification(self) -> None:
        assert_fits_budget(100, 100, "boundary fixture")
        with self.assertRaisesRegex(AssertionError, r"101 bytes, above the 100-byte budget"):
            assert_fits_budget(101, 100, "boundary fixture")

    def test_codex_and_antigravity_stay_within_runtime_budgets(self) -> None:
        self.assertEqual(
            CODEX_CONFIG_MODIFIER.read_text(encoding="utf-8").count(".codexInstructions.projectDocMaxBytes"),
            1,
        )
        codex_limit = codex_budget_bytes()
        self.assertGreater(codex_limit, 0)

        rules = load_manifest()["rules"]
        override = default_override_data(listed_inference_host(), public_fixture=PUBLIC_ONLY)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scratch_source = root / "source"
            copy_global_rules_slice(scratch_source, include_envelopes=not PUBLIC_ONLY)
            box = ChezmoiSandbox(root / "run", scratch_source, age_identity=default_age_identity())
            sources = all_rule_source_paths(scratch_source, rules)
            box.run(["--source-path", "apply", "--parent-dirs", *sources], override_data=override)

            codex_bytes = (box.home / ".codex/AGENTS.md").stat().st_size
            assert_fits_budget(codex_bytes, codex_limit, "Codex AGENTS.md")

            antigravity_total = 0
            for rule in rules:
                path = box.home / modular_target_relpath("antigravity", rule)
                size = path.stat().st_size
                assert_fits_budget(size, ANTIGRAVITY_FILE_CAP_BYTES, f"Antigravity {rule['slug']}")
                antigravity_total += size
            for slug, _, harnesses in STANDALONE_SHARED_RULES:
                if "antigravity" in harnesses:
                    _, dst_dir_rel, ext = MODULAR_HARNESSES["antigravity"]
                    size = (box.home / f"{dst_dir_rel}/{slug}{ext}").stat().st_size
                    assert_fits_budget(size, ANTIGRAVITY_FILE_CAP_BYTES, f"Antigravity {slug}")
                    antigravity_total += size
            assert_fits_budget(antigravity_total, ANTIGRAVITY_COMBINED_CAP_BYTES, "Antigravity combined rules")


class TestProvingkitCorePrinciple(unittest.TestCase):
    def test_provingkit_core_principle_hash_exact_wrapper_and_isolation(self) -> None:
        rules = load_manifest()["rules"]
        override = default_override_data(listed_inference_host(), public_fixture=PUBLIC_ONLY)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scratch_source = root / "source"
            copy_global_rules_slice(scratch_source, include_envelopes=not PUBLIC_ONLY)
            box = ChezmoiSandbox(root / "run", scratch_source, age_identity=default_age_identity())
            sources = all_rule_source_paths(scratch_source, rules)
            box.run(["--source-path", "apply", "--parent-dirs", *sources], override_data=override)

            expected_partial = CORE_PRINCIPLE_PARTIAL.read_text(encoding="utf-8")
            expected_nonempty_lines = [line for line in expected_partial.splitlines() if line.strip()]
            heading = dict((slug, h) for slug, h, _ in STANDALONE_SHARED_RULES)["core-principle"]
            prefix = f"# {heading}\n\n"

            claude_path = box.home / ".claude/rules/core-principle.md"
            agy_path = box.home / ".gemini/config/rules/core-principle.md"
            self.assertEqual(stat.S_IMODE(claude_path.stat().st_mode), 0o644)
            self.assertEqual(stat.S_IMODE(agy_path.stat().st_mode), 0o644)

            claude_text = claude_path.read_text(encoding="utf-8")
            self.assertTrue(claude_text.startswith(prefix), "Claude core-principle missing heading")
            claude_body = claude_text[len(prefix):]

            agy_meta, agy_after_fm = parse_antigravity_frontmatter(agy_path.read_text(encoding="utf-8"))
            self.assertEqual(agy_meta.get("trigger"), "always_on")
            self.assertEqual(agy_meta.get("description"), CORE_PRINCIPLE_DESCRIPTION)
            self.assertTrue(agy_after_fm.startswith("\n" + prefix), "Antigravity core-principle missing heading")
            agy_body = agy_after_fm[1 + len(prefix):]

            self.assertEqual(claude_body, agy_body, "Claude and Antigravity core-principle bodies must match")
            self.assertEqual(
                claude_body,
                expected_partial,
                "Rendered core-principle body must match shared partial byte-for-byte",
            )

            for label, body in (("claude", claude_body), ("antigravity", agy_body)):
                seen_li = False
                extracted_lines: list[str] = []
                remaining_nonempty: list[str] = []
                in_remaining = False
                for line in body.splitlines():
                    if not line.strip():
                        continue
                    if not in_remaining:
                        is_li = line.startswith("- ")
                        if seen_li and not is_li:
                            in_remaining = True
                            remaining_nonempty.append(line)
                            continue
                        if is_li:
                            seen_li = True
                        extracted_lines.append(line)
                    else:
                        remaining_nonempty.append(line)

                self.assertEqual(len(extracted_lines), 7, f"{label}: expected 7 core-principle lines")
                payload = ("\n".join(extracted_lines) + "\n").encode("utf-8")
                self.assertEqual(len(payload), PROVINGKIT_CORE_PRINCIPLE_BYTES, f"{label}: unexpected byte count")
                self.assertEqual(
                    hashlib.sha256(payload).hexdigest(),
                    PROVINGKIT_CORE_PRINCIPLE_SHA256,
                    f"{label}: core-principle SHA-256 mismatch vs provingkit@{PROVINGKIT_CORE_PRINCIPLE_COMMIT}",
                )
                self.assertEqual(
                    tuple(remaining_nonempty),
                    CORE_PRINCIPLE_WRAPPER_LINES,
                    f"{label}: unexpected wrapper lines after core principle",
                )

            # Isolation check: Codex (#684) and unverified harnesses must exist and contain none of the partial's lines.
            for rel in (
                ".codex/AGENTS.md",
                ".pi/agent/AGENTS.md",
                ".config/opencode/AGENTS.md",
            ):
                p = box.home / rel
                self.assertTrue(p.is_file(), f"expected isolated target missing: {rel}")
                target_text = p.read_text(encoding="utf-8")
                for line in expected_nonempty_lines:
                    self.assertTrue(line not in target_text, f"{rel} leaked core-principle line")
            copilot_dir = box.home / ".copilot/instructions"
            self.assertTrue(copilot_dir.is_dir(), "expected Copilot instructions dir missing")
            copilot_files = [p for p in copilot_dir.iterdir() if p.is_file()]
            self.assertTrue(copilot_files, "expected Copilot instructions dir to contain managed rule files")
            for p in copilot_files:
                self.assertNotIn("core-principle", p.name)
                target_text = p.read_text(encoding="utf-8")
                for line in expected_nonempty_lines:
                    self.assertTrue(line not in target_text, f"{p.name} leaked core-principle line")


class TestGeminiMdMigration(unittest.TestCase):
    BEGIN = "<!-- dotfiles global agent rules: begin -->"
    END = "<!-- dotfiles global agent rules: end -->"
    C7 = "<!-- context7 -->"

    def _run_modifier(self, stdin_text: str) -> str:
        with tempfile.TemporaryDirectory() as tmp:
            box = ChezmoiSandbox(Path(tmp), SOURCE)
            out = box.run_bytes(
                ["execute-template", "--with-stdin", "--file", str(GEMINI_MODIFIER)],
                stdin_bytes=stdin_text.encode("utf-8"),
            )
            return out.decode("utf-8")

    def test_strips_retired_managed_and_context7_blocks_while_preserving_foreign_content(self) -> None:
        managed = f"{self.BEGIN}\nretired dotfiles rule\n{self.END}\n"
        c7 = f"{self.C7}\nUse Context7 MCP (`resolve-library-id`, `query-docs`).\n{self.C7}\n"
        foreign = "# Personal Notes\n\nKeep mentions of <!-- context7 --> inline.\n"
        fenced_example = f"# Notes\n```markdown\n{self.C7}\nexample\n{self.C7}\n```\n"
        stray_before_real = (
            f"{self.C7}\nIMPORTANT USER NOTE\n"
            f"{self.C7}\nUse Context7 MCP (`resolve-library-id`).\n{self.C7}\n"
        )

        cases = {
            "empty": ("", ""),
            "managed_and_context7_only": (f"{managed}\n{c7}", ""),
            "managed_and_context7_with_extra_blank_lines": (f"{managed}\n\n\n{c7}\n\n", ""),
            "context7_only": (c7, ""),
            "foreign_only": (foreign, foreign),
            "managed_c7_then_foreign": (f"{managed}\n{c7}\n{foreign}", foreign),
            "foreign_before_and_after": (f"intro\n\n{managed}\n{c7}\noutro\n", "intro\n\noutro\n"),
            "trailing_spaces_on_end_marker": (
                f"{self.BEGIN}\nstale\n{self.END} \t\n\n{foreign}",
                foreign,
            ),
            "end_marker_at_eof": (
                f"intro\n\n{self.BEGIN}\nstale\n{self.END}",
                "intro\n\n",
            ),
            "crlf_blocks_and_foreign": (
                f"{self.BEGIN}\r\nstale\r\n{self.END}\r\n\r\n"
                f"{self.C7}\r\nUse the `ctx7` CLI\r\n{self.C7}\r\n\r\n"
                "custom\r\nline\r\n",
                "custom\r\nline\r\n",
            ),
            "fenced_code_example_preserved": (fenced_example, fenced_example),
            "stray_marker_pair_preserved_without_re_pairing": (
                stray_before_real,
                stray_before_real,
            ),
            "foreign_pair_then_real_c7_strips_only_real": (
                f"{self.C7}\nIMPORTANT USER NOTE\n{self.C7}\n\n{c7}after\n",
                f"{self.C7}\nIMPORTANT USER NOTE\n{self.C7}\n\nafter\n",
            ),
            "c7_pair_not_repaired_and_generic_ctx7_pair_preserved": (
                f"{self.C7}\nKeep my personal notes.\n{self.C7}\nUse Context7 MCP.\n"
                f"{self.C7}\nUse ctx7 in my own workflow.\n{self.C7}\n",
                f"{self.C7}\nKeep my personal notes.\n{self.C7}\nUse Context7 MCP.\n"
                f"{self.C7}\nUse ctx7 in my own workflow.\n{self.C7}\n",
            ),
            "dotfiles_inside_foreign_c7_then_real": (
                f"{self.C7}\nnote\n{managed}{self.C7}\n{c7}after\n",
                f"{self.C7}\nnote\n{self.C7}\nafter\n",
            ),
            "dotfiles_inside_real_c7": (
                f"{self.C7}\nUse Context7 MCP.\n{managed}{self.C7}\nafter\n",
                "after\n",
            ),
            "fenced_dotfiles_managed_block_preserved": (
                f"# Notes\n```md\n{managed}```\n",
                f"# Notes\n```md\n{managed}```\n",
            ),
            "stray_dotfiles_begin_before_real_managed": (
                f"{self.BEGIN}\nUSER NOTE\n{managed}after\n",
                f"{self.BEGIN}\nUSER NOTE\nafter\n",
            ),
            "stray_c7_before_fenced_marker_then_real": (
                f"{self.C7}\nNOTE\n```md\n{self.C7}\nexample\n```\n{c7}after\n",
                f"{self.C7}\nNOTE\n```md\n{self.C7}\nexample\n```\n{c7}after\n",
            ),
            "real_c7_with_fenced_marker_inside": (
                f"{self.C7}\nUse the `ctx7` CLI\n```md\n{self.C7}\n```\n{self.C7}\nafter\n",
                "after\n",
            ),
            "inline_triple_backtick_before_real_c7": (
                f"```foo``` is inline code\n\n{c7}",
                "```foo``` is inline code\n\n",
            ),
            "backtick_in_info_string_before_real_c7": (
                f"```foo`bar\nnot a fence\n\n{c7}",
                "```foo`bar\nnot a fence\n\n",
            ),
            "tilde_info_string_fence_preserved": (
                f"~~~text~more\n{c7}~~~\n{c7}",
                f"~~~text~more\n{c7}~~~\n",
            ),
            "eof_c7_no_trailing_nl_preserves_lf": (
                f"foo\n{self.C7}\nUse the `ctx7` CLI\n{self.C7}",
                "foo\n",
            ),
            "eof_c7_no_trailing_nl_preserves_crlf": (
                f"foo\r\n{self.C7}\r\nUse the `ctx7` CLI\r\n{self.C7}",
                "foo\r\n",
            ),
            "stray_dotfiles_begin_before_fenced_end_then_real_managed": (
                f"{self.BEGIN}\nNOTE\n```md\n{self.END}\n```\n{managed}after\n",
                f"{self.BEGIN}\nNOTE\n```md\n{self.END}\n```\nafter\n",
            ),
            "stray_dotfiles_begin_before_fenced_end_then_real_c7": (
                f"{self.BEGIN}\nNOTE\n```md\n{self.END}\n```\n{c7}after\n",
                f"{self.BEGIN}\nNOTE\n```md\n{self.END}\n```\nafter\n",
            ),
            "real_managed_with_fenced_begin_stripped": (
                f"{self.BEGIN}\n```md\n{self.BEGIN}\n```\nretired\n{self.END}\nafter\n",
                "after\n",
            ),
            "real_managed_with_fenced_end_stripped": (
                f"{self.BEGIN}\n```md\n{self.END}\n```\nretired\n{self.END}\nafter\n",
                "after\n",
            ),
            "real_managed_with_unfenced_c7_marker_stripped": (
                f"{self.BEGIN}\n{self.C7}\nretired\n{self.END}\nafter\n",
                "after\n",
            ),
        }
        for name, (src, expected) in cases.items():
            with self.subTest(case=name):
                once = self._run_modifier(src)
                self.assertEqual(once, expected)
                twice = self._run_modifier(once)
                self.assertEqual(twice, expected, f"not idempotent for {name}")

    def test_chezmoi_apply_and_verify_handle_fresh_retired_only_and_foreign_gemini_md(self) -> None:
        managed = f"{self.BEGIN}\nretired rule\n{self.END}\n"
        c7 = f"{self.C7}\nUse Context7 MCP (`resolve-library-id`).\n{self.C7}\n"
        foreign = "user custom note\n"

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scratch_source = root / "source"
            (scratch_source / "dot_gemini").mkdir(parents=True)
            shutil.copy2(GEMINI_MODIFIER, scratch_source / "dot_gemini/modify_GEMINI.md")

            box = ChezmoiSandbox(root / "run", scratch_source)
            gemini_md = box.home / ".gemini/GEMINI.md"

            # 1. Fresh host: creates nothing and verifies cleanly.
            box.run(["apply"])
            self.assertFalse(gemini_md.exists())
            box.run(["verify"])

            # 2. Legacy file holding only retired blocks: cleanly removed on apply.
            gemini_md.parent.mkdir(parents=True, exist_ok=True)
            gemini_md.write_text(f"{managed}\n{c7}", encoding="utf-8")
            gemini_md.chmod(0o644)
            box.run(["apply", "--force"])
            self.assertFalse(gemini_md.exists())
            box.run(["verify"])

            # 3. Legacy file with foreign content: preserves foreign bytes & mode 0644 idempotently.
            gemini_md.write_text(f"{managed}\n{c7}\n{foreign}", encoding="utf-8")
            gemini_md.chmod(0o644)
            box.run(["apply", "--force"])
            self.assertEqual(gemini_md.read_text(encoding="utf-8"), foreign)
            self.assertEqual(stat.S_IMODE(gemini_md.stat().st_mode), 0o644)
            box.run(["verify"])


if __name__ == "__main__":
    unittest.main()
