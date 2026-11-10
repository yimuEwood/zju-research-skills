from __future__ import annotations

import copy
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "skills/zju-research-director/scripts/build_research_brief.py"
SPEC = importlib.util.spec_from_file_location("research_memory", SCRIPT)
MEMORY = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MEMORY)


def mission():
    return {
        "schema_version": "1.1", "mission_id": "MATERIALS-1",
        "research_question": "Does the coating slow degradation at 25 °C?",
        "domain": "materials", "objectives": [], "constraints": {"autonomy_ceiling": "L1"},
        "requested_deliverables": ["hypothesis_set"], "current_stage": "execution", "status": "active",
        "evidence_records": [{"evidence_id": "E-1", "source_anchor": "run-1.csv:row 3"}],
        "hypotheses": [{"hypothesis_id": "H-1", "statement": "Coating slows degradation"}],
        "claims": [], "experiments": [], "decisions": [], "open_loops": [], "route": [],
    }


def run(identifier="R-1", **overrides):
    record = {"run_id": identifier, "status": "completed", "outcome": "negative",
              "summary": "No improvement under the recorded conditions.", "evidence_ids": ["E-1"],
              "hypothesis_ids": ["H-1"], "context": {"dataset": "data-v1", "temperature_C": 25,
                                                          "assumptions": ["same batch"]}}
    record.update(overrides)
    return record


def context():
    return {"current_context": {"temperature_C": 25, "assumptions": ["same batch"], "dataset": "data-v1"}}


