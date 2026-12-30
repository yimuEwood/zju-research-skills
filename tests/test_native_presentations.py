"""Real PPTX package checks, including cases missed by a text-only content check."""
import io
import tempfile
import unittest
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

import jsonschema
from openpyxl import load_workbook

from tests.specialization_support import ROOT, cli, read_json, script, write_json


EXAMPLES = ROOT / "examples" / "组会演示"
REGISTRY = ROOT / "evals/fixtures/real-artifacts/analysis-output/result-registry.json"
BUILDER = script("paper2ppt", "build_presentation")
AUDITOR = script("paper2ppt", "audit_presentation")
CHART = script("paper2ppt", "native_chart")
VALIDATOR = script("paper2ppt", "validate_deck_plan")
TIMER = script("paper2ppt", "rehearse_talk")


class NativeEvidence(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.plan = read_json(EXAMPLES / "deck-plan.json")
        self.table = self.plan["slides"][1]
        self.charts = read_json(EXAMPLES / "charts.json")
        self.source = self.base / "示范.json"
        self.output = self.base / "组会.pptx"

    def build(self, plan, registry=None):
        return BUILDER.build_presentation(write_json(self.source, plan), self.output, registry_path=registry)

    def change(self, name, old, new):
        target = self.base / "mutated.pptx"
        with zipfile.ZipFile(self.output) as src, zipfile.ZipFile(target, "w") as dst:
            for part in src.namelist():
                content = src.read(part)
                if part == name:
                    self.assertIn(old, content)
                    content = content.replace(old, new, 1)
                dst.writestr(part, content)
        return target

    def test_registry_and_native_table_without_layout(self):
        self.table.pop("layout")
        self.table["table"]["values"][1][3] = "{{result:RES-ANOVA:estimate|.3f}}"
        self.table["table"]["source_anchor"] = "Test data p.2"
        self.table["table"]["values"][2][3] = 0
        m = self.build(self.plan, REGISTRY)
        self.assertEqual(m["qa"]["geometry_and_media"]["table_slides"], [2])
        self.assertEqual(m["native_tables"][0]["columns"], 4)
        self.assertEqual(m["result_uses"][0]["rendered"], "0.896")
        with zipfile.ZipFile(self.output) as z:
            s = ET.fromstring(z.read("ppt/slides/slide2.xml"))
            cells = [x.text for x in s.findall(".//a:tc//a:t", AUDITOR.NS)]
            self.assertEqual(cells[7], "0.896")
            self.assertEqual(cells[-1], "0")
            self.assertEqual(len(cells), 12)
            self.assertIn(b"Test data p.2", z.read("ppt/notesSlides/notesSlide2.xml"))

    def test_wrong_table_type_and_silent_layout_drops(self):
        for change in ({"layout": "text"}, {"layout": "figure-text"}, {"table": None},
                       {"table": {"values": [["a", "b"], [1]]}}, {"tables": []},
                       {"table": {"values": [["a", "b"], [None, 1]]}},
                       {"table": {"values": [["a", "b"], [False, 1]]}}):
            with self.subTest(change=change):
                self.plan["slides"][1] = {**self.table, **change}
                self.assertFalse(VALIDATOR.validate(self.plan)["valid"])
                with self.assertRaises(ValueError):
                    self.build(self.plan)
                self.assertFalse(self.output.exists())

    def test_long_columns_do_not_disappear(self):
        self.table["table"]["values"][1][0] = "不适合放在一页" * 30
        with self.assertRaisesRegex(ValueError, "overflow"):
            self.build(self.plan)
        self.assertFalse(self.output.exists())

    def test_native_frame_bounds(self):
        self.build(self.plan)
        part = "ppt/slides/slide2.xml"
        path = self.change(part, b'<p:xfrm><a:off x="685800"', b'<p:xfrm><a:off x="13000000"')
        self.assertIn("out_of_bounds", {f["code"] for f in AUDITOR.audit_presentation(path)["findings"]})

    def test_microsoft_office_compatibility_regressions(self):
        self.build(self.plan)
        for part, old, new, expected in (
            ("ppt/slides/slide2.xml", b"2006/table", b"2006/main/table", "invalid_native_table_uri"),
            ("ppt/slideMasters/slideMaster1.xml", b"2147483649", b"1", "invalid_layout_id"),
            ("ppt/theme/theme1.xml", b"<a:effectStyle><a:effectLst/></a:effectStyle>", b"", "incomplete_theme_style_matrix"),
            ("ppt/notesMasters/_rels/notesMaster1.xml.rels", b"theme2.xml", b"theme1.xml", "shared_master_theme"),
        ):
            path = self.change(part, old, new)
            self.assertIn(expected, {f["code"] for f in AUDITOR.audit_presentation(path)["findings"]})

    def test_table_value_mismatch_on_reopen(self):
        self.build(self.plan)
        path = self.change("ppt/slides/slide2.xml", b"90.2%", b"91.2%")
        result = BUILDER.verify_pptx(path, expected_slide_count=3, expected_tables={2: self.table["table"]["values"]})
        self.assertFalse(result["valid"])

    def test_line_and_column_data_are_editable_and_repeatable(self):
        manifest = self.build(self.charts)
        self.assertEqual(manifest["qa"]["geometry_and_media"]["chart_slides"], [1, 2])
        self.assertEqual(manifest["native_charts"][0]["type"], "column")
        with zipfile.ZipFile(self.output) as z:
            book = load_workbook(io.BytesIO(z.read("ppt/embeddings/data1.xlsx")))
            self.assertEqual(book.active["B2"].value, .78)
            self.assertEqual(book.active["B2"].number_format, "0%")
            book.close()
            self.assertIn(b'<c:min val="0"/>', z.read("ppt/charts/chart1.xml"))
            self.assertIn(b'<c:lineChart>', z.read("ppt/charts/chart2.xml"))
            self.assertIn(b'/package"', z.read("ppt/charts/_rels/chart1.xml.rels"))
        self.assertEqual(manifest["artifact"], self.build(self.charts)["artifact"])

    def test_chart_can_read_verified_numbers(self):
        chart = self.charts["slides"][0]["chart"]
        chart["series"][0]["values"][0] = "{{result:RES-ANOVA:estimate}}"
        self.assertEqual(self.build(self.charts, REGISTRY)["result_uses"][0]["field"], "estimate")
        chart["series"][0]["values"][0] = "{{result:RES-ANOVA:estimate|.1f}}"
        with self.assertRaisesRegex(ValueError, "unformatted"):
            self.build(self.charts, REGISTRY)

    def test_chart_omissions_and_nonuniform_categories(self):
        chart = self.charts["slides"][1]["chart"]
        for change in ({"equally_spaced": False}, {"categories": ["A", "A"]},
                       {"type": "scatter"}, {"y_title": ""}, {"series": [{"name": "A", "values": [1, 2]}]}):
            with self.assertRaises(ValueError):
                CHART.check_config({**chart, **change})
        self.charts["slides"][0]["chart"]["series"][0]["values"] = [78, 86]
        with self.assertRaisesRegex(ValueError, "percentage"):
            self.build(self.charts)

    def test_chart_reopen_detects_a_different_cache(self):
        self.build(self.charts)
        path = self.change("ppt/charts/chart1.xml", b">0.78<", b">0.8<")
        r = BUILDER.verify_pptx(path, expected_slide_count=2,
                                expected_charts={1: self.charts["slides"][0]["chart"]})
        self.assertFalse(r["valid"])

    def test_example_plans_agree_with_schema(self):
        schema = read_json(ROOT / "skills/zju-paper2ppt/references/deck-plan.schema.json")
        for plan in (self.plan, self.charts):
            jsonschema.validate(plan, schema)
            self.assertTrue(VALIDATOR.validate(plan)["valid"])

    def test_discussion_and_negative_time(self):
        self.assertFalse(VALIDATOR.validate({**self.plan, "discussion_seconds": 31})["valid"])
        for bad in (-1, 0, float("nan"), float("inf"), True):
            self.table["estimated_seconds"] = bad
            self.assertFalse(VALIDATOR.validate(self.plan)["valid"])

    def interval(self, **overrides):
        result = {"result_id": "D1", "status": "verified", "unit":"mm", "effect_measure":"mean_difference",
                  "estimate":0.4, "ci":{"level":.95, "lower":-.8, "upper":1.3}, **overrides}
        return CHART.prepare({"type":"interval", "result_id":"D1"},
                             BUILDER.resolve_result_tokens, {"D1":result})

    def test_native_interval_is_one_xy_series_with_symmetric_zero_scale(self):
        for low, center, high in ((-1.4,-.8,-.3), (-.5,0,.5), (.1,.4,.6), (-1.2, .3, 1.9)):
            data, refs = self.interval(estimate=center, ci={"level":.9, "lower":low, "upper":high})
            self.assertEqual(data["values"], [low, center, high])
            self.assertEqual([u["field"] for u in refs], ["ci.lower", "estimate", "ci.upper"])
            self.assertEqual(data["level_label"],"90% 置信区间")
            self.assertGreater(data["limit"], max(abs(low), abs(high)))
            graph = ET.fromstring(CHART._graph(data))
            axes = graph.findall(".//{*}valAx")
            self.assertEqual(len(axes), 2)
            self.assertEqual(float(axes[0].find("./{*}scaling/{*}min").get("val")), -float(axes[0].find("./{*}scaling/{*}max").get("val")))
            self.assertEqual(axes[1].find("./{*}crossesAt").get("val"), "0")
            self.assertEqual(graph.find(".//{*}scatterChart/{*}ser/{*}dPt/{*}idx").get("val"), "1")

    def test_interval_rejects_ratio_units_missing_intervals_and_unsigned_layout_claims(self):
        for change in ({"effect_measure":"odds_ratio"}, {"unit":"%"}, {"effect_unit":"cm"},
                       {"estimate":None},{"status":"preliminary"},{"ci":None},{"estimate":-2},
                       {"estimate": True}, {"ci":{"lower":-.4, "upper":.4,"level":95}}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.interval(**change)
        for chart in ({"type":"interval","result_id":"R1","limits":[4,8]},
                      {"type":"interval","result_id":"R1","values":[1,2,3]},
                      {"type":"interval","result_id":""}):
            with self.assertRaises(ValueError):
                CHART.check_config(chart)

    def test_invisible_interval_uses_a_native_table_with_distinguishable_numbers(self):
        slide = self.charts["slides"][0]
        slide.update(chart={"type":"interval","result_id":"CI"}, layout="chart",
                     on_slide_text=["解释一。","解释二。","解释三。"])
        row = {"result_id":"CI","unit":"mm","effect_measure":"mean_difference","status":"verified",
               "estimate":500,"ci":{"lower":499.9992, "upper":500.0008, "level":.95}}
        manifest = self.build(self.charts, write_json(self.base/"reg.json",{"results":[row]}))
        self.assertEqual(manifest["layout_substitutions"][0]["reason"], "interval_points_too_close")
        self.assertEqual(manifest["native_tables"][0]["rows"], 2)
        self.assertEqual([x["location"] for x in manifest["result_uses"]],
                         ["slide[1].table.r2c1","slide[1].table.r2c2","slide[1].table.r2c3"])
        with zipfile.ZipFile(self.output) as z:
            sheet = ET.fromstring(z.read("ppt/slides/slide1.xml"))
            values = [v.text for v in sheet.findall(".//{*}tc//{*}t")]
            self.assertEqual(values[3:], ["499.9992", "500", "500.0008"])
            self.assertNotIn("ppt/charts/chart1.xml",z.namelist())

    def test_interval_preserves_small_or_asymmetric_endpoints(self):
        data, _ = self.interval(estimate=7.88e-7, ci={"level":.995,"lower":1.8e-8, "upper":1.5e-6})
        self.assertIn("E", data["format"])
        self.assertEqual(data["level_label"], "99.5% 置信区间")
        book = load_workbook(io.BytesIO(CHART._workbook(data)))
        try:
            self.assertEqual([book.active[f"B{i}"].value for i in range(2,5)], data["values"])
            self.assertEqual([book.active[f"C{i}"].value for i in range(2,5)], [1, 1, 1])
        finally:
            book.close()

    def test_run_sheet_has_transitions_and_estimates(self):
        self.table["speaker_notes"] = "演示数据 " * 120
        result = TIMER.timing(self.plan)
        self.assertEqual(result["overlong_slides"], ["S02"])
        self.assertEqual(result["planned_slack_seconds"], 0)
        self.assertEqual(result["slides"][1]["start"], 35)
        self.assertFalse(result["speech_model"]["actual_rehearsal"])
        path = self.base / "讲稿.md"
        cli(TIMER, self.base, "--plan", write_json(self.source, self.plan), "--output", path)
        self.assertIn("预计超时", path.read_text(encoding="utf-8"))

    def test_tiny_and_bounded_probabilities(self):
        results = {"T": {"status": "verified", "p_value": 4.397390529328661e-8}}
        new, meta = BUILDER.resolve_result_tokens("P = {{result:T:p_value|.4f}}", results)
        self.assertEqual(new, "P = 4.40e-08")
        self.assertEqual(meta[0]["format"], ".2e")
        results["T"]["p_value"] = {"operator": "<", "value": .001}
        self.assertEqual(BUILDER.resolve_result_tokens("P {{result:T:p_value|.2f}}", results)[0], "P <0.001")
        with self.assertRaisesRegex(ValueError, "operator"):
            BUILDER.resolve_result_tokens("P = {{result:T:p_value|.2f}}", results)
