import os
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
import zipfile


CLI = Path(os.environ["PLUGIN_SYNC_TEST_PREFIX"]) / "bin" / "plugin-sync"


class RecordTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.baseline = self.root / "baseline.md"
        self.baseline.write_bytes(b"# Inventory\n")
        self.section = self.root / "section.md"
        self.section.write_bytes(b"## Sample\n\nChecked the sample.\n")
        self.report = self.root / "report.json"
        self.report_data = {"missing": ["sample-item"],
                            "baseline_sha256": hashlib.sha256(self.baseline.read_bytes()).hexdigest()}
        self.report.write_text(json.dumps(self.report_data))
        self.evidence = self.root / "evidence.json"
        self.checksum = self.root / "evidence.sha256"

    def command(self):
        return [str(CLI), "record", "--baseline", str(self.baseline),
                "--section", str(self.section), "--report", str(self.report),
                "--evidence", str(self.evidence), "--checksum", str(self.checksum)]

    def invoke(self):
        return subprocess.run(self.command(), capture_output=True, text=True)

    def test_evidence_and_printed_digest_identify_the_appended_section(self):
        result = self.invoke()
        self.assertEqual(result.returncode, 0, result.stderr)
        after = b"# Inventory\n\n## Sample\n\nChecked the sample.\n"
        self.assertEqual(self.baseline.read_bytes(), after)
        self.assertEqual(result.stdout, hashlib.sha256(after).hexdigest() + "\n")
        evidence_bytes = self.evidence.read_bytes()
        evidence = json.loads(evidence_bytes)
        self.assertEqual(evidence["baseline_after_sha256"], result.stdout.strip())
        self.assertEqual(evidence["baseline_before_sha256"], hashlib.sha256(b"# Inventory\n").hexdigest())
        self.assertEqual(evidence["section_sha256"], hashlib.sha256(self.section.read_bytes()).hexdigest())
        self.assertEqual(evidence["report"], self.report_data)
        self.assertEqual(self.checksum.read_text(), hashlib.sha256(evidence_bytes).hexdigest() + "\n")

    def test_retry_preserves_the_original_record_and_recovers_a_missing_checksum(self):
        first = self.invoke()
        self.assertEqual(first.returncode, 0, first.stderr)
        evidence = self.evidence.read_bytes()
        checksum = self.checksum.read_bytes()
        self.checksum.unlink()
        second = self.invoke()
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(second.stdout, first.stdout)
        self.assertEqual(self.baseline.read_bytes().count(b"## Sample"), 1)
        self.assertEqual(self.evidence.read_bytes(), evidence)
        self.assertEqual(self.checksum.read_bytes(), checksum)

    def test_existing_unrelated_checksum_is_preserved_and_nothing_is_appended(self):
        self.checksum.write_bytes(b"prior contents\n")
        result = self.invoke()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")
        self.assertEqual(self.checksum.read_bytes(), b"prior contents\n")
        self.assertFalse(self.evidence.exists())
        self.assertEqual(self.baseline.read_bytes(), b"# Inventory\n")

    def test_a_stale_report_leaves_the_new_baseline_intact(self):
        self.baseline.write_bytes(b"# Edited inventory\n")
        result = self.invoke()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")
        self.assertFalse(self.evidence.exists())
        self.assertFalse(self.checksum.exists())
        self.assertEqual(self.baseline.read_bytes(), b"# Edited inventory\n")

    def test_concurrent_retries_append_once(self):
        callers = [subprocess.Popen(self.command(), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                   for _ in range(3)]
        results = [caller.communicate(timeout=10) for caller in callers]
        self.assertEqual([caller.returncode for caller in callers], [0, 0, 0], results)
        self.assertEqual(len({out for out, err in results}), 1)
        self.assertEqual(self.baseline.read_bytes().count(b"## Sample"), 1)

    def test_output_cannot_alias_an_input(self):
        self.checksum = self.baseline
        result = self.invoke()
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.evidence.exists())
        self.assertEqual(self.baseline.read_bytes(), b"# Inventory\n")

    def test_partial_evidence_can_finish_the_append(self):
        result = self.invoke()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.baseline.write_bytes(b"# Inventory\n")
        self.checksum.unlink()
        replay = self.invoke()
        self.assertEqual(replay.returncode, 0, replay.stderr)
        self.assertEqual(replay.stdout, result.stdout)
        self.assertEqual(self.baseline.read_bytes().count(b"## Sample"), 1)

    def test_ambiguous_report_is_rejected_before_writing(self):
        self.report.write_text('{"missing": ["one"], "missing": [], "baseline_sha256": "' +
                               self.report_data["baseline_sha256"] + '"}')
        result = self.invoke()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.baseline.read_bytes(), b"# Inventory\n")
        self.assertFalse(self.evidence.exists())

    def test_retry_after_a_later_append_preserves_both_records(self):
        first = self.invoke()
        self.assertEqual(first.returncode, 0, first.stderr)
        first_report = self.report.read_bytes()
        first_section = self.section.read_bytes()
        first_evidence = self.evidence
        first_checksum = self.checksum
        self.evidence = self.root / "next.json"
        self.checksum = self.root / "next.sha256"
        self.report.write_text(json.dumps({"baseline_sha256": first.stdout.strip(), "missing": []}))
        self.section.write_bytes(b"## Second sample\n\nAnother comparison.\n")
        second = self.invoke()
        self.assertEqual(second.returncode, 0, second.stderr)
        current = self.baseline.read_bytes()
        self.evidence, self.checksum = first_evidence, first_checksum
        self.report.write_bytes(first_report)
        self.section.write_bytes(first_section)
        replay = self.invoke()
        self.assertEqual(replay.returncode, 0, replay.stderr)
        self.assertEqual(replay.stdout, second.stdout)
        self.assertEqual(self.baseline.read_bytes(), current)

    def mapped_command(self):
        selector = self.command()
        index = selector.index("--section")
        selector[index:index + 2] = ["--account-map", str(self.root / "map.json"),
                                     "--account-ref", str(self.root / "reference")]
        return selector

    def prepare_map(self):
        (self.root / "map.json").write_text('{"slot-7":"Trial ledger"}')
        (self.root / "reference").write_text("slot-7\n")
        self.report_data.update(table_sha256="a" * 64, read_sha256="b" * 64,
                                missing=[{"name": "Paper lantern"}], extra=[], duplicate=[],
                                state_mismatch=[], unclassified=[],
                                checks=[{"name": "Paper lantern", "check": "single_entry",
                                         "count": 0, "ok": False}])
        self.report.write_text(json.dumps(self.report_data))

    def test_account_map_generates_a_section_from_the_diff(self):
        self.prepare_map()
        table = self.root / "table.json"
        table.write_text(json.dumps({"format": 1, "counts": {"page": [0, 0]}, "rules": [
            {"name": "Paper lantern", "want": "installed", "versions": "follow-listing",
             "single_entry": True, "cite": {"line": 1, "text": "# Inventory"}}]}))
        read = self.root / "read.json"
        read.write_text('{"row_count":0,"layers":["page"],"plugins":[]}')
        report = subprocess.check_output([str(CLI), "diff", "--table", str(table),
                                          "--baseline", str(self.baseline), "--read", str(read)])
        self.report.write_bytes(report)
        result = subprocess.run(self.mapped_command(), capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        baseline = self.baseline.read_text()
        self.assertIn("## Trial ledger", baseline)
        self.assertIn('Missing (1)', baseline)
        self.assertIn('Paper lantern', baseline)
        self.assertIn('Checks (1 failed of 1)', baseline)
        self.assertEqual(json.loads(self.evidence.read_bytes())["report"], json.loads(report))

    def test_account_map_records_the_filenames_from_an_archive_diff(self):
        self.prepare_map()
        table = self.root / "table.json"
        table.write_text(json.dumps({"format": 1, "counts": {"page": [1, 1]}, "rules": [
            {"name": "Paper lantern", "want": "installed", "versions": "follow-listing",
             "archive": "sample.zip", "cite": {"line": 1, "text": "# Inventory"}}]}))
        tree = self.root / "copy"
        tree.mkdir()
        (tree / "trim ").write_bytes(b"changed")
        (tree / "local\\copy").write_bytes(b"extra")
        with zipfile.ZipFile(self.root / "sample.zip", "w") as bundle:
            bundle.writestr(" cover", b"missing")
            bundle.writestr("trim ", b"original")
        installations = self.root / "copies.json"
        installations.write_text('{"sample":"copy"}')
        read = self.root / "read.json"
        read.write_text(json.dumps({"row_count": 1, "plugins": [
            {"name": "Paper lantern", "source": "ink", "layer": "page", "state": "enabled",
             "installed": "sample"}]}))
        report = subprocess.check_output([str(CLI), "diff", "--table", str(table),
                                          "--baseline", str(self.baseline), "--read", str(read),
                                          "--store", str(self.root), "--installations", str(installations)])
        self.report.write_bytes(report)
        result = subprocess.run(self.mapped_command(), capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        check = json.loads(self.evidence.read_bytes())["report"]["checks"][0]
        self.assertEqual(check["differences"], {
            "missing": [" cover"], "changed": ["trim "], "extra": ["local\\copy"],
        })
        self.assertIn("    " + json.dumps(check, sort_keys=True) + "\n", self.baseline.read_text())

    def test_mapped_heading_preserves_unicode_and_escapes_markdown_punctuation(self):
        self.prepare_map()
        (self.root / "map.json").write_text(
            json.dumps({"slot-7": "Caffe\u0301 — l’élan_a [west] #"}), encoding="utf-8",
        )
        result = subprocess.run(self.mapped_command(), capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.baseline.read_text(encoding="utf-8").splitlines()[2],
                         "## Caffe\u0301 — l’élan\\_a \\[west\\] \\#")

    def test_mapped_record_rejects_invalid_archive_difference_paths(self):
        for paths in ([], [""], ["same", "same"], ["/root"], ["../root"], ["a/../b"],
                      ["a//b"], ["./part"], ["trailing/"], ["nul\x00byte"], [False]):
            with self.subTest(paths=paths):
                self.baseline.write_bytes(b"# Inventory\n")
                self.evidence.unlink(missing_ok=True)
                self.checksum.unlink(missing_ok=True)
                self.prepare_map()
                self.report_data["checks"] = [{
                    "name": "Paper lantern", "source": "ink", "layer": "page", "check": "archive",
                    "installed": "sample", "ok": False, "differences": {"extra": paths},
                }]
                self.report.write_text(json.dumps(self.report_data))
                result = subprocess.run(self.mapped_command(), capture_output=True, text=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, "")
                self.assertEqual(self.baseline.read_bytes(), b"# Inventory\n")
                self.assertFalse(self.evidence.exists())

    def test_invalid_account_selection_or_report_cannot_append_a_section(self):
        for failure in ("multiline", "duplicate key", "duplicate heading", "unknown reference",
                        "nonstring", "no reference file", "missing findings", "bad row",
                        "partial mismatch", "check without result", "aliased output"):
            with self.subTest(failure=failure):
                self.prepare_map()
                account_map = self.root / "map.json"
                reference = self.root / "reference"
                command = self.mapped_command()
                if failure == "multiline":
                    account_map.write_text(json.dumps({"slot-7": "One\n## Two"}))
                elif failure == "duplicate key":
                    account_map.write_text('{"slot-7":"One","slot-7":"Two"}')
                elif failure == "duplicate heading":
                    account_map.write_text('{"slot-7":"One","slot-8":"One"}')
                elif failure == "unknown reference":
                    reference.write_text("missing")
                elif failure == "nonstring":
                    account_map.write_text('{"slot-7":42}')
                elif failure == "no reference file":
                    reference.unlink()
                elif failure == "missing findings":
                    del self.report_data["missing"]
                elif failure == "bad row":
                    self.report_data["missing"] = ["Paper lantern"]
                elif failure == "partial mismatch":
                    self.report_data["state_mismatch"] = [{"name": "Paper lantern"}]
                elif failure == "check without result":
                    del self.report_data["checks"][0]["ok"]
                elif failure == "aliased output":
                    command[-1] = str(account_map)
                self.report.write_text(json.dumps(self.report_data))
                result = subprocess.run(command, capture_output=True, text=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, "")
                self.assertFalse(self.evidence.exists())
                self.assertEqual(self.baseline.read_bytes(), b"# Inventory\n")
