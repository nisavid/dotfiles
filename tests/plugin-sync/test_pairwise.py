import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


COMMAND = Path(os.environ["PLUGIN_SYNC_TEST_PREFIX"]) / "bin" / "plugin-sync"


class PairwiseDiff(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.baseline = self.root / "first.json"
        self.read = self.root / "second.json"
        self.table = self.root / "counts.json"
        self.output = self.root / "comparison.json"
        self.descriptor = {"format": 1, "counts": {"baseline": [3, 3], "read": [3, 3]}, "rules": []}
        self.table.write_text(json.dumps(self.descriptor))

    def run_diff(self):
        return subprocess.run([COMMAND, "diff", "--pairwise", "--baseline", self.baseline,
                               "--read", self.read, "--table", self.table, "--output", self.output],
                              capture_output=True, text=True)

    def test_exact_names_and_version_multiplicity(self):
        def write(path, entries):
            rows = [{"name": name, "source": "wax", "layer": "inventory",
                     "state": "enabled", "version": version} for name, version in entries]
            path.write_text(json.dumps({"plugins": rows, "row_count": len(rows)}))
        write(self.baseline, [("Tile", "a"), ("Tile", "a"), ("Paper", "b")])
        write(self.read, [("Tile", "a"), ("Rim", "b"), ("Rim", "c")])
        result = self.run_diff()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "")
        report = json.loads(self.output.read_text())
        self.assertEqual(report["only_in_baseline"], ["Paper"])
        self.assertEqual(report["only_in_read"], ["Rim"])
        self.assertEqual(report["version_differences"],
                         [{"name": "Tile", "baseline": ["a", "a"], "read": ["a"]}])
        self.assertEqual(report["version_not_observed"], [])
        self.assertEqual(report["repeated_names"], {"baseline": {"Tile": 2}, "read": {"Rim": 2}})
        for side in ("baseline", "read", "table"):
            self.assertEqual(report[side + "_sha256"], hashlib.sha256(getattr(self, side).read_bytes()).hexdigest())

    def test_desktop_rows_do_not_supply_versions_or_resolve_friendly_names(self):
        rows = [{"name": s, "id": s + "@chalk", "enabled": False, "installPath": "unused"}
                for s in ("Raw key", "Pin", "Pin")]
        self.baseline.write_text(json.dumps({"plugins": rows}))
        rows[0] = {"name": "Tile", "id": "Tile@chalk", "enabled": True, "installPath": "unused"}
        self.read.write_text(json.dumps({"plugins": rows}))
        result = self.run_diff()
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(self.output.read_text())
        self.assertEqual(report["only_in_baseline"], ["Raw key"])
        self.assertEqual(report["only_in_read"], ["Tile"])
        self.assertEqual(report["version_not_observed"], ["Pin"])
        self.assertEqual(report["version_differences"], [])

    def test_portable_pair_requires_presence_states_and_valid_declared_layers(self):
        rows = [{"name": "Pin", "source": "wax", "layer": "inventory", "state": state}
                for state in ("installed", "enabled", "disabled")]
        valid = {"plugins": rows, "row_count": len(rows)}
        self.baseline.write_text(json.dumps(valid))
        self.read.write_text(json.dumps({**valid, "layers": ["inventory"]}))
        result = self.run_diff()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.output.unlink()
        invalid = [rows[0], rows[1] | {"name": "Tile", "state": "absent"}, rows[2]]
        for side_name in ("baseline", "read"):
            side = getattr(self, side_name)
            for change in ({"layers": None}, {"plugins": invalid}):
                with self.subTest(side=side_name, change=change):
                    side.write_text(json.dumps({**valid, **change}))
                    result = self.run_diff()
                    self.assertNotEqual(result.returncode, 0)
                    self.assertEqual(result.stdout, "")
                    self.assertFalse(self.output.exists())
                    if "plugins" in change:
                        for detail in (f"{side_name} row 2", "Tile", "wax", "inventory", "absent"):
                            self.assertIn(detail, result.stderr)
                    side.write_text(json.dumps(valid))

    def test_both_counts_and_rule_free_mode_are_enforced_before_publication(self):
        self.baseline.write_text('{"plugins":[]}')
        self.read.write_text('{"plugins":[]}')
        for counts, rules in (
                ({"baseline": [1, 2], "read": [0, 0]}, []),
                ({"baseline": [0, 0], "read": [1, 2]}, []),
                ({"baseline": [0, 0]}, []),
                ({"baseline": [0, 0], "read": [0, 0]}, [{}]),
                ({"baseline": [0, 0], "read": [False, 2]}, [])):
            with self.subTest(counts=counts, rules=rules):
                self.table.write_text(json.dumps({"format": 1, "counts": counts, "rules": rules}))
                result = self.run_diff()
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, "")
                self.assertFalse(self.output.exists())
        self.table.write_text(json.dumps({"format": 1, "counts": {"baseline": [0, 0], "read": [0, 2]},
                                          "rules": []}))
        result = self.run_diff()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(self.output.read_bytes())["row_counts"], {"baseline": 0, "read": 0})
        self.output.unlink()
        self.table.write_text(json.dumps(self.descriptor))
        result = subprocess.run([COMMAND, "diff", "--baseline", self.baseline, "--read", self.read,
                                 "--table", self.table, "--output", self.output], capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.output.exists())
