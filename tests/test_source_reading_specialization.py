import copy
import hashlib
import tempfile
import unittest
from pathlib import Path

from reportlab.pdfgen.canvas import Canvas
from tests.specialization_support import cli, read_json, script, write_json

pack = script("fulltext-access", "assemble_source_pack")
access = script("fulltext-access", "classify_access")
reader = script("paper-reader", "build_reading_packet")
pdf = script("paper-reader", "prepare_source")
xml = script("paper-reader", "parse_jats")
audit = script("reference-audit", "audit_claim_support")


class SourceReading(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.article = self.root / "文献.xml"
        self.article.write_text("""<article><body><sec id="s1"><title>结果</title>
        <p id="p1">涂层的透过率为91.1%，见图2。</p><p id="p2">Café: no change after 24 h.</p>
        <fig id="f2"><label>Fig. 2</label><caption><p>Optical response</p></caption></fig>
        <table-wrap id="t1"><label>Table 1</label><table><tr><td>Film</td><td>91.1%</td></tr></table></table-wrap>
        <disp-formula id="q"><label>(1)</label><tex-math>y=mx</tex-math></disp-formula>
        </sec></body></article>""", encoding="utf-8")
        self.jats = xml.parse_jats(self.article)
        self.component = {"component_id": "main", "record_id": "P1", "role": "full_text",
                          "version": "VoR", "local_path": self.article.name}
        self.plan = {"record_id": "P1", "version_requested": "VoR", "components": [self.component]}

    def packet(self, requests, **kw):
        return reader.build_packet(self.jats, {"source_id": "P1", "requests": requests, **kw})

    def make_pdf(self):
        path = self.root / "two-column.pdf"
        page = Canvas(str(path), pagesize=(612, 792), invariant=1)
        page.drawString(60, 750, "2 Results")
        page.drawString(60, 700, "Sample A: transmittance was 91.1%.")
        page.drawString(320, 700, "Sample B: transmittance was 90.2%.")
        page.drawString(60, 500, "Fig. 2. Paired panels")
        page.drawString(60, 475, "Equation (1) is y = 2x.")
        page.showPage()
        page.rect(120, 130, 35, 35)
        page.showPage()
        page.save()
        return pdf.prepare_source(path)

    def test_url_isnt_the_source_and_doi_parentheses_survive(self):
        view = access.classify({"doi":"doi: 10.1234/X(6)).", "oa_url":"https://example.org/paper"})
        self.assertEqual(view["reader_handoff"]["record_id"], "doi:10.1234/x(6)")
        self.assertFalse(view["reader_handoff"]["ready"])
        self.component.pop("local_path")
        self.assertFalse(pack.assemble(self.plan, self.root)["reader_handoff"]["ready"])

    def test_component_version_identity_and_hash(self):
        for field, value in (("version", "preprint"), ("record_id", "P2"), ("sha256", "1"*64)):
            plan = copy.deepcopy(self.plan)
            plan["components"][0][field] = value
            self.assertFalse(pack.assemble(plan, self.root)["reader_handoff"]["ready"])
        self.plan["required_components"] = [{"role":"full_text"}, {"role":"supplement"}]
        self.plan["components"].append({**self.component,"role":"supplement","component_id":"S","version":"preprint"})
        self.assertEqual(pack.assemble(self.plan, self.root)["missing_components"], [{"role":"supplement"}])

    def test_missing_pdf_and_retraction_review(self):
        wrong = self.root/"paper.pdf"
        wrong.write_text("<html>login</html>", encoding="utf-8")
        self.component["local_path"] = wrong.name
        self.assertFalse(pack.assemble(self.plan, self.root)["reader_handoff"]["ready"])
        self.component["local_path"] = self.article.name
        self.plan["components"].append({**self.component,"component_id":"notice","role":"retraction"})
        assembled = pack.assemble(self.plan, self.root)
        self.assertFalse(assembled["reader_handoff"]["ready"])
        self.assertEqual(assembled["notice_review_pending"], ["notice"])

    def test_different_primary_files_need_selection(self):
        path = self.root/"copy.txt"
        path.write_text("Different version", encoding="utf-8")
        self.plan["components"].append({**self.component, "component_id":"other", "local_path":path.name})
        self.assertTrue(pack.assemble(self.plan, self.root)["primary_content_conflict"])
        self.plan["required_components"] = [{"role":"full_text","component_id":"main"}]
        self.assertTrue(pack.assemble(self.plan, self.root)["reader_handoff"]["ready"])

    def test_pdf_objects_section_and_empty_page(self):
        bundle = self.make_pdf()
        packet = reader.build_packet(bundle, {"requests":[
            {"request_id":"where","section":"Results"},
            {"request_id":"graph","object":{"kind":"figure","label":"2"}},
            {"request_id":"image","anchor":"[p. 2]","quotation":"not found"},
            {"request_id":"bad","anchor":"[p. 99]"}]})
        self.assertGreaterEqual(len(packet["requests"][0]["passage_anchors"]), 3)
        self.assertIn(packet["requests"][1]["passage_anchors"][0], packet["coverage"]["visual_review_pending"])
        self.assertEqual(packet["requests"][2]["status"], "needs_ocr")
        self.assertEqual(packet["requests"][2]["quotation_status"], "not_assessed")
        self.assertEqual(packet["requests"][3]["status"], "not_found")
        self.assertEqual(packet["coverage"]["ocr_required_pages"][0]["page_number"], 2)

    def test_chinese_section_and_caption_in_text(self):
        file = self.root/"稿件.md"
        file.write_text("## 结果\n样品透过率见图2，计算方法见公式（3）。", encoding="utf-8")
        bundle = pdf.prepare_source(file)
        self.assertEqual(bundle["inventories"]["figures"][0]["label"], "2")
        self.assertEqual(bundle["inventories"]["equations"][0]["label"], "3")
        packet = reader.build_packet(bundle, {"requests":[{"request_id":"one","section":"结果"}]})
        self.assertEqual(len(packet["passages"]), 2)
        self.assertIsNone(packet["passages"][0]["page_number"])

    def test_jats_query_object_and_equation(self):
        packet = self.packet([{"request_id":"a","query":"透过率"},
                              {"request_id":"b","object":{"kind":"table","label":"表1"}},
                              {"request_id":"c","object":{"kind":"equation","label":"1"}},
                              {"request_id":"d","object":{"kind":"figure","label":"图2"}}])
        self.assertEqual([p["kind"] for p in packet["passages"]], ["paragraph","table","equation","figure"])
        self.assertIn("Film | 91.1%", packet["passages"][1]["text"])
        self.assertIn("y=mx", packet["passages"][2]["text"])
        self.assertEqual(packet["coverage"]["unvisited_section_ids"], ["s1"])

    def test_whitespace_and_unicode_but_not_negation_or_numbers(self):
        anchor = self.jats["paragraphs"][1]["anchor"]
        options = ["Cafe\u0301:  no change\nafter 24 h.", "Café: change after 24 h.", "no change after 72 h."]
        packet = self.packet([{"request_id":str(i), "anchor":anchor, "quotation":q} for i,q in enumerate(options)])
        self.assertEqual([r["quotation_status"] for r in packet["requests"]], ["matched","not_matched","not_matched"])
        self.assertEqual(len(packet["passages"]), 1)

    def test_truncation_is_not_evidence_of_absence(self):
        query = [{"request_id":"a","query":"透过率","quotation":"透过率"}]
        packet = self.packet(query, max_chars=2)
        self.assertEqual(packet["requests"][0]["status"], "budget_limited")
        self.assertEqual(packet["requests"][0]["quotation_status"], "not_assessed")
        with self.assertRaises(ValueError):
            self.packet(query, source_sha256="a"*64)
        with self.assertRaises(ValueError):
            self.packet([{**query[0], "limit":-1}])

    def claims(self):
        packet = self.packet([{"request_id":"a","query":"透过率"}])
        fact = {"fact_id":"F1","source_id":"P1","source_sha256":packet["source_sha256"],
                "source_anchor":packet["passages"][0]["anchor"], "quotation":"透过率为91.1%",
                "key":"transmittance","value":91.1,"unit":"%"}
        atom = {"atom_id":"A1","key":"transmittance","value":91.1,"unit":"%","evidence_fact_ids":["F1"]}
        return {"reading_packets":[packet],"claims":[{"claim_id":"C1","atoms":[atom]}],"evidence_facts":[fact]}

    def test_claim_agreement_is_not_entailment(self):
        report = audit.audit(self.claims())
        self.assertTrue(report["valid"])
        self.assertEqual(report["fact_grounding"]["F1"], "quotation_located")
        self.assertEqual(report["scope"]["scientific_entailment"], "requires_context_review")
        self.assertEqual(report["scope"]["bibliographic_identity"], "not_assessed")

    def test_same_anchor_from_other_paper_or_wrong_value_is_unverified(self):
        for key, value in (("source_id","P2"), ("source_sha256","f"*64), ("quotation","透过率为91.2%")):
            payload = self.claims()
            payload["evidence_facts"][0][key] = value
            report = audit.audit(payload)
            self.assertFalse(report["valid"])
            self.assertEqual(report["claims"][0]["atoms"][0]["status"], "unverified")
        payload = self.claims()
        payload["reading_packets"][0]["passages"][0]["text"] += " 额外文本"
        self.assertFalse(audit.audit(payload)["valid"])

    def test_unit_case_matters(self):
        payload = self.claims()
        payload["claims"][0]["atoms"][0]["unit"] = "mW"
        payload["evidence_facts"][0]["unit"] = "MW"
        self.assertFalse(audit.audit(payload)["valid"])

    def test_file_chain_and_source_protection(self):
        source = write_json(self.root/"source.json", self.plan)
        dest = self.root/"pack.json"
        cli(pack, self.root, "--input", source, "--output", dest)
        handoff = read_json(dest)["reader_handoff"]
        bundle = self.root/"bundle.json"
        cli(xml, self.root, "--input", handoff["sources"][0]["path"], "--output", bundle)
        plan = write_json(self.root/"plan.json", {"source_id":handoff["record_id"],
                          "source_sha256":handoff["sources"][0]["source_sha256"],
                          "requests":[{"request_id":"a","query":"透过率"}]})
        packet = self.root/"packet.json"
        cli(reader, self.root, "--bundle", bundle, "--plan", plan, "--output", packet)
        payload = self.claims()
        payload.pop("reading_packets")
        claims = write_json(self.root/"claim.json", payload)
        report = self.root/"report.json"
        cli(audit, self.root, claims, "--packet", packet, "--output", report)
        self.assertTrue(read_json(report)["valid"])
        cli(pack, self.root, "--input", source, "--output", self.article, code=2)
        self.assertEqual(hashlib.sha256(self.article.read_bytes()).hexdigest(), self.jats["source"]["sha256"])
