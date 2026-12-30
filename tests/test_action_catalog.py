"""CLI, Fast Mode and provider contracts for the 20-skill catalog."""
import json
from pathlib import Path
import tempfile
import unittest
from types import SimpleNamespace

from tests.specialization_support import ROOT, cli, read_json, script


FIND = script("research-director", "find_actions")
ROUTE = script("research-director", "route_fast_request")
RESOLVE = script("research-director", "resolve_executor")
TOOL = SimpleNamespace(__file__=ROOT / "tools/zju_skills.py")
CAP = read_json(FIND.REFS / "capability-registry.yaml")
EXEC = read_json(FIND.REFS / "executor-registry.yaml")


class ActionTests(unittest.TestCase):
    def test_all_core_skills_have_real_local_commands(self):
        catalog = FIND.catalog()
        self.assertTrue(all(item["available"] for item in catalog))
        self.assertEqual({item["skill"] for item in catalog}, set(CAP["skills"]) | {"zju-research-director"})
        self.assertEqual(len({r["key"] for r in catalog}), len(catalog))

    def test_names_and_chinese_requests_match_intended_tasks(self):
        for query, expected in [("返修", "response"), ("画森林图", "forest"), ("pubchem", "pubchem"),
                                ("我想比较两份稿件", "diff"), ("帮我生成可编辑表格", "ppt"), ("组会", "rehearse")]:
            with self.subTest(query=query):
                result = FIND.find(query)
                self.assertEqual(result["execution_claim"], "not_executed")
                self.assertIn(expected, [a["key"] for a in result["actions"]])

    def test_all_specialists_bind_to_a_real_executor_or_report_missing_inputs(self):
        tested = set()
        for item in FIND.catalog():
            if not item["required_input_groups"] or item["output"] not in EXEC["logical_capabilities"]:
                continue
            key = item["output"]
            with self.subTest(output=key):
                have = [g[0] for g in item["required_input_groups"]]
                req = {"request_id":"x", "objective":"test", "requested_output":key, "available_inputs":have}
                complete = ROUTE.route(req, CAP)
                self.assertEqual(complete["selected_specialist"], item["skill"])
                self.assertFalse(complete["input_packet"]["missing_required_input_groups"])
                self.assertIn(complete["status"], {"ready", "escalate"})
                for idx in range(len(have)):
                    req["available_inputs"] = have[:idx] + have[idx+1:]
                    missing = ROUTE.route(req, CAP)
                    self.assertTrue(missing["input_packet"]["missing_required_input_groups"])
                    self.assertNotEqual(missing["status"], "ready")
                provider = "script.zju." + item["skill"][4:].replace("-", "_") + "." + Path(item["script"]).stem
                result = RESOLVE.resolve_executors(EXEC, {"platform":"codex","available":[provider]},
                                                   [{"capability":key,"accepts":have,"produces":[key]}])
                self.assertFalse(result["unresolved"])
                self.assertEqual(result["selected"][0]["provider_id"], provider)
                tested.add(item["skill"])
        self.assertEqual(tested, set(CAP["skills"]))

    def test_cli_finds_inputs_and_runs_one_local_action(self):
        with tempfile.TemporaryDirectory() as d:
            result = json.loads(cli(TOOL, d, "find", "diff", "--have", "source_text", "--json"))
            self.assertEqual(result["actions"][0]["missing_input_groups"], [["revised_manuscript"]])
            target = Path(d) / "排练.md"
            cli(TOOL, d, "run", "rehearse", "--plan", ROOT/"examples/组会演示/deck-plan.json", "--output", target)
            self.assertIn("讲稿排练单", target.read_text(encoding="utf-8"))
            cli(TOOL, d, "run", "../not-an-action", code=2)
