"""Numbered retrieval, false captions, and matrix plots. Synthetic layouts only."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import fitz
from reportlab.pdfgen.canvas import Canvas
from tests.specialization_support import script

READER = script("paper-reader", "build_reading_packet")
PREP = script("paper-reader", "prepare_source")
LOCATE = script("paper2ppt", "locate_figures")
PAPER = script("research-director", "run_paper")


def search(query, *texts):
    units = [{"kind": "block", "text": text} for text in texts]
    hits, _ = READER._search(units, query, 100)
    return [hit["text"] for hit in hits]


class NumberedPaperObjects(unittest.TestCase):
    def test_no_partial_identifier_match(self):
        self.assertEqual(search("Table 1", "One 1 here", "Table 10", "Table 1a", "Table 1.2",
                                "Table 1-2", "table 1. Scatter", "table 11", "Stable 1"),
                         ["table 1. Scatter"])

    def test_caption_before_body_across_languages(self):
        self.assertEqual(search("图 2", "See figure 2.", "图2表示一个条件。", "Fig. 2 | Data.",
                                "Another panel 2.", "Fig. 2b. Example."),
                         ["Fig. 2 | Data.", "图2表示一个条件。", "See figure 2."])

    def test_appendix_prefix_is_significant(self):
        texts = ("Fig. A.1: Full", "图A.12 测试", "Fig. 1: short", "Fig. A1: other")
        self.assertEqual(search("Figure A.1", *texts), [texts[0]])
        self.assertEqual(search("图1", *texts), [texts[2]])
        self.assertEqual(search("Fig. A1", *texts), [texts[3]])
        self.assertEqual(search("图2", *texts), [])

    def test_matched_equation_and_algorithm_labels(self):
        self.assertEqual(search("公式（3）", "Eq. (30)", "Equation 3", "Eq. (3)", "图3"),
                         ["Equation 3", "Eq. (3)"])
        self.assertEqual(search("Algorithm 1", "算法 10", "第 1 步", "算法1：开始"), ["算法1：开始"])

    def test_bare_display_tag_is_not_a_citation(self):
        self.assertEqual(search("Eq. (3)", "Our trial (3)", "α + β (3)", "y = mx (30)",
                                "Further detail from a related study with n = 20 (3)"), ["α + β (3)"])
        units = [{"kind":"block", "text":"y = mx\n(3)", "visual_review_required":False}]
        hits, _ = READER._search(units,"公式 3",3)
        self.assertTrue(hits[0]["visual_review_required"])
        self.assertFalse(units[0]["visual_review_required"])

    def test_jats_separate_label_does_not_manufacture_a_quote(self):
        bundle = {"source":{"sha256":"b"*64}, "bundle_type":"jats-reader-bundle",
                  "inventories":{"figures":[{"anchor":"#f2","label":"Fig. 2","caption":"Thin films"}]}}
        request = {"request_id":"s","query":"图2","quotation":"图2"}
        output = READER.build_packet(bundle, {"requests":[request]})
        self.assertEqual(output["requests"][0]["passage_anchors"], ["#f2"])
        self.assertNotEqual(output["requests"][0]["quotation_status"], "matched")
        self.assertEqual(output["passages"][0]["text"], "Thin films")

    def test_partial_keywords_remain_available(self):
        self.assertEqual(search("conclusion","6. Conclusions"),["6. Conclusions"])
        self.assertEqual(search("optical response", "Response", "Optical response", "irrelevant"),
                         ["Optical response","Response"])

    def test_layout_and_slide_readers_agree_on_prose(self):
        with TemporaryDirectory() as tmp:
            src = Path(tmp)/"test.pdf"
            c = Canvas(str(src), invariant=1)
            for i,text in enumerate(["Figure 5 compares the two papers.", "Fig. 5 further illustrates a difference.",
                                    "Figure A.1: Comparing observations.", "Table 2).", "Table A.2: Results"]):
                c.drawString(50,700-40*i,text)
            c.save()
            doc = PREP.prepare_source(src)
            captions = lambda kind: [m["label"] for m in doc["inventories"][kind] if m["role"] == "caption_candidate"]
            self.assertEqual(captions("figures"), ["A.1"])
            self.assertEqual(captions("tables"), ["A.2"])
            with fitz.open(src) as pdf:
                self.assertEqual([r[1] for r in LOCATE.page_geometry(pdf[0])[2]], ["A.1"])
            with PAPER.modules():
                result = PAPER.searchable(doc, PAPER.blocks_of(doc), ["图 A.1"])[0]
            self.assertEqual(result["candidates"], 1)
            self.assertTrue(result["matches"][0]["numbered_locator"])
            self.assertFalse(result["matches"][0]["exact_phrase"])

    def test_display_equations_not_sections_or_new_columns(self):
        def block(x, y, text, font="CMR10"):
            return {"type":"text", "bbox":[x,y,x+182,y+30], "text":text,
                    "styles":[{"size":10,"font":font,"flags":0}]}
        body = "A compact paragraph with words and numbers\nin a real column of text."
        raw = [block(55,130,"3. Results"),block(55,180,body),block(315,75,"3.1. Right lane"),
               block(315,180,body),block(350,240,"1\nlog(u)dudx"),
               block(350,300,"E(v) = x − y + sin(u) + log(x) +\n a + b + c + d + e + f + g + h + i")]
        pages=PREP._decorate_pages([{"page_number":1, "layout_blocks":raw, "width_points":600}])
        titles = PREP._layout_sections(pages)
        self.assertEqual(pages[0]["column_count_candidate"],2)
        self.assertEqual([s["heading"] for s in titles],["3. Results","3.1. Right lane"])
        self.assertTrue(titles[0]["anchor"].endswith("block-0001]"))

    def test_horizontal_table_cells_are_not_section_titles(self):
        raw = [{"type":"text","bbox":[20,100,515,110],"text":"Method\nMean\nError",
                "styles":[{"size":10,"flags":0,"font":"Helvetica"}]},
               {"type":"text","bbox":[20,140,200,150],"text":"B.2. Additional checks",
                "styles":[{"size":10,"flags":16,"font":"Helvetica-Bold"}]}]
        pages=PREP._decorate_pages([{"page_number":1,"layout_blocks":raw,"width_points":600}])
        self.assertEqual([s["heading"] for s in PREP._layout_sections(pages)],["B.2. Additional checks"])

    def grid(self):
        panels=[(fitz.Rect(x,y,x+90,y+30),"vector") for x in (50,150) for y in (120,175,230)]
        lines=[(fitz.Rect(261,213,490,227),"Adjacent text"),
               (fitz.Rect(47,266,221,272),"(e) sample      (f) another sample")]
        return fitz.Rect(0,0,600,800),lines,[(fitz.Rect(43,278,236,290),"1","Figure 1: Panels")],panels,[],[]

    def test_three_by_two_panels_not_adjacent_column(self):
        geo = self.grid()
        box,kinds,review = LOCATE.candidate_rect(0,geo)
        self.assertTrue(all(box.contains(shape) for shape,_ in geo[3]))
        self.assertEqual(len(kinds),6)
        self.assertFalse(box.intersects(geo[1][0][0]))
        self.assertIn("stacked_grid_check_all_rows",review)

    def test_grid_does_not_cross_caption_or_missing_panel(self):
        geo=self.grid()
        geo[2].append((fitz.Rect(41,153,240,166),"2","Figure 2: Above"))
        box,_,_ = LOCATE.candidate_rect(0,geo)
        self.assertGreater(box.y0,150)
        geo=self.grid()
        geo[3].pop(1)
        box,_,_ = LOCATE.candidate_rect(0,geo)
        self.assertGreater(box.y0,202)
