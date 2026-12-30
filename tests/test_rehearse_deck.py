"""Use the actual OOXML presentation sequence, even after editing or hiding slides."""
from pathlib import Path
import tempfile
import unittest
from xml.etree import ElementTree as ET
import zipfile

from tests.specialization_support import ROOT, cli, read_json, script, write_json


TIMER = script("paper2ppt","rehearse_talk")
AUDIT = script("paper2ppt","audit_presentation")
BUILDER = script("paper2ppt","build_presentation")
STUDY = script("research-director","audit_study")
PLAN = ROOT/"examples/组会演示/deck-plan.json"


class RehearseDeck(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.original = self.root/"组会.pptx"
        self.deck = self.root/"修订.pptx"
        self.out = self.root/"试讲.json"
        self.plan = read_json(PLAN)
        BUILDER.build_presentation(PLAN, self.original)

    def revise(self, *changes):
        with zipfile.ZipFile(self.original) as source, zipfile.ZipFile(self.deck,"w") as target:
            for name in source.namelist():
                body = source.read(name)
                if "reverse" in changes and name == "ppt/presentation.xml":
                    doc = ET.fromstring(body)
                    ids = doc.find("p:sldIdLst", AUDIT.NS)
                    ids[:] = list(reversed(list(ids)))
                    body = ET.tostring(doc)
                if "hide" in changes and name == "ppt/slides/slide2.xml":
                    doc = ET.fromstring(body)
                    doc.set("show","0")
                    body = ET.tostring(doc)
                if "mislink" in changes and name == "ppt/slides/_rels/slide2.xml.rels":
                    body = body.replace(b"notesSlide2.xml", b"nonexistent.xml")
                if "rename" in changes:
                    if name == "ppt/notesSlides/notesSlide2.xml":
                        name = "ppt/notesSlides/notesSlide70.xml"
                    elif name == "ppt/slides/_rels/slide2.xml.rels":
                        body = body.replace(b"notesSlide2.xml", b"notesSlide70.xml")
                if "broken" in changes and name == "ppt/_rels/presentation.xml.rels":
                    body = body.replace(b"slides/slide1.xml",b"slides/missing.xml")
                if "figure" in changes and name == "ppt/notesSlides/notesSlide1.xml":
                    body = body.replace(b"[Sources]",b"[Figure F1] LABEL | p. 2\n[Sources]")
                if "fields" in changes and name == "ppt/notesSlides/notesSlide3.xml":
                    body = body.replace(b'type="body"', b'type="sldNum"')
                target.writestr(name,body)

    def test_reordered_presentation_and_renamed_notes(self):
        self.revise("reverse","rename")
        data = TIMER.from_deck(self.deck, 3, discussion=30)
        self.assertEqual([s["title"] for s in data["slides"]], [s["title"] for s in self.plan["slides"][::-1]])
        self.assertIn("notesSlide70", data["slides"][1]["notes_part"])
        self.assertEqual(data["slides"][1]["speaker_notes"],self.plan["slides"][1]["speaker_notes"])
        self.assertEqual(data["slides"][-1]["end"],150)
        self.assertTrue(AUDIT.audit_presentation(self.deck)["valid"])
        self.assertEqual(STUDY.slide_values(self.deck)["slide[1].title"],self.plan["slides"][-1]["title"])
        original = self.original.read_bytes()
        cli(TIMER,self.root,"--pptx",self.deck,"--minutes",3,"--discussion",30,"--output",self.out)
        self.assertEqual(read_json(self.out), data)
        self.assertEqual(original,self.original.read_bytes())

    def test_hidden_page_is_skipped_and_ids_still_identify_the_source(self):
        self.revise("hide")
        data = TIMER.from_deck(self.deck,2)
        self.assertEqual([r["slide_id"] for r in data["slides"]],["p1","p3"])
        self.assertEqual(data["excluded_hidden"],["p2"])
        self.assertIn("隐藏页：p2",TIMER.as_text(data))
        self.assertTrue(STUDY.slide_values(self.deck)["slide[2].hidden"])
        self.assertEqual(AUDIT.audit_presentation(self.deck)["hidden_slides"],[2])
        self.assertEqual(len(TIMER.from_deck(self.deck,2,include_hidden=True)["slides"]),3)
        with self.assertRaises(ValueError):
            TIMER.timed_walk(data, {"p2":12},120)

    def test_empty_or_unlinked_notes_are_unknown_not_zero(self):
        self.revise("mislink","fields")
        data = TIMER.from_deck(self.deck, 4)
        self.assertEqual(data["missing_notes"],["p2","p3"])
        self.assertIsNone(data["estimated_slack_seconds"])
        self.assertIn("暂不判断", TIMER.as_text(data))
        self.assertEqual(AUDIT.audit_presentation(self.deck)["notes_count"], 1)
        TIMER.timed_walk(data, {"p2":35}, 240)
        self.assertIsNone(data["rehearsal"]["seconds"])
        self.assertFalse(data["speech_model"]["actual_rehearsal"])

    def test_captions_sources_and_result_metadata_are_not_spoken(self):
        self.revise("figure")
        old = TIMER.from_deck(self.original,3)
        new = TIMER.from_deck(self.deck,3)
        self.assertEqual(old["estimated_slack_seconds"], new["estimated_slack_seconds"])
        self.assertTrue(new["slides"][0]["sources"])
        self.assertNotIn("[Sources]", new["slides"][0]["speaker_notes"])
        self.assertNotIn("LABEL", new["slides"][0]["speaker_notes"])
        self.assertIn("图注（不计时）",TIMER.as_text(new))

    def test_broken_presentation_sequence_is_not_replaced_by_filenames(self):
        self.revise("broken")
        with self.assertRaisesRegex(ValueError, "slide reference"):
            TIMER.from_deck(self.deck,3)
        cli(TIMER,self.root,"--pptx",self.deck,"--minutes",3,"--output",self.out,code=2)
        self.assertFalse(self.out.exists())

    def test_full_rehearsal_reports_clock_and_preserves_discussion(self):
        data = TIMER.timing(self.plan)
        TIMER.timed_walk(data, {"S01":36,"S02":85,"S03":49},180)
        self.assertEqual(data["slides"][2]["walk_start"],121)
        self.assertEqual(data["slides"][1]["cut_seconds"],25)
        self.assertEqual(data["rehearsal"]["slack_seconds"],-20)
        self.assertIn("超出 20 秒", TIMER.as_text(data))
        self.assertTrue(data["speech_model"]["actual_rehearsal"])
        self.assertEqual(data["rehearsal"]["overlong_slides"],["S01","S02"])

    def test_partial_rehearsal_is_explicit_and_never_a_recording_claim(self):
        observed = write_json(self.root/"times.json",{"p2":42.5})
        cli(TIMER,self.root,"--pptx",self.original,"--minutes",2,"--discussion",12,
            "--times",observed,"--output",self.out)
        data = read_json(self.out)
        self.assertFalse(data["speech_model"]["actual_rehearsal"])
        self.assertEqual(data["rehearsal"]["coverage"], "partial")
        self.assertEqual([r["timing_source"] for r in data["slides"]],["estimated","measured","estimated"])
        self.assertEqual(data["slides"][1]["observed_seconds"],42.5)
        self.assertIn("已计时 1 页", TIMER.as_text(data))

    def test_invalid_budget_or_rehearsal_is_not_interpreted_as_seconds(self):
        for minutes, reserve in ((None,0),(1,-2),(2,120),(2,float("inf"))):
            with self.assertRaises(ValueError):
                TIMER.from_deck(self.original,minutes,reserve)
        data = TIMER.from_deck(self.original, 3)
        for value in ({}, {"S01":2},{"p1":0},{"p1":True},{"p3":float("nan")},{"p3":"1:10"}):
            with self.assertRaises(ValueError):
                TIMER.timed_walk(data,value,180)
        cli(TIMER,self.root,"--pptx",self.original,"--output",self.out,code=2)
        self.assertFalse(self.out.exists())


if __name__ == "__main__":
    unittest.main()
