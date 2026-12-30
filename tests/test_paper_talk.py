"""Check the actual evidence bound to each slide, not just whether a PPTX exists."""
import copy
from pathlib import Path
import tempfile
import unittest
import zipfile
from xml.etree import ElementTree as ET

from tests.specialization_support import cli, read_json, script, write_json
from tests.test_pdf_to_slides import make_pdf

RUN = script("research-director","run_paper")
SLIDES = script("paper2ppt","build_presentation")
AUDIT = script("reference-audit","audit_claim_support")


def proposal(plan, blocks):
    plan.update(project_id="synthetic",source_id="TEST-1",duration_minutes=2,
                credit="练习资料：仅用于版式验证。")
    refs = ["Both panels are synthetic examples", "six observations"]
    plan["slides"] = [
        {"title":"练习用的模拟图","claim":"这不是测量数据。","speaker_notes":"先看两个不同的例子。",
         "estimated_seconds":22,"layout":"title"},
        {"title":"图一显示三个时刻的示例读数","claim":"每个时刻有两个点。",
         "figure_ids":[plan["figures"][0]["figure_id"]],"estimated_seconds":40,
         "speaker_notes":"先读坐标。","boundary":"示例不能用于定量推断。"}]
    for slide, phrase in zip(plan["slides"], refs):
        key = next(k for k,b in blocks.items() if phrase in b["text"])
        slide["evidence"]=[{"block":key,"quotation":phrase,"inspected":True}]
    plan["figures"][0].update(caption="图一，时间与读数。",crop_confirmed=True)
    return plan


