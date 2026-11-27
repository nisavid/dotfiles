import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


CLI = Path(os.environ["PLUGIN_SYNC_TEST_PREFIX"]) / "bin" / "plugin-sync"
DIRECTORY_SYNC_ERROR = "injected record directory sync failure"
FAIL_DIRECTORY_SYNC = """
import errno
import os
from pathlib import Path
import runpy
import sys

target = Path(sys.argv.pop(1))
contents = bytes.fromhex(sys.argv.pop(1))
parent = target.parent.stat()
fsync = os.fsync

def fail_after_publication(fd):
    if (os.path.samestat(os.fstat(fd), parent) and target.is_file()
            and (not contents or target.read_bytes() == contents)):
        raise OSError(errno.EIO, "injected record directory sync failure")
    fsync(fd)

os.fsync = fail_after_publication
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name="__main__")
"""


class RecordDurabilityTests(unittest.TestCase):
    before = b"# Inventory\n"
    section_bytes = b"## Sample\n\nChecked the sample.\n"
    after = b"# Inventory\n\n## Sample\n\nChecked the sample.\n"

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.baseline = self.root / "baseline.md"
        self.baseline.write_bytes(self.before)
        self.section = self.root / "section.md"
        self.section.write_bytes(self.section_bytes)
        self.report = self.root / "report.json"
        self.write_report(self.report, self.before)

    def write_report(self, path, baseline):
        report = {group: [] for group in ("missing", "extra", "duplicate", "state_mismatch",
                                         "unclassified", "checks")}
        report.update(baseline_sha256=hashlib.sha256(baseline).hexdigest(),
                      table_sha256="a" * 64, read_sha256="b" * 64)
        path.write_text(json.dumps(report))

    def invoke(self, evidence, checksum, *options, fail_after=None, contents=b"",
               section=None, report=None):
        command = [str(CLI), "record", "--baseline", str(self.baseline),
                   "--section", str(section or self.section), "--report", str(report or self.report),
                   "--evidence", str(evidence), "--checksum", str(checksum), *options]
        if fail_after is not None:
            command = [sys.executable, "-I", "-B", "-c", FAIL_DIRECTORY_SYNC,
                       str(fail_after), contents.hex(), *command]
        return subprocess.run(command, capture_output=True, text=True, timeout=10)

    def assert_sync_failure(self, result):
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn(DIRECTORY_SYNC_ERROR, result.stderr)
        self.assertEqual(result.stdout, "")

    def check_retry(self, evidence, checksum, target, output):
        options = ("--output", str(output)) if output else ()
        baseline_published = target == self.baseline
        contents = self.after if baseline_published else b""
        pending_baseline = self.after if baseline_published else self.before
        self.assert_sync_failure(self.invoke(evidence, checksum, *options,
                                             fail_after=target, contents=contents))
        self.assertEqual(self.baseline.read_bytes(), pending_baseline)
        published = {path: path.read_bytes() for path in (evidence, checksum, output)
                     if path is not None and path.exists()}
        self.assertTrue(target.exists())
        target_stat = target.stat()

        self.assert_sync_failure(self.invoke(evidence, checksum, *options,
                                             fail_after=target, contents=contents))
        self.assertEqual(self.baseline.read_bytes(), pending_baseline)

        retry = self.invoke(evidence, checksum, *options)
        self.assertEqual(retry.returncode, 0, retry.stderr)
        self.assertEqual(self.baseline.read_bytes(), self.after)
        self.assertTrue(os.path.samestat(target.stat(), target_stat))
        for path, data in published.items():
            self.assertEqual(path.read_bytes(), data)
        self.assertEqual(checksum.read_text(), hashlib.sha256(evidence.read_bytes()).hexdigest() + "\n")
        expected_digest = hashlib.sha256(self.after).hexdigest() + "\n"
        if output:
            self.assertEqual(retry.stdout, "")
            self.assertEqual(output.read_text(), expected_digest)
        else:
            self.assertEqual(retry.stdout, expected_digest)

    def test_retry_requires_sync_of_publications_in_distinct_or_shared_directories(self):
        for separate in (False, True):
            for failure in ("evidence", "checksum", "digest", "baseline"):
                with self.subTest(separate=separate, failure=failure):
                    root = self.root / f"{separate}-{failure}"
                    root.mkdir()
                    self.baseline = root / "baseline.md"
                    self.baseline.write_bytes(self.before)
                    destinations = {"baseline": self.baseline}
                    for name in ("evidence", "checksum", "digest"):
                        directory = root / name if separate else root
                        directory.mkdir(exist_ok=True)
                        destinations[name] = directory / name
                    self.check_retry(destinations["evidence"], destinations["checksum"],
                                     destinations[failure],
                                     destinations["digest"] if failure == "digest" else None)

    def test_retry_reports_the_later_append_only_after_syncing_its_directory(self):
        records = self.root / "records"
        records.mkdir()
        evidence = records / "sample.json"
        checksum = records / "evidence.sha256"
        original = self.invoke(evidence, checksum)
        self.assertEqual(original.returncode, 0, original.stderr)
        first_record = evidence.read_bytes()

        later_section = self.root / "later.md"
        later_bytes = b"## Second sample\n\nAnother comparison.\n"
        later_section.write_bytes(later_bytes)
        later_report = self.root / "later.json"
        self.write_report(later_report, self.after)
        current = self.after + b"\n" + later_bytes
        later = self.invoke(records / "later.json", records / "later.sha256",
                            section=later_section, report=later_report,
                            fail_after=self.baseline, contents=current)
        self.assert_sync_failure(later)
        self.assertEqual(self.baseline.read_bytes(), current)

        self.assert_sync_failure(self.invoke(evidence, checksum, fail_after=self.baseline,
                                             contents=current))
        retry = self.invoke(evidence, checksum)
        self.assertEqual(retry.returncode, 0, retry.stderr)
        self.assertEqual(retry.stdout, hashlib.sha256(current).hexdigest() + "\n")
        self.assertEqual(self.baseline.read_bytes(), current)
        self.assertEqual(evidence.read_bytes(), first_record)
