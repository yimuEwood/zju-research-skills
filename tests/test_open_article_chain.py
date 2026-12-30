"""One article from lookup through the JATS reader, using in-memory HTTP fixtures."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import httpx
from tests.specialization_support import cli, read_json, script, write_json

ACCESS = script("fulltext-access", "fetch_open_fulltext")
READER = script("paper-reader", "parse_jats")
PACKET = script("paper-reader", "build_reading_packet")
DOI = "10.1234/sample(2)"
PMCID = "PMC1234"

ARTICLE = """<article xmlns="urn:test:jats"><front><article-meta>
<article-id pub-id-type="doi">10.1234/Sample(2)</article-id>
<article-id pub-id-type="pmid">123</article-id><article-id pub-id-type="pmc">1234</article-id>
<permissions><license>CC0</license></permissions></article-meta></front><body>
<sec id="r"><title>Results</title><p>One measurement.</p>
<fig id="f1"><label>Figure 1</label><caption><title>First.</title><p>Caption
<inline-formula id="eq"><inline-graphic href="eq.png"/></inline-formula> ends.</p></caption>
<graphic href="fig.png"/></fig></sec></body>
<back><ref-list><ref><article-id pub-id-type="doi">10.9999/unrelated</article-id></ref></ref-list></back>
</article>"""
OAI = ("""<OAI-PMH xmlns="http://www.openarchives.org/OAI/2.0/"><GetRecord><record>
<header><identifier>oai:pubmedcentral.nih.gov:1234</identifier></header><metadata>"""
       + ARTICLE + "</metadata></record></GetRecord></OAI-PMH>")


def lookup(entry=None):
    entry = entry or {"doi": DOI, "pmcid": PMCID, "pmid": "123", "source": "MED", "inEPMC": "Y"}
    return {"hitCount": 1, "resultList": {"result": [entry]}}


class OpenSourceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.package = self.root / "正文包"
        self.snapshot = self.root / "lookup.json"
        self.urls = []

    def fetch(self, *, body=OAI, provider="pmc-oai", records=None, **identifiers):
        def get(request):
            self.urls.append(request.url)
            if request.url.path.endswith("/search"):
                return httpx.Response(200, json=records or lookup())
            return httpx.Response(200, content=body.encode())

        with patch.object(os, "environ", {**os.environ, ACCESS.LIVE_ENV: "1"}):
            return ACCESS.fetch_open_fulltext(**identifiers, output_dir=self.package, live=True,
                                              transport=httpx.MockTransport(get), provider=provider,
                                              record_snapshot=self.snapshot)

    def test_lookup_retrieval_record_replay_and_reader_handoff(self):
        report = self.fetch(doi="https://doi.org/10.1234/Sample(2).")
        self.assertEqual(report["target"], {"doi": DOI, "pmid": "123", "pmcid": PMCID})
        self.assertEqual(len(self.urls), 2)
        self.assertEqual(self.urls[1].params["metadataPrefix"], "pmc")
        self.assertEqual(self.urls[1].params["verb"], "GetRecord")
        self.assertEqual(self.urls[1].params["identifier"], "oai:pubmedcentral.nih.gov:1234")
        replay = self.root / "复查"
        result = ACCESS.fetch_open_fulltext(pmid="123", output_dir=replay, snapshot=self.snapshot)
        self.assertEqual(result["artifact"], report["artifact"])
        bundle = READER.parse_jats(replay)
        self.assertEqual(bundle["source"]["target"], report["target"])
        self.assertEqual(bundle["coverage"]["image_only_formulas"], 1)
        self.assertEqual(bundle["coverage"]["paragraphs"], 1)
        self.assertNotIn("Caption", bundle["paragraphs"][0]["text"])
        figure = bundle["inventories"]["figures"][0]
        self.assertEqual(figure["graphic_hrefs"], ["fig.png"])
        self.assertEqual(figure["caption_formula_graphics"], ["eq.png"])
        self.assertEqual(figure["caption"], "First. Caption ⟦formula⟧ ends.")
        formula = bundle["inventories"]["formulas"][0]
        packet = PACKET.build_packet(bundle, {"requests": [
            {"request_id":"E", "anchor":formula["anchor"], "quotation":"x=1"},
            {"request_id":"F", "object":{"kind":"figure","label":"图1"}}]})
        self.assertEqual(packet["requests"][0]["status"], "needs_visual_review")
        self.assertEqual(packet["requests"][0]["quotation_status"], "not_assessed")
        self.assertEqual(packet["passages"][0]["graphic_hrefs"], ["eq.png"])

    def test_pmcid_queries_exactly_one_provider_and_replays_after_a_move(self):
        result = self.fetch(pmcid=PMCID)
        self.assertEqual(len(self.urls), 1)
        self.assertEqual(result["target"]["doi"], DOI)
        moved = self.root/"移动后"
        self.package.rename(moved)
        out = self.root/"reader.json"
        cli(READER, self.root, "--input", moved/"source-pack.json", "--output", out)
        self.assertEqual(read_json(out)["source"]["sha256"], result["artifact"]["sha256"])

    def test_one_search_hit_must_still_match(self):
        for wrong in [{"doi": "10.1234/other"}, {"pmid": "111"}, {"pmid":"098"}]:
            with self.subTest(wrong=wrong), self.assertRaises(ACCESS.FullTextError) as issue:
                self.fetch(**wrong)
            self.assertEqual(issue.exception.code, "identifier_mismatch")
        self.assertEqual(len(self.urls), 3)
        self.assertFalse(self.package.exists())

    def test_pmid_fallback_is_only_allowed_on_med_records(self):
        data = lookup({"source":"AGR", "id":"123", "pmcid":PMCID})
        with self.assertRaises(ACCESS.FullTextError):
            self.fetch(pmid="123", records=data)
        data["resultList"]["result"][0]["source"] = "MED"
        self.assertEqual(self.fetch(pmid="123", records=data)["target"]["pmcid"], PMCID)

    def test_articles_with_mismatching_ids_cannot_be_delivered(self):
        for body, code in [
            (OAI.replace("gov:1234", "gov:9999"), "identifier_mismatch"),
            (OAI.replace("Sample(2)", "Sample(3)"), "article_identifier_mismatch"),
            (OAI.replace(">1234<", ">5432<"), "article_identifier_mismatch"),
            (OAI.replace(">123<", ">987<"), "article_identifier_mismatch"),
            (OAI.replace("article-id", "custom-id"), "article_identifier_missing"),
            (OAI.replace("<header>", '<header status="deleted">'), "identifier_mismatch"),
            (OAI.replace(ARTICLE, ARTICLE * 2), "invalid_oai"),
            (OAI.replace(ARTICLE, "<article><front/></article>"), "bodyless_jats")
        ]:
            with self.subTest(code=code), self.assertRaises(ACCESS.FullTextError) as issue:
                self.fetch(doi=DOI, body=body)
            self.assertEqual(issue.exception.code, code)
        self.assertFalse(self.snapshot.exists())
        self.assertFalse(self.package.exists())

    def test_non_reusable_article_has_no_artifact(self):
        error = '<OAI-PMH xmlns="http://www.openarchives.org/OAI/2.0/"><error code="cannotDisseminateFormat"/></OAI-PMH>'
        with self.assertRaisesRegex(ACCESS.FullTextError, "cannotDisseminateFormat"):
            self.fetch(pmcid=PMCID, body=error)
        self.assertFalse(self.package.exists())

    def test_xml_identity_cannot_be_borrowed_from_citations(self):
        with self.assertRaises(ACCESS.FullTextError) as issue:
            self.fetch(pmcid=PMCID, provider="europepmc", body=ARTICLE.replace("article-meta", "other"))
        self.assertEqual(issue.exception.code, "article_identifier_missing")
        self.assertFalse(self.package.exists())

    def test_modified_files_and_cross_paper_snapshots(self):
        result = self.fetch(doi=DOI)
        xml = Path(result["reader_handoff"]["source_path"])
        xml.write_bytes(xml.read_bytes() + b"\n")
        with self.assertRaisesRegex(READER.JatsParseError, "does not match"):
            READER.parse_jats(self.package)
        with self.assertRaises(ACCESS.FullTextError):
            ACCESS.fetch_open_fulltext(doi="10.1234/different", output_dir=self.root/"bad", snapshot=self.snapshot)
        tampered = read_json(self.snapshot)
        tampered["jats_xml"] = tampered["jats_xml"].replace("measurement", "other")
        write_json(self.snapshot, tampered)
        with self.assertRaisesRegex(ACCESS.FullTextError, "content has changed"):
            ACCESS.fetch_open_fulltext(doi=DOI, output_dir=self.root/"bad", snapshot=self.snapshot)

    def test_reader_refuses_a_package_with_wrong_metadata_even_when_hash_is_correct(self):
        self.fetch(doi=DOI)
        path = self.package/"source-pack.json"
        contents = read_json(path)
        contents["target"]["pmid"] = "202"
        write_json(path, contents)
        with self.assertRaisesRegex(READER.JatsParseError, "metadata differ"):
            READER.parse_jats(path)

    def test_avoid_duplicate_formulas_and_keep_mathml_structure(self):
        path = self.root/"math.xml"
        path.write_text("""<article><body><p>A <inline-formula><alternatives>
            <tex-math>1/2</tex-math><math><mfrac><mn>1</mn><mn>2</mn></mfrac></math></alternatives>
            </inline-formula>; B <inline-formula><math><msup><mi>x</mi><mn>2</mn></msup></math></inline-formula>.
            </p><disp-formula><label>(1)</label>y=0</disp-formula></body></article>""", encoding="utf-8")
        result = READER.parse_jats(path)
        eq = result["inventories"]["formulas"]
        self.assertEqual([f["representation"] for f in eq], ["tex","mathml","plain_text"])
        self.assertIn("msup", eq[1]["mathml"])
        self.assertEqual(eq[2]["text"], "y=0")
        self.assertNotIn("1/212", result["paragraphs"][0]["text"])
        self.assertTrue(result["paragraphs"][0]["visual_review_required"])
