import os
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile
import unittest
import zipfile

COMMAND = Path(os.environ["PLUGIN_SYNC_TEST_PREFIX"]) / "bin" / "plugin-sync"
RULE_SCHEMA = Path(__file__).resolve().parents[2] / "docs/agent-equipment/plugin-sync/rule-table.schema.json"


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

    def test_citations_use_only_markdown_line_endings(self):
        first = "First part\u2028same line."
        for ending in ("\r", "\n", "\r\n"):
            with self.subTest(ending=ending):
                self.baseline.write_bytes((first + ending + "Next line.").encode())
                for number, text, valid in ((2, "same line.", False), (1, first, True),
                                            (2, "Next line.", True)):
                    self.row["cite"] = {"line": number, "text": text}
                    result = self.invoke("validate")
                    self.assertEqual(result.returncode == 0, valid, result.stderr)

    def test_rejects_malformed_or_conflicting_policy(self):
        for update in ({"want": "maybe"}, {"want": 1}, {"versions": "frozen"},
                       {"typo": True}, {"sources": []}, {"layer": "absent"},
                       {"single_entry": 1}, {"skills": {"fold": "off"}},
                       {"want": "optional", "allowed_states": ["enabled"]},
                       {"want": "absent", "allowed_states": ["awaiting-link"], "skills": {"fold": False}},
                       {"forbidden_versions": ["v", "v"]}, {"archive": "../parcel.zip"}):
            with self.subTest(update=update):
                self.rules["rules"] = [self.row | update]
                self.assertNotEqual(self.invoke("validate").returncode, 0)
        self.rules["rules"] = [self.row, self.row | {"sources": ["chalk"]}]
        self.assertNotEqual(self.invoke("validate").returncode, 0)
        self.rules["rules"] = [self.row]
        self.rules["counts"] = {"page": [True, 20]}
        self.assertNotEqual(self.invoke("validate").returncode, 0)

    def test_schema_and_runtime_agree_on_archive_prefixes(self):
        schema = json.loads(RULE_SCHEMA.read_bytes())
        invalid = schema["$defs"]["rule"]["properties"]["archive"]["not"]["pattern"]
        for archive, valid in (("C:sample.zip", False), ("9:sample.zip", False),
                               ("é:sample.zip", False), ("📦:sample.zip", False),
                               ("bundle:sample.zip", True), ("📦x:sample.zip", True)):
            with self.subTest(archive=archive):
                self.row["archive"] = archive
                result = self.invoke("validate")
                self.assertEqual(result.returncode == 0, valid, result.stderr)
                self.assertEqual(re.search(invalid, archive) is None, valid)
                # ECMAScript without Unicode mode matches UTF-16 code units.
                encoded = archive.encode("utf-16-le")
                units = "".join(chr(int.from_bytes(encoded[i:i + 2], "little"))
                                for i in range(0, len(encoded), 2))
                self.assertEqual(re.search(invalid, units) is None, valid)

    def diff(self, read, *options):
        path = self.root / "saved.json"
        path.write_text(json.dumps(read))
        return self.invoke("diff", "--read", path, *options)

    def test_private_report_matches_stdout_and_preserves_existing_files(self):
        read = {"row_count": 1, "plugins": [
            {"name": "Paper dial", "source": "ink", "layer": "page", "state": "disabled"}]}
        printed = self.diff(read)
        self.assertEqual(printed.returncode, 0, printed.stderr)
        output = self.root / "report.json"
        saved = self.diff(read, "--output", output)
        self.assertEqual(saved.returncode, 0, saved.stderr)
        self.assertEqual(saved.stdout, "")
        self.assertEqual(output.read_bytes(), printed.stdout.encode())
        self.assertEqual(output.stat().st_mode & 0o777, 0o600)
        for destination in (output, self.baseline):
            before = destination.read_bytes()
            collision = self.diff(read, "--output", destination)
            self.assertNotEqual(collision.returncode, 0)
            self.assertEqual(collision.stdout, "")
            self.assertEqual(destination.read_bytes(), before)

    def test_each_matched_copy_needs_its_own_exact_version_and_digest(self):
        digest = hashlib.sha256(b"synthetic content").hexdigest()
        self.row.update(expected_version="3.0", expected_sha256=digest,
                        aliases={"chalk": ["dial-legacy"]})
        match = dict(name="Paper dial", source="ink", layer="page", state="enabled",
                     version="3.0", sha256=digest)
        other = match | dict(name="dial-legacy", source="chalk", state="disabled",
                             version="3", sha256="0" * 64)
        result = self.diff({"row_count": 2, "plugins": [match, other]})
        self.assertEqual(result.returncode, 0, result.stderr)
        checks = json.loads(result.stdout)["checks"]
        self.assertCountEqual([(c["source"], c["check"], c["expected"], c["observed"], c["ok"])
                               for c in checks],
                              [("ink", "expected_version", "3.0", "3.0", True),
                               ("ink", "expected_sha256", digest, digest, True),
                               ("chalk", "expected_version", "3.0", "3", False),
                               ("chalk", "expected_sha256", digest, "0" * 64, False)])

    def test_optional_pins_require_evidence_only_on_present_copies(self):
        self.rules["counts"]["page"] = [0, 2]
        self.row["want"] = "optional"
        obs = dict(name="Paper dial", source="ink", layer="page", state="installed")
        for field, value in (("version", "5.2"), ("sha256", "d" * 64)):
            with self.subTest(field=field):
                self.rules["rules"] = [self.row | {"expected_" + field: value}]
                for rows in ([], [obs | {field: value}]):
                    result = self.diff(dict(row_count=len(rows), layers=["page"], plugins=rows))
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual([c["ok"] for c in json.loads(result.stdout)["checks"]],
                                     [True] if rows else [])
                output = self.root / "report.json"
                result = self.diff(dict(row_count=2, plugins=[obs | {field: value}, obs]),
                                   "--output", output)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(field, result.stderr)
                for part in ("Paper dial", "ink", "page"):
                    self.assertIn(part, result.stderr)
                self.assertFalse(output.exists())
                self.assertEqual(result.stdout, "")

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

    def test_optional_and_absent_rules_allow_listed_states(self):
        self.rules["rules"] = [
            self.row | {"sources": ["ink"], "want": "optional", "allowed_states": ["awaiting-link"]},
            self.row | {"sources": ["chalk"], "want": "absent", "allowed_states": ["awaiting-link"]},
        ]
        waiting = dict(name="Paper dial", source="ink", layer="page", state="awaiting-link")
        result = self.diff({"row_count": 2, "plugins": [waiting, waiting | {"source": "chalk"}]})
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["extra"], [{"name": "Paper dial", "source": "chalk", "layer": "page"}])
        for group in ("missing", "state_mismatch", "unclassified", "duplicate"):
            self.assertEqual(report[group], [])

    def test_inventory_checks_include_disabled_entries_and_read_archive_bytes(self):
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

    def test_invalid_portable_row_identifies_its_position_and_available_identity(self):
        row = dict(name="Paper dial", source="ink", layer="page", state="enabled")
        alias = row | {"name": "dial-legacy", "source": "chalk"}
        output = self.root / "report.json"
        for invalid, layers, details in (
            (alias | {"version": False}, {}, ("dial-legacy", "chalk", "page", "version")),
            (alias | {"skills": {"fold": 1}}, {}, ("dial-legacy", "fold")),
            (alias | {"sha256": False}, {}, ("dial-legacy", "SHA-256")),
            (alias | {"layer": "board"}, {"layers": ["page"]}, ("dial-legacy", "board", "undeclared")),
            (alias | {"layer": "board"}, {}, ("dial-legacy", "board", "unexpected layer")),
            (None, {}, ("expected a JSON object",)),
        ):
            with self.subTest(invalid=invalid, layers=layers):
                read = {"row_count": 2, "plugins": [row, invalid], **layers}
                result = self.diff(read, "--output", output)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, "")
                self.assertFalse(output.exists())
                for value in ("read row 2", *details):
                    self.assertIn(value, result.stderr)

    def test_known_name_from_an_unlisted_source_is_extra(self):
        self.row["allowed_states"] = ["awaiting-link"]
        for state in ("enabled", "awaiting-link", "unrecognized"):
            with self.subTest(state=state):
                row = dict(name="Paper dial", layer="page", state=state, source="wax")
                result = self.diff({"plugins": [row], "row_count": 1})
                self.assertEqual(result.returncode, 0, result.stderr)
                report = json.loads(result.stdout)
                self.assertEqual(report["extra"], [{"name": "Paper dial", "source": "wax", "layer": "page"}])
                self.assertEqual(report["unclassified"], [])
                self.assertEqual(len(report["missing"]), 1)

    def test_unfamiliar_name_preserves_the_observed_state(self):
        unknown = dict(name="Bell", source="paint", layer="page", state="awaiting-link")
        result = self.diff({"row_count": 1, "plugins": [unknown]})
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["unclassified"], [unknown])
        self.assertEqual(report["missing"], [{"name": "Paper dial", "sources": ["ink", "chalk"]}])

    def test_missing_evidence_errors_identify_the_observed_row(self):
        output = self.root / "report.json"
        rule = self.row | {"aliases": {"ink": ["dial-legacy"]}}
        for requirements, state, detail in (
                ({"want": "enabled"}, "installed", "enabled state"),
                ({"want": "disabled"}, "installed", "enabled state"),
                ({"skills": {"fold": True}}, "enabled", "fold"),
                ({"forbidden_versions": ["v1"]}, "enabled", "version")):
            with self.subTest(requirements=requirements):
                self.rules["rules"] = [rule | requirements]
                row = dict(name="dial-legacy", source="ink", layer="page", state=state)
                result = self.diff({"row_count": 1, "plugins": [row]}, "--output", output)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, "")
                self.assertFalse(output.exists())
                for value in (row["name"], row["source"], row["layer"], detail):
                    self.assertIn(value, result.stderr)

    def test_archive_errors_distinguish_missing_store_and_binding_for_the_observed_row(self):
        self.row.update(aliases={"ink": ["dial-legacy"]}, archive="sample.zip")
        row = dict(name="dial-legacy", source="ink", layer="page", state="enabled", installed="leaf")
        paths = self.root / "copies.json"
        paths.write_text(json.dumps({"other": "tree"}))
        output = self.root / "report.json"
        for options, detail in (
            (("--installations", paths), "lacks --store"),
            (("--store", self.root), "lacks installation binding"),
            (("--store", self.root, "--installations", paths), "lacks installation binding"),
        ):
            with self.subTest(detail=detail, options=options):
                result = self.diff({"row_count": 1, "plugins": [row]}, "--output", output, *options)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, "")
                self.assertFalse(output.exists())
                for value in (row["name"], row["source"], row["layer"], detail):
                    self.assertIn(value, result.stderr)

    def test_unusable_archive_comparison_identifies_the_triggering_listing(self):
        self.row.update(aliases={"chalk": ["dial-legacy"]}, archive="sample.zip")
        with zipfile.ZipFile(self.root / "sample.zip", "w") as stream:
            stream.writestr("contents", b"paper")
        tree = self.root / "tree"
        tree.mkdir()
        (tree / "contents").write_bytes(b"paper")
        good = dict(name="Paper dial", source="ink", layer="page", state="enabled", installed="trunk")
        alias = good | {"name": "dial-legacy", "source": "chalk", "installed": "leaf"}
        paths = self.root / "copies.json"
        output = self.root / "report.json"
        for destination, detail in (("tree", "installed copy reused"),
                                    ("missing-tree", "archive check failed")):
            with self.subTest(destination=destination):
                paths.write_text(json.dumps({"trunk": "tree", "leaf": destination}))
                result = self.diff({"row_count": 2, "plugins": [good, alias]}, "--store", self.root,
                                   "--installations", paths, "--output", output)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, "")
                self.assertFalse(output.exists())
                for value in (alias["name"], alias["source"], alias["layer"], detail):
                    self.assertIn(value, result.stderr)

    def test_unallowed_state_identifies_the_selected_listing_row_without_a_report(self):
        report = self.root / "report.json"
        waiting = dict(name="Paper dial", source="chalk", layer="page", state="awaiting-link")
        unexpected = waiting | {"name": "dial-legacy", "source": "ink"}
        selected_rule = self.row | {"sources": ["ink"], "aliases": {"ink": ["dial-legacy"]}}
        other_rule = self.row | {"sources": ["chalk"], "want": "optional", "allowed_states": ["awaiting-link"]}
        for want in ("enabled", "disabled", "installed", "optional", "absent"):
            with self.subTest(want=want):
                self.rules["rules"] = [selected_rule | {"want": want}, other_rule]
                result = self.diff({"row_count": 2, "plugins": [waiting, unexpected]}, "--output", report)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, "")
                self.assertFalse(report.exists())
                self.assertIn("unknown state", result.stderr)
                for value in unexpected.values():
                    self.assertIn(value, result.stderr)

    def test_excluded_copy_alongside_a_required_copy_identifies_both_sources(self):
        self.rules["counts"] = {"page": [1, 5], "desktop": [0, 1]}
        self.rules["rules"] = [
            self.row | {"sources": ["ink"]},
            self.row | {"sources": ["chalk"], "want": "absent"},
            self.row | {"sources": ["clay"], "want": "optional"},
        ]
        kept = dict(name="Paper dial", layer="page", source="ink", state="enabled")
        excluded = kept | {"source": "chalk", "state": "disabled"}
        for rows, duplicates in [
                ([kept, excluded, kept | {"source": "clay"}],
                 [{"name": "Paper dial", "layer": "page", "sources": ["chalk", "ink"]}]),
                ([excluded], []), ([kept | {"layer": "desktop"}, excluded], []),
                ([kept, kept | {"source": "clay"}], [])]:
            with self.subTest(rows=rows):
                result = self.diff({"row_count": len(rows), "plugins": rows,
                                    "layers": ["page", "desktop"]})
                self.assertEqual(result.returncode, 0, result.stderr)
                report = json.loads(result.stdout)
                self.assertEqual(report["duplicate"], duplicates)
                if rows == [excluded]:
                    self.assertEqual(report["missing"], [{"name": "Paper dial", "sources": ["ink"]}])
                    self.assertEqual(report["extra"], [
                        {"name": "Paper dial", "layer": "page", "source": "chalk"}])

    def test_aliases_identify_only_the_selected_listing_source_and_layer(self):
        self.rules["counts"] = {"desktop": [2, 2], "synced": [2, 2], "page": [1, 1]}
        self.rules["rules"] = [
            self.row | {"sources": ["ink"], "aliases": {"ink": ["wheel-34"]}},
            self.row | {"sources": ["chalk"], "layer": "desktop", "want": "absent",
                        "aliases": {"chalk": ["wheel-27"]}},
        ]
        def seen(name, layer, source):
            return dict(name=name, layer=layer, source=source, state="enabled")
        rows = [seen("wheel-34", "desktop", "ink"), seen("wheel-27", "desktop", "chalk"),
                seen("Paper dial", "synced", "ink"), seen("wheel-34", "synced", "clay"),
                seen("wheel-27", "page", "chalk")]
        result = self.diff({"row_count": len(rows), "plugins": rows})
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["missing"], [])
        self.assertEqual(report["extra"], [{"name": "Paper dial", "source": "chalk", "layer": "desktop"}])
        self.assertEqual(report["duplicate"], [
            {"name": "Paper dial", "layers": ["desktop", "synced"]},
            {"name": "Paper dial", "layer": "desktop", "sources": ["chalk", "ink"]}])
        self.assertEqual(report["unclassified"], [
            {"name": "wheel-34", "source": "clay", "layer": "synced", "state": "enabled"},
            {"name": "wheel-27", "source": "chalk", "layer": "page", "state": "enabled"}])

    def test_aliases_must_select_an_unambiguous_name_source_and_layer(self):
        first = self.row | {"aliases": {"ink": ["wheel-34"]}, "layer": "page"}
        self.rules["counts"]["desktop"] = [0, 1]
        for other, valid in [
                ({"name": "wheel-34"}, False),
                ({"name": "wheel-34", "sources": ["clay"]}, True),
                ({"name": "wheel-34", "layer": "desktop"}, True),
                ({"name": "Gauge", "aliases": {"ink": ["wheel-34"]}}, False),
                ({"name": "Gauge", "aliases": {"chalk": ["wheel-34"]}}, True),
                ({"name": "Gauge", "aliases": {"chalk": ["Paper dial"]}}, False)]:
            with self.subTest(other=other):
                self.rules["rules"] = [first, self.row | other]
                result = self.invoke("validate")
                self.assertEqual(result.returncode == 0, valid, result.stderr)
        for aliases in ({}, [], {"clay": ["wheel-34"]}, {"ink": ["Paper dial"]},
                        {"ink": []}, {"ink": ["wheel", "wheel"]}, {"ink": "wheel"}):
            with self.subTest(aliases=aliases):
                self.rules["rules"] = [self.row | {"aliases": aliases}]
                self.assertNotEqual(self.invoke("validate").returncode, 0)

    def test_enabled_rows_with_the_same_observed_name_duplicate_when_only_one_alias_matches(self):
        self.rules["counts"] = {"desktop": [1, 2], "synced": [1, 2]}
        for layer, other_layer in (("desktop", "synced"), ("synced", "desktop")):
            self.rules["rules"] = [self.row | {"layer": layer, "aliases": {"ink": ["wheel-34"]}}]
            matched = dict(name="wheel-34", layer=layer, source="ink", state="enabled")
            for source in ("ink", "clay"):
                unmatched = matched | {"layer": other_layer, "source": source}
                with self.subTest(layer=layer, source=source):
                    rows = [matched, unmatched, unmatched, matched | {"source": "clay"}]
                    result = self.diff({"plugins": rows, "row_count": len(rows)})
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(json.loads(result.stdout)["duplicate"], [
                        {"name": "Paper dial", "layers": ["desktop", "synced"]}])

    def test_enabled_cross_layer_duplicates_use_the_shared_identity(self):
        self.rules["counts"] = {"desktop": [1, 1], "synced": [1, 1]}
        desktop_rule = self.row | {"sources": ["ink"], "aliases": {"ink": ["wheel-34"]}}
        desktop = dict(name="wheel-34", layer="desktop", source="ink", state="enabled")
        for name, observed, duplicate in (
            ("Paper dial", "wheel-27", "Paper dial"),
            ("Gauge", "wheel-34", "wheel-34"),
            ("Gauge", "wheel-27", None),
        ):
            with self.subTest(name=name, observed=observed):
                synced_rule = self.row | {"name": name, "sources": ["chalk"],
                                          "aliases": {"chalk": [observed]}}
                self.rules["rules"] = [desktop_rule, synced_rule]
                synced = desktop | {"name": observed, "source": "chalk", "layer": "synced"}
                result = self.diff({"plugins": [desktop, synced], "row_count": 2})
                self.assertEqual(result.returncode, 0, result.stderr)
                expected = [{"name": duplicate, "layers": ["desktop", "synced"]}] if duplicate else []
                self.assertEqual(json.loads(result.stdout)["duplicate"], expected)

    def test_canonical_duplicate_does_not_hide_other_rows_sharing_its_alias(self):
        self.rules["counts"] = {"desktop": [2, 2], "synced": [2, 2]}
        observed = "wheel-34"
        listings = [("Paper dial", "desktop", "ink"), ("Paper dial", "synced", "chalk"),
                    ("Gauge", "desktop", "clay"), ("Bell", "synced", "wax")]
        self.rules["rules"] = [
            self.row | {"name": name, "layer": layer, "sources": [source],
                        "aliases": {source: [observed]}}
            for name, layer, source in listings
        ]
        rows = [dict(name=observed, layer=layer, source=source, state="enabled")
                for _, layer, source in listings]
        result = self.diff({"plugins": rows, "row_count": len(rows)})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["duplicate"], [
            {"name": "Paper dial", "layers": ["desktop", "synced"]},
            {"name": "wheel-34", "layers": ["desktop", "synced"]},
        ])

    def test_saved_desktop_rows_use_the_qualified_identifier_without_opening_paths(self):
        self.rules["counts"] = {"desktop": [1, 1]}
        read = {"plugins": [{"id": "Paper dial@ink", "name": "Paper dial", "enabled": True,
                             "installPath": "unread-tree"}]}
        result = self.diff(read)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["missing"], [])

    def test_desktop_pins_need_evidence_from_the_saved_copy(self):
        self.rules["counts"] = {"desktop": [1, 1]}
        native = {"plugins": [dict(id="Paper dial@ink", name="Paper dial", enabled=True,
                                   installPath="unread-tree")]}
        copy = dict(name="Paper dial", source="ink", layer="desktop", state="enabled")
        output = self.root / "report.json"
        for field, expected, different in (("version", "4.2", "4.1"),
                                           ("sha256", "a" * 64, "0" * 64)):
            pin = "expected_" + field
            self.rules["rules"] = [self.row | {"layer": "desktop", pin: expected}]
            with self.subTest(pin=pin):
                result = self.diff(native, "--output", output)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("read lacks " + field, result.stderr)
                self.assertEqual(result.stdout, "")
                self.assertFalse(output.exists())
            for observed, ok in ((expected, True), (different, False)):
                with self.subTest(pin=pin, observed=observed):
                    read = {"row_count": 1, "plugins": [copy | {field: observed}]}
                    result = self.diff(read)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(json.loads(result.stdout)["checks"], [
                        dict(name="Paper dial", source="ink", layer="desktop", check=pin,
                             expected=expected, observed=observed, ok=ok)])

    def test_invalid_desktop_row_identifies_its_position_and_listing(self):
        self.rules["counts"] = {"desktop": [2, 2]}
        good = dict(id="Paper dial@ink", name="Paper dial", enabled=True, installPath="unused")
        other = good | {"id": "wheel-34@chalk", "name": "wheel-34"}
        output = self.root / "report.json"
        for invalid in (other | {"enabled": 1}, other | {"id": "wheel-34@"}, other | {"id": True},
                        other | {"installPath": None}, None):
            with self.subTest(invalid=invalid):
                result = self.diff({"plugins": [good, invalid]}, "--output", output)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, "")
                self.assertFalse(output.exists())
                self.assertIn("Desktop row 2", result.stderr)
                if invalid is not None:
                    self.assertIn("wheel-34", result.stderr)

    def test_native_desktop_read_can_supply_one_neutral_inventory(self):
        self.rules["counts"] = {"inventory": [2, 2]}
        self.rules["rules"] = [
            self.row | {"layer": "inventory", "sources": ["ink"]},
            self.row | {"layer": "inventory", "sources": ["chalk"], "want": "absent",
                        "aliases": {"chalk": ["wheel-27"]}},
        ]
        read = {"plugins": [
            {"name": name, "id": name + "@" + source, "enabled": state, "installPath": "unread-tree"}
            for name, source, state in [("Paper dial", "ink", True), ("wheel-27", "chalk", False)]]}
        result = self.diff(read)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["duplicate"], [
            {"name": "Paper dial", "layer": "inventory", "sources": ["chalk", "ink"]}])
        self.rules["counts"]["inventory"] = [3, 3]
        self.assertNotEqual(self.diff(read).returncode, 0)
        self.rules["counts"]["inventory"] = [2, 2]
        self.rules["counts"]["page"] = [0, 0]
        self.assertNotEqual(self.diff(read).returncode, 0)

    def test_single_entry_names_the_distinct_matched_sources_in_one_layer(self):
        self.rules["rules"][0]["sources"].append("clay")
        self.row["aliases"] = {"ink": ["wheel-34"], "chalk": ["wheel-27"]}
        kept = dict(name="wheel-34", source="ink", layer="page", state="enabled")
        rows = [kept, kept | {"name": "wheel-27", "source": "chalk", "state": "disabled"}, kept]
        for single, expected in [(False, []), (True, [
                {"name": "Paper dial", "layer": "page", "sources": ["chalk", "ink"]}])]:
            with self.subTest(single=single):
                self.row["single_entry"] = single
                result = self.diff({"row_count": len(rows), "plugins": rows})
                self.assertEqual(result.returncode, 0, result.stderr)
                report = json.loads(result.stdout)
                self.assertEqual(report["duplicate"], expected)
                self.assertEqual(report["extra"], [{"name": "Paper dial", "layer": "page",
                                                    "sources": ["ink", "chalk", "clay"],
                                                    "copies_over_one": 2}])

    def test_only_simultaneously_enabled_sync_and_desktop_rows_are_duplicate(self):
        self.rules["counts"] = {layer: [1, 1] for layer in ("desktop", "synced", "page")}
        def seen(layer, state):
            return dict(name="Paper dial", source="ink", layer=layer, state=state)
        rows = [seen("desktop", "disabled"), seen("synced", "enabled"), seen("page", "enabled")]
        result = self.diff({"plugins": rows, "row_count": 3})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["duplicate"], [])

    def test_aliased_plugin_and_skill_mismatches_keep_source_and_layer(self):
        self.rules["counts"] = {"page": [2, 2], "desktop": [1, 1]}
        self.row.update(sources=["ink"], layer="page", aliases={"ink": ["wheel-34"]},
                        skills={"fold": True})
        selected = dict(name="wheel-34", source="ink", layer="page", state="disabled",
                        skills={"fold": False})
        unselected = {key: value for key, value in selected.items() if key != "skills"}
        rows = [selected, unselected | {"source": "chalk"}, unselected | {"layer": "desktop"}]
        result = self.diff({"plugins": rows, "row_count": len(rows)})
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        identity = {"name": "Paper dial", "source": "ink", "layer": "page"}
        self.assertEqual(report["state_mismatch"], [
            identity | {"expected": "enabled", "observed": "disabled"},
            identity | {"skill": "fold", "expected": True, "observed": False}])
        self.assertEqual(report["unclassified"], rows[1:])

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
