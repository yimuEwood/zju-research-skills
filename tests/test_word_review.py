"""Read tracked Word changes, table locators and explicit group changes."""
from pathlib import Path
import json
import tempfile
import unittest
from xml.sax.saxutils import escape
import zipfile

from tests.specialization_support import cli, read_json, script, write_json
from tests.test_revision_workflow import AFTER, BEFORE, tracker


READ = script("scientific-writing","manuscript_source")
DIFF = script("scientific-writing","compare_manuscripts")
STYLE = script("scientific-writing","diagnose_prose")
REPLY = script("review-response","reconcile_responses")


def fixture(target, body, comments=False):
    payload = ('<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
               'xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math">'
               f'<w:body>{body}</w:body></w:document>')
    with zipfile.ZipFile(target,"w") as archive:
        archive.writestr("word/document.xml", payload.encode())
        if comments:
            archive.writestr("word/comments.xml", "<comments>old review</comments>")
    return target


def tracked(before, after):
    return ('<w:p><w:del w:id="7"><w:r><w:delText>'+escape(before)+'</w:delText></w:r></w:del>'
            '<w:ins w:id="8"><w:r><w:t>'+escape(after)+'</w:t></w:r></w:ins></w:p>')


class WordReview(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.input = self.root/"修订稿.docx"
        self.output = self.root/"核对.json"

    def test_final_and_original_are_distinct_and_table_locator_is_physical(self):
        body = ('<w:p><w:r><w:t>Results</w:t></w:r></w:p><w:tbl><w:tr><w:tc>'
                '<w:p><w:r><w:t>效应</w:t></w:r></w:p></w:tc><w:tc>'
                +tracked("高0.9个百分点。","高0.9%。")+'</w:tc></w:tr></w:tbl>')
        path = fixture(self.input,body,True)
        expected_bytes = path.read_bytes()
        cli(DIFF,self.root,"--tracked",path,"--output",self.output)
        result = read_json(self.output)
        change, = result["changes"]
        self.assertEqual(change["before"]["locations"],["table[1].row[1].cell[2].paragraph[1]"])
        self.assertEqual(change["after"]["text"],"高0.9%。")
        self.assertEqual(change["review"][0]["removed"],["0.9pp"])
        self.assertEqual(result["inputs"]["before"]["view"],"original")
        self.assertEqual(result["inputs"]["after"]["view"],"final")
        self.assertTrue(any("批注" in s for s in result["inputs"]["after"]["warnings"]))
        self.assertEqual(expected_bytes,path.read_bytes())
        human = self.root/"changes.md"
        cli(DIFF,self.root,"--tracked",path,"--output",human)
        self.assertIn("数值或单位",human.read_text(encoding="utf-8"))

    def test_moved_text_cached_citations_exclusions_and_split_runs(self):
        body = ('<w:p><w:moveFrom><w:r><w:t>Old</w:t></w:r></w:moveFrom>'
                '<w:moveTo><w:r><w:t>New</w:t></w:r></w:moveTo></w:p>'
                '<w:p><w:r><w:instrText>ADDIN ... 9012</w:instrText><w:t>[6]</w:t></w:r>'
                '<w:hyperlink><w:r><w:t>may </w:t></w:r><w:r><w:t>potentially</w:t></w:r></w:hyperlink>'
                '<w:drawing><w:txbxContent><w:p><w:r><w:t>12.2</w:t></w:r></w:p></w:txbxContent></w:drawing>'
                '<m:oMath><m:r><m:t>90</m:t></m:r></m:oMath></w:p>')
        doc = fixture(self.input,body)
        self.assertEqual(READ.read_manuscript(doc,"original")[0],"Old\n[6]may potentially")
        text, anchors, info = READ.read_manuscript(doc)
        self.assertEqual(text,"New\n[6]may potentially")
        self.assertIn("paragraph[2]",anchors)
        self.assertEqual(len(info["warnings"]),3)
        cli(STYLE,self.root,"--input",doc,"--output",self.output)
        match, = read_json(self.output)["findings"]
        self.assertEqual(match["location"],"paragraph[2]")

    def test_tracker_can_use_the_two_views_of_one_file(self):
        fixture(self.input,tracked(BEFORE,AFTER))
        packet = write_json(self.root/"tracker.json",tracker())
        cli(REPLY,self.root,"--tracked",self.input,"--tracker",packet,"--output",self.output)
        check = read_json(self.output)["by_role"]["reviewer_1"][0]["actions"][0]["change"]
        self.assertTrue(check["matched"])
        self.assertEqual(check["revision"]["matches"][0]["locations"],["paragraph[1]"])

    def test_no_tracked_changes_cannot_prove_revision(self):
        fixture(self.input,"<w:p><w:r><w:t>Only one version</w:t></w:r></w:p>")
        cli(DIFF,self.root,"--tracked",self.input,"--output",self.output,code=2)
        self.assertFalse(self.output.exists())

    def test_invalid_container_and_empty_text_give_specific_errors(self):
        self.input.write_bytes(b"word")
        with self.assertRaisesRegex(ValueError,"unreadable DOCX"):
            READ.read_manuscript(self.input)
        fixture(self.input,"<w:p/>")
        with self.assertRaisesRegex(ValueError,"no readable"):
            READ.read_manuscript(self.input)


class RevisionCues(unittest.TestCase):
    def kinds(self, before, after, aliases=None):
        return {r["kind"]:r for r in DIFF.compare(before,after,aliases)["changes"][0]["review"]}

    def test_same_single_value_and_swapped_groups(self):
        result = self.kinds("试制组比对照组高 0.4 dB [6]。","对照组比试制组高 0.4 dB [6]。")
        self.assertEqual(result["groups_order"]["before"], ["试制组","对照组"])
        self.assertEqual(result["check_group_binding"]["values"],["0.4dB"])
        self.assertNotIn("quantities", result)
        self.assertNotIn("citations", result)

    def test_group_aliases_allow_translation_not_swapping(self):
        aliases = {"试制组":"pilot","标准组":"standard","Pilot":"pilot","Standard":"standard"}
        self.assertEqual(self.kinds("试制组：2.7 dB", "Pilot: 2.7 dB", aliases),{})
        with self.assertRaisesRegex(ValueError,"conflicting"):
            self.kinds("x","y",{"Pilot":"A","PILOT":"B"})
        self.assertIn("groups",self.kinds("标准组：2.7 dB", "Pilot: 2.7 dB",aliases))

    def test_reversing_scope_of_signals_can_preserve_signal_set(self):
        flags = self.kinds("A increased. B decreased.", "A decreased. B increased.")
        self.assertIn("signals_order",flags)
        self.assertIn("null",self.kinds("结果不高于 6。", "结果高于 6。")["signals"]["removed"])

    def test_probability_direction_with_no_spaces_and_unit_identity(self):
        result = self.kinds("P<0.05 and 4 GHz","P>0.05 and 4 MHz")
        self.assertEqual(result["quantities"]["removed"],["<0.05","4GHz"])
        self.assertEqual(result["quantities"]["added"],[">0.05","4MHz"])

    def test_error_bar_definition_and_registered_status_are_not_style(self):
        flags = self.kinds("Prespecified mean ± SD", "Post hoc median ± SEM")
        self.assertEqual(set(flags["signals"]["added"]),{"exploratory","median","error_se"})
        self.assertNotIn("groups",self.kinds("standard deviation","standard error"))

    def test_citation_change_appears_in_markdown(self):
        result = DIFF.compare("A [7].","A [5].")
        self.assertIn("引文：删去 [7]；加入 [5]", DIFF.review_notes(result))
