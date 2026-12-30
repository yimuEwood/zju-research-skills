"""One report should connect evidence checks without converting triage into a score."""
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
import zipfile

from tests.specialization_support import ROOT, read_json, script, cli


REVIEW = script("scientific-writing", "review_revision")
TOOL = SimpleNamespace(__file__=ROOT / "tools/zju_skills.py")
DEMO = ROOT / "examples" / "改稿复查"
LIBRARY = ROOT / "examples" / "引用核对" / "文献库.bib"


class RevisionReviewTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.output = self.folder / "检查 1"

    def doc(self, body, name="稿件.md"):
        path = self.folder / name
        path.write_text(body, encoding="utf-8")
        return path

    def run_text(self, new, old=None, **kwargs):
        before = self.doc(old, "旧稿.md") if old is not None else None
        files = REVIEW.build(self.doc(new), before=before, **kwargs)
        return json.loads(files["review.json"])

    def test_action_end_to_end_with_known_change_in_citation_target(self):
        cli(TOOL, self.folder, "run", "revise", "--input", DEMO/"修改稿.md", "--before", DEMO/"原稿.md",
            "--library", LIBRARY, "--output-dir", self.output)
        data = read_json(self.output / "review.json")
        first = [r["code"] for r in data["queue"] if r["priority"] == 1]
        self.assertCountEqual(first, ["test_p_mismatch", "missing_entry", "target_changed"])
        self.assertEqual(first, [r["code"] for r in data["queue"][:3]])
        self.assertTrue(all(r.get("change_id") for r in data["queue"][:3]))
        self.assertEqual(len(data["current"]["citations"]["libraries"][0]["sha256"]), 64)
        self.assertEqual(data["current"]["statistics"]["test_pairs"][0]["status"], "review_mismatch")
        self.assertEqual(data["earlier"]["statistics"]["test_pairs"][0]["status"], "compatible_at_displayed_precision")
        doc = (self.output/"index.md").read_text(encoding="utf-8")
        for needle in ["核对 n", "复算 P ≈ 0.15065", "原稿也有", "line[7]", "D003", "可能或许"]:
            self.assertIn(needle, doc)
        for leaf in ("citations.md", "changes.md", "statistics.md", "review.json"):
            self.assertIn("("+leaf+")", doc)
            self.assertTrue((self.output/leaf).is_file())

    def test_tracker_revisits_mismatches_and_tracks_further_edits_in_one_comment(self):
        files = REVIEW.build(DEMO/"修改稿.md", before=DEMO/"原稿.md", libraries=[LIBRARY],
                             tracker=DEMO/"答审记录.json")
        data = json.loads(files["review.json"])
        rows = data["tracker"]["items"]
        self.assertEqual(data["tracker"]["review_required"], 3)
        self.assertEqual(rows[0]["issues"], ["revision_not_found"])
        self.assertEqual(rows[1]["issues"], ["same_location_flagged"])
        self.assertEqual(rows[1]["checks_at_location"], ["test_p_mismatch"])
        self.assertEqual(rows[1]["locations"], ["line[7]"])
        self.assertEqual(rows[1]["change_id"], "D003")
        self.assertEqual(rows[2]["issues"], ["unresolved_action"])
        self.assertEqual(rows[3]["issues"], [])
        self.assertEqual(data["tracker"]["matched_changes"],1)
        self.assertIn("摘要、图注、结论", files["responses.md"])
        self.assertNotIn("我们已检查", files["responses.md"])
        self.assertIn("responses.md", files["index.md"])

    def test_detects_stale_locator_without_questioning_unverifiable_page_numbers(self):
        sample = read_json(DEMO/"答审记录.json")
        for loc, expected in [("line[7]",["location_changed"]),("page 9",[])]:
            sample["items"][-1]["location"] = loc
            packet = self.doc(json.dumps(sample),"tracker.json")
            data = json.loads(REVIEW.build(DEMO/"修改稿.md", before=DEMO/"原稿.md", tracker=packet)["review.json"])
            self.assertEqual(data["tracker"]["items"][-1]["issues"], expected)

    def test_optional_inputs_need_their_actual_context(self):
        p = self.doc("text")
        for kwargs in ({"tracker":DEMO/"答审记录.json"}, {"source_table":LIBRARY}, {"study":self.folder}):
            with self.assertRaises(ValueError):
                REVIEW.build(p, **kwargs)

    def test_current_only_no_fake_delta_or_grade(self):
        files = REVIEW.build(self.doc("The result may possibly change."))
        data = json.loads(files["review.json"])
        self.assertIsNone(data["earlier"])
        self.assertNotIn("changes.md", files)
        self.assertNotIn("score", data)
        self.assertEqual(data["counts"], {"current":1})
        self.assertEqual(data["queue"][0]["code"], "stacked_hedge")
        self.assertIn("只有当前稿", files["index.md"])

    def test_diagnostics_match_as_multiset_not_line_or_set(self):
        data = self.run_text("小节\n\n可能或许有效。\n可能或许有效。", "可能或许有效。")
        hints = [r for r in data["queue"] if r["source"] == "prose"]
        self.assertEqual([h["state"] for h in hints], ["new", "repeated"])
        self.assertEqual(hints[1]["previous_location"], "line[1]")
        self.assertEqual(hints[1]["location"], "line[3]")

    def test_removed_line_is_not_a_verified_fix(self):
        data = self.run_text("内容保留。", "内容保留。\n显而易见的是，仍然如此。")
        self.assertEqual(data["not_redetected"][0]["code"], "empty_preamble")
        self.assertNotIn("resolved", data)
        self.assertNotIn("fixed", data)

    def test_plain_text_does_not_report_missing_screens_as_defects(self):
        data = self.run_text("The measurements were taken twice.")
        self.assertFalse(data["queue"])
        self.assertTrue(data["current"]["limits"])
        self.assertTrue(data["current"]["statistics"]["warnings"])

    def test_excludes_bibliography_code_and_uses_original_anchors(self):
        hidden = "可能或许 t(5)=1.696, P=.015"
        data = self.run_text(f"正文\n~~~python\n{hidden}\n~~~\n" + chr(96)+hidden+chr(96) +
                             f"\n表面可能或许残留。\n## 参考文献\n[1] {hidden}")
        self.assertFalse(data["current"]["statistics"]["test_pairs"])
        self.assertEqual([(r["location"],r["code"]) for r in data["queue"]], [("line[6]","stacked_hedge")])

    def test_moved_marker_and_renumbering_is_not_a_silent_rebind(self):
        old = "表 1 见文献 [1]。\n## 参考文献\n[1] A. doi:10.1234/x"
        new = "方法 [1]。\n表 1 见文献 [2]。\n## 参考文献\n[1] B. doi:10.1234/y\n[2] A. doi:10.1234/x"
        data = self.run_text(new, old)
        self.assertNotIn("target_changed", [r["code"] for r in data["queue"]])

    def test_pmid_change_and_unlike_identifier_types(self):
        text = "处理见文献 [1]。\n## 参考文献\n[1] A. "
        for target, expected in [("PMID: 78", True), ("doi:10.1234/abc", False)]:
            data = self.run_text(text+target, text+"PMID: 12")
            self.assertEqual(expected, any(r["code"] == "target_changed" for r in data["queue"]))

    def test_no_assumed_identity_on_duplicate_number(self):
        old = "依据 [1]。\n## 参考文献\n[1] A. PMID: 12"
        data = self.run_text(old.replace("12","34")+"\n[1] A. PMID: 56", old)
        codes = [r["code"] for r in data["queue"]]
        self.assertIn("duplicate_number", codes)
        self.assertNotIn("target_changed", codes)

    def test_tracked_reference_targets_and_table_cells_use_the_selected_view(self):
        p = self.folder/"带修订.docx"
        xml = """<w:document xmlns:w="urn:w"><w:body>
          <w:p><w:r><w:t>Evidence [1].</w:t></w:r></w:p>
          <w:tbl><w:tr><w:tc><w:p><w:r><w:t>t(5)=1.696, </w:t></w:r>
          <w:del><w:r><w:delText>P=.151</w:delText></w:r></w:del>
          <w:ins><w:r><w:t>P=.015</w:t></w:r></w:ins></w:p></w:tc></w:tr></w:tbl>
          <w:p><w:r><w:t>References</w:t></w:r></w:p>
          <w:p><w:r><w:t>[1] A. PMID: </w:t></w:r>
          <w:del><w:r><w:delText>123</w:delText></w:r></w:del>
          <w:ins><w:r><w:t>456</w:t></w:r></w:ins></w:p>
          </w:body></w:document>"""
        with zipfile.ZipFile(p,"w") as zf:
            zf.writestr("word/document.xml", xml)
            zf.writestr("word/footnotes.xml","")
        raw = p.read_bytes()
        cli(REVIEW,self.folder,"--input",p,"--tracked","--output-dir",self.output)
        data = read_json(self.output/"review.json")
        rows = {r["code"]:r for r in data["queue"]}
        self.assertIn("123 → pmid:456", rows["target_changed"]["observed"])
        self.assertIn("cell[1]", rows["test_p_mismatch"]["location"])
        self.assertTrue(rows["test_p_mismatch"]["change_id"])
        self.assertIn("脚注", (self.output/"index.md").read_text(encoding="utf-8"))
        self.assertEqual(raw, p.read_bytes())

    def test_bad_requests_do_not_leave_outputs(self):
        manuscript = self.doc("样品总数 n = 23。")
        for extra in [("--tracked",), ("--tracked","--before",manuscript), ("--library",self.folder/"none.bib"),
                      ("--group-aliases",self.doc("{}", "aliases.json"))]:
            cli(REVIEW, self.folder, "--input", manuscript, "--output-dir", self.output, *extra, code=2)
            self.assertFalse(self.output.exists())
        cli(REVIEW,self.folder,"--input", manuscript,"--output-dir", self.folder, code=2)
        self.assertEqual(manuscript.read_text(encoding="utf-8"), "样品总数 n = 23。")

    def test_unchanged_body_with_other_fields_no_unrelated_change_id(self):
        data = self.run_text("t(5)=1.696, P=.015\n末行", "t(5)=1.696, P=.015\n开头")
        self.assertEqual(data["queue"][0]["state"], "repeated")
        self.assertNotIn("change_id", data["queue"][0])

    def test_action_lookup_and_inputs(self):
        finder = script("research-director","find_actions")
        for query in ("投稿前复查论文的数字、引用和措辞", "改稿复查", "manuscript preflight"):
            first = finder.find(query, ["manuscript"])["actions"][0]
            self.assertEqual(first["key"], "revise")
            self.assertEqual(first["missing_input_groups"], [])


if __name__ == "__main__":
    unittest.main()
