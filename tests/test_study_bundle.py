"""Rebuild both Office outputs from the same data without an installed Office suite."""
from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from xml.etree import ElementTree as ET

import jsonschema
from scipy import stats

from tests.specialization_support import ROOT, cli, read_json, script, write_json

STUDY = script("research-director", "run_study")
AUDIT = script("research-director", "audit_study")
PPT = script("paper2ppt", "build_presentation")
DOC = script("scientific-writing", "build_research_docx")
FMT = script("statistics-audit", "render_result_tokens")
SCAN = script("statistics-audit", "scan_reporting")
TOOL = SimpleNamespace(__file__=ROOT/"tools/zju_skills.py")


def visible(path, members):
    with zipfile.ZipFile(path) as z:
        return " ".join("".join(ET.fromstring(z.read(k)).itertext()) for k in members)


class Demo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.root = Path(folder.name)
        cls.run1 = cls.root/"教学样例"
        cls.report = json.loads(cli(TOOL, cls.root, "demo", "--output-dir", cls.run1))
        cls.result = cls.run1/"result-registry.json"
        cls.source = cls.root/"新数据"
        cli(TOOL, cls.root, "demo", "--init", "--output-dir", cls.source)

    def test_both_demo_templates_follow_published_schemas(self):
        for folder in (self.source, ROOT/"skills"/"zju-research-director"/"assets"/"paired"):
            for skill, schema, f in [("scientific-writing", "research-document-source", "report"),
                                     ("scientific-figure", "executable-figure", "figure-spec"),
                                     ("paper2ppt", "deck-plan", "deck")]:
                with self.subTest(source=str(folder), asset=f):
                    schema_file = ROOT/"skills"/("zju-"+skill)/"references"/(schema+".schema.json")
                    jsonschema.validate(read_json(folder/(f+".json")), read_json(schema_file))

    def test_companion_inputs_and_scipy_agree(self):
        self.assertEqual(len(list(self.source.iterdir())), 6)
        self.assertEqual(self.report["counts"]["experimental_units"], 10)
        self.assertEqual(self.report["counts"]["raw_rows"], 20)
        self.assertEqual(self.report["result"]["unit"], "个百分点")
        estimate = self.report["result"]
        self.assertAlmostEqual(estimate["estimate"], -1.3)
        ref = stats.ttest_ind([4.2,4.6,4.0,4.2,4.5], [5.5,6.0,5.2,5.6,5.7], equal_var=False)
        self.assertAlmostEqual(estimate["p_value"], ref.pvalue, 12)
        self.assertAlmostEqual(estimate["ci"]["upper"], ref.confidence_interval().high, 12)
        for name, digest in read_json(self.run1/"study-manifest.json")["files"].items():
            self.assertEqual(digest, STUDY.digest(self.run1/name))
            if name.endswith((".json",".md")):
                self.assertNotIn(str(self.root), (self.run1/name).read_text(encoding="utf-8"))

    def test_word_and_slides_embed_the_verified_figure(self):
        digest = STUDY.digest(self.run1/"F6.png")
        for name, field, directory in [("report.docx","figures","word/media/"),
                                       ("meeting.pptx","figure_assets","ppt/media/")]:
            metadata = read_json((self.run1/name).with_suffix(".manifest.json"))
            self.assertEqual(metadata[field][0]["binding"], "matched_image_and_registry")
            self.assertEqual(metadata[field][0]["sha256"], digest)
            with zipfile.ZipFile(self.run1/name) as z:
                media = [k for k in z.namelist() if k.startswith(directory)]
                self.assertEqual(len(media),1)
                self.assertEqual(hashlib.sha256(z.read(media[0])).hexdigest(), digest)
        self.assertEqual(self.report["overlong_slides"], [])
        self.assertEqual(self.report["slide_count"], 3)

    def check_revision(self, path, expected, unexpected):
        for text in (visible(path/"report.docx", ["word/document.xml"]),
                     visible(path/"meeting.pptx", ["ppt/slides/slide1.xml"]),
                     visible(path/"meeting.pptx", ["ppt/notesSlides/notesSlide1.xml"]),
                     (path/"rehearsal.md").read_text(encoding="utf-8")):
            self.assertIn(expected,text)
            self.assertNotIn(unexpected,text)
            self.assertNotIn("{{", text)

    def test_replacing_readings_reverses_sign_across_deliverables(self):
        self.check_revision(self.run1,"-1.30","+1.30")
        source = self.root/"changed"
        shutil.copytree(self.source, source)
        raw = source/"raw.csv"
        data = raw.read_text(encoding="utf-8")
        raw.write_text(data.replace("Pilot","Temp").replace("Standard","Pilot").replace("Temp","Standard"),encoding="utf-8")
        dest = self.root/"run2"
        cli(TOOL, self.root, "run", "study", "--input-dir", source, "--output-dir", dest)
        self.check_revision(dest,"+1.30","-1.30")
        self.assertNotEqual(STUDY.digest(dest/"F6.png"), STUDY.digest(self.run1/"F6.png"))
        self.assertEqual(read_json(dest/"study-manifest.json")["counts"]["raw_rows"], 20)

    def test_stale_registry_image_or_manifest_is_rejected(self):
        stale = self.root/"stale.json"
        stale.write_bytes(self.result.read_bytes()+b"\n")
        for builder, name, out in ((DOC.build_docx,"report","a.docx"),
                                   (PPT.build_presentation,"deck","a.pptx")):
            with self.assertRaisesRegex(ValueError, "exact result registry"):
                builder(self.run1/(name+".json"), self.root/out, registry_path=stale)
            self.assertFalse((self.root/out).exists())
        with self.assertRaisesRegex(ValueError,"recorded in"):
            DOC.check_figure_source({"figure_id":"F6","manifest":"figure-manifest.json"},self.run1,"123",self.result)

    def test_failed_run_cannot_replace_old_evidence(self):
        cli(STUDY, self.root, "--output-dir", self.run1, code=2)
        folder = self.root/"wrong"
        shutil.copytree(self.source, folder)
        plan = read_json(folder/"analysis-contract.json")
        plan["design"]["technical_replicates"] = 3
        write_json(folder/"analysis-contract.json", plan)
        broken = self.root/"incomplete"
        error = cli(STUDY, self.root,"--input-dir", folder, "--output-dir",broken,code=2)
        self.assertIn("number of readings", error)
        self.assertFalse((broken/"study-manifest.json").exists())

    def test_image_relationship_rechecked(self):
        path = self.root/"missing.docx"
        with zipfile.ZipFile(self.run1/"report.docx") as z, zipfile.ZipFile(path, "w") as bad:
            for m in z.namelist():
                if not m.startswith("word/media/"):
                    bad.writestr(m, z.read(m))
        self.assertFalse(DOC.verify_docx(path)["valid"])

    def test_probability_representation_in_text_doc_and_slides(self):
        row = {"result_id":"R","status":"verified"}
        for value, expected in ((4.397e-8,"4.40e-08"), ({"operator":"<","value":0.0015},"<0.0015"),
                                (0.99995,"0.99995"),(0.01,"0.010")):
            row["p_value"] = value
            tmpl = "P {{result:R:p_value|.3f}}"
            a = FMT.render(tmpl,{"results":[row]})
            self.assertEqual(a["text"], "P "+expected)
            self.assertEqual(a["text"], DOC.resolve_result_tokens(tmpl, {"R":row})[0])
            self.assertEqual(a["text"], PPT.resolve_result_tokens(tmpl, {"R":row})[0])
        self.assertFalse(FMT.render(tmpl, {"results":[row,row]})["valid"])
        row["p_value"] = {"operator":"<","value":0.0015}
        self.assertFalse(FMT.render("P = {{result:R:p_value}}", {"results":[row]})["valid"])

    def test_interval_endpoints_never_lose_direction_at_display_precision(self):
        for value, expected in [(0.00443, "+0.004"), (-0.00000014, "-1.40e-07"),
                                (0.0, "+0.00"), (3.456, "+3.46")]:
            row = {"result_id":"R", "status":"verified", "ci":{"lower":value}}
            token = "{{result:R:ci.lower|+.2f}}"
            displayed, uses = DOC.resolve_result_tokens(token, {"R":row})
            self.assertEqual(displayed, expected)
            self.assertEqual(displayed, format(value, uses[0]["format"]))
            self.assertEqual(displayed, FMT.render(token, {"results":[row]})["text"])
            self.assertEqual(displayed, PPT.resolve_result_tokens(token, {"R":row})[0])

    def test_tight_interval_not_collapsed_in_any_report_or_talk(self):
        row = {"result_id":"R", "status":"verified", "estimate":500,
               "ci":{"lower":499.9992, "upper":500.0008}}
        text = "{{result:R:estimate|+.2f}} [{{result:R:ci.lower|+.2f}}, {{result:R:ci.upper|+.2f}}]"
        expected = "+500.0000 [+499.9992, +500.0008]"
        self.assertEqual(FMT.render(text, {"results":[row]})["text"], expected)
        self.assertEqual(DOC.resolve_result_tokens(text, {"R":row})[0], expected)
        self.assertEqual(PPT.resolve_result_tokens(text, {"R":row})[0], expected)

    def test_read_back_actual_words_titles_cells_notes_and_rehearsal(self):
        report = AUDIT.audit(self.run1)
        self.assertTrue(report["valid"], report)
        self.assertEqual(report["checked_uses"], sum(self.report["linked_fields"].values()))
        self.assertEqual(report["matched_positions"], report["registry_check"]["compared_fields"])
        self.assertEqual(report["registry_check"]["mismatches"], 0)

    def test_paired_glass_complete_pairs_and_one_opposite_change(self):
        target = self.root / "paired"
        run = json.loads(cli(TOOL, self.root, "demo", "--example", "paired", "--output-dir", target))
        self.assertEqual(run["counts"]["experimental_units"], 6)
        self.assertEqual(run["counts"]["raw_rows"], 24)
        self.assertEqual(run["counts"]["analysis_rows"], 12)
        before = [88.2, 89.5, 87, 90, 87.9, 88.9]
        after = [89.4, 90.1, 88.6, 89.7, 88.8, 90]
        self.assertAlmostEqual(run["result"]["p_value"], stats.ttest_rel(after, before).pvalue, 12)
        self.assertAlmostEqual(run["result"]["estimate"], .85)
        row = read_json(target/"result-registry.json")["results"][0]
        self.assertEqual(row["paired_changes"]["decreased"], 1)
        self.assertEqual(row["paired_changes"]["increased"], 5)
        self.assertEqual(row["paired_changes"]["unchanged"], 0)
        self.assertEqual(read_json(target/"figure-manifest.json")["panels"][0]["details"]["complete_pairs_rendered"], 6)
        self.assertIn("5 片升高，1 片降低", visible(target/"report.docx", ["word/document.xml"]))
        self.assertTrue(AUDIT.audit(target)["valid"])

    def change_office_value(self, name, part, old, new, work):
        dest = self.root/work
        shutil.copytree(self.run1, dest)
        with zipfile.ZipFile(self.run1/name) as z, zipfile.ZipFile(dest/name,"w") as updated:
            self.assertIn(old, z.read(part))
            for member in z.namelist():
                body = z.read(member)
                updated.writestr(member, body.replace(old,new,1) if member == part else body)
        return dest

    def test_recompute_from_original_readings_and_compare_with_separate_copy(self):
        dest = self.change_office_value("report.docx", "word/document.xml", b"5.60%", b"6.50%", "review-copy")
        revised = dest/"report.docx"
        output = self.root/"revision-review"
        cli(TOOL, self.root, "run", "revise", "--study", self.run1, "--input", revised, "--output-dir", output)
        result = read_json(output/"review.json")
        self.assertTrue(AUDIT.audit(self.run1)["valid"])
        replay = result["study"]["reanalysis"]
        self.assertEqual(replay["status"], "matched")
        self.assertAlmostEqual(replay["recomputed"]["estimate"], -1.3)
        self.assertEqual(replay["counts"]["experimental_units"], 10)
        self.assertEqual(result["counts"]["study"], 1)
        problem = result["queue"][0]
        self.assertEqual((problem["expected"], problem["actual"]), ("5.60","6.50"))
        self.assertEqual(problem["change_id"], "D001")
        self.assertEqual(problem["location"], "paragraph[4]")
        self.assertIn("记录 11、12、13", problem["action"])
        self.assertNotIn("记录 1、2", problem["action"])
        self.assertIn("Welch", (output/"study.md").read_text(encoding="utf-8"))
        self.assertIn("study.md", (output/"index.md").read_text(encoding="utf-8"))

    def test_changed_raw_file_blocks_replay_even_when_word_is_unchanged(self):
        folder = self.root/"raw-change"
        shutil.copytree(self.run1, folder)
        raw = folder/"raw.csv"
        raw.write_bytes(raw.read_bytes() + b"\n")
        report = AUDIT.audit(folder, reanalyze=True)
        self.assertFalse(report["valid"])
        self.assertEqual(report["reanalysis"]["status"],"blocked")
        self.assertIn("raw.csv",report["reanalysis"]["reason"])
        self.assertEqual(report["display_issues"],[])

    def test_reaggregation_detects_disagreement_in_saved_units(self):
        folder = self.root/"changed-aggregates"
        shutil.copytree(self.run1, folder)
        table = read_json(folder/"units.json")
        table["rows"][0][table["mapping"]["value_column"]] += 1
        write_json(folder/"units.json",table)
        record = read_json(folder/"study-manifest.json")
        record["files"]["units.json"] = STUDY.digest(folder/"units.json")
        write_json(folder/"study-manifest.json",record)
        report = AUDIT.audit(folder, reanalyze=True)
        self.assertFalse(report["valid"])
        self.assertEqual(report["reanalysis"]["status"], "blocked")
        self.assertIn("实验单位", report["reanalysis"]["reason"])

    def test_replay_detects_change_smaller_than_printed_precision(self):
        folder = self.root/"hidden-precision"
        shutil.copytree(self.run1, folder)
        path = folder/"result-registry.json"
        registry = read_json(path)
        registry["results"][0]["estimate"] += .00001
        write_json(path,registry)
        manifest = read_json(folder/"study-manifest.json")
        manifest["files"][path.name] = STUDY.digest(path)
        write_json(folder/"study-manifest.json",manifest)
        report = AUDIT.audit(folder, reanalyze=True)
        self.assertFalse(report["valid"])
        self.assertEqual(report["display_issues"], [])
        self.assertEqual(report["reanalysis"]["status"], "different")
        self.assertEqual(report["reanalysis"]["value_differences"][0]["field"],"estimate")

    def test_altered_table_not_rescued_by_notes_with_correct_number(self):
        dest = self.change_office_value("meeting.pptx","ppt/slides/slide2.xml",b"5.60%",b"5.86%","edited-table")
        report = json.loads(cli(TOOL, self.root, "run", "check-study", dest, code=1))
        self.assertEqual(report["changed_files"], ["meeting.pptx"])
        self.assertEqual(report["matched_positions"], report["checked_uses"] - 1)
        issue, = report["display_issues"]
        self.assertEqual(issue["anchor"], "meeting.pptx#slide[2].table.r2c3")
        self.assertEqual(issue["observed"], "5.86")
        self.assertTrue(report["registry_check"]["valid"])

    def test_missing_percent_sign_is_visible_even_with_unchanged_digits(self):
        dest = self.change_office_value("report.docx", "word/document.xml", b"5.60%", b"5.60 ", "no-percent")
        report = AUDIT.audit(dest)
        self.assertFalse(report["valid"])
        issue, = report["display_issues"]
        self.assertIn("report.docx#paragraph", issue["anchor"])
        self.assertEqual(issue["field"], "group_summaries.Standard.mean")

    def test_edited_rehearsal_and_unchanged_report(self):
        dest = self.root/"edited-notes"
        shutil.copytree(self.run1, dest)
        note = dest/"rehearsal.md"
        note.write_text(note.read_text(encoding="utf-8").replace("-1.30", "+1.30"), encoding="utf-8")
        report = AUDIT.audit(dest)
        self.assertFalse(report["valid"])
        self.assertEqual(report["changed_files"], ["rehearsal.md"])
        self.assertEqual(len(report["display_issues"]), 2)
        self.assertTrue(all(item["anchor"].startswith("rehearsal.md#slide[1]") for item in report["display_issues"]))

    def test_changed_data_invalidates_even_an_unchanged_deck(self):
        dest = self.root/"stale-study"
        shutil.copytree(self.run1, dest)
        path = dest/"raw.csv"
        path.write_text(path.read_text(encoding="utf-8").replace("4.1,", "4.3,", 1), encoding="utf-8")
        report = AUDIT.audit(dest)
        self.assertEqual(report["changed_files"], ["raw.csv"])
        self.assertFalse(report["valid"])
        self.assertEqual(report["display_issues"], [])

    def test_preface_moves_values_but_does_not_certify_prose(self):
        dest = self.change_office_value("report.docx", "word/document.xml", "平均雾度：".encode(),
                                        "仅限本次。平均雾度：".encode(), "prefix")
        report = AUDIT.audit(dest)
        self.assertFalse(report["valid"])
        self.assertEqual(report["changed_files"], ["report.docx"])
        self.assertEqual(report["display_issues"], [])
        self.assertGreaterEqual(len(report["moved_positions"]), 5)
        self.assertTrue(all(row["current_span"][0] == row["old_span"][0] + 5 for row in report["moved_positions"]))

    def test_inserted_paragraph_remaps_unique_complete_text(self):
        dest = self.change_office_value("report.docx", "word/document.xml", b"<w:body>",
                                        b"<w:body><w:p><w:r><w:t>Intro</w:t></w:r></w:p>", "intro")
        report = AUDIT.audit(dest)
        self.assertEqual(report["display_issues"], [])
        self.assertFalse(report["valid"])
        self.assertEqual(report["moved_positions"][0]["current_location"], "paragraph[5]")

    def test_different_length_error_does_not_cascade_to_later_numbers(self):
        dest = self.change_office_value("report.docx", "word/document.xml", b"5.60%", b"6.500%", "longer")
        report = AUDIT.audit(dest)
        issue, = report["display_issues"]
        self.assertEqual(issue["observed"], "6.500")
        self.assertGreaterEqual(len(report["moved_positions"]), 5)

    def test_p_operator_change_is_reported_with_same_digits(self):
        dest = self.change_office_value("report.docx", "word/document.xml", b"P = ", b"P &lt; ", "operator")
        issue, = AUDIT.audit(dest)["display_issues"]
        self.assertEqual(issue["field"], "p_value")
        self.assertIn("P <", issue["nearby"])

    def test_review_describes_changes_and_never_replaces_an_existing_report(self):
        dest = self.change_office_value("report.docx", "word/document.xml", b"5.60%", b"15.60%", "new-digit")
        out = self.root/"核对"/"成品.md"
        cli(TOOL, self.root, "run", "check-study", dest, "--output", out, code=1)
        body = out.read_text(encoding="utf-8")
        self.assertIn("需要复核", body)
        self.assertIn("5.60 | 15.60", body)
        self.assertIn("report.docx#paragraph[4]", body)
        cli(AUDIT, self.root, self.run1, "--output", out, code=2)
        self.assertEqual(body, out.read_text(encoding="utf-8"))

    def test_legacy_ledger_without_stored_context_still_checks_exact_positions(self):
        dest = self.root/"legacy"
        shutil.copytree(self.run1, dest)
        ledger = read_json(dest/"result-uses.json")
        self.assertEqual(ledger["schema_version"], "1.1")
        write_json(dest/"result-uses.json", {"schema_version":"1.0", "uses":ledger["uses"]})
        self.assertTrue(AUDIT.audit(dest, building=True)["valid"])

    def test_result_in_word_agrees_with_independent_reporting_scan(self):
        report = json.loads(cli(SCAN, self.root, "--input", self.run1/"report.docx"))
        pair, = report["test_pairs"]
        self.assertEqual(pair["status"], "compatible_at_displayed_precision")

    def test_chart_cache_tampering_is_separate_from_the_workbook(self):
        file = "ppt/charts/chart3.xml"
        with zipfile.ZipFile(self.run1/"meeting.pptx") as z:
            old = ET.fromstring(z.read(file)).findall(".//{*}xVal//{*}pt/{*}v")[1].text
        dest = self.change_office_value("meeting.pptx", file, f">{old}<".encode(), b">10.25<", "chart-edit")
        report = AUDIT.audit(dest)
        self.assertEqual(report["matched_positions"], report["checked_uses"] - 1)
        issue, = report["display_issues"]
        self.assertEqual(issue["field"], "estimate")
        self.assertEqual(issue["observed"],"10.25")

    def change_embedded_cell(self, cell, value, suffix):
        import io
        import openpyxl
        part = "ppt/embeddings/data3.xlsx"
        with zipfile.ZipFile(self.run1/"meeting.pptx") as z:
            original = z.read(part)
        book = openpyxl.load_workbook(io.BytesIO(original))
        book["Data"][cell] = value
        new = io.BytesIO()
        book.save(new)
        book.close()
        dest = self.change_office_value("meeting.pptx", part, original, new.getvalue(), suffix)
        return AUDIT.audit(dest)

    def test_changed_embedded_cell_reports_exact_coordinate_with_unchanged_cache(self):
        result = self.change_embedded_cell("B3", 4.56, "book-edit")
        self.assertFalse(result["valid"])
        issue, = result["display_issues"]
        self.assertEqual(issue["workbook_cell"],"Data!B3")
        self.assertEqual(issue["workbook_observed"],"4.56")
        self.assertAlmostEqual(float(issue["chart_cache"]),-1.30)
        self.assertIn("内嵌工作簿 Data!B3", AUDIT.render_review(result))

    def test_displaced_interval_point_is_not_silently_accepted(self):
        issue, = self.change_embedded_cell("C2", .2, "book-row")["display_issues"]
        self.assertEqual(issue["issue"], "invalid interval alignment")

    def test_paired_design_must_use_matching_plot(self):
        scaffold = self.root/"paired-input"
        cli(TOOL, self.root, "demo", "--example","paired","--init","--output-dir",scaffold)
        fig = read_json(scaffold/"figure-spec.json")
        fig["plot_type"] = "group_comparison"
        write_json(scaffold/"figure-spec.json",fig)
        err = cli(STUDY, self.root, "--input-dir", scaffold, "--output-dir", self.root/"wrong-plot",code=2)
        self.assertIn("paired_comparison", err)
