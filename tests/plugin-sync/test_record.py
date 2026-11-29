import os
import hashlib
import json
from pathlib import Path
import subprocess
import sys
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
        self.report_data = {
            "baseline_sha256": hashlib.sha256(self.baseline.read_bytes()).hexdigest(),
            "table_sha256": "a" * 64, "read_sha256": "b" * 64, "missing": [{"name": "sample-item"}],
            "extra": [], "duplicate": [], "state_mismatch": [], "unclassified": [], "checks": [],
        }
        self.report.write_text(json.dumps(self.report_data))
        self.evidence = self.root / "evidence.json"
        self.checksum = self.root / "evidence.sha256"

    def command(self):
        return [str(CLI), "record", "--baseline", str(self.baseline),
                "--section", str(self.section), "--report", str(self.report),
                "--evidence", str(self.evidence), "--checksum", str(self.checksum)]

    def invoke(self, *options):
        return subprocess.run([*self.command(), *options], capture_output=True, text=True)

    def test_supplied_section_requires_a_column_one_hash_heading_and_final_lf(self):
        for section in (b"Title\n=====\n", b" ## Title\n", b"####### Title\n", b"#Title\n",
                        b"## \t\nBody\n", "## \u00a0\n".encode(), b"# Title", b"# Title\r"):
            with self.subTest(section=section):
                self.section.write_bytes(section)
                result = self.invoke()
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("column-one hash heading", result.stderr)
                self.assertFalse(self.evidence.exists())
                self.assertEqual(self.baseline.read_bytes(), b"# Inventory\n")
        section = b"######\tSample\r\n"
        baseline = b"# Inventory\r\n\r\n"
        self.section.write_bytes(section)
        self.baseline.write_bytes(baseline)
        self.report_data["baseline_sha256"] = hashlib.sha256(baseline).hexdigest()
        self.report.write_text(json.dumps(self.report_data))
        result = self.invoke()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.baseline.read_bytes(), baseline + section)

    def test_fresh_sections_require_text_before_optional_closing_hashes(self):
        before = self.baseline.read_bytes()
        for section, valid in ((b"## ###\n", False), (b"### \t# \t\r\n", False),
                               (b"## Title ###\r\n", True), (b"## \\###\n", True),
                               ("## \u00a0Title ###\r\n".encode(), True),
                               ("## \u00a0###\n".encode(), True),
                               ("## \u00a0 ###\n".encode(), False)):
            with self.subTest(section=section):
                self.baseline.write_bytes(before)
                self.evidence.unlink(missing_ok=True)
                self.checksum.unlink(missing_ok=True)
                self.section.write_bytes(section)
                result = self.invoke()
                if valid:
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(self.baseline.read_bytes(), before + b"\n" + section)
                else:
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn("column-one hash heading", result.stderr)
                    self.assertEqual(self.baseline.read_bytes(), before)
                    self.assertFalse(self.evidence.exists())
                    self.assertFalse(self.checksum.exists())

    def test_record_preserves_existing_markdown_blank_lines(self):
        for before, separator in ((b"# Sheet", b"\n\n"), (b"# Sheet\r\n", b"\r\n"),
                                  (b"# Sheet\r", b"\r"), (b"# Sheet\r\r", b""),
                                  (b"# Sheet\n \t\r\n", b""), (b"# Sheet\n \t", b"\n")):
            with self.subTest(before=before):
                self.baseline.write_bytes(before)
                self.evidence.unlink(missing_ok=True)
                self.checksum.unlink(missing_ok=True)
                self.report_data["baseline_sha256"] = hashlib.sha256(before).hexdigest()
                self.report.write_text(json.dumps(self.report_data))
                result = self.invoke()
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(self.baseline.read_bytes(), before + separator + self.section.read_bytes())

    def test_retries_preserve_existing_heading_and_separator_bytes(self):
        before = b"# Inventory\r\n\r\n"
        section = b"## ###\r\n"
        self.section.write_bytes(section)
        for separator in (b"\n", b""):
            with self.subTest(separator=separator):
                self.checksum.unlink(missing_ok=True)
                self.check_recorded_retry(before, section, before + separator + section)

    def check_recorded_retry(self, before, section, after):
        self.baseline.write_bytes(after)
        self.report_data["baseline_sha256"] = hashlib.sha256(before).hexdigest()
        self.report.write_text(json.dumps(self.report_data))
        evidence = {
            "report": self.report_data, "baseline_before_bytes": len(before),
            "baseline_before_sha256": hashlib.sha256(before).hexdigest(),
            "baseline_after_sha256": hashlib.sha256(after).hexdigest(),
            "section_sha256": hashlib.sha256(section).hexdigest(),
        }
        raw_evidence = (json.dumps(evidence, indent=2, sort_keys=True) + "\n").encode()
        self.evidence.write_bytes(raw_evidence)
        self.evidence.chmod(0o600)
        result = self.invoke()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.baseline.read_bytes(), after)
        self.assertEqual(self.evidence.read_bytes(), raw_evidence)
        self.assertEqual(result.stdout.strip(), evidence["baseline_after_sha256"])

    def test_digest_file_retries_preserve_the_original_record(self):
        output = self.root / "baseline.sha256"
        for _ in range(2):
            result = self.invoke("--output", output)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, "")
            self.assertEqual(self.baseline.read_bytes().count(b"## Sample"), 1)
            self.assertEqual(output.read_text(), hashlib.sha256(self.baseline.read_bytes()).hexdigest() + "\n")
            self.assertEqual(output.stat().st_mode & 0o777, 0o600)
        output.unlink()
        result = self.invoke("--output", output)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(output.read_text(), hashlib.sha256(self.baseline.read_bytes()).hexdigest() + "\n")

    def test_retry_rejects_a_matching_digest_with_group_or_other_access(self):
        output = self.root / "baseline.sha256"
        original = self.baseline.read_bytes()
        result = self.invoke("--output", output)
        self.assertEqual(result.returncode, 0, result.stderr)
        prospective = output.read_bytes()
        self.baseline.write_bytes(original)
        output.chmod(0o644)

        result = self.invoke("--output", output)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")
        self.assertEqual(self.baseline.read_bytes(), original)
        self.assertEqual(output.read_bytes(), prospective)
        self.assertEqual(output.stat().st_mode & 0o777, 0o644)

        output.chmod(0o600)
        retry = self.invoke("--output", output)
        self.assertEqual(retry.returncode, 0, retry.stderr)
        self.assertEqual(retry.stdout, "")
        self.assertEqual(self.baseline.read_bytes().count(b"## Sample"), 1)
        self.assertEqual(output.read_bytes(), prospective)

    def test_conflicting_digest_destinations_leave_every_record_file_intact(self):
        occupied = self.root / "occupied"
        occupied.write_bytes(b"earlier digest")
        symlink = self.root / "symlink"
        symlink.symlink_to(self.root / "absent")
        oversized = self.root / ("x" * (os.pathconf(self.root, "PC_NAME_MAX") + 1))
        for conflict in (occupied, self.baseline, self.checksum, self.evidence, symlink,
                         self.root / "absent" / "digest", oversized):
            with self.subTest(destination=conflict):
                result = self.invoke("--output", conflict)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, "")
                self.assertEqual(occupied.read_bytes(), b"earlier digest")
                self.assertEqual(self.baseline.read_bytes(), b"# Inventory\n")
                self.assertFalse(self.evidence.exists())
                self.assertFalse(self.checksum.exists())

    def test_late_digest_collision_preserves_the_baseline_and_allows_retry(self):
        occupied = self.root / "baseline.sha256"
        # Force a competing writer after staging, with real filesystem operations.
        inject_collision = """
import os, runpy, sys

link = os.link
output = sys.argv[-1]

def publish(source, destination):
    if os.fspath(destination) == output:
        with open(output, 'xb') as competing:
            competing.write(b'competing digest\\n')
    link(source, destination)

os.link = publish
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name='__main__')
"""
        result = subprocess.run([sys.executable, "-I", "-B", "-c", inject_collision,
                                 *self.command(), "--output", occupied], capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")
        self.assertEqual(occupied.read_bytes(), b"competing digest\n")
        self.assertEqual(self.baseline.read_bytes(), b"# Inventory\n")
        evidence = self.evidence.read_bytes()
        self.assertEqual(self.checksum.read_text(), hashlib.sha256(evidence).hexdigest() + "\n")

        output = self.root / "retry.sha256"
        retry = self.invoke("--output", output)
        self.assertEqual(retry.returncode, 0, retry.stderr)
        self.assertEqual(retry.stdout, "")
        self.assertEqual(self.baseline.read_bytes().count(b"## Sample"), 1)
        self.assertEqual(output.read_text(), hashlib.sha256(self.baseline.read_bytes()).hexdigest() + "\n")
        self.assertEqual(self.evidence.read_bytes(), evidence)
        self.assertEqual(occupied.read_bytes(), b"competing digest\n")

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

    def test_retry_rejects_matching_evidence_or_checksum_with_group_or_other_access(self):
        original = self.baseline.read_bytes()
        first = self.invoke()
        self.assertEqual(first.returncode, 0, first.stderr)
        self.baseline.write_bytes(original)
        output = self.root / "baseline.sha256"

        for path in (self.evidence, self.checksum):
            with self.subTest(destination=path.name):
                contents = path.read_bytes()
                self.baseline.write_bytes(original)
                output.unlink(missing_ok=True)
                path.chmod(0o644)
                try:
                    result = self.invoke("--output", output)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertEqual(result.stdout, "")
                    self.assertEqual(self.baseline.read_bytes(), original)
                    self.assertFalse(output.exists())
                    self.assertEqual(path.stat().st_mode & 0o777, 0o644)
                    self.assertEqual(path.read_bytes(), contents)
                finally:
                    path.chmod(0o600)

    def test_retry_rejects_matching_evidence_or_checksum_owned_by_another_user(self):
        original = self.baseline.read_bytes()
        first = self.invoke()
        self.assertEqual(first.returncode, 0, first.stderr)
        # Simulate a different effective UID without requiring privileged chown.
        different_user = """
import os, runpy, sys

other_user = os.geteuid() + 1
os.geteuid = lambda: other_user
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name='__main__')
"""
        saved = {path: path.read_bytes() for path in (self.evidence, self.checksum)}
        for path, contents in saved.items():
            with self.subTest(destination=path.name):
                self.baseline.write_bytes(original)
                self.evidence.unlink(missing_ok=True)
                self.checksum.unlink(missing_ok=True)
                path.write_bytes(contents)
                path.chmod(0o600)
                result = subprocess.run([sys.executable, "-I", "-B", "-c", different_user,
                                         *self.command()], capture_output=True, text=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, "")
                self.assertEqual(self.baseline.read_bytes(), original)
                self.assertEqual(path.read_bytes(), contents)
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_publication_reuses_only_private_evidence_or_checksum_from_a_competing_writer(self):
        inject_collision = """
import os, runpy, sys
from pathlib import Path

target = Path(sys.argv.pop(1))
mode = int(sys.argv.pop(1), 8)
foreign_owner = sys.argv.pop(1) == 'True'
link = os.link

def publish(source, destination):
    if Path(destination) == target:
        with target.open('xb') as competing:
            competing.write(Path(source).read_bytes())
        target.chmod(mode)
        if foreign_owner:
            other_user = os.geteuid() + 1
            os.geteuid = lambda: other_user
    link(source, destination)

os.link = publish
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name='__main__')
"""
        original = self.baseline.read_bytes()
        appended = b"# Inventory\n\n## Sample\n\nChecked the sample.\n"
        for path in (self.evidence, self.checksum):
            for mode, foreign_owner in (("600", False), ("644", False), ("600", True)):
                with self.subTest(destination=path.name, mode=mode, foreign_owner=foreign_owner):
                    self.baseline.write_bytes(original)
                    self.evidence.unlink(missing_ok=True)
                    self.checksum.unlink(missing_ok=True)
                    result = subprocess.run([sys.executable, "-I", "-B", "-c", inject_collision,
                                             str(path), mode, str(foreign_owner), *self.command()],
                                            capture_output=True, text=True, timeout=10)
                    if mode == "600" and not foreign_owner:
                        self.assertEqual(result.returncode, 0, result.stderr)
                        self.assertEqual(self.baseline.read_bytes(), appended)
                    else:
                        self.assertNotEqual(result.returncode, 0)
                        self.assertEqual(result.stdout, "")
                        self.assertEqual(self.baseline.read_bytes(), original)
                        if path == self.evidence:
                            self.assertFalse(self.checksum.exists())
                    self.assertEqual(path.stat().st_mode & 0o777, int(mode, 8))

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

    def test_outside_edit_during_record_is_preserved(self):
        edit_after_checksum = """
import os
from pathlib import Path
import runpy
import sys

baseline, checksum = map(Path, sys.argv[1:3])
link = os.link
def publish_then_edit(source, destination):
    link(source, destination)
    if destination == checksum:
        baseline.write_text("# Outside edit")

os.link = publish_then_edit
sys.argv = sys.argv[3:]
runpy.run_path(sys.argv[0], run_name="__main__")
"""
        result = subprocess.run([sys.executable, "-I", "-B", "-c", edit_after_checksum,
                                 self.baseline, self.checksum, *self.command()],
                                capture_output=True, text=True, timeout=10)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("baseline changed before the append", result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertEqual(self.baseline.read_bytes(), b"# Outside edit")

    def test_concurrent_retries_append_once(self):
        def stop_and_drain(caller):
            if caller.poll() is None:
                caller.kill()
            caller.communicate()

        callers = []
        for _ in range(3):
            caller = subprocess.Popen(self.command(), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            self.addCleanup(stop_and_drain, caller)
            callers.append(caller)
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
        report = json.dumps(self.report_data)
        self.report.write_text(report[:-1] + ', "missing": []}')
        result = self.invoke()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("duplicate JSON key: missing", result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertEqual(self.baseline.read_bytes(), b"# Inventory\n")
        self.assertFalse(self.evidence.exists())
        self.assertFalse(self.checksum.exists())

    def test_retry_after_a_later_append_preserves_both_records(self):
        first = self.invoke()
        self.assertEqual(first.returncode, 0, first.stderr)
        first_report = self.report.read_bytes()
        first_section = self.section.read_bytes()
        first_evidence = self.evidence
        first_checksum = self.checksum
        self.evidence = self.root / "next.json"
        self.checksum = self.root / "next.sha256"
        self.report.write_text(json.dumps(self.report_data | {"baseline_sha256": first.stdout.strip(), "missing": []}))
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

    def test_pairwise_report_never_changes_its_replayable_input(self):
        self.prepare_map()
        self.baseline = self.root / "first"
        snapshot = b'{"plugins": [], "layers": ["inventory"], "row_count": 0}\n'
        self.baseline.write_bytes(snapshot)
        other = self.root / "second"
        other.write_bytes(snapshot)
        table = self.root / "counts"
        table.write_text(json.dumps({"format": 1, "counts": {"baseline": [0, 0], "read": [0, 0]},
                                    "rules": []}))
        pair = [CLI, "diff", "--pairwise", "--baseline", self.baseline, "--read", other, "--table", table]
        report = subprocess.check_output(pair)
        self.report.write_bytes(report)
        output = self.root / "digest"
        for command in (self.command(), self.mapped_command()):
            with self.subTest(command=command[4]):
                result = subprocess.run([*command, "--output", output], capture_output=True, text=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("policy diff", result.stderr)
                self.assertEqual(result.stdout, "")
                self.assertEqual(self.baseline.read_bytes(), snapshot)
                self.assertEqual(subprocess.check_output(pair), report)
                self.assertFalse(any(p.exists() for p in (self.evidence, self.checksum, output)))

    def test_both_section_modes_protect_non_markdown_baselines_even_with_a_policy_report(self):
        self.prepare_map()
        output = self.root / "digest"
        for filename, baseline in (("ledger.md", b'{"plugins":[]}\n'), ("ledger", b'\xef\xbb\xbf[]'),
                                   ("ledger", b'{"format":1,"format":2}'), ("ledger", b'# Sheet\x00\n'),
                                   ("ledger", b'\xff\xfeX'), ("ledger.JSON", b'{"plugins":'),
                                   (".json", b"Policy text"), (".JSON", b"Other text"),
                                   ("ledger", b'"NaN"'), ("ledger", b"123")):
            self.baseline = self.root / filename
            self.baseline.write_bytes(baseline)
            self.report_data["baseline_sha256"] = hashlib.sha256(baseline).hexdigest()
            self.report.write_text(json.dumps(self.report_data))
            for command in (self.command(), self.mapped_command()):
                with self.subTest(baseline=baseline, mode=command[4]):
                    result = subprocess.run([*command, "--output", output], capture_output=True, text=True)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertEqual(result.stdout, "")
                    self.assertEqual(self.baseline.read_bytes(), baseline)
                    self.assertFalse(any(p.exists() for p in (self.evidence, self.checksum, output)))

    def test_a_matching_digest_alone_cannot_authorize_an_append(self):
        self.prepare_map()
        before = self.baseline.read_bytes()
        output = self.root / "digest"
        for report in ({"baseline_sha256": self.report_data["baseline_sha256"]},
                       self.report_data | {"only_in_baseline": []}):
            self.report.write_text(json.dumps(report))
            for command in (self.command(), self.mapped_command()):
                with self.subTest(fields=sorted(report), mode=command[4]):
                    result = subprocess.run([*command, "--output", output], capture_output=True, text=True)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn("policy diff", result.stderr)
                    self.assertEqual(self.baseline.read_bytes(), before)
                    self.assertFalse(any(p.exists() for p in (self.evidence, self.checksum, output)))

    def test_each_record_mode_leaves_the_policy_baseline_readable_by_diff(self):
        self.prepare_map()
        self.baseline = self.root / "ledger"
        table = self.root / "table"
        read = self.root / "rows"
        read.write_text(json.dumps({"row_count": 0, "plugins": [], "layers": ["page"]}))
        comparison = [CLI, "diff", "--baseline", self.baseline, "--table", table, "--read", read]
        for original in (b'Keep the dial.\n\n```json\n{"example": true}\n```\n',
                         b'NaN\n', b'Infinity\n', b'-Infinity\n'):
            rule = {"name": "dial", "want": "optional", "versions": "follow-listing",
                    "cite": {"line": 1, "text": original.decode().splitlines()[0]}}
            table.write_text(json.dumps({"format": 1, "counts": {"page": [0, 0]}, "rules": [rule]}))
            for command in (self.command(), self.mapped_command()):
                with self.subTest(original=original, mode=command[4]):
                    self.evidence.unlink(missing_ok=True)
                    self.checksum.unlink(missing_ok=True)
                    self.baseline.write_bytes(original)
                    self.report.write_bytes(subprocess.check_output(comparison))
                    result = subprocess.run(command, capture_output=True, text=True)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(json.loads(subprocess.check_output(comparison))["baseline_sha256"],
                                     result.stdout.strip())
                    self.assertTrue(self.baseline.read_bytes().startswith(original))
                    self.assertEqual(subprocess.check_output(command, text=True), result.stdout)

    def test_supplied_section_must_leave_a_readable_text_baseline(self):
        self.section.write_bytes(b"## Sheet\n\npartial\x00text\n")
        result = self.invoke()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.baseline.read_bytes(), b"# Inventory\n")
        self.assertFalse(self.evidence.exists())
        self.assertFalse(self.checksum.exists())

    def test_generated_section_identifies_the_invalid_report_row(self):
        self.prepare_map()
        self.report_data["checks"].append({"name": "torn-page", "check": "single_entry"})
        self.report.write_text(json.dumps(self.report_data))
        result = subprocess.run(self.mapped_command(), capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("checks row 2", result.stderr)
        self.assertIn("torn-page", result.stderr)
        self.assertFalse(self.evidence.exists())

    def test_account_map_records_single_entry_results(self):
        self.prepare_map()
        table = self.root / "table.json"
        read = self.root / "read.json"
        matches = [
            {"name": "Paper lantern", "source": "ink", "layer": "page", "state": "enabled"},
            {"name": "Paper lantern", "source": "chalk", "layer": "page", "state": "disabled"},
        ]
        for want, count, failed, missing in (
            ("optional", 0, 0, 0),
            ("optional", 1, 0, 0),
            ("optional", 2, 1, 0),
            ("installed", 0, 1, 1),
            ("installed", 1, 0, 0),
            ("installed", 2, 1, 0),
        ):
            with self.subTest(want=want, count=count):
                self.baseline.write_bytes(b"# Inventory\n")
                self.evidence.unlink(missing_ok=True)
                self.checksum.unlink(missing_ok=True)
                table.write_text(json.dumps({"format": 1, "counts": {"page": [count, count]}, "rules": [
                    {"name": "Paper lantern", "layer": "page", "want": want, "versions": "follow-listing",
                     "single_entry": True, "cite": {"line": 1, "text": "# Inventory"}}]}))
                read.write_text(json.dumps({"row_count": count, "layers": ["page"], "plugins": matches[:count]}))
                report = subprocess.check_output([str(CLI), "diff", "--table", str(table),
                                                  "--baseline", str(self.baseline), "--read", str(read)])
                self.report.write_bytes(report)
                result = subprocess.run(self.mapped_command(), capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                baseline = self.baseline.read_text()
                self.assertIn("## Trial ledger\n", baseline)
                self.assertIn(f"Missing ({missing})\n", baseline)
                self.assertIn(f"Checks ({failed} failed of 1)\n", baseline)
                check = {"name": "Paper lantern", "layer": "page", "check": "single_entry",
                         "allow_zero": want == "optional", "count": count, "ok": failed == 0}
                self.assertIn("    " + json.dumps(check, sort_keys=True) + "\n", baseline)
                self.assertEqual(json.loads(report)["checks"], [check])
                self.assertEqual(json.loads(self.evidence.read_bytes())["report"], json.loads(report))

    def test_record_retains_each_exact_comparison_and_counts_its_result(self):
        self.prepare_map()
        table = self.root / "table.json"
        read = self.root / "read.json"
        rule = {"name": "Paper lantern", "want": "installed", "versions": "follow-listing",
                "expected_version": "v2", "expected_sha256": "a" * 64, "forbidden_versions": ["v1"],
                "cite": {"line": 1, "text": "# Inventory"}}
        table.write_text(json.dumps({"format": 1, "counts": {"page": [2, 2]}, "rules": [rule]}))
        identity = {"name": "Paper lantern", "layer": "page", "state": "installed"}
        rows = [dict(identity, source="ink", version="v2", sha256="0" * 64),
                dict(identity, source="chalk", version="v1", sha256="a" * 64)]
        read.write_text(json.dumps({"row_count": len(rows), "plugins": rows}))
        for command in (self.command(), self.mapped_command()):
            with self.subTest(selector=command[4]):
                self.baseline.write_bytes(b"# Inventory\n")
                self.evidence.unlink(missing_ok=True)
                self.checksum.unlink(missing_ok=True)
                report = subprocess.check_output([CLI, "diff", "--table", table,
                                                  "--baseline", self.baseline, "--read", read])
                self.report.write_bytes(report)
                result = subprocess.run(command, capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                saved = json.loads(self.evidence.read_bytes())["report"]
                self.assertEqual(saved, json.loads(report))
                outcomes = {(r["source"], r["check"]): r["ok"] for r in saved["checks"]}
                self.assertEqual(outcomes, {("ink", "expected_version"): True,
                                            ("ink", "expected_sha256"): False,
                                            ("ink", "forbidden_version"): True,
                                            ("chalk", "expected_version"): False,
                                            ("chalk", "expected_sha256"): True,
                                            ("chalk", "forbidden_version"): False})
                if "--account-map" in command:
                    self.assertIn("Checks (3 failed of 6)", self.baseline.read_text())

    def test_record_rejects_results_that_contradict_or_lack_their_evidence(self):
        self.prepare_map()
        before = self.baseline.read_bytes()
        self.report_data["missing"] = []
        output = self.root / "digest"
        identity = {"name": "Dial", "source": "ink", "layer": "page"}
        version = dict(identity, check="expected_version", expected="v2", ok=True)
        digest = dict(identity, check="expected_sha256", expected="a" * 64, ok=True)
        excluded = dict(identity, check="forbidden_version", observed="v1")
        single = {"name": "Dial", "check": "single_entry"}
        bad_checks = [
            version, dict(version, observed="v1"), dict(version, observed="v2", ok=False),
            digest, dict(digest, observed="0" * 64), dict(digest, observed="bad", ok=False),
            dict(digest, expected="0" * 64, observed="0" * 64),
            dict(excluded, forbidden_versions=["v1"], ok=True),
            dict(excluded, forbidden_versions=["v2"], ok=False),
            dict(single, count=0, allow_zero=False, ok=True),
            dict(single, count=0, allow_zero=True, ok=False),
            dict(single, count=1, ok=False), dict(single, count=2, ok=True),
        ]
        bad_states = [dict(identity, expected="disabled", observed="disabled"),
                      dict(identity, expected="disabled", observed="installed"),
                      dict(identity, expected="installed", observed="enabled"),
                      dict(identity, skill="fold", expected=False, observed=False)]
        cases = [("checks", row) for row in bad_checks]
        cases.extend(("state_mismatch", row) for row in bad_states)
        for group, row in cases:
            for command in (self.command(), self.mapped_command()):
                with self.subTest(group=group, row=row, mode=command[4]):
                    self.report_data.update(checks=[], state_mismatch=[])
                    self.report_data[group] = [row]
                    self.report.write_text(json.dumps(self.report_data))
                    result = subprocess.run([*command, "--output", output], capture_output=True, text=True)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn(f"{group} row 1", result.stderr)
                    self.assertEqual(self.baseline.read_bytes(), before)
                    self.assertFalse(any(p.exists() for p in (self.evidence, self.checksum, output)))

    def test_earlier_excluded_version_result_requires_evidence_from_the_original_append(self):
        before = self.baseline.read_bytes()
        section = self.section.read_bytes()
        self.report_data["checks"] = [{"name": "Dial", "source": "ink", "layer": "page",
                                       "check": "forbidden_version", "observed": "v1", "ok": True}]
        self.report.write_text(json.dumps(self.report_data))
        fresh = self.invoke()
        self.assertNotEqual(fresh.returncode, 0)
        self.assertIn("generate a fresh diff", fresh.stderr)
        self.assertEqual(self.baseline.read_bytes(), before)
        self.assertFalse(self.evidence.exists())
        self.assertFalse(self.checksum.exists())
        self.check_recorded_retry(before, section, before + b"\n" + section)

    def test_missing_copy_cannot_pass_a_zero_count_when_source_order_varies(self):
        self.report_data["missing"] = [{"name": "Dial", "sources": ["ink", "chalk"]}]
        self.report_data["checks"] = [{"name": "Dial", "sources": ["chalk", "ink"],
                                       "check": "single_entry", "count": 0, "ok": True}]
        self.report.write_text(json.dumps(self.report_data))
        result = self.invoke()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("single-entry", result.stderr)
        self.assertEqual(self.baseline.read_bytes(), b"# Inventory\n")
        self.assertFalse(self.evidence.exists())

    def test_record_cross_checks_copy_counts_and_observations_in_both_modes(self):
        self.prepare_map()
        identity = {"name": "Dial", "source": "ink", "layer": "page"}
        version = dict(identity, check="expected_version", expected="v1", observed="v1", ok=True)
        sha = dict(identity, check="expected_sha256", expected="a" * 64, observed="a" * 64, ok=True)
        excluded = dict(identity, check="forbidden_version", observed="v1", forbidden_versions=["v3"],
                        sha256="a" * 64, ok=True)
        single = {"name": "Dial", "sources": ["ink", "chalk"], "check": "single_entry",
                  "count": 1, "allow_zero": False, "ok": True}
        missing = {"name": "Dial", "sources": ["ink", "chalk"]}
        overflow = {"name": "Dial", "layer": "page", "sources": ["chalk", "ink"], "copies_over_one": 1}
        mismatch = dict(identity, expected="disabled", observed="enabled")
        layer_pair = {"name": "Dial", "layers": ["desktop", "synced"]}
        source_pair = {"name": "Dial", "layer": "page", "sources": ["ink", "chalk"]}
        wildcard = {"name": "Dial", "check": "single_entry", "count": 1, "ok": True}
        other_scope = dict(single, layer="page", sources=["ink"])
        cases = [
            dict(checks=[single, other_scope]),
            dict(checks=[dict(single, sources=["ink", "paint"]), dict(single, sources=["paint", "chalk"])]),
            dict(checks=[single], missing=[{"name": "Dial", "sources": ["ink"]}]),
            dict(checks=[version], extra=[identity]),
            dict(checks=[single], extra=[identity]),
            dict(extra=[overflow, identity]),
            dict(missing=[missing], extra=[identity]),
            dict(checks=[version], unclassified=[dict(identity, source="chalk")]),
            dict(extra=[identity], unclassified=[dict(identity, layer="sheet")]),
            dict(checks=[wildcard], duplicate=[layer_pair]),
            dict(missing=[{"name": "Dial"}], duplicate=[layer_pair]),
            dict(checks=[dict(wildcard, layer="desktop")], missing=[{"name": "Dial", "layer": "synced"}],
                 duplicate=[layer_pair]),
            dict(checks=[single], duplicate=[source_pair]),
            dict(checks=[dict(single, count=0, ok=True, allow_zero=True)], duplicate=[source_pair]),
            dict(missing=[missing], checks=[version]),
            dict(missing=[missing], state_mismatch=[mismatch]),
            dict(missing=[missing], extra=[overflow]),
            dict(checks=[single], extra=[overflow]),
            dict(checks=[single, dict(single, count=2, ok=False)]),
            dict(checks=[dict(single, layer="page", count=3, ok=False)], extra=[overflow]),
            dict(checks=[dict(single, count=3, ok=False)], extra=[overflow, dict(overflow, layer="sheet")]),
            dict(checks=[single, version, version]),
            dict(checks=[dict(single, count=2, ok=False), version]),
            dict(checks=[single, version, dict(version, source="chalk")]),
            dict(checks=[single], state_mismatch=[mismatch, mismatch]),
            dict(checks=[version, dict(excluded, observed="v2")]),
            dict(checks=[version, version, dict(version, observed="v2", ok=False), excluded,
                         dict(excluded, observed="v2"), dict(excluded, observed="v2")]),
            dict(checks=[sha, dict(excluded, sha256="b" * 64)]),
            dict(checks=[sha, sha, dict(sha, observed="b" * 64, ok=False), excluded,
                         dict(excluded, sha256="b" * 64), dict(excluded, sha256="b" * 64)]),
            dict(checks=[sha, {key: val for key, val in excluded.items() if key != "sha256"}]),
            dict(checks=[version, version, excluded]),
            dict(checks=[version, dict(version, expected="v2", observed="v2")]),
            dict(checks=[sha, dict(sha, expected="b" * 64, observed="b" * 64)]),
            dict(checks=[excluded, dict(excluded, forbidden_versions=["v4"])]),
            dict(checks=[version, dict(excluded, forbidden_versions=["v1"], ok=False)]),
            dict(checks=[version, version, sha]),
            dict(checks=[version], state_mismatch=[mismatch, mismatch]),
            dict(checks=[dict(single, count=2, ok=False)], extra=[
                dict(overflow, sources=["ink"]), dict(overflow, sources=["chalk"])]),
        ]
        for overrides in cases:
            for command in (self.command(), self.mapped_command()):
                with self.subTest(report=overrides, mode=command[4]):
                    self.baseline.write_bytes(b"# Inventory\n")
                    self.evidence.unlink(missing_ok=True)
                    self.checksum.unlink(missing_ok=True)
                    report = self.report_data | dict(missing=[], extra=[], checks=[], state_mismatch=[],
                                                     duplicate=[], unclassified=[]) | overrides
                    self.report.write_text(json.dumps(report))
                    result = subprocess.run(command, capture_output=True, text=True)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn("Dial", result.stderr)
                    self.assertEqual(self.baseline.read_bytes(), b"# Inventory\n")
                    self.assertFalse(self.evidence.exists())
                    self.assertFalse(self.checksum.exists())

    def test_retry_preserves_an_earlier_zero_copy_failure_for_an_optional_entry(self):
        before = self.baseline.read_bytes()
        section = self.section.read_bytes()
        self.report_data.update(missing=[], checks=[{"name": "Dial", "check": "single_entry",
                                                     "count": 0, "ok": False}])
        self.report.write_text(json.dumps(self.report_data))
        self.assertNotEqual(self.invoke().returncode, 0)
        self.assertFalse(self.evidence.exists())
        self.check_recorded_retry(before, section, before + b"\n" + section)

    def test_record_preserves_reordered_checks_for_repeated_copies_and_disjoint_rules(self):
        self.prepare_map()
        base = {"name": "Dial", "want": "installed", "versions": "follow-listing", "single_entry": True,
                "expected_version": "v1", "expected_sha256": "a" * 64, "forbidden_versions": ["v3"],
                "cite": {"line": 1, "text": "# Inventory"}}
        table = self.root / "table.json"
        table.write_text(json.dumps({"format": 1, "counts": {"page": [4, 4], "sheet": [2, 2]}, "rules": [
            dict(base, sources=["ink"], layer="page"),
            dict(base, sources=["chalk"], expected_version="v2"),
            dict(base, sources=["ink"], layer="sheet", expected_sha256="c" * 64),
            dict(base, sources=["paint"], layer="page"),
        ]}))
        row = {"name": "Dial", "source": "ink", "layer": "page", "state": "installed",
               "version": "v1", "sha256": "a" * 64}
        rows = [row, row, dict(row, version="v3", sha256="b" * 64), dict(row, source="chalk"),
                dict(row, source="chalk", layer="sheet"), dict(row, layer="sheet", sha256="c" * 64)]
        read = self.root / "rows.json"
        read.write_text(json.dumps({"plugins": rows, "row_count": 6}))
        report = json.loads(subprocess.check_output([CLI, "diff", "--table", table, "--baseline",
                                                     self.baseline, "--read", read]))
        checks = report["checks"]
        report["checks"] = ([c for c in checks if c["check"] == "forbidden_version"][::-1]
                            + [c for c in checks if c["check"] != "forbidden_version"])
        self.report.write_text(json.dumps(report))
        result = subprocess.run(self.mapped_command(), capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(self.evidence.read_bytes())["report"], report)

    def test_account_map_records_unclassified_rows_with_or_without_an_observed_state(self):
        self.prepare_map()
        row = {"name": "Loose leaf", "source": "ink", "layer": "page"}
        for entry in (row, row | {"state": "queued"}):
            with self.subTest(entry=entry):
                self.baseline.write_bytes(b"# Inventory\n")
                self.evidence.unlink(missing_ok=True)
                self.checksum.unlink(missing_ok=True)
                self.report_data["unclassified"] = [entry]
                self.report.write_text(json.dumps(self.report_data))
                result = subprocess.run(self.mapped_command(), capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("    " + json.dumps(entry, sort_keys=True) + "\n", self.baseline.read_text())
                self.assertEqual(json.loads(self.evidence.read_bytes())["report"]["unclassified"], [entry])

    def test_record_distinguishes_duplicate_spellings_and_excluded_copies_from_checked_copies(self):
        self.prepare_map()
        rule = {"want": "enabled", "versions": "follow-listing", "single_entry": True,
                "expected_version": "v1", "cite": {"line": 1, "text": "# Inventory"}}
        table = self.root / "table.json"
        table.write_text(json.dumps({"format": 1, "counts": {"desktop": [4, 4], "synced": [2, 2]}, "rules": [
            dict(rule, name="Dial", sources=["ink"], aliases={"ink": ["Pointer"]}),
            dict(rule, name="Card", sources=["ink"]),
            {"name": "Card", "want": "absent", "sources": ["chalk"], "versions": "follow-listing",
             "cite": rule["cite"]},
        ]}))
        row = {"source": "ink", "layer": "desktop", "state": "enabled", "version": "v1"}
        rows = [dict(row, name="Pointer"), dict(row, name="Pointer", source="wax", layer="synced"),
                dict(row, name="Card"), dict(row, name="Card", source="chalk"),
                dict(row, name="Scrap"), dict(row, name="Scrap", layer="synced")]
        read = self.root / "rows.json"
        read.write_text(json.dumps({"plugins": rows, "row_count": len(rows)}))
        self.report.write_bytes(subprocess.check_output([CLI, "diff", "--table", table, "--baseline",
                                                        self.baseline, "--read", read]))
        report = json.loads(self.report.read_bytes())
        self.assertCountEqual([r["name"] for r in report["duplicate"]], ["Dial", "Card", "Scrap"])
        self.assertEqual(report["extra"], [{"name": "Card", "source": "chalk", "layer": "desktop"}])
        self.assertCountEqual([r["name"] for r in report["unclassified"]], ["Pointer", "Scrap", "Scrap"])
        result = subprocess.run(self.mapped_command(), capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(self.evidence.read_bytes())["report"], report)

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

    def test_record_requires_both_compared_layers_for_a_cross_layer_duplicate(self):
        self.prepare_map()
        for layers in (["desktop"], ["synced", "other"], ["desktop", "desktop"],
                       ["desktop", "synced"]):
            with self.subTest(layers=layers):
                self.report_data["duplicate"] = [{"name": "reed", "layers": layers}]
                self.report.write_text(json.dumps(self.report_data))
                result = subprocess.run(self.mapped_command(), capture_output=True, text=True)
                if layers == ["desktop", "synced"]:
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertIn("Duplicate (1)", self.baseline.read_text())
                else:
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn("duplicate row 1", result.stderr)
                    self.assertFalse(self.evidence.exists())

    def test_account_section_records_distinct_sources_for_a_duplicate(self):
        self.prepare_map()
        row = {"name": "Folded card", "layer": "page", "sources": ["chalk", "ink"]}
        for sources in (["ink"], ["ink", "ink"], row["sources"]):
            with self.subTest(sources=sources):
                self.report_data["duplicate"] = [row | {"sources": sources}]
                self.report.write_text(json.dumps(self.report_data))
                result = subprocess.run(self.mapped_command(), capture_output=True, text=True)
                if sources == row["sources"]:
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertIn("Duplicate (1)", self.baseline.read_text())
                    self.assertIn(json.dumps(row, sort_keys=True), self.baseline.read_text())
                else:
                    self.assertNotEqual(result.returncode, 0)
                    self.assertFalse(self.evidence.exists())

    def test_mapped_heading_preserves_unicode_and_escapes_markdown_punctuation(self):
        self.prepare_map()
        (self.root / "map.json").write_text(
            json.dumps({"slot-7": "Caffe\u0301 — l’élan_a [west] #"}), encoding="utf-8",
        )
        result = subprocess.run(self.mapped_command(), capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.baseline.read_text(encoding="utf-8").splitlines()[2],
                         "## Caffe\u0301 — l’élan\\_a \\[west\\] \\#")

    def test_archive_checks_need_distinct_installed_copies_across_the_whole_report(self):
        self.prepare_map()
        before = self.baseline.read_bytes()
        first = dict(name="Dial", source="ink", layer="page", check="archive",
                     installed="sample", ok=True, differences={})
        second = dict(first, name="Wheel", layer="desktop")
        for key in ("sample", "other"):
            for command in (self.command(), self.mapped_command()):
                with self.subTest(key=key, mode=command[4]):
                    self.baseline.write_bytes(before)
                    self.evidence.unlink(missing_ok=True)
                    self.checksum.unlink(missing_ok=True)
                    self.report_data["checks"] = [first, dict(second, installed=key)]
                    self.report.write_text(json.dumps(self.report_data))
                    result = subprocess.run(command, capture_output=True, text=True)
                    if key == "other":
                        self.assertEqual(result.returncode, 0, result.stderr)
                    else:
                        self.assertNotEqual(result.returncode, 0)
                        self.assertIn("checks row 2", result.stderr)
                        self.assertIn("Wheel", result.stderr)
                        self.assertEqual(self.baseline.read_bytes(), before)
                        self.assertFalse(self.evidence.exists())
                        self.assertFalse(self.checksum.exists())

    def test_mapped_archive_result_must_agree_with_its_differences(self):
        self.prepare_map()
        before = self.baseline.read_bytes()
        output = self.root / "baseline.sha256"
        for changed, ok in ((True, True), (False, False), (True, False), (False, True)):
            with self.subTest(changed=changed, ok=ok):
                self.baseline.write_bytes(before)
                for path in (self.evidence, self.checksum, output):
                    path.unlink(missing_ok=True)
                self.report_data["checks"] = [{
                    "name": "Gauging card", "source": "chalk", "layer": "page", "check": "archive",
                    "installed": "sample", "ok": ok, "differences": {"changed": ["dial"]} if changed else {},
                }]
                self.report.write_text(json.dumps(self.report_data))
                result = subprocess.run([*self.mapped_command(), "--output", output],
                                        capture_output=True, text=True)
                if ok != changed:
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertIn(f"Checks ({int(changed)} failed of 1)", self.baseline.read_text())
                else:
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn("checks row 1", result.stderr)
                    self.assertIn("Gauging card", result.stderr)
                    self.assertEqual(self.baseline.read_bytes(), before)
                    self.assertFalse(any(p.exists() for p in (self.evidence, self.checksum, output)))

    def test_mapped_record_rejects_invalid_archive_difference_paths(self):
        self.prepare_map()
        self.report_data["missing"] = []
        self.report_data["checks"] = [{
            "name": "Paper lantern", "source": "ink", "layer": "page", "check": "archive",
            "installed": "sample", "ok": False, "differences": {"extra": ["dial"], "missing": ["dial"]},
        }]
        self.report.write_text(json.dumps(self.report_data))
        self.assertNotEqual(subprocess.run(self.mapped_command(), capture_output=True).returncode, 0)
        self.assertFalse(self.evidence.exists())
        for paths in ([], [""], ["same", "same"], ["/root"], ["../root"], ["a/../b"],
                      ["a//b"], ["./part"], ["trailing/"], ["nul\x00byte"], [False]):
            with self.subTest(paths=paths):
                self.baseline.write_bytes(b"# Inventory\n")
                self.evidence.unlink(missing_ok=True)
                self.checksum.unlink(missing_ok=True)
                self.prepare_map()
                self.report_data["missing"] = []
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
                if failure == "duplicate key":
                    self.assertIn("duplicate JSON key: slot-7", result.stderr)
                self.assertEqual(result.stdout, "")
                self.assertFalse(self.evidence.exists())
                self.assertEqual(self.baseline.read_bytes(), b"# Inventory\n")
