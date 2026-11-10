"""Editorial diagnostics preserve source bytes and distinguish narrow phrase cases.

The rewrite examples are development material for agent forward tests. These
tests evaluate the diagnostic's observable behavior, not generated prose quality.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "skills/zju-scientific-writing/scripts/diagnose_prose.py"
FIXTURES = ROOT / "evals/fixtures/writing-calibration-cases.json"
spec = importlib.util.spec_from_file_location("diagnose_prose", SCRIPT)
assert spec and spec.loader
diagnostic = importlib.util.module_from_spec(spec)
spec.loader.exec_module(diagnostic)


class WritingCalibrationTests(unittest.TestCase):
    def test_realistic_editorial_cases_and_clean_controls(self):
        cases = json.loads(FIXTURES.read_text(encoding="utf-8"))["cases"]
        self.assertGreaterEqual(len(cases), 12)
        self.assertEqual(len({case["case_id"] for case in cases}), len(cases))
        for case in cases:
            with self.subTest(case=case["case_id"]):
                report = diagnostic.diagnose(case["source"])
                self.assertEqual([item["rule_id"] for item in report["findings"]], case["diagnostic_rules"])
                self.assertTrue(case["preserve"])
                self.assertTrue(case["reject"])

    def test_unicode_spans_resolve_to_original_with_crlf_and_emoji(self):
        source = "🧪 摘要\r\n这一变化或许可能与溶剂有关。\r\nIt is worth noting that n = 12."
        report = diagnostic.diagnose(source)
        self.assertEqual(len(report["findings"]), 2)
        self.assertEqual(report["source_sha256"], hashlib.sha256(source.encode("utf-8")).hexdigest())
        for item in report["findings"]:
            self.assertEqual(source[item["start"]:item["end"]], item["text"])
            self.assertEqual(item["action"], "review_in_context")
        self.assertEqual(report["findings"][0]["line"], 2)
        self.assertEqual(report["findings"][0]["column"], 5)
        self.assertNotIn("score", report)

    def test_fences_inline_code_and_quoted_review_are_untouched(self):
        source = '\n'.join([
            '```text', 'may potentially', '```',
            '~~~text', '或许可能', '~~~',
            '> We do not claim universal validity.',
            'The literal ``could possibly`` is preserved.',
            'The reviewer wrote "It is worth noting that n = 2".',
            'The reviewer wrote “可能或许成立”.',
            'A genuine result might possibly reflect drift.',
        ])
        report = diagnostic.diagnose(source)
        self.assertEqual([item["text"] for item in report["findings"]], ["might possibly"])
        self.assertEqual(report["findings"][0]["candidate_phrase"], "might")

    def test_unclosed_fence_is_excluded(self):
        self.assertEqual(diagnostic.diagnose("```python\nmay potentially\n")['findings'], [])

    def test_multiline_code_and_single_quoted_text_are_excluded(self):
        source = "The literal `may\npotentially` is code. 'could possibly' is quoted. X might possibly vary."
        report = diagnostic.diagnose(source)
        self.assertEqual([item['text'] for item in report['findings']], ['might possibly'])
        self.assertEqual(diagnostic.diagnose("The author's estimate may potentially vary.")['findings'][0]['text'], 'may potentially')

    def test_single_hedges_real_conditions_and_contrasts_are_retained(self):
        source = (
            "The result may reflect drift. It suggests an association, not causation. "
            "We cannot infer equivalence from this test. Only after calibration should acquisition begin. "
            "初步结果提示可能存在差异。仅在校准完成后测量。两种方法不可互相替代。"
        )
        self.assertEqual(diagnostic.diagnose(source)["findings"], [])

    def test_scope_detection_never_supplies_missing_facts(self):
        item = diagnostic.diagnose("We do not claim the effect is causal.")["findings"][0]
        self.assertEqual(item["rule_id"], "scope_framing")
        self.assertIsNone(item["candidate_phrase"])
        self.assertIn("Keep real exclusions", item["revision_hint"])

    def test_multiple_qualifiers_keep_modal_strength_in_phrase_candidate(self):
        report = diagnostic.diagnose("X could perhaps potentially affect Y; Z may possibly change.")
        self.assertEqual([item["candidate_phrase"] for item in report["findings"]], ["could", "may"])
        self.assertEqual(report, diagnostic.diagnose("X could perhaps potentially affect Y; Z may possibly change."))

    def test_cli_unicode_paths_preserve_source_bytes(self):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / "论文草稿.md"
            output = Path(temp) / "诊断.json"
            content = "# 草稿\r\nX may potentially vary (n = 18).\r\n".encode("utf-8")
            source.write_bytes(content)
            completed = subprocess.run([sys.executable, str(SCRIPT), "--input", str(source), "--output", str(output)], cwd=temp, capture_output=True, check=False)
            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertEqual(source.read_bytes(), content)
            report = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(report["source_sha256"], hashlib.sha256(content).hexdigest())
            self.assertEqual(report["findings"][0]["text"], "may potentially")

    def test_cli_refuses_overwriting_the_source(self):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / "draft.md"
            source.write_text("X may potentially vary.", encoding="utf-8")
            completed = subprocess.run([sys.executable, str(SCRIPT), "--input", str(source), "--output", str(source)], capture_output=True, check=False)
            self.assertNotEqual(completed.returncode, 0)
            self.assertIn(b"output must differ", completed.stderr)
            self.assertEqual(source.read_text(encoding="utf-8"), "X may potentially vary.")

    def test_invalid_utf8_is_an_explicit_cli_error(self):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / "invalid.txt"
            source.write_bytes(b"\xff\xfe\x00")
            completed = subprocess.run([sys.executable, str(SCRIPT), "--input", str(source)], capture_output=True, check=False)
            self.assertNotEqual(completed.returncode, 0)
            self.assertIn(b"utf-8", completed.stderr)


if __name__ == "__main__":
    unittest.main()
