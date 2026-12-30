"""End-to-end fixtures for manuscript editing, review and revision."""
import json
import tempfile
import unittest
from pathlib import Path

from tests.specialization_support import ROOT, cli, read_json, script, write_json


DIFF = script("scientific-writing", "compare_manuscripts")
STYLE = script("scientific-writing", "diagnose_prose")
REVIEWS = script("reviewer", "triage_reviews")
REPLY = script("review-response", "reconcile_responses")
SCHEDULE = script("proposal-writer", "audit_feasibility")
BEFORE = "The coated film was more transparent."
AFTER = "After 24 h, transmittance was 91.1% for coated films and 90.2% for controls."
VERBATIM = "Please quantify the difference and add a comparison at 72 h."


def example(skill, file):
    text = (ROOT / "skills" / ("zju-"+skill) / "references" / file).read_text(encoding="utf-8")
    return json.loads(text.rsplit("```json", 1)[1].split("```", 1)[0])


def concerns():
    data = example("reviewer", "report-contract.md")
    first = data["reports"][0]
    row = first["concerns"][0]
    row.update(source_comment_id="Q1", verbatim_comment=VERBATIM, concern="Quantify the difference")
    first["concerns"].append({**row, "concern_id": "M2", "concern": "Add a comparison at 72 h",
                               "severity": "minor", "blocking": False})
    data["reports"].append({**first, "source_role": "reviewer_2", "concerns": [
        {**row, "verbatim_comment": "Independent question.", "blocking": False}]})
    return data


def tracker():
    result = REVIEWS.triage(concerns())
    for item in result["items"]:
        if item["source_role"] == "reviewer_2":
            item.update(status="disagreed_with", response_text="The calibration method was prespecified.",
                        disagreement_rationale="An independent protocol specifies it.")
        elif item["concern_id"] == "M1":
            item.update(status="verified_complete", evidence_status="verified", action_type="manuscript_edit",
                        location="p. 4, para. 2", response_text="We now report both values.",
                        manuscript_change="Quantified the contrast.",
                        manuscript_diff={"before": BEFORE, "after": AFTER, "dependent_artifacts": ["Abstract"]})
        else:
            item.update(action_type="new_experiment", response_text="We measured both groups at 72 h.")
    return result


