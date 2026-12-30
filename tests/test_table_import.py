"""Import a real two-sheet workbook and contrast it with explicit delimited data."""
from __future__ import annotations

import csv
import io
import json
from pathlib import Path
import shutil
import tempfile
import unittest
import zipfile

import jsonschema
from scipy import stats

from tests.specialization_support import ROOT, cli, read_json, script, write_json

table = script("research-director", "study_table")
recipe = script("research-director", "study_recipe")
study = script("research-director", "run_study")
audit = script("research-director", "audit_study")
fit = script("statistics-audit", "execute_analysis")
EXAMPLES = ROOT / "examples" / "测量表"
BOOK = EXAMPLES / "模拟测量.xlsx"
THICK = EXAMPLES / "厚度.json"
GLASS = EXAMPLES / "透过率.json"


def config():
    return dict(study_id="ID", outcome="位移", unit="mm", method="welch_ttest",
                experimental_unit="单片", condition="24 小时", reference="v1.1", comparison="试制 2",
                columns={"id": "片号", "group": "条件", "value": "位移"}, readings=1, assignment="not_recorded")


class TableImport(unittest.TestCase):
    def test_numeric_ids_stay_distinct_and_excel_percentages_convert_once(self):
        raw, trace = table.normalize(BOOK.read_bytes(), ".xlsx", read_json(GLASS))
        records = list(csv.DictReader(io.StringIO(raw.decode("utf-8"))))
        self.assertEqual({"001", "1", "002", "2", "003", "3"}, {r["sample"] for r in records})
        self.assertEqual(float(records[0]["value"]), 89.1)
        self.assertEqual(trace["multiplier"], 100)
        self.assertTrue(trace["excel_percent"])
        self.assertEqual(list(range(2, 26)), trace["source_rows"])
        self.assertEqual({"A": "第一次", "B": "第二次"}, trace["group_codes"])

    def test_sheet_name_required_no_fallback_to_first(self):
        for sheet in ("随便选", None):
            spec = read_json(THICK)
            del spec["sheet"]
            if sheet:
                spec.update(sheet=sheet)
            with self.assertRaisesRegex(ValueError, "透过率.*厚度"):
                table.normalize(BOOK.read_bytes(), ".xlsx", spec)

    def test_explicit_fraction_scale_required(self):
        spec = read_json(GLASS)
        del spec["value_scale"]
        with self.assertRaisesRegex(ValueError, "value_scale"):
            table.normalize(BOOK.read_bytes(), ".xlsx", spec)
        with self.assertRaisesRegex(ValueError, "Excel percentage"):
            table.normalize(BOOK.read_bytes(), ".xlsx", dict(spec, value_scale="percent"))
        with self.assertRaisesRegex(ValueError, "outside"):
            table.measurement("89.1", "D2", "fraction", False)
        self.assertEqual("89.1", table.measurement("89.1", "D2", "percent", False))
        self.assertEqual("0", table.measurement("0", "D2", "fraction", False))

    def test_spec_rejects_unit_conflicts_typo_and_duplicate_roles(self):
        for change in ({"method": "automatic"}, {"columns": {"id":"片号","group":"条件","value":"片号"}},
                       {"readings": 2}, {"decimals": True}, {"readigns": 2}, {"assignment": "randomized"},
                       {"ignore_columns": ["片号"]}, {"value_scale": "fraction"}, {"comparison": "v1.1"},
                       {"plot_labels": {"reference":"A"}}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                table.settings(dict(config(), **change))

    def test_tables_skip_only_empty_rows_and_preserve_source_line(self):
        payload = "片号\t位移\t条件\t波长\t备注\n\n09\t0\t试制 2\t500\tA\n1\t0.6\tv1.1\t500\tB\n".encode("utf-8-sig")
        spec = dict(config(), expected_constants={"波长":500}, ignore_columns=["备注"])
        raw, trace = table.normalize(payload, ".tsv", spec)
        self.assertIn("09,B,1,0\n", raw.decode("utf-8"))
        self.assertEqual(trace["blank_rows"], [2])
        self.assertEqual(trace["source_rows"], [3,4])
        self.assertEqual(trace["multiplier"], 1)
        with self.assertRaisesRegex(ValueError, "row 3.*波长"):
            table.normalize(payload, ".tsv", dict(spec, expected_constants={"波长":505}))

    def test_unmapped_or_duplicate_columns_not_silently_dropped(self):
        for raw, reason in [("片号,条件,位移,时间\n1,v1.1,0,4", "ignore_columns"),
                            ("片号,条件,位移,位移\n1,v1.1,0,2", "duplicate"),
                            ("片号,条件,位移\n1,v1.1,1,000", "3 columns"),
                            ("片号,条件,位移\n1,v1.1,NA", "missing"),
                            ("片号,条件,位移\n1,other,3.3", "row 2"),
                            ("片号,条件,位移\n1,v1.1,20%", "number")]:
            with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, reason):
                table.normalize(raw.encode("utf-8"), ".csv", config())

    def test_contract_has_no_invented_registration_or_template_measurements(self):
        provenance = {"spec_sha256": "a"*64, "raw_sha256": "b"*64}
        files = recipe.definitions(config(), provenance)
        self.assertEqual(files["analysis-contract.json"]["outcomes"][0]["role"], "exploratory")
        self.assertIn("不代表预注册", files["analysis-contract.json"]["provenance"])
        self.assertNotIn("模拟", json.dumps(files, ensure_ascii=False))
        self.assertIn("v1.1", json.dumps(files["deck.json"]))
        self.assertNotIn("group_summaries.v1.1", json.dumps(files["deck.json"]))

    def test_interval_boundary_and_comparison_direction(self):
        for low, high, expected in [(0, 2, "includes_zero"),(-1, 0, "includes_zero"),(-1, 1, "includes_zero"),
                                     (0.1, 1, "above_zero"),(-2, -0.1, "below_zero")]:
            result = {"ci":{"lower":low,"upper":high}}
            fit._contrast_units({"unit":"mm","method":"welch_ttest"}, result, {})
            self.assertEqual(expected, result["contrast_summary"]["interval_position"])


