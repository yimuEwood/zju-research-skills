"""Synthetic two-column, raster, rotated and scan-like pages for the source-to-slide workflow."""
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

import fitz
from PIL import Image, ImageDraw
from reportlab.pdfgen import canvas
from reportlab.lib.utils import ImageReader

from tests.specialization_support import cli, read_json, script, write_json

LOC = script("paper2ppt","locate_figures")
EXTRACT = script("paper2ppt","extract_figure_assets")
BUILD = script("paper2ppt","build_presentation")
PREP = script("paper-reader","prepare_source")


def make_pdf(folder):
    pdf = folder/"example.pdf"
    image = Image.new("RGB",(630,400),"#e6eff7")
    draw = ImageDraw.Draw(image)
    draw.ellipse((120,100,260,240),fill="#087276")
    draw.ellipse((390,140,480,230),fill="#087276")
    draw.rectangle((450,340,580,350),fill="#142839")
    stream = io.BytesIO()
    image.save(stream,"PNG")
    stream.seek(0)
    source = ImageReader(stream)
    c = canvas.Canvas(str(pdf),pagesize=(600,640),invariant=True)
    c.setFont("Helvetica-Bold",19)
    c.drawString(32,592,"How to distinguish two kinds of evidence")
    c.setFont("Helvetica",11)
    c.drawString(32,560,"Figure 1 shows the six observations. Figure 2 is a diagram for layout testing.")
    c.setStrokeColorRGB(.11,.25,.36)
    c.setLineWidth(1.2)
    c.line(70,334,262,334)
    c.line(70,334,70,508)
    for i in range(3):
        c.line(66,334+i*80,70,334+i*80)
        c.drawRightString(60,330+i*80,str(2*i))
        c.drawCentredString(78+i*87,314,str(1+i))
    c.drawCentredString(158,294,"Time (h)")
    c.saveState()
    c.translate(38,415)
    c.rotate(90)
    c.drawCentredString(0,0,"Signal (mV)")
    c.restoreState()
    c.setFillColorRGB(.05,.38,.58)
    for x,y in ((78,365),(78,375),(165,420),(165,432),(252,452),(252,468)):
        c.circle(x,y,4,stroke=0,fill=1)
    c.setFillColorRGB(.12,.17,.22)
    c.drawImage(source,320,322,width=245,height=156)
    c.drawString(32,263,"Figure 1. Signal measured at three times.")
    c.drawString(320,263,"Fig. 2 | Diagram with a reference bar.")
    c.drawString(32,218,"Both panels are synthetic examples for testing.")
    c.drawString(320,218,"The bar has no assigned physical length.")
    c.showPage()
    c.drawImage(source,75,234,width=402,height=256)
    c.drawString(75,204,"Fig. S3. Rotation test.")
    c.showPage()
    c.drawImage(source,0,0,width=600,height=640)
    c.showPage()
    c.save()
    result = folder/"three-pages.pdf"
    with fitz.open(pdf) as doc:
        doc[1].set_rotation(90)
        doc.save(result)
    return result