class CheckLanguage(unittest.TestCase):
    def signals(self, a, b):
        return {x["kind"]: x for x in DIFF.compare(a, b)["changes"][0]["review"]}

    def test_units_not_interchangeable(self):
        result = self.signals("高0.9个百分点。", "高0.9%。")["quantities"]
        self.assertEqual(result["removed"], ["0.9pp"])
        self.assertEqual(result["added"], ["0.9%"])

    def test_qualifiers_parallel_groups_and_causation(self):
        flags = self.signals("我们分别取两批，结果提示可能相关。", "我们先后处理了两批，结果证明会导致差异。")
        self.assertIn("parallel", flags["signals"]["removed"])
        self.assertIn("sequence", flags["signals"]["added"])
        self.assertIn("causal", flags["signals"]["added"])
        self.assertIn("uncertainty", flags["signals"]["removed"])

    def test_citation_id_is_not_an_experiment_value(self):
        flags = self.signals("The mean was 12 mg/L [1].", "The mean was 12 mg/L [2].")
        self.assertEqual(set(flags), {"citations"})

    def test_direction_sign_and_statistical_wording(self):
        flags = self.signals("Not significantly lower (P > .05, −3.0 mV).",
                             "Significantly higher (P < .05, 3.0 mV).")
        self.assertIn("null", flags["signals"]["removed"])
        self.assertIn("increase", flags["signals"]["added"])
        self.assertIn("-3.0mV", flags["quantities"]["removed"])

    def test_value_order_and_group_caution(self):
        a = "A: 3 mg/L, B: 4 mg/L."
        self.assertIn("quantities_order", self.signals(a, "A: 4 mg/L, B: 3 mg/L."))
        self.assertIn("check_group_binding", self.signals(a, "B: 3 mg/L, A: 4 mg/L."))

    def test_run_on_actual_manuscript_files(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            old, new, output = base / "旧版.md", base / "新版.md", base / "delta.json"
            old.write_text("## 结果\n"+BEFORE+"\n结论", encoding="utf-8")
            new.write_text("## 结果\n"+AFTER+"\n结论", encoding="utf-8")
            cli(DIFF, base, "--before", old, "--after", new, "--output", output)
            delta = read_json(output)
            self.assertEqual(delta["changed_blocks"], 1)
            self.assertEqual(delta["changes"][0]["after"]["line_start"], 2)
            self.assertNotEqual(delta["source_sha256"], delta["revision_sha256"])

    def test_diagnostics_keep_examples_intact(self):
        source = "希望能够初步尝试进行一定程度上的性能对比。“具有重要意义” 没有修正。"
        self.assertEqual([f["rule_id"] for f in STYLE.diagnose(source)["findings"]], ["buried_action"])
        self.assertEqual(STYLE.diagnose("可能与浓度相关。")["findings"], [])


class ReviewAndResponse(unittest.TestCase):
    def test_shared_claim_is_not_a_single_merged_objection(self):
        packet = tracker()
        self.assertEqual(packet["priority_counts"], {"blocking": 1, "major": 1, "minor": 1})
        self.assertEqual(len(packet["review_together"][0]["comment_ids"]), 3)
        self.assertEqual(len({r["comment_id"] for r in packet["items"]}), 3)
        self.assertEqual([r["priority"] for r in packet["items"]], ["blocking", "major", "minor"])

    def test_open_second_action_prevents_completed_letter(self):
        result = REPLY.reconcile(tracker(), BEFORE, AFTER)
        self.assertFalse(result["can_assemble_all"])
        group = result["by_role"]["reviewer_1"][0]
        self.assertEqual(len(group["actions"]), 2)
        self.assertEqual(group["verbatim_comment"], VERBATIM)
        self.assertNotIn("response", group["actions"][1])
        with self.assertRaisesRegex(ValueError, "unresolved"):
            REPLY.letter(result, "reviewer_1")
        letter = REPLY.letter(result, "reviewer_2")
        self.assertIn("Independent question.", letter)
        self.assertNotIn("72 h", letter)

    def test_actual_edit_and_location_needed(self):
        for old, new, issue in ((BEFORE, BEFORE, "unchanged"), (BEFORE, AFTER + AFTER, "revision_ambiguous"),
                               (AFTER, AFTER, "original_not_found"), (BEFORE, AFTER.replace("91.1", "91.2"), "revision_not_found")):
            result = REPLY.reconcile(tracker(), old, new)
            self.assertIn(issue, result["issues"][0]["issues"])

    def test_duplicate_locations_can_be_disambiguated(self):
        item = tracker()["items"][0]
        item["manuscript_diff"].update(before_line=2, after_line=2)
        result = REPLY.verify_change(item, BEFORE + "\n" + BEFORE, BEFORE + "\n" + AFTER)
        self.assertTrue(result["matched"])
        self.assertEqual(result["revision"]["matches"][0]["start_line"], 2)

    def test_existing_sentence_is_not_a_new_change(self):
        item = tracker()["items"][0]
        result = REPLY.verify_change(item, BEFORE + "\n" + AFTER, AFTER + "\nMinor edit.")
        self.assertFalse(result["matched"])
        self.assertIn("revision_occurrence_not_added", result["issues"])

    def test_duplicate_action_and_altered_verbatim_are_rejected(self):
        for field, bad in (("verbatim_comment", "Edited quote"), ("action_id", tracker()["items"][0]["action_id"])):
            packet = tracker()
            packet["items"][-1][field] = bad
            with self.assertRaises(ValueError):
                REPLY.reconcile(packet, BEFORE, AFTER)

    def test_separate_actual_markdown_letter(self):
        with tempfile.TemporaryDirectory() as temp:
            d = Path(temp)
            cli(REVIEWS, d, "--reviews", write_json(d / "reports.json", concerns()), "--output", d / "queue.json")
            self.assertEqual(len(read_json(d / "queue.json")["items"]), 3)
            packet = tracker()
            packet["items"][-1].update(status="disagreed_with", response_text="Only the 24 h comparison is available.",
                                        disagreement_rationale="The supplied data concern 24 h only.")
            for f, value in (("old", BEFORE), ("new", AFTER)):
                (d / f).write_text(value, encoding="utf-8")
            cli(REPLY, d, "--tracker", write_json(d / "actions.json", packet), "--before", "old", "--after", "new",
                "--role", "reviewer_1", "--output", "R1.md")
            letter = (d / "R1.md").read_text(encoding="utf-8")
            self.assertEqual(letter.count(VERBATIM), 1)
            self.assertIn(AFTER, letter)
            self.assertNotIn("Independent question", letter)


class ScheduleTests(unittest.TestCase):
    def setUp(self):
        self.data = example("proposal-writer", "schedule.md")

    def test_gap_absorbs_one_week_but_not_two(self):
        result = SCHEDULE.audit(self.data)
        self.assertTrue(result["valid"])
        timing = result["schedule"]
        self.assertEqual(timing["lower_bound_weeks"], 5)
        self.assertEqual(timing["scenario"]["overrun_weeks"], 0)
        self.assertEqual(timing["scenario"]["missed_due_weeks"], {"B": 1})
        self.data["scenario_extra_weeks"]["A"] = 1
        self.assertEqual(SCHEDULE.audit(self.data)["schedule"]["scenario"]["missed_due_weeks"], {})

    def test_parallel_paths_and_resource_conflict(self):
        work = self.data["work_packages"]
        work.append({**work[0], "wp_id": "C"})
        work.append({**work[0], "wp_id": "D", "end_week": 1, "resource_demand": {}})
        work[1]["dependencies"] = ["A", "C", "D"]
        result = SCHEDULE.audit(self.data)
        self.assertFalse(result["valid"])
        self.assertEqual(len(result["resource_overloads"]), 2)
        timing = result["schedule"]
        self.assertEqual(timing["critical_path_count"], 2)
        self.assertEqual(set(timing["critical_work_packages"]), {"A", "B", "C"})
        self.assertEqual(next(r["total_float_weeks"] for r in timing["timing"] if r["wp_id"] == "D"), 1)

    def test_invalid_topology_does_not_generate_a_schedule(self):
        self.data["work_packages"][0]["dependencies"] = ["B"]
        self.assertIsNone(SCHEDULE.audit(self.data)["schedule"])
        self.data["work_packages"][0]["dependencies"] = ["MISSING"]
        self.assertIsNone(SCHEDULE.audit(self.data)["schedule"])

    def test_invalid_schedule_does_not_crash(self):
        self.data["work_packages"][1].update(end_week="3", resource_demand="invalid")
        self.assertFalse(SCHEDULE.audit(self.data)["valid"])