class SharedWorksheet(unittest.TestCase):
    def test_profile_and_figure_loader_read_the_same_identifiers(self):
        io_module = script("statistics-audit", "measurement_io")
        figure = script("scientific-figure", "render_from_registry")
        profiler = script("statistics-audit", "profile_dataset")
        with self.assertRaisesRegex(ValueError, "worksheet"):
            fit.load_rows(BOOK)
        with self.assertRaisesRegex(ValueError, "excel_percent_scale"):
            profiler.profile(BOOK, sheet="透过率")
        options = {"sheet":"透过率", "excel_percent_scale":"percent"}
        profile = profiler.profile(BOOK, **options)
        ids = next(col for col in profile["column_profiles"] if col["column"] == "样片编号")
        self.assertEqual(ids["unique_nonmissing"], 6)
        values, metadata = io_module.read_table(BOOK, **options)
        self.assertEqual(values, figure.load_rows(BOOK, **options))
        self.assertEqual(values[0]["透过率（%）"], 89.1)
        self.assertEqual(metadata["percent_columns"], ["透过率（%）"])
        self.assertEqual("001", values[0]["样片编号"])

    def test_direct_plot_cannot_switch_excel_sheet(self):
        figure = script("scientific-figure", "render_from_registry")
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            spec = read_json(THICK)
            raw, trace = table.normalize(BOOK.read_bytes(), ".xlsx", spec)
            records = recipe.definitions(spec, {**trace, "spec_sha256": "0"*64})
            plan, plot = records["analysis-contract.json"], records["figure-spec.json"]
            plan["sheet"] = "厚度"
            roles = {"experimental_unit_column":"批内样片编号", "group_column":"材料组", "value_column":"厚度（mm）"}
            plan["analyses"][0]["execution"].update(roles)
            plot.update(**roles, formats=["png"])
            registry, run = fit.execute(BOOK, write_json(root/"plan.json", plan))
            self.assertAlmostEqual(0.1475, registry["results"][0]["estimate"])
            self.assertEqual("厚度", run["inputs"]["data"]["worksheet"]["sheet"])
            reg = write_json(root/"results.json", registry)
            manifest, _ = figure.render(BOOK, reg, write_json(root/"plot.json", plot), root)
            self.assertEqual("厚度", manifest["panels"][0]["worksheet"]["sheet"])
            plot["sheet"] = "透过率"
            with self.assertRaisesRegex(ValueError, "differs from the analyzed worksheet"):
                figure.render(BOOK, reg, write_json(root/"wrong.json", plot), root)


