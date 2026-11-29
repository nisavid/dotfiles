"""Exercise the probe with synthetic page evidence and a private test-only PATH."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


def cli_row(name, enabled=True, scope="synced"):
    return {"id": f"{name}@{scope}", "scope": scope, "enabled": enabled}


def page_row(name, state="enabled", source="fixture", layer="page"):
    return {"name": name, "source": source, "layer": layer, "state": state}


class ProbeTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        command = self.root / "claude"
        command.write_text(
            f"#!{sys.executable}\n"
            "from pathlib import Path\n"
            "import sys\n"
            "Path('cli-started').touch()\n"
            "assert sys.argv[1:] == ['plugin', 'list', '--json']\n"
            "sys.stdout.buffer.write(Path('fixture.json').read_bytes())\n"
        )
        command.chmod(0o700)
        self.page = self.root / "page.json"
        self.raw = self.root / "cli.json"

    def probe(self, page, cli, *options, interpreter_args=()):
        self.page.write_text(json.dumps(page))
        fixture = cli if isinstance(cli, bytes) else json.dumps(cli, indent=2).encode() + b"\n"
        (self.root / "fixture.json").write_bytes(fixture)
        cmd = Path(os.environ["PLUGIN_SYNC_TEST_PREFIX"]) / "bin" / "plugin-sync"
        result = subprocess.run(
            [sys.executable, *interpreter_args, cmd, "probe", "--page", self.page, "--save-cli", self.raw, *options],
            env={**os.environ, "PATH": str(self.root)},
            cwd=self.root, capture_output=True, text=True,
        )
        return result, fixture

    def test_private_comparison_requires_separate_fresh_destinations(self):
        page = {"row_count": 1, "plugins": [page_row("reed")]}
        cli = [cli_row("reed")]
        output = self.root / "comparison.json"
        output.write_bytes(b"existing")
        for collision in (output, self.raw, self.page):
            with self.subTest(destination=collision):
                result, _ = self.probe(page, cli, "--output", collision)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, "")
                self.assertFalse(self.raw.exists())
                self.assertEqual(output.read_bytes(), b"existing")
        output.unlink()
        result, fixture = self.probe(page, cli, "--output", output)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertEqual(json.loads(output.read_bytes())["status"], "match")
        self.assertEqual(output.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.raw.read_bytes(), fixture)

    def test_capture_compares_cli_bytes_if_saved_path_is_replaced(self):
        page = {"row_count": 1, "plugins": [page_row("reed")]}
        replacement = self.root / "replacement.json"
        replacement.write_bytes(b"[]")
        replace_capture = """
import os
from pathlib import Path
import runpy
import sys

capture, replacement = map(Path, sys.argv[1:3])
link = os.link
def publish_then_replace(source, destination):
    link(source, destination)
    if destination == capture:
        replacement.replace(capture)