class PaperTalk(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name)
        cls.pdf = make_pdf(cls.root)
        cls.work = cls.root/"索引 A"
        cli(RUN,cls.root,"--pdf",cls.pdf,"--pages","1-2","--query","six observations",
            "--query","missing","--output-dir",cls.work)
        cls.plan = proposal(read_json(cls.work/"plan.draft.json"),read_json(cls.work/"blocks.json"))
        cls.source = read_json(cls.work/"reader-source-bundle.json")
        cls.target = cls.root/"试讲 B"
        cli(RUN,cls.root,"--pdf",cls.pdf,"--plan",write_json(cls.root/"plan.json",cls.plan),
            "--output-dir",cls.target)
        cls.output = read_json(cls.target/"paper-manifest.json")

    def test_prep_selects_preview_not_text_range(self):
        result = read_json(self.work/"paper-manifest.json")
        self.assertEqual(result["pages"],3)
        self.assertEqual(result["preview_pages"],[1,2])
        self.assertIn(3,result["ocr_pages"])
        self.assertIn("PDF 第 3 页",(self.work/"index.md").read_text(encoding="utf-8"))
        self.assertFalse((self.work/"meeting.pptx").exists())
        self.assertTrue(all(not f["crop_confirmed"] for f in read_json(self.work/"plan.draft.json")["figures"]))

    def test_literal_hits_are_not_other_query_hits(self):
        first,second = read_json(self.work/"matches.json")
        self.assertTrue(first["matches"][0]["exact_phrase"])
        self.assertEqual(second["candidates"],0)

    def test_slide_by_slide_notes_and_source_checks(self):
        self.assertEqual(self.output["slides"],2)
        self.assertEqual(self.output["matched_quotations"],2)
        self.assertEqual(self.output["figure_placements"],1)
        self.assertEqual(self.output["distinct_crops"],1)
        self.assertTrue(self.output["review_required"])
        with zipfile.ZipFile(self.target/"meeting.pptx") as archive:
            def text(part):
                return " ".join(t.text or "" for t in ET.fromstring(archive.read(part)).iterfind(".//{*}t"))
            self.assertIn("练习资料",text("ppt/notesSlides/notesSlide1.xml"))
            self.assertNotIn("six observations",text("ppt/notesSlides/notesSlide1.xml"))
            self.assertIn("six observations",text("ppt/notesSlides/notesSlide2.xml"))
            self.assertIn("不能用于定量",text("ppt/notesSlides/notesSlide2.xml"))
            self.assertNotIn("six observations",text("ppt/slides/slide2.xml"))
        talk = (self.target/"rehearsal.md").read_text(encoding="utf-8")
        self.assertNotIn("练习资料",talk)
        self.assertNotIn("six observations",talk)
        self.assertIn("先读坐标",talk)

    def test_swapped_attributions_are_detected_even_when_all_exist(self):
        plan = read_json(self.target/"deck.json")
        details = [s["source_anchors"]+s["source_details"] for s in plan["slides"]]
        report = SLIDES.verify_pptx(self.target/"meeting.pptx",expected_slide_count=2,
            expected_anchors=set(details[0]+details[1]),expected_notes={1:details[1],2:details[0]})
        self.assertFalse(report["valid"])
        self.assertEqual(len(report["findings"]),2)

    def test_evidence_can_be_checked_without_retyping_a_page(self):
        packet = read_json(self.target/"reading-packet.json")
        row = read_json(self.target/"evidence.json")[1]
        self.assertEqual(row["source_sha256"],self.output["source_sha256"])
        self.assertEqual(AUDIT._ground({**row,"source_anchor":row["anchor"]},AUDIT._packet_index([packet])),
                         "quotation_located")

    def test_unmatched_quote_leaves_no_partial_deliverable(self):
        plan = copy.deepcopy(self.plan)
        plan["slides"][1]["evidence"][0]["quotation"]="nine observations"
        dest = self.root/"failed"
        with self.assertRaisesRegex(ValueError,"quotation not located"):
            RUN.run(self.pdf,dest,plan=write_json(self.root/"no.json",plan))
        self.assertFalse(dest.exists())

    def test_wrong_paper_and_missing_evidence_do_not_pass(self):
        for field,value,pattern in [("source_sha256","f"*64,"source_sha256"),("credit","","credit"),
                                    ("slides",[{}],"evidence")]:
            with RUN.modules(), self.assertRaisesRegex(ValueError,pattern):
                RUN.verify_text(self.source,{**self.plan,field:value})

    def test_same_quote_elsewhere_not_enough(self):
        plan = copy.deepcopy(self.plan)
        plan["slides"][1]["evidence"][0]["block"] = plan["slides"][0]["evidence"][0]["block"]
        with RUN.modules(), self.assertRaisesRegex(ValueError,"quotation not located"):
            RUN.verify_text(self.source,plan)

    def test_unconfirmed_crop_changed_page_and_missing_manual_justification(self):
        for field,value,pattern in [("crop_confirmed",False,"crop_confirmed"),("page",2,"caption anchor"),
                                    ("source_sha256","a"*64,"different source"),("label","3","caption anchor"),
                                    ("reader_caption_anchors",[],"manual_reason")]:
            with self.subTest(field=field), RUN.modules(), self.assertRaisesRegex(ValueError,pattern):
                plan = copy.deepcopy(self.plan)
                plan["figures"][0][field] = value
                RUN.take_figures(self.pdf,self.root,plan,self.source)

    def test_draft_ignored_if_not_selected_no_asset_for_text_only(self):
        plan = {**self.plan,"slides":self.plan["slides"][:1]}
        result = self.root/"short"
        outcome = RUN.run(self.pdf,result,plan=write_json(self.root/"short.json",plan))
        self.assertEqual(outcome["distinct_crops"],0)
        self.assertFalse((result/"assets").exists())

    def test_ocr_page_needs_an_explicitly_inspected_anchor(self):
        source = copy.deepcopy(self.source)
        source["ocr_required_pages"].append({"page_number":1})
        plan = copy.deepcopy(self.plan)
        plan["slides"][0]["evidence"][0].pop("inspected")
        with RUN.modules(), self.assertRaisesRegex(ValueError,"OCR page"):
            RUN.verify_text(source,plan)

    def test_cannot_reuse_destination_or_mix_prepare_and_delivery_flags(self):
        with self.assertRaisesRegex(ValueError,"new output"):
            RUN.run(self.pdf,self.target)
        with self.assertRaisesRegex(ValueError,"not when building"):
            RUN.run(self.pdf,self.root/"bogus",plan=self.root/"plan.json",queries=["sample"])

    def test_same_image_on_two_pages_only_rendered_once(self):
        plan = copy.deepcopy(self.plan)
        plan["slides"][0].pop("layout")
        plan["slides"][0]["figure_ids"] = plan["slides"][1]["figure_ids"]
        out = self.root/"twice"
        result = RUN.run(self.pdf,out,plan=write_json(self.root/"twice.json",plan))
        self.assertEqual((result["figure_placements"],result["distinct_crops"]),(2,1))
        self.assertEqual(len(list((out/"assets").glob("*.png"))),1)
        self.assertEqual(read_json(out/"meeting.manifest.json")["figure_assets"][1]["binding"],"matched_pdf_crop")