class CompleteImports(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name)
        cls.draft, cls.ready = cls.root/"核对", cls.root/"报告"
        cls.preview = json.loads(cli(study, cls.root, "--data", BOOK, "--spec", GLASS, "--inspect", "--output-dir", cls.draft))
        cls.generated = json.loads(cli(study, cls.root, "--input-dir", cls.draft, "--output-dir", cls.ready))

    def test_preview_reports_units_without_statistics(self):
        self.assertEqual(self.preview["unit_counts_by_group"], {"A": 6, "B": 6})
        self.assertEqual(self.preview["counts"]["raw_rows"], 24)
        self.assertEqual("prepared_not_fitted", self.preview["status"])
        for filename in ("study-manifest.json", "result-registry.json", "report.docx", "meeting.pptx"):
            self.assertFalse((self.draft/filename).exists())

    def test_read_back_all_consumers_including_interval_summary(self):
        self.assertAlmostEqual(self.generated["result"]["estimate"], 2/3)
        expected = stats.ttest_1samp([1.7,0.7,-0.4,1.2,1.4,-0.6], 0)
        self.assertAlmostEqual(expected.pvalue, self.generated["result"]["p_value"])
        viewed = audit.audit(self.ready, source=BOOK)
        self.assertTrue(viewed["valid"])
        self.assertEqual(viewed["external_source"], "matched")
        self.assertIn("包含零", audit.slide_values(self.ready/"meeting.pptx")["slide[3].title"])
        self.assertIn("不能由此认定两者等效", (self.ready/"rehearsal.md").read_text(encoding="utf-8"))
        self.assertIn("不能由此认定两者等效", "".join(audit.word_values(self.ready/"report.docx").values()))
        self.assertIn("未舍入", "".join(audit.word_values(self.ready/"report.docx").values()))
        slide = audit.slide_values(self.ready/"meeting.pptx")
        self.assertIn("未舍入", slide["slide[1].body[3]"])
        self.assertIn("未舍入", slide["slide[1].notes"])

    def test_xlsx_second_sheet_uses_independent_units(self):
        output = self.root/"独立"
        data = json.loads(cli(study, self.root, "--data", BOOK, "--spec", THICK, "--output-dir", output))
        self.assertEqual(data["counts"]["experimental_units"], 8)
        self.assertAlmostEqual(data["result"]["estimate"], 0.1475)
        self.assertEqual(data["result"]["unit"], "mm")
        self.assertEqual(data["table_import"]["sheet"], "厚度")
        self.assertIn("高于零", audit.slide_values(output/"meeting.pptx")["slide[3].title"])
        self.assertNotIn("百分点", "".join(audit.word_values(output/"report.docx").values()))

    def test_reimport_preserves_identifiers_percent_scale_and_source_rows(self):
        data = audit.audit(self.ready, source=BOOK, reanalyze=True)
        self.assertTrue(data["valid"])
        replay = data["reanalysis"]
        self.assertEqual((replay["status"], replay["external_reimport"]), ("matched","matched"))
        self.assertAlmostEqual(replay["recomputed"]["estimate"], 2/3)
        detail = replay["reading_map"]
        self.assertEqual((detail["sheet"], detail["multiplier"]), ("透过率", 100))
        first = detail["rows"][0]
        self.assertEqual((first["unit_id"], first["group"], first["source_rows"]), ("001","第一次",[2,3]))
        self.assertAlmostEqual(first["value"], 89.3)
        self.assertIn("001 | 第一次 | 2、3", audit.render_review(data))

    def test_same_selected_data_in_resaved_workbook_still_distinguished_from_exact_source(self):
        path = self.root / "resaved.xlsx"
        shutil.copyfile(BOOK, path)
        with zipfile.ZipFile(path,"a") as bundle:
            bundle.comment = b"exported again"
        result = audit.audit(self.ready, source=path, reanalyze=True)
        self.assertEqual(result["external_source"], "changed")
        self.assertFalse(result["valid"])
        self.assertEqual(result["reanalysis"]["external_reimport"], "matched")
        self.assertEqual(result["display_issues"], [])

    def test_changed_spreadsheet_does_not_replace_the_analysis_data(self):
        path = self.root/"changed.xlsx"
        with zipfile.ZipFile(BOOK) as source, zipfile.ZipFile(path, "w") as target:
            for name in source.namelist():
                raw = source.read(name)
                if name == "xl/worksheets/sheet1.xml":
                    self.assertIn(b">0.891<", raw)
                    raw = raw.replace(b">0.891<", b">0.8915<", 1)
                target.writestr(name,raw)
        report = audit.audit(self.ready, source=path, reanalyze=True)
        self.assertFalse(report["valid"])
        self.assertEqual(report["reanalysis"]["external_reimport"], "different")
        self.assertEqual(report["reanalysis"]["status"], "matched")
        self.assertIn("当前结果不能用于新表", audit.render_review(report))
        self.assertTrue(audit.audit(self.ready)["valid"])

    def test_imported_inputs_pass_the_public_schemas(self):
        for name, owner, schema in (("figure-spec","scientific-figure","executable-figure"),
                                    ("report","scientific-writing","research-document-source"),
                                    ("deck","paper2ppt","deck-plan")):
            schema_path = ROOT/"skills"/("zju-"+owner)/"references"/(schema+".schema.json")
            jsonschema.validate(read_json(self.ready/(name+".json")), read_json(schema_path))

    def test_external_change_does_not_falsely_report_word_edit(self):
        copy = self.root/"changed.csv"
        copy.write_text("not the original", encoding="utf-8")
        report = json.loads(cli(audit, self.root, self.ready, "--source", copy, code=1))
        self.assertEqual(report["external_source"], "changed")
        self.assertEqual(report["display_issues"], [])
        self.assertFalse(report["valid"])

    def test_preview_data_cannot_be_substituted_silently(self):
        other = self.root/"other"
        shutil.copytree(self.draft, other)
        (other/"raw.csv").write_text("different", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "rebuild"):
            study.prepare(other, self.root/"final")