class ResearchMemoryTests(unittest.TestCase):
    def test_same_context_retains_negative_result_and_raw_history(self):
        data = mission()
        data["experiments"] = [run()]
        original = copy.deepcopy(data)
        result = MEMORY.build_brief(data, context())
        self.assertTrue(result["entries"][0]["reusable_in_current_context"])
        self.assertEqual(result["entries"][0]["next_action"], "review_negative_evidence_before_repeating_same_design")
        self.assertEqual(result["history"]["experiments"], original["experiments"])
        self.assertEqual(data, original)
        self.assertIn("E-1", result["markdown"])

    def test_changed_assumptions_reopens_applicability(self):
        data = mission()
        data["experiments"] = [run()]
        supplied = context()
        supplied["current_context"]["assumptions"] = ["new batch"]
        result = MEMORY.build_brief(data, supplied)["entries"][0]
        self.assertFalse(result["reusable_in_current_context"])
        self.assertEqual(result["context_changes"], ["assumptions"])
        self.assertEqual(result["context_match"], "changed")

    def test_missing_context_never_implies_matching_context(self):
        data = mission()
        data["experiments"] = [run()]
        result = MEMORY.build_brief(data)
        self.assertEqual(result["entries"][0]["context_match"], "unknown")
        self.assertFalse(result["entries"][0]["reusable_in_current_context"])

    def test_missing_null_and_numeric_type_changes_are_visible(self):
        data = mission()
        data["experiments"] = [run()]
        supplied = context()
        supplied["current_context"]["batch_correction"] = None
        supplied["current_context"]["temperature_C"] = 25.0
        result = MEMORY.build_brief(data, supplied)["entries"][0]
        self.assertEqual(result["context_changes"], ["batch_correction", "temperature_C"])
        self.assertEqual(result["context_match"], "changed")
        self.assertFalse(result["reusable_in_current_context"])

    def test_interrupted_run_requires_output_inspection_not_scientific_rejection(self):
        data = mission()
        data["experiments"] = [run(status="partial", outcome="inconclusive", next_action="Check raw spectra before rerunning")]
        entry = MEMORY.build_brief(data, context())["entries"][0]
        self.assertFalse(entry["reusable_in_current_context"])
        self.assertEqual(entry["next_action"], "inspect_existing_outputs_before_resume")
        self.assertEqual(entry["supplied_next_action"], "Check raw spectra before rerunning")

    def test_execution_failure_is_not_a_negative_scientific_finding(self):
        data = mission()
        data["experiments"] = [run(status="failed", outcome="operational_failure", summary="Instrument connection lost")]
        entry = MEMORY.build_brief(data, context())["entries"][0]
        self.assertFalse(entry["reusable_in_current_context"])
        self.assertEqual(entry["outcome"], "operational_failure")
        self.assertEqual(entry["next_action"], "resolve_execution_failure_before_retry")

    def test_null_result_does_not_become_disproof(self):
        data = mission()
        data["experiments"] = [run(outcome="null", summary="Difference 0.2, CI [-1.3, 1.7]")]
        entry = MEMORY.build_brief(data, context())["entries"][0]
        self.assertEqual(entry["next_action"], "retain_uncertainty_and_plan_a_discriminating_test")
        self.assertEqual(entry["outcome"], "null")

    def test_conflicting_outcomes_are_kept_together_and_not_reused(self):
        data = mission()
        data["experiments"] = [run(), run("R-2", outcome="positive", summary="Improved lifetime in independent repeat")]
        result = MEMORY.build_brief(data, context())
        self.assertEqual(result["conflicts"][0]["record_ids"], ["R-1", "R-2"])
        self.assertTrue(all(not item["reusable_in_current_context"] for item in result["entries"]))
        self.assertEqual(len(result["history"]["experiments"]), 2)

    def test_different_contexts_do_not_create_a_direct_contradiction(self):
        data = mission()
        other = run("R-2", outcome="positive")
        other["context"]["temperature_C"] = 60
        data["experiments"] = [run(), other]
        self.assertEqual(MEMORY.build_brief(data, context())["conflicts"], [])

    def test_explicit_supersession_retains_both_records(self):
        data = mission()
        data["experiments"] = [run(), run("R-2", outcome="positive", supersedes=["R-1"],
                                                supersession_reason="Corrected sample-label assignment")]
        result = MEMORY.build_brief(data, context())
        self.assertEqual(result["entries"][0]["superseded_by"], ["R-2"])
        self.assertFalse(result["entries"][0]["reusable_in_current_context"])
        self.assertTrue(result["entries"][1]["reusable_in_current_context"])
        self.assertEqual(result["conflicts"], [])
        self.assertEqual(len(result["history"]["experiments"]), 2)

    def test_invalid_supersession_links_or_cycles_fail(self):
        for replacement in ("missing", "R-1"):
            data = mission()
            data["experiments"] = [run(supersedes=[replacement], supersession_reason="Correction")]
            with self.assertRaises(ValueError):
                MEMORY.build_brief(data, context())
        data["experiments"] = [run(supersedes=["R-2"], supersession_reason="Correction"),
                               run("R-2", supersedes=["R-1"], supersession_reason="Correction")]
        with self.assertRaisesRegex(ValueError, "cycle"):
            MEMORY.build_brief(data, context())

    def test_budget_reports_essential_omissions_and_preserves_json(self):
        data = mission()
        data["experiments"] = [run(f"R-{i}", summary="Negative result " + "x" * 300) for i in range(8)]
        data["open_loops"] = [{"loop_id": "LOOP-1", "status": "open", "question": "Does humidity explain the disagreement?"}]
        result = MEMORY.build_brief(data, context(), max_chars=700)
        self.assertLessEqual(len(result["markdown"]), 700)
        self.assertIn("LOOP-1", result["markdown"])
        self.assertEqual(result["reading_status"], "needs_full_context")
        self.assertTrue(result["budget"]["omitted_essential_ids"])
        self.assertEqual(len(result["history"]["experiments"]), 8)

    def test_long_converging_supersession_history_preserves_all_records(self):
        data = mission()
        count = 120
        data["experiments"] = [
            run(f"R-{index:04d}", supersedes=[f"R-{prior:04d}" for prior in range(max(0, index - 2), index)],
                supersession_reason="Combined correction from preceding records")
            for index in range(count)
        ]
        result = MEMORY.build_brief(data, context())
        self.assertEqual(len(result["history"]["experiments"]), count)
        self.assertEqual(result["entries"][0]["superseded_by"], ["R-0001", "R-0002"])
        self.assertEqual([item["record_id"] for item in result["entries"] if item["reusable_in_current_context"]],
                         [f"R-{count - 1:04d}"])

    def test_deep_supersession_chain_needs_no_recursion(self):
        data = mission()
        count = 1200
        data["experiments"] = [
            run(f"R-{index:04d}", supersedes=[f"R-{index - 1:04d}"] if index else [],
                supersession_reason="Corrected record")
            for index in range(count)
        ]
        result = MEMORY.build_brief(data, context())
        self.assertEqual(len(result["history"]["experiments"]), count)
        self.assertEqual(result["entries"][-1]["superseded_by"], [])
        self.assertTrue(result["entries"][-1]["reusable_in_current_context"])
        self.assertTrue(all(not item["reusable_in_current_context"] for item in result["entries"][:-1]))

    def test_mission_prerequisites_control_next_step(self):
        data = mission()
        data["route"] = [{"step_id": "S1", "status": "running", "prerequisites": []},
                         {"step_id": "S2", "status": "ready", "prerequisites": ["S1"], "skill": "zju-statistics-audit"}]
        self.assertIsNone(MEMORY.build_brief(data)["next_ready_step"])
        data["route"][0]["status"] = "completed"
        self.assertEqual(MEMORY.build_brief(data)["next_ready_step"]["step_id"], "S2")

    def test_missing_evidence_blocks_reuse_and_preserves_missing_ids(self):
        data = mission()
        data["experiments"] = [run(evidence_ids=["DOES-NOT-EXIST"])]
        entry = MEMORY.build_brief(data, context())["entries"][0]
        self.assertFalse(entry["reusable_in_current_context"])
        self.assertEqual(entry["unresolved_evidence_ids"], ["DOES-NOT-EXIST"])

    def test_context_sidecar_requires_existing_ids_and_consistency(self):
        data = mission()
        data["experiments"] = [run()]
        supplied = context()
        supplied["record_contexts"] = {"UNKNOWN": {"dataset": "v1"}}
        with self.assertRaisesRegex(ValueError, "absent"):
            MEMORY.build_brief(data, supplied)
        supplied["record_contexts"] = {"R-1": {"dataset": "v2"}}
        with self.assertRaisesRegex(ValueError, "disagree"):
            MEMORY.build_brief(data, supplied)

    def test_approved_decision_reuse_requires_matching_evidence(self):
        data = mission()
        data["decisions"] = [{"decision_id": "D-1", "status": "approved", "statement": "Use the orthogonal assay",
                              "source_anchor": "notebook.md#decision", "context": context()["current_context"]}]
        self.assertTrue(MEMORY.build_brief(data, context())["entries"][0]["reusable_in_current_context"])
        data["decisions"][0]["status"] = "proposed"
        self.assertFalse(MEMORY.build_brief(data, context())["entries"][0]["reusable_in_current_context"])

    def test_deterministic_cli_from_other_directory_and_input_preservation(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source, sidecar, output, markdown = [root / name for name in ("研究.json", "context.json", "brief.json", "brief.md")]
            data = mission()
            data["experiments"] = [run()]
            source.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            sidecar.write_text(json.dumps(context()), encoding="utf-8")
            original = source.read_bytes()
            args = [sys.executable, str(SCRIPT), "--mission", str(source), "--context", str(sidecar),
                    "--output", str(output), "--markdown", str(markdown)]
            env = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
            first = subprocess.run(args, cwd=root, env=env, capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(first.returncode, 0, first.stderr or first.stdout)
            first_bytes = output.read_bytes()
            second = subprocess.run(args, cwd=root, env=env, capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(second.returncode, 0, second.stderr or second.stdout)
            self.assertEqual(first_bytes, output.read_bytes())
            self.assertEqual(source.read_bytes(), original)
            self.assertEqual(json.loads(first_bytes)["markdown"], markdown.read_text(encoding="utf-8"))
            invalid = subprocess.run(args[:args.index("--output")] + ["--output", str(source)],
                                     cwd=root, env=env, capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(invalid.returncode, 2)
            self.assertEqual(source.read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
