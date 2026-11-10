from __future__ import annotations

import copy
import importlib.util
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills/zju-paper2ppt/scripts"
# Actual entry points exercised: build_presentation.py, audit_presentation.py,
# extract_figure_assets.py. Their artifacts are inspected, not just imported.


def load(name):
    if str(SCRIPTS) not in sys.path:
        sys.path.insert(0, str(SCRIPTS))
    spec = importlib.util.spec_from_file_location("ppt_test_" + name, SCRIPTS / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def make_inputs(base: Path):
    base.mkdir(parents=True, exist_ok=True)
    for name, dims, color in (("wide.png", (1500, 650), "#0072B2"),
                              ("tall.png", (650, 1100), "#009E73"),
                              ("compare.jpg", (1000, 800), "#D55E00")):
        image = Image.new("RGB", dims, "white")
        draw = ImageDraw.Draw(image)
        draw.rectangle((40, 40, dims[0]-40, dims[1]-40), outline="#172D4D", width=4)
        draw.text((70, 65), "SYNTHETIC TEST FIGURE - not research data", fill="black", font_size=24)
        draw.line((100, dims[1]-100, dims[0]-100, dims[1]-100), fill="black", width=4)
        draw.line((100, 120, 100, dims[1]-100), fill="black", width=4)
        draw.line([(120, dims[1]-150), (dims[0]//2, dims[1]//2), (dims[0]-110, 150)], fill=color, width=10)
        draw.text((dims[0]//2, dims[1]-70), "Time (a.u.)", fill="black", font_size=22)
        image.save(base/name)
    def figure(identifier, name, caption):
        return {"figure_id": identifier, "path": name, "source_anchor": "Synthetic source p. 1, " + identifier,
                "caption": caption}
    slides = [
        {"slide_id": "S1", "title": "Synthetic fixture: evidence layouts", "claim": "This deck tests rendering, not scientific findings.",
         "on_slide_text": ["Source labels and notes remain editable."], "layout": "text"},
        {"slide_id": "S2", "title": "Wide figures retain their axes", "claim": "One figure carries the main visual comparison.",
         "layout": "figure-dominant", "figures": [figure("F1", "wide.png", "A wide test figure, shown without cropping.")]},
        {"slide_id": "S3", "title": "Tall figures keep their original proportions", "claim": "Use a narrow explanation beside a tall figure.",
         "on_slide_text": ["Full panel labels remain visible."], "layout": "figure-text",
         "figures": [figure("F2", "tall.png", "A tall test figure with its full border.")]},
        {"slide_id": "S4", "title": "Compare two panels without distortion", "claim": "Each panel keeps its own caption and provenance.",
         "layout": "comparison", "figures": [figure("F1", "wide.png", "Wide panel from the synthetic source."),
                                                 figure("F3", "compare.jpg", "Second panel; no experimental inference.")]},
    ]
    for slide in slides:
        slide.update(source_anchors=["Synthetic source p. 1"], speaker_notes="Explain the layout and inspect the source labels. These are synthetic fixtures.", estimated_seconds=45)
    plan = {"project_id": "PPT-DEMO", "source_id": "SYNTHETIC-1", "paper_type": "materials",
            "audience": "Research software developers", "duration_minutes": 5,
            "terminology_ledger": {"a.u.": "arbitrary units"}, "slides": slides}
    path = base / "deck-plan.json"
    path.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    from reportlab.pdfgen.canvas import Canvas
    canvas = Canvas(str(base / "source.pdf"), pagesize=(600, 400), invariant=1)
    canvas.drawString(30, 370, "Synthetic source: fixture only, not a research paper")
    canvas.drawImage(str(base / "wide.png"), 30, 60, width=540, height=234)
    canvas.drawString(30, 35, "Fig. 1. Wide synthetic panel with axes and full border.")
    canvas.save()
    return path, plan


class Paper2PptFigureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.builder = load("build_presentation")
        cls.audit = load("audit_presentation")
        cls.extractor = load("extract_figure_assets")

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.plan_path, self.plan = make_inputs(self.base)

    def tearDown(self):
        self.tmp.cleanup()

    def write_plan(self):
        self.plan_path.write_text(json.dumps(self.plan, ensure_ascii=False), encoding="utf-8")

    def test_four_layouts_embed_real_images_preserve_aspect_and_reopen(self):
        output = self.base / "deck.pptx"
        report = self.builder.build_presentation(self.plan_path, output)
        self.assertEqual(report["slide_count"], 4)
        self.assertEqual(len(report["figure_assets"]), 4)
        for figure in report["figure_assets"]:
            _, _, width, height = figure["placement_inches"]
            self.assertAlmostEqual(width/height, figure["width_px"]/figure["height_px"], places=5)
        self.assertTrue(report["qa"]["geometry_and_media"]["valid"])
        with zipfile.ZipFile(output) as archive:
            self.assertEqual(len([n for n in archive.namelist() if n.startswith("ppt/media/")]), 3)
            for slide_no in (2, 3, 4):
                content = archive.read(f"ppt/slides/slide{slide_no}.xml").decode()
                self.assertIn("p:pic", content)
                self.assertNotIn("srcRect", content)
        try:
            from pptx import Presentation
        except ImportError:
            Presentation = None
        if Presentation:
            deck = Presentation(output)
            self.assertEqual(len(deck.slides), 4)
            self.assertEqual(sum(s.shape_type == 13 for slide in deck.slides for s in slide.shapes), 4)
            self.assertIn("[Figure F1]", deck.slides[1].notes_slide.notes_text_frame.text)

    def test_repeated_build_is_byte_identical(self):
        first, second = self.base / "a.pptx", self.base / "b.pptx"
        self.builder.build_presentation(self.plan_path, first)
        self.builder.build_presentation(self.plan_path, second)
        self.assertEqual(first.read_bytes(), second.read_bytes())

    def test_long_bilingual_sources_fit_footer_and_remain_complete_in_notes(self):
        anchors = ["10.1234/" + "source-reference-" * 20, "论文第十二页图二及补充材料" * 15]
        for slide in self.plan["slides"]:
            slide["source_anchors"] = anchors
        self.write_plan()
        output = self.base / "long-sources.pptx"
        self.builder.build_presentation(self.plan_path, output)
        with zipfile.ZipFile(output) as archive:
            for index in range(1, 5):
                notes = archive.read(f"ppt/notesSlides/notesSlide{index}.xml").decode("utf-8")
                for anchor in anchors:
                    self.assertIn(anchor, notes)
                self.assertIn("full sources in notes", archive.read(f"ppt/slides/slide{index}.xml").decode("utf-8"))
        self.assertTrue(self.audit.audit_presentation(output)["valid"])

    def test_zero_height_picture_returns_audit_finding(self):
        output = self.base / "deck.pptx"
        self.builder.build_presentation(self.plan_path, output)
        damaged = self.base / "damaged.pptx"
        with zipfile.ZipFile(output) as source, zipfile.ZipFile(damaged, "w") as target:
            for member in source.infolist():
                data = source.read(member.filename)
                if member.filename == "ppt/slides/slide2.xml":
                    root = ET.fromstring(data)
                    extent = root.find(".//p:pic/p:spPr/a:xfrm/a:ext", self.audit.NS)
                    extent.set("cy", "0")
                    data = ET.tostring(root)
                target.writestr(member, data)
        result = self.audit.audit_presentation(damaged)
        self.assertFalse(result["valid"])
        self.assertIn("out_of_bounds", [row["code"] for row in result["findings"]])

    def test_missing_image_rejected_before_output_write(self):
        self.plan["slides"][1]["figures"][0]["path"] = "missing.png"
        self.write_plan()
        output = self.base / "deck.pptx"
        with self.assertRaisesRegex(ValueError, "missing"):
            self.builder.build_presentation(self.plan_path, output)
        self.assertFalse(output.exists())

    def test_duplicate_figure_id_rejected(self):
        self.plan["slides"][3]["figures"][1]["figure_id"] = "F1"
        self.write_plan()
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.builder.build_presentation(self.plan_path, self.base / "deck.pptx")

    def test_figure_caption_and_source_anchor_are_required(self):
        for field in ("caption", "source_anchor"):
            original = self.plan["slides"][1]["figures"][0][field]
            self.plan["slides"][1]["figures"][0][field] = ""
            self.write_plan()
            with self.assertRaisesRegex(ValueError, field):
                self.builder.build_presentation(self.plan_path, self.base / "deck.pptx")
            self.plan["slides"][1]["figures"][0][field] = original

    def test_overfull_text_is_rejected_without_shrinking(self):
        self.plan["slides"][1]["claim"] = "实验条件和观察结果" * 70
        self.write_plan()
        with self.assertRaisesRegex(ValueError, "overflow"):
            self.builder.build_presentation(self.plan_path, self.base / "deck.pptx")

    def test_layout_must_match_image_count(self):
        self.plan["slides"][1]["layout"] = "comparison"
        self.write_plan()
        with self.assertRaisesRegex(ValueError, "requires 2"):
            self.builder.build_presentation(self.plan_path, self.base / "deck.pptx")

    def test_audit_finds_missing_media(self):
        source = self.base / "deck.pptx"
        self.builder.build_presentation(self.plan_path, source)
        broken = self.base / "broken.pptx"
        with zipfile.ZipFile(source) as archive, zipfile.ZipFile(broken, "w") as dest:
            for name in archive.namelist():
                if not name.startswith("ppt/media/"):
                    dest.writestr(name, archive.read(name))
        report = self.audit.audit_presentation(broken)
        self.assertFalse(report["valid"])
        self.assertIn("missing_embedded_image", [f["code"] for f in report["findings"]])

    def test_audit_finds_bounds_and_distortion(self):
        source = self.base / "deck.pptx"
        self.builder.build_presentation(self.plan_path, source)
        broken = self.base / "broken.pptx"
        with zipfile.ZipFile(source) as archive, zipfile.ZipFile(broken, "w") as dest:
            for name in archive.namelist():
                content = archive.read(name)
                if name == "ppt/slides/slide2.xml":
                    root = ET.fromstring(content)
                    transform = root.find(".//p:pic/p:spPr/a:xfrm", self.audit.NS)
                    transform.find("a:ext", self.audit.NS).set("cx", "20000000")
                    content = ET.tostring(root)
                dest.writestr(name, content)
        codes = [f["code"] for f in self.audit.audit_presentation(broken)["findings"]]
        self.assertIn("out_of_bounds", codes)
        self.assertIn("distorted_image", codes)

    def test_pdf_crop_has_page_hash_dimensions_and_padding(self):
        selection = [{"figure_id": "Fig1", "page": 1, "rect": [30, 106, 570, 340],
                      "source_anchor": "p. 1 Fig. 1", "caption": "Synthetic figure", "padding_points": 6}]
        report = self.extractor.extract_assets(self.base/"source.pdf", selection, self.base/"crops")
        asset = report["assets"][0]
        self.assertEqual(asset["rendered_rect"], [24.0, 100.0, 576.0, 346.0])
        self.assertEqual(len(asset["source_sha256"]), 64)
        self.assertEqual(asset["crop_context_review"], "required")
        with Image.open(self.base/"crops"/asset["path"]) as image:
            self.assertEqual(image.size, (asset["width_px"], asset["height_px"]))

    def test_pdf_invalid_bounds_and_page_are_rejected(self):
        item = {"figure_id": "F1", "page": 1, "rect": [-1, 10, 100, 100],
                "source_anchor": "p. 1", "caption": "Fixture"}
        with self.assertRaisesRegex(ValueError, "within"):
            self.extractor.extract_assets(self.base/"source.pdf", [item], self.base/"crops")
        item.update(page=2, rect=[1, 1, 100, 100])
        with self.assertRaisesRegex(ValueError, "page"):
            self.extractor.extract_assets(self.base/"source.pdf", [item], self.base/"crops")

    def test_source_assets_untouched_after_build(self):
        before = {p.name: p.read_bytes() for p in self.base.iterdir() if p.suffix in {".png", ".jpg", ".pdf"}}
        self.builder.build_presentation(self.plan_path, self.base/"deck.pptx")
        self.assertEqual(before, {name: (self.base/name).read_bytes() for name in before})

    def test_output_cannot_replace_a_source_figure(self):
        target = self.base / "wide.png"
        before = target.read_bytes()
        with self.assertRaisesRegex(ValueError, "must not replace"):
            self.builder.build_presentation(self.plan_path, target)
        self.assertEqual(target.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