class SourceToSlides(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name)
        cls.pdf = make_pdf(cls.root)
        cls.bundle = write_json(cls.root/"reader.json",PREP.prepare_source(cls.pdf))
        cls.preview = cls.root/"preview"
        cli(LOC, cls.root, "--pdf", cls.pdf, "--pages", "1,2-3", "--bundle", cls.bundle,
            "--output-dir",cls.preview)
        cls.index = read_json(cls.preview/"figure-index.json")
        cls.rows = cls.index["candidates"]
        cls.chosen = [{**row,"crop_confirmed":True,"caption":row["caption_excerpt"]} for row in cls.rows]
        cls.assets = cls.root/"assets"
        cli(EXTRACT,cls.root,"--pdf",cls.pdf,"--selections",write_json(cls.root/"select.json",cls.chosen),
            "--output-dir",cls.assets,"--dpi",160)
        cls.manifest = read_json(cls.assets/"figure-assets.json")

    def test_two_columns_two_types_and_no_prose_lookalikes(self):
        self.assertEqual([r["label"] for r in self.rows],["1","2","S3"])
        self.assertEqual(self.rows[0]["object_types"],["vector"])
        self.assertEqual(self.rows[1]["object_types"],["raster"])
        self.assertLess(self.rows[0]["rect"][2],self.rows[1]["rect"][0])
        self.assertTrue(all(len(row["reader_caption_anchors"])==1 for row in self.rows))
        self.assertEqual([r["role"] for r in read_json(self.bundle)["inventories"]["figures"][:2]],
                         ["cross_reference","cross_reference"])
        self.assertEqual(self.index["pages"][0]["candidate_count"],2)

    def test_axes_including_rotated_y_title_are_fully_inside(self):
        box = fitz.Rect(self.chosen[0]["rect"])
        with fitz.open(self.pdf) as doc:
            for expected in ("Signal","mV","Time","(h)"):
                caption_top = self.chosen[0]["caption_rect"][1]
                matches = [r for r in doc[0].search_for(expected) if r.y1 < caption_top]
                self.assertEqual(len(matches),1,expected)
                self.assertTrue(box.contains(matches[0]),expected)
                self.assertLess(box.y1,caption_top)
        self.assertEqual(self.manifest["assets"][0]["edge_check"]["possible_cuts"],0)

    def test_rotated_page_uses_displayed_orientation(self):
        asset = self.manifest["assets"][2]
        self.assertEqual(asset["page_rotation"],90)
        self.assertGreater(asset["height_px"],asset["width_px"])
        with Image.open(self.assets/asset["path"]) as image:
            # The rotated reference bar occupies the bottom-left of this image.
            # Raster spans y=234..490 with 5 pt margin. A 90 degree rotation
            # maps the center of its dark reference bar (y=345 of 400) to x.
            bar_x = (5 + 256*(1-345/400)) / (256+10)
            self.assertLess(sum(image.getpixel((int(image.width*bar_x),int(image.height*.80)))),260)
        self.assertEqual(asset["source_sha256"],hashlib.sha256(self.pdf.read_bytes()).hexdigest())

    def test_full_page_scan_is_not_a_confirmed_figure(self):
        page = self.index["pages"][2]
        self.assertTrue(page["large_background_or_scan"])
        self.assertTrue(page["manual_selection_required"])
        self.assertEqual(page["candidate_count"],0)
        self.assertTrue((self.preview/page["preview"]["path"]).is_file())

    def test_partial_raster_and_cut_word_are_reported(self):
        with fitz.open(self.pdf) as doc:
            a = LOC.crop_risks(doc[0],fitz.Rect(320,158,450,300))
            self.assertEqual(a["first_items"][0]["kind"],"partial_raster")
            rect = doc[0].search_for("Signal")[0]
            b = LOC.crop_risks(doc[0],fitz.Rect(rect.x0,rect.y0,rect.x1,(rect.y0+rect.y1)/2))
            self.assertEqual(b["first_items"][0]["kind"],"cut_word")

    def test_drafts_and_unrelated_source_are_rejected(self):
        with self.assertRaisesRegex(ValueError,"crop_confirmed"):
            EXTRACT.extract_assets(self.pdf,self.rows,self.root/"draft")
        choice = {**self.chosen[0],"source_sha256":"0"*64}
        with self.assertRaisesRegex(ValueError,"another PDF"):
            EXTRACT.extract_assets(self.pdf,[choice],self.root/"wrong")
        with self.assertRaisesRegex(ValueError,"same PDF"):
            LOC.inventory(self.root/"example.pdf",self.root/"another","1",self.bundle)
        with self.assertRaisesRegex(ValueError,"unique"):
            EXTRACT.extract_assets(self.pdf,[self.chosen[0],{**self.chosen[0],
                "figure_id":self.chosen[0]["figure_id"].lower()}],self.root/"case-collision")

    def test_subset_ranges_and_unknown_figures(self):
        self.assertEqual(LOC.page_numbers("5,4-6,1",9),[1,4,5,6])
        for scope in ["21-42","2-1","5,","x","0,1"]:
            with self.assertRaises(ValueError):
                LOC.page_numbers(scope,50)
        self.assertIsNotNone(LOC.CAPTION.match("图 3：透过率"))
        self.assertIsNotNone(LOC.CAPTION.match("Extended Data Fig. 2 | A caption"))
        self.assertIsNone(LOC.CAPTION.match("Refer to Fig. 2 for the procedure."))

    def test_pdf_to_native_presentation_keeps_traceable_crops(self):
        figures = [
            {"figure_id":row["figure_id"],"path":"assets/"+row["path"],"manifest":"assets/figure-assets.json",
             "caption":"Original figure, synthetic fixture.","source_anchor":row["source_anchor"]}
            for row in self.manifest["assets"][:2]]
        plan = {"project_id":"QA","source_id":"example","paper_type":"methods","audience":"同学",
                "duration_minutes":1,"terminology_ledger":{},"slides":[
                    {"slide_id":"S1","layout":"comparison","title":"Two kinds of evidence",
                     "claim":"Only the left panel has calibrated axes.",
                     "source_anchors":["Example"],"speaker_notes":"Source: synthetic example.",
                     "estimated_seconds":25,"figures":figures}]}
        path = write_json(self.root/"slides.json",plan)
        output = self.root/"talk.pptx"
        built = BUILD.build_presentation(path,output)
        with zipfile.ZipFile(output) as doc:
            images = {hashlib.sha256(doc.read(name)).hexdigest() for name in doc.namelist() if name.startswith("ppt/media/")}
        for row in built["figure_assets"]:
            self.assertEqual(row["binding"],"matched_pdf_crop")
            self.assertEqual(row["page"],1)
            self.assertEqual(row["source_sha256"],self.index["source_sha256"])
            self.assertIn(row["sha256"],images)
        figures[0]["source_anchor"] = "Wrong page 12"
        write_json(path,plan)
        with self.assertRaisesRegex(ValueError,"source_anchor"):
            BUILD.build_presentation(path,self.root/"bad.pptx")
