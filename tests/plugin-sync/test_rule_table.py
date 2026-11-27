import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import unittest


COMMAND = Path(os.environ["PLUGIN_SYNC_TEST_PREFIX"]) / "bin" / "plugin-sync"
SCHEMA = Path(__file__).resolve().parents[2] / "docs/agent-equipment/plugin-sync/rule-table.schema.json"


class RuleTableValidation(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.baseline = Path(workspace.name) / "baseline.md"
        self.table = Path(workspace.name) / "table.json"
        self.rule = {
            "name": "Paper dial",
            "want": "optional",
            "versions": "follow-listing",
            "cite": {"line": 1, "text": "Keep the dial."},
        }
        self.policy = {"format": 1, "counts": {"page": [0, 1]}, "rules": [self.rule]}
        self.baseline.write_bytes(b"Keep the dial.\n")

    def validate(self):
        self.table.write_text(json.dumps(self.policy))
        return subprocess.run([COMMAND, "validate", "--table", self.table, "--baseline", self.baseline],
                              capture_output=True, text=True)

    def test_schema_and_command_require_citation_text_to_fit_one_markdown_line(self):
        schema = json.loads(SCHEMA.read_bytes())
        constraint = schema["$defs"]["citation"]["properties"]["text"]
        forbidden_pattern = constraint.get("not", {}).get("pattern", r"(?!)")
        first_line = "Keep the dial.\u2028Observe the mark."
        self.baseline.write_bytes((first_line + "\r\nA second line.").encode("utf-8"))
        examples = [(first_line, True)]
        for ending in ("\r", "\n", "\r\n"):
            examples.extend([(first_line + ending, False), (first_line + ending + "A second line.", False)])
        for citation, accepted in examples:
            with self.subTest(citation=citation):
                self.rule["cite"]["text"] = citation
                result = self.validate()
                self.assertEqual(result.returncode == 0, accepted, result.stderr)
                # Exercise the text patterns without adding a schema-validator dependency.
                matches_schema = (bool(re.search(constraint["pattern"], citation))
                                  and not re.search(forbidden_pattern, citation))
                self.assertEqual(matches_schema, accepted)

    def test_exact_expectations_reject_placeholders_and_contradictory_rules(self):
        for constraints in ({"expected_sha256": "0" * 64}, {"expected_sha256": "A" * 64},
                            {"expected_sha256": "a" * 63}, {"expected_sha256": "a" * 64 + "\n"},
                            {"expected_version": " 1"}, {"want": "absent", "expected_version": "1"},
                            {"want": "absent", "expected_sha256": "a" * 64},
                            {"expected_version": "1", "forbidden_versions": ["1", "2"]}):
            with self.subTest(constraints=constraints):
                self.policy["rules"] = [self.rule | constraints]
                self.assertNotEqual(self.validate().returncode, 0)

    def test_rule_errors_identify_the_rejected_row_and_name_when_available(self):
        second = self.rule | {"name": "Gauging card"}
        examples = [
            (False, None, "expected a JSON object"),
            (second | {"want": "sometimes"}, "Gauging card", "unknown required state"),
            (second | {"cite": {"line": 1, "text": "Different policy."}}, "Gauging card", "citation"),
            (self.rule, "Paper dial", "overlapping rule selectors"),
        ]
        for invalid, name, reason in examples:
            with self.subTest(invalid=invalid):
                self.policy["rules"] = [self.rule, invalid]
                result = self.validate()
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, "")
                self.assertIn("rule row 2", result.stderr)
                if name:
                    self.assertIn(name, result.stderr)
                self.assertIn(reason, result.stderr)
