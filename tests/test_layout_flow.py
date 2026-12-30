"""Independent page layout fixtures, no third-party PDF bundled."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import fitz
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.utils import ImageReader
from PIL import Image

from tests.specialization_support import script

SOURCE = script("paper-reader", "prepare_source")
PACKET = script("paper-reader", "build_reading_packet")
LOCATE = script("paper2ppt", "locate_figures")


def paragraph(c, x, y, name, lines=6, repeats=1):
    c.setFont("Helvetica", 9)
    for i in range(lines):
        c.drawString(x, y-11*i, f"{name} line {i}: " + "Signal in this sample. "*repeats)


def heading(c, x, y, name):
    c.setFont("Helvetica-Bold", 11)
    c.drawString(x, y, name)


class LayoutReadingTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name)/"paper.pdf"
        self.pdf = Canvas(str(self.path), pagesize=(600, 740), invariant=1)

    def finish(self):
        self.pdf.showPage()
        self.pdf.save()
        return SOURCE.prepare_source(self.path)

    def section(self, source, name):
        rows = PACKET.build_packet(source, {"requests":[{"request_id":"Q","section":name}]})["passages"]
        return "\n".join(r["text"] for r in rows)

    def three_lanes(self):
        for i, x in enumerate([45,220,395], 1):
            y = (540,685,585)[i-1]
            heading(self.pdf,x,y, f"Rule {i}: Keep the baseline")
            paragraph(self.pdf,x,y-27,f"Arm {i}", (11,23,14)[i-1])
        heading(self.pdf,45,345,"References")
        for i,x in enumerate([45,220,395], 1):
            paragraph(self.pdf,x,315,f"Ref {i}")

    def test_three_columns_follow_local_headings_not_horizontal_lines(self):
        self.three_lanes()
        bundle = self.finish()
        self.assertEqual(bundle["pages"][0]["column_count_candidate"],3)
        self.assertEqual([s["heading"].split(":")[0] for s in bundle["detected_sections"]],
                         ["Rule 1","Rule 2","Rule 3","References"])
        for i in [1,2,3]:
            section = self.section(bundle,f"Rule {i}: Keep the baseline")
            self.assertIn(f"Arm {i} line 0",section)
            for j in {1,2,3}-{i}:
                self.assertNotIn(f"Arm {j}",section)

    def test_references_restart_across_lanes(self):
        self.three_lanes()
        source = self.finish()
        text = self.section(source,"References")
        self.assertNotIn("Arm ",text)
        for i in [1,2,3]:
            self.assertIn(f"Ref {i}",text)

    def test_two_columns_keep_original_ids_and_right_lane_continuation(self):
        heading(self.pdf,40,635,"Thin film response")
        paragraph(self.pdf,40,608,"Left",14,2)
        paragraph(self.pdf,315,642,"Right",12,2)
        heading(self.pdf,315,480,"Discussion")
        paragraph(self.pdf,315,440,"Outcome",6,2)
        source = self.finish()
        response = self.section(source,"Thin film response")
        self.assertLess(response.index("Left"),response.index("Right"))
        self.assertNotIn("Outcome",response)
        block = next(b for b in source["pages"][0]["layout_blocks"] if "Right line 4" in b["text"])
        queried = PACKET.build_packet(source,{"requests":[{"request_id":"a","anchor":block["anchor"]}]})
        self.assertIn("Right line 4",queried["passages"][0]["text"])
        self.assertEqual(queried["passages"][0]["section"],"Thin film response")

    def test_earlier_line_based_pdf_bundles_are_still_usable(self):
        original = {"source":{"sha256":"a"*64,"format":"pdf"},"bundle_type":"reader-source-bundle",
                    "pages":[{"page_number":1,"anchor":"[p. 1]","text":"Study\nResults\nAn observation."}],
                    "detected_sections":[{"section_id":"a","heading":"Results","anchor":"[p. 1, line 2]"}]}
        self.assertEqual(self.section(original,"Results"),"Results\nAn observation.")

    def test_short_running_header_and_small_type_are_retrievable_not_body(self):
        heading(self.pdf,40,675,"Results")
        paragraph(self.pdf,40,650,"Sample",10,2)
        self.pdf.setFont("Helvetica",6)
        self.pdf.drawString(40,420,"Small-print metadata only")
        bundle = self.finish()
        self.assertNotIn("Small-print",self.section(bundle,"Results"))
        packet = PACKET.build_packet(bundle,{"requests":[{"request_id":"b","query":"metadata"}]})
        self.assertIn("Small-print",packet["passages"][0]["text"])

    def test_page_border_does_not_swallow_mixed_vector_and_code_panel(self):
        c = self.pdf
        c.line(32,30,32,710)
        c.line(37,690,600,690)
        c.rect(40,540,222,145)
        c.setFont("Courier",9)
        c.drawString(350,645,"sample = [4, 5, 6]")
        c.drawString(45,512,"Fig. 1 | Mixed panel.")
        self.finish()
        with fitz.open(self.path) as doc:
            box,kinds,reason = LOCATE.candidate_rect(0,LOCATE.page_geometry(doc[0]))
            self.assertIn("vector",kinds)
            self.assertGreater(box.y0,50)
            self.assertGreater(box.x1,425)
            self.assertLess(box.y1,220)
            self.assertIn("top_float_check_labels_and_adjacent_columns",reason)

    def test_nearby_prose_above_a_raster_and_line_wrapped_cross_reference(self):
        c = self.pdf
        c.setFont("Helvetica",10)
        c.drawString(40,525,"Last line from a text column")
        c.drawImage(ImageReader(Image.new("RGB",(200,100),"white")),40,350,400,155)
        c.drawString(40,332,"Figure 4. Composite bitmap.")
        c.drawString(40,232,"The bounded observation appears in")
        c.drawString(40,220,"Figure 4.")
        result = self.finish()
        with fitz.open(self.path) as doc:
            geo = LOCATE.page_geometry(doc[0])
            self.assertEqual(len(geo[2]),1)
            box,_,_ = LOCATE.candidate_rect(0,geo)
            self.assertGreater(box.y0,223)
            self.assertEqual(LOCATE.crop_risks(doc[0],box)["possible_cuts"],0)
        self.assertEqual([m["role"] for m in result["inventories"]["figures"]],
                         ["caption_candidate","cross_reference"])
