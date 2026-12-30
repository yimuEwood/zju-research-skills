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

    def test_index_distinguishes_conversation_from_available_commands(self):
        rows = FIND.find("")["skills"]
        self.assertEqual(len(rows), len(CAP["skills"]) + 1)
        self.assertTrue(all(item["available"] and item["label"] for item in rows))
        self.assertEqual({r["skill"] for r in rows}, set(CAP["skills"]) | {"zju-research-director"})
        result = FIND.find("校外访问 WOS")
        self.assertEqual(result["skills"][0]["skill"], "zju-fulltext-access")
        self.assertFalse(any(a["suggested"] for a in result["actions"]))
        with tempfile.TemporaryDirectory() as work:
            view = cli(TOOL, work, "find", "校外访问 WOS")
            self.assertIn("$zju-fulltext-access", view)
            self.assertNotIn("zju_skills.py run ", view)

    def test_distinguish_editorial_and_campus_requests_from_available_file_tools(self):
        for q, expected in [("帮我审稿，找出方法缺陷", "reviewer"), ("校外访问 WOS", "fulltext-access")]:
            result = FIND.find(q)
            self.assertEqual(result["skills"][0]["skill"], "zju-"+expected)
            self.assertFalse(any(a["suggested"] for a in result["actions"]))
        access = FIND.find("题录在附件，能列出开放全文和浙大的入口吗")
        self.assertEqual([a["key"] for a in access["actions"] if a["suggested"]][0],"access")
        self.assertNotIn("open-text", [a["key"] for a in access["actions"] if a["suggested"]])
        self.assertEqual(FIND.find("回复审稿人时是否漏掉要求")["skills"][0]["skill"],"zju-review-response")
        self.assertTrue(FIND.find("review")["actions"][0]["suggested"])

    def test_chinese_english_full_width_and_unrelated_fragments(self):
        for q, skill in [
            ("全文翻译并给中英对照", "paper-reader"), ("summarize this paper", "paper-reader"),
            ("ＮＭＲ 溶剂", "chemistry-databases"), ("组会讲哪几张图", "paper2ppt"),
            ("从我上次的课题继续做", "research-director"), ("检查红绿色盲和灰度效果", "scientific-figure"),
            ("审计大小写不统一的 DOI", "reference-audit"),
            ("润色英文摘要，不改变显著性", "scientific-writing"),
            ("替我写一封回复审稿人的信", "review-response"),
        ]:
            with self.subTest(q=q):
                result = FIND.find(q)
                self.assertEqual(result["skills"][0]["skill"], "zju-" + skill)
                self.assertTrue(result["skills"][0]["matched_terms"])
        for term in ("catalog", "biology", "greeting", "今天天气怎么样"):
            self.assertEqual(FIND.find(term)["skills"], [])

    def test_identifiers_and_invocation_names_narrow_to_one_skill(self):
        for item in FIND.catalog():
            with self.subTest(key=item["key"]):
                result = FIND.find(item["key"])
                self.assertEqual([a["key"] for a in result["actions"]], [item["key"]])
                self.assertEqual([s["skill"] for s in result["skills"]], [item["skill"]])
                self.assertEqual(FIND.find(item["script"])["actions"][0]["key"], item["key"])
        result = FIND.find("$zju-reference-audit")
        self.assertGreater(len(result["actions"]), 1)
        self.assertEqual({r["skill"] for r in result["actions"]}, {"zju-reference-audit"})

    def test_missing_and_live_requirements_are_visible(self):
        for q, key in [
            ("帮我核对 DOI", "resolve"), ("拉取一篇 JATS 开放全文", "open-text"),
            ("论文的引用网络", "graph"), ("一份 Excel 中多少缺失值", "profile"),
            ("基金申请书排版成 Word", "grant"), ("检查统计报告", "scan"),
            ("同一化合物沸点能否对比", "conditions"), ("make slides from this PDF", "paper")
        ]:
            with self.subTest(q=q):
                self.assertEqual(FIND.find(q)["actions"][0]["key"], key)
        self.assertEqual(FIND.find("graph", ["seed_records"])["actions"][0]["missing_input_groups"],
                         [["seed_identifiers"]])
        self.assertEqual(FIND.find("resolve", ["pmid"])["actions"][0]["missing_input_groups"], [])
        with tempfile.TemporaryDirectory() as work:
            view = cli(TOOL, work, "find", "核对 DOI")
            self.assertIn("ZJU_RESEARCH_LIVE_API=1", view)
            self.assertIn("doi 或 pmid", view)
            self.assertIn("未运行", view)