os.link = publish_then_replace
sys.argv = sys.argv[3:]
runpy.run_path(sys.argv[0], run_name="__main__")
"""
        result, _ = self.probe(page, [cli_row("reed")], interpreter_args=(
            "-I", "-B", "-c", replace_capture, self.raw, replacement))
        self.assertEqual(self.raw.read_bytes(), b"[]")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["status"], "match")

    def test_replays_two_saved_listings_without_starting_the_cli(self):
        cmd = Path(os.environ["PLUGIN_SYNC_TEST_PREFIX"]) / "bin" / "plugin-sync"
        args = [sys.executable, cmd, "probe", "--page", self.page, "--read-cli", self.raw]
        env = {**os.environ, "PATH": ""}
        page = {"rows": [{"name": "reed", "marketplace": "brook", "enabled": True}],
                "has_more": False, "degraded": False}
        self.page.write_text(json.dumps(page))
        raw = json.dumps([cli_row("reed")]).encode()
        self.raw.write_bytes(raw)
        result = subprocess.run(args, env=env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["status"], "match")
        self.assertEqual(self.raw.read_bytes(), raw)
        for change in ({"has_more": True}, {"degraded": 0}, {"row_count": 3},
                       {"rows": [{"name": "reed", "marketplace": "brook", "enabled": 1}]},
                       {"plugins": []}):
            with self.subTest(change=change):
                self.page.write_text(json.dumps(page | change))
                result = subprocess.run(args, env=env, capture_output=True, text=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, "")

    def test_offline_replay_respects_completeness_markers_on_legacy_pages(self):
        cmd = Path(os.environ["PLUGIN_SYNC_TEST_PREFIX"]) / "bin" / "plugin-sync"
        output = self.root / "report.json"
        args = [sys.executable, cmd, "probe", "--page", self.page, "--read-cli", self.raw,
                "--output", output]
        self.raw.write_text(json.dumps([cli_row("reed")]))
        formats = [
            ({"plugins": [page_row("reed")], "row_count": 1}, "match"),
            ({"fields": ["name@marketplace", "display_name", "authored_version"],
              "plugins": [["reed@brook", "Reed", "a"]]}, "inconclusive"),
        ]
        for page, expected in formats:
            for flags in ({}, {"has_more": False, "degraded": False}):
                self.page.write_text(json.dumps({**page, **flags}))
                result = subprocess.run(args, capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(json.loads(output.read_bytes())["status"], expected)
                output.unlink()
            for flags in ({"has_more": True}, {"degraded": True}, {"has_more": 0}):
                with self.subTest(expected=expected, flags=flags):
                    self.page.write_text(json.dumps({**page, **flags}))
                    result = subprocess.run(args, capture_output=True, text=True)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertEqual(result.stdout, "")
                    self.assertFalse(output.exists())

    def test_offline_layer_declaration_covers_every_observed_row(self):
        rows = [page_row("reed"), page_row("moss", layer="desktop")]
        page = {"plugins": rows, "row_count": len(rows)}
        cmd = Path(os.environ["PLUGIN_SYNC_TEST_PREFIX"]) / "bin" / "plugin-sync"
        self.raw.write_text(json.dumps([cli_row("reed")]))
        output = self.root / "report.json"
        args = [cmd, "probe", "--page", self.page, "--read-cli", self.raw, "--output", output]
        for declaration in ({}, {"layers": ["page", "desktop", "unused"]}):
            self.page.write_text(json.dumps({**page, **declaration}))
            result = subprocess.run(args, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(output.read_bytes())["status"], "match")
            output.unlink()
        for layers in (None, ["desktop"], ["page"], ["page", "desktop", "page"]):
            with self.subTest(layers=layers):
                self.page.write_text(json.dumps({**page, "layers": layers}))
                result = subprocess.run(args, capture_output=True, text=True)
                self.assertNotEqual(result.returncode, 0)
                if layers == ["page"]:
                    self.assertIn("page row 2", result.stderr)
                    self.assertIn("moss", result.stderr)
                self.assertEqual(result.stdout, "")
                self.assertFalse(output.exists())

    def test_malformed_portable_row_is_rejected_before_either_mode_uses_cli_evidence(self):
        rows = [page_row("reed"), page_row("moss", layer="page ")]
        self.page.write_text(json.dumps({"plugins": rows, "row_count": len(rows)}))
        saved = self.root / "fixture.json"
        saved.write_text(json.dumps([cli_row("reed")]))
        cmd = Path(os.environ["PLUGIN_SYNC_TEST_PREFIX"]) / "bin" / "plugin-sync"
        for mode, listing in (("--save-cli", self.raw), ("--read-cli", saved),
                              ("--read-cli", self.root / "missing.json")):
            with self.subTest(mode=mode, listing=listing):
                output = listing.with_name(f"{listing.stem}-report.json")
                result = subprocess.run(
                    [sys.executable, cmd, "probe", "--page", self.page,
                     mode, listing, "--output", output],
                    env={**os.environ, "PATH": str(self.root)},
                    cwd=self.root, capture_output=True, text=True,
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("expected nonempty text", result.stderr)
                self.assertEqual(result.stdout, "")
                self.assertFalse((self.root / "cli-started").exists())
                self.assertFalse(self.raw.exists())
                self.assertFalse(output.exists())

    def test_matching_synced_states_and_original_cli_bytes(self):
        rows = [
            page_row("sprig", "disabled") | {
                "version": "2", "skills": {"fold": False}, "installed": "sprig-copy",
                "sha256": "a" * 64,
            },
            page_row("reed", layer="desktop"),
        ]
        cli = [cli_row("sprig", False), cli_row("moss", scope="user")]
        result, fixture = self.probe({"row_count": 2, "plugins": rows}, cli)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.raw.read_bytes(), fixture)
        self.assertEqual(self.raw.stat().st_mode & 0o777, 0o600)
        self.assertEqual(json.loads(result.stdout)["status"], "match")

    def test_differences_preserve_multiplicity_and_disabled_state(self):
        rows = [page_row("sprig"), page_row("sprig"), page_row("reed", "disabled")]
        cli = [cli_row("reed"), cli_row("sprig")]
        result, _ = self.probe({"row_count": 3, "plugins": rows}, cli)
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["status"], "different")
        self.assertEqual(report["page_only"], [
            {"name": "reed", "state": "disabled", "count": 1},
            {"name": "sprig", "state": "enabled", "count": 1},
        ])
        self.assertEqual(report["cli_only"], [
            {"name": "reed", "state": "enabled", "count": 1},
        ])

    def test_report_explains_why_matching_names_cannot_resolve_source(self):
        rows = [page_row("reed", source="spring"), page_row("reed", source="brook")]
        result, _ = self.probe({"row_count": 2, "plugins": rows}, [cli_row("reed")] * 2)
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["status"], "inconclusive")
        self.assertEqual(report["ambiguous_sources"], ["reed"])

    def test_unknown_rows_do_not_erase_known_states_or_attribute_ambiguous_excess(self):
        page = {"row_count": 2, "plugins": [page_row("reed", "disabled"), page_row("reed", "unknown")]}
        disabled = cli_row("reed", False)
        enabled = cli_row("reed")
        for cli, status, missing, extra in (
            ([enabled, enabled], "different", [("disabled", 1)], [("enabled", 1)]),
            ([disabled, enabled], "inconclusive", [], []),
            ([disabled, disabled, enabled], "different", [], [(None, 1)]),
            ([disabled, disabled, enabled, enabled], "different", [], [("enabled", 1), (None, 1)]),
        ):
            with self.subTest(cli=cli):
                self.raw.unlink(missing_ok=True)
                result, _ = self.probe(page, cli)
                self.assertEqual(result.returncode, 0, result.stderr)
                report = json.loads(result.stdout)
                self.assertEqual(report["status"], status)
                self.assertEqual(report["projection"], ["name", "enabled", "multiplicity"])
                self.assertEqual(report["state_unavailable"], ["reed"])
                self.assertEqual(report["page_only"], [
                    {"name": "reed", "state": state, "count": count} for state, count in missing
                ])
                self.assertEqual(report["cli_only"], [
                    {"name": "reed", "state": state, "count": count} for state, count in extra
                ])

    def test_positional_page_compares_names_without_claiming_enabled_state(self):
        page = {"fields": ["name@marketplace", "display_name", "authored_version"],
                "plugins": [["reed@spring", "Reed", "2"]]}
        result, _ = self.probe(page, [cli_row("reed", False)])
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["status"], "inconclusive")
        self.assertEqual(report["projection"], ["name", "multiplicity"])
        self.assertEqual(report["state_unavailable"], ["reed"])

    def test_empty_cli_listing_is_saved_and_reports_missing_page_rows(self):
        page = {"row_count": 1, "plugins": [page_row("reed", "disabled")]}
        raw = b"  []\n"
        result, _ = self.probe(page, raw)
        self.assertEqual(self.raw.read_bytes(), raw)
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["status"], "different")
        self.assertEqual(report["page_only"], [{"name": "reed", "state": "disabled", "count": 1}])
        self.assertEqual(report["cli_only"], [])

    def test_ambiguous_cli_json_is_saved_but_produces_no_comparison(self):
        page = {"plugins": [page_row("reed")], "row_count": 1}
        raw = b'[{"id":"reed@synced","enabled":false,"enabled":true,"scope":"synced"}]'
        result, _ = self.probe(page, raw)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.raw.read_bytes(), raw)
        self.assertEqual(result.stdout, "")
        self.assertIn("duplicate", result.stderr)

    def test_non_page_or_incomplete_inputs_do_not_start_a_comparison(self):
        for page in (
            {"plugins": [{"id": "reed@fixture", "name": "Reed", "enabled": True}]},
            {"plugins": [page_row("reed")], "row_count": 3},
            {"plugins": [page_row("reed", layer="desktop")], "row_count": 1},
            {"result": "unchanged"},
            {"fields": ["other"], "plugins": [["reed@fixture"]]},
        ):
            with self.subTest(page=page):
                result, _ = self.probe(page, [cli_row("reed")])
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, "")
                self.assertFalse(self.raw.exists())

    def test_capture_rejects_incomplete_pages_before_starting_the_cli(self):
        page = {"plugins": [page_row("reed")], "row_count": 1}
        positional = {"fields": ["name@marketplace", "display_name", "authored_version"],
                      "plugins": [["reed@brook", "Reed", "a"]]}
        for capture in (dict(page, has_more=True), dict(page, degraded=True),
                        dict(positional, has_more=True), dict(positional, degraded=True),
                        dict(page, layers=["desktop"])):
            with self.subTest(capture=capture):
                result, _ = self.probe(capture, [cli_row("reed")])
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse((self.root / "cli-started").exists())
                self.assertFalse(self.raw.exists())
                self.assertEqual(result.stdout, "")

    def test_page_diagnostics_locate_invalid_native_and_positional_rows(self):
        native = {"has_more": False, "degraded": False, "rows": [
            {"name": "reed", "marketplace": "brook", "enabled": True},
            {"name": "sprig", "marketplace": "brook ", "enabled": True},
        ]}
        positional = {"fields": ["name@marketplace", "display_name", "authored_version"],
                      "plugins": [["reed@brook", "Reed", "1"], ["sprig @brook", "Sprig", "2"]]}
        for page in (native, positional):
            with self.subTest(page=page):
                result, _ = self.probe(page, [cli_row("reed")])
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("page row 2", result.stderr)
                self.assertIn("sprig", result.stderr)
                self.assertFalse((self.root / "cli-started").exists())
                self.assertFalse(self.raw.exists())

    def test_cli_capture_identifies_malformed_rows_before_scope_filtering(self):
        page = {"row_count": 1, "plugins": [page_row("reed")]}
        malformed = {"id": "sprig@synced ", "scope": "synced ", "enabled": True}
        result, _ = self.probe(page, [cli_row("reed"), malformed])
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("CLI row 2", result.stderr)
        self.assertIn("sprig", result.stderr)
        self.assertEqual(result.stdout, "")

    def test_existing_cli_evidence_is_preserved(self):
        self.raw.write_bytes(b"earlier capture")
        result, _ = self.probe({"row_count": 1, "plugins": [page_row("reed")]},
                               [cli_row("reed")])
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.raw.read_bytes(), b"earlier capture")
        self.assertEqual(result.stdout, "")

    def test_conflicting_cli_scope_and_id_cannot_report_a_match(self):
        row = cli_row("reed")
        row["scope"] = "user"
        result, _ = self.probe({"row_count": 1, "plugins": [page_row("reed")]}, [row])
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")
        self.assertIn("disagree", result.stderr)


if __name__ == "__main__":
    unittest.main()
