import os
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

COMMAND = Path(os.environ["PLUGIN_SYNC_TEST_PREFIX"]) / "bin" / "plugin-sync"


class InventoryCommands(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.baseline = self.root / "baseline.md"
        self.baseline.write_text("Policy on paper.\n")
        self.row = {"name": "Paper dial", "want": "enabled", "sources": ["ink", "chalk"],
                    "versions": "follow-listing", "cite": {"line": 1, "text": "Policy on paper."}}
        self.rules = {"format": 1, "counts": {"page": [1, 9]}, "rules": [self.row]}

    def invoke(self, action, *options):
        table = self.root / "table.json"
        table.write_text(json.dumps(self.rules))
        return subprocess.run([COMMAND, action, "--table", table,
                               "--baseline", self.baseline, *options],
                              capture_output=True, text=True)

    def test_policy_is_tied_to_the_cited_line(self):
        self.assertEqual(self.invoke("validate").returncode, 0)
        self.baseline.write_text("A different policy.\n")
        result = self.invoke("validate")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("citation", result.stderr)

    def test_rejects_malformed_or_conflicting_policy(self):
        for update in ({"want": "maybe"}, {"want": 1}, {"versions": "frozen"},
                       {"typo": True}, {"sources": []}, {"layer": "absent"},
                       {"single_entry": 1}, {"skills": {"fold": "off"}},
                       {"forbidden_versions": ["v", "v"]}, {"archive": "../parcel.zip"}):
            with self.subTest(update=update):
                self.rules["rules"] = [self.row | update]
                self.assertNotEqual(self.invoke("validate").returncode, 0)
        self.rules["rules"] = [self.row, self.row | {"sources": ["chalk"]}]
        self.assertNotEqual(self.invoke("validate").returncode, 0)
        self.rules["rules"] = [self.row]
        self.rules["counts"] = {"page": [True, 20]}
        self.assertNotEqual(self.invoke("validate").returncode, 0)

    def diff(self, read, *options):
        path = self.root / "saved.json"
        path.write_text(json.dumps(read))
        return self.invoke("diff", "--read", path, *options)

    def test_reports_distinct_findings_and_preserves_source_identity(self):
        self.rules["counts"].update(synced=[1, 1], desktop=[1, 4])
        self.rules["rules"] += [
            self.row | {"name": "Velvet wheel", "want": "disabled"},
            self.row | {"name": "Paper dial", "sources": ["wax"], "want": "absent"},
            self.row | {"name": "Marble"},
            self.row | {"name": "Twig", "allowed_states": ["awaiting-link"]},
        ]
        def seen(name, source, state="enabled", layer="page"):
            return dict(name=name, source=source, state=state, layer=layer)
        rows = [seen("Paper dial", "chalk", layer="synced"), seen("Paper dial", "ink", layer="desktop"),
                seen("Paper dial", "wax", "disabled"), seen("Velvet wheel", "ink"),
                seen("Twig", "ink", "awaiting-link"), seen("Bell", "paint")]
        result = self.diff({"row_count": len(rows), "plugins": rows})
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        for key, names in {"missing": ["Marble"], "extra": ["Paper dial"],
                           "duplicate": ["Paper dial"], "state_mismatch": ["Velvet wheel"],
                           "unclassified": ["Bell"]}.items():
            self.assertEqual([item["name"] for item in report[key]], names)
        self.assertEqual(report["baseline_sha256"], hashlib.sha256(self.baseline.read_bytes()).hexdigest())

    def test_inventory_checks_include_disabled_entries_and_read_archive_bytes(self):
        import zipfile
        self.rules["rules"][0] |= {"single_entry": True, "forbidden_versions": ["x.7"],
                                   "skills": {"fold": False}, "archive": "sample.zip"}
        bundle = self.root / "sample.zip"
        with zipfile.ZipFile(bundle, "w") as stream:
            stream.writestr("contents", b"paper")
        bindings = {}
        rows = []
        for key, data, version, state, switch in [
                ("left", b"paper", "x.8", "enabled", False),
                ("right", b"patched", "x.7", "disabled", True)]:
            tree = self.root / key
            tree.mkdir()
            (tree / "contents").write_bytes(data)
            bindings[key] = key
            rows.append(dict(name="Paper dial", source="ink", layer="page", state=state,
                             skills={"fold": switch}, version=version, installed=key))
        paths = self.root / "copies.json"
        paths.write_text(json.dumps(bindings))
        result = self.diff({"plugins": rows, "row_count": 2}, "--store", self.root,
                           "--installations", paths)
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual([(c["check"], c["ok"]) for c in report["checks"]],
                         [("single_entry", False), ("forbidden_version", True), ("archive", True),
                          ("forbidden_version", False), ("archive", False)])
        self.assertEqual(report["checks"][-1]["differences"], {"changed": ["contents"]})
        self.assertEqual(report["state_mismatch"][-1]["skill"], "fold")

    def test_bad_or_partial_read_never_emits_a_diff(self):
        base = dict(name="Paper dial", source="ink", layer="page", state="enabled")
        for read in (
                {"result": "complete"}, {"plugins": []}, {"row_count": True, "plugins": [base]},
                {"row_count": 2, "plugins": [base]}, {"row_count": 0, "layers": ["page"], "plugins": []},
                {"row_count": 1, "plugins": [base | {"state": "unrecognized"}]},
                {"row_count": 1, "plugins": [base | {"state": "installed"}]},
                {"row_count": 1, "plugins": [base | {"layer": "other"}]},
                {"row_count": 1, "plugins": [base | {"enabled": False}]},
                {"row_count": 1, "plugins": [base | {"name": False}]}):
            with self.subTest(read=read):
                result = self.diff(read)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, "")
                self.assertNotIn("Traceback", result.stderr)

    def test_known_name_from_an_unlisted_source_is_extra(self):
        result = self.diff({"plugins": [dict(name="Paper dial", layer="page", state="enabled",
                                             source="wax")], "row_count": 1})
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual([o["source"] for o in report["extra"]], ["wax"])
        self.assertEqual(report["unclassified"], [])
        self.assertEqual(len(report["missing"]), 1)

    def test_saved_desktop_rows_use_the_qualified_identifier_without_opening_paths(self):
        self.rules["counts"] = {"desktop": [1, 1]}
        read = {"plugins": [{"id": "Paper dial@ink", "name": "Paper dial", "enabled": True,
                             "installPath": "unread-tree"}]}
        result = self.diff(read)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["missing"], [])

    def test_only_simultaneously_enabled_sync_and_desktop_rows_are_duplicate(self):
        self.rules["counts"] = {layer: [1, 1] for layer in ("desktop", "synced", "page")}
        def seen(layer, state):
            return dict(name="Paper dial", source="ink", layer=layer, state=state)
        rows = [seen("desktop", "disabled"), seen("synced", "enabled"), seen("page", "enabled")]
        result = self.diff({"plugins": rows, "row_count": 3})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["duplicate"], [])

    def test_report_identifies_its_inputs_and_retains_an_observed_digest(self):
        self.rules["rules"][0]["forbidden_versions"] = ["bad-label"]
        row = dict(name="Paper dial", layer="page", source="ink", state="enabled",
                   version="another-label", sha256="a" * 64)
        result = self.diff({"plugins": [row], "row_count": 1})
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["checks"][0]["sha256"], "a" * 64)
        for field, filename in [("read_sha256", "saved.json"), ("table_sha256", "table.json")]:
            self.assertEqual(report[field], hashlib.sha256((self.root / filename).read_bytes()).hexdigest())

    def test_indented_baseline_lines_can_be_cited_verbatim(self):
        self.baseline.write_text("Heading\n  - Nested condition\n")
        self.row["cite"] = {"line": 2, "text": "  - Nested condition"}
        result = self.invoke("validate")
        self.assertEqual(result.returncode, 0, result.stderr)
