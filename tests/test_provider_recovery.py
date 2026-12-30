"""Transport failures, cross-database identity and bibliographic round trips."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx

from tests.specialization_support import cli, read_json, script, write_json

query = script("literature-search", "query_providers")
norm = script("literature-search", "normalize_records")
resolve = script("reference-audit", "resolve_reference")
DOI = "10.1234/test(42)"


def epage(uid="82", total=1, cursor=None):
    row = {"id": uid, "pmid": uid, "source": "MED", "doi": DOI, "title": "薄膜测量",
           "journalInfo": {"volume": "17", "issue": "3", "journal": {"title": "Measurements"}},
           "pageInfo": "145-159"}
    return {"hitCount": total, "nextCursorMark": cursor, "resultList": {"result": [row]}}


def snapshot(base, provider, term, *pages):
    return write_json(base / (provider + ".json"), {"provider": provider, "query": term, "responses": [
        {"page": n, "response": page} for n, page in enumerate(pages, 1)]})


class ProviderRecovery(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)

    def mock_live(self, providers, handler, term="measurement", pages=2):
        with patch.object(os, "environ", {"ZJU_RESEARCH_LIVE_API": "1", "ZJU_OPENALEX_API_KEY": "dummy-openalex"}):
            return query.search(term, providers, page_size=1, pages=pages, live=True,
                                transport=httpx.MockTransport(handler), record_snapshot_dir=self.base,
                                cache_dir=self.base / "cache")

    def test_retry_after_retains_first_page_and_partial_replay(self):
        def handler(req):
            self.assertEqual(req.headers["authorization"], "Bearer dummy-openalex")
            self.assertNotIn("dummy-openalex", str(req.url))
            self.assertEqual(req.url.params["per_page"], "1")
            if req.url.params["page"] == "1":
                return httpx.Response(200, json={"meta": {"count": 4}, "results": [
                    {"id": "W22", "display_name": "Sample", "biblio": {"first_page": "6", "last_page": "8"}}]})
            return httpx.Response(429, headers={"Retry-After": "52"})
        result = self.mock_live(["openalex"], handler)
        self.assertEqual(result["records"][0]["pages"], "6-8")
        self.assertEqual(result["failures"][0]["retry_after_seconds"], 52)
        self.assertEqual(result["execution"]["provider_progress"]["openalex"]["failed_page"], 2)
        replay = query.search("measurement", ["openalex"], pages=2, snapshot_dir=self.base)
        self.assertEqual(replay["records"], result["records"])
        self.assertEqual(replay["failures"][0]["code"], "snapshot_page_shortfall")
        for p in self.base.rglob("*.json"):
            self.assertNotIn("dummy-openalex", p.read_text(encoding="utf-8"))

    def test_europepmc_uses_working_cursor_and_core_journal(self):
        seen = []
        def handler(req):
            self.assertNotIn("authorization", req.headers)
            seen.append(req.url.params["cursorMark"])
            self.assertEqual(req.url.params["query"], "EXT_ID:82 AND SRC:MED")
            return httpx.Response(200, json=epage(str(81 + len(seen)), 2, "cursor+/="))
        result = self.mock_live(["europepmc"], handler, "PMID:82")
        self.assertEqual(seen, ["*", "cursor+/="])
        self.assertEqual(result["records"][0]["venue"], "Measurements")
        self.assertEqual(result["execution"]["provider_progress"]["europepmc"]["status"], "exhausted")
        replay = resolve.resolve_reference(pmid="82", providers=["europepmc"], snapshot_dir=self.base)
        self.assertEqual(replay["canonical"]["issue"], "3")

    def test_stalled_cursor_does_not_repeat_the_first_page(self):
        result = self.mock_live(["europepmc"], lambda req: httpx.Response(200, json=epage(total=4, cursor="*")))
        self.assertEqual(result["failures"][0]["code"], "cursor_stalled")
        self.assertEqual(len(result["records"]), 1)

    def test_repeated_page_is_not_coverage(self):
        one = epage(total=3)
        snapshot(self.base, "europepmc", "topic", one, one)
        result = query.search("topic", ["europepmc"], pages=2, snapshot_dir=self.base)
        self.assertEqual(result["failures"][0]["code"], "duplicate_page")
        self.assertEqual(result["execution"]["pages_parsed_by_provider"], {"europepmc": 1})

    def test_provider_errors_do_not_discard_healthy_sources(self):
        snapshot(self.base, "openalex", DOI, {"meta": {}, "results": [{"biblio": "bad"}]})
        snapshot(self.base, "europepmc", DOI, epage())
        (self.base / "crossref.json").write_text("broken", encoding="utf-8")
        result = query.search(DOI, ["openalex", "crossref", "europepmc"], snapshot_dir=self.base)
        self.assertEqual([e["code"] for e in result["failures"]], ["invalid_provider_payload", "invalid_snapshot"])
        self.assertEqual(result["records"][0]["pmid"], "82")

    def test_summary_internal_id_must_match_search(self):
        bad = {"esearch": {"esearchresult": {"idlist": ["23"]}},
               "esummary": {"result": {"uids": ["23"], "23": {"articleids": [{"idtype": "pubmed", "value": "99"}]}}}}
        with self.assertRaisesRegex(query.ProviderError, "different PMID"):
            query.parse_pubmed(bad)
        bad["esummary"]["result"]["uids"] = []
        with self.assertRaisesRegex(query.ProviderError, "different ESearch"):
            query.parse_pubmed(bad)

    def test_identifier_complement_tracks_primary_and_donor_sources(self):
        snapshot(self.base, "crossref", DOI, {"status": "ok", "message": {"items": [
            {"DOI": DOI, "title": ["薄膜测量"], "volume": 17, "article-number": "e141"}]}})
        snapshot(self.base, "europepmc", DOI, epage())
        result = resolve.resolve_reference(doi="https://doi.org/" + DOI + ").", providers=["europepmc", "crossref"],
                                           snapshot_dir=self.base)
        self.assertEqual(result["status"], "verified_two_source")
        self.assertEqual(result["canonical"]["pmid"], "82")
        self.assertEqual(result["canonical"]["article_number"], "e141")
        self.assertEqual(result["canonical_field_sources"]["pages"], "europepmc")
        self.assertEqual(result["canonical_field_sources"]["volume"], "crossref")

    def test_missing_provider_is_not_evidence_of_absence(self):
        result = resolve.resolve_reference(doi=DOI, snapshot_dir=self.base)
        self.assertEqual(result["status"], "search_incomplete")
        self.assertIsNone(result["canonical"])
        self.assertTrue(result["human_confirmation_required"])

    def test_legacy_number_only_pmid_snapshot(self):
        snapshot(self.base, "europepmc", "82", epage())
        result = resolve.resolve_reference(pmid="82", snapshot_dir=self.base, providers=["europepmc"])
        self.assertEqual(result["status"], "single_source_only")
        wrong = resolve.resolve_reference(pmid="83", snapshot_dir=self.base, providers=["europepmc"])
        self.assertEqual(wrong["status"], "search_incomplete")


class CrossSourceLibrary(unittest.TestCase):
    def test_one_identifier_and_a_bridge_are_order_independent(self):
        rows = [{"doi": DOI + ".", "provider": "cr", "source_id": "91"},
                {"pmid": "82", "pmcid": "PMCID: PMC92"},
                {"pmid": "PMID: 82", "doi": DOI}, {"pmcid": "PMC92", "citation_key": "chen"}]
        for order in (rows, rows[::-1]):
            merged, = norm.deduplicate(order)
            self.assertEqual(merged["identity_key"], "doi:" + DOI)
            self.assertEqual(merged["source_record_positions"], [1, 2, 3, 4])
            repeated, = norm.deduplicate([merged])
            self.assertEqual(repeated["citation_keys"], ["chen"])
            self.assertEqual(repeated["provider_ids"], ["cr:91"])

    def test_disputed_links_do_not_arbitrarily_assign_pmid(self):
        records = norm.deduplicate([{"doi": DOI, "pmid": "82"}, {"pmid": "82"},
                                    {"doi": "10.1234/b", "pmid": "82"}])
        self.assertEqual(len(records), 3)
        data, withheld = norm.ris_export(records)
        self.assertEqual(data, "")
        self.assertTrue(all("identifier_conflict: doi" in item["reasons"] for item in withheld))
        self.assertEqual(len(withheld), 3)

    def test_title_or_library_local_keys_are_not_work_identifiers(self):
        rows = norm.parse_bibtex("@article{x,title={A}}\n@article{x,title={B}}")
        rows += norm.parse_ris("TY  - JOUR\nID  - x\nTI  - C\nER  -\n" * 2)
        result = norm.deduplicate(rows)
        self.assertEqual(len(result), 4)
        self.assertTrue(all(row["identifier_missing"] for row in result))
        self.assertEqual(len(norm.ris_export(result)[1]), 4)

    def test_multiple_input_cli_round_trip_with_origins(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            bib = base / "样片.bib"
            bib.write_text("@article{chen, title={薄膜的雾度}, author={陈元 and Wang, Li}, year=2025,"
                           "pages={S13--S17}, number={4}, volume={6}, doi={" + DOI + "}}", encoding="utf-8")
            sources = write_json(base / "second.json", [{"doi": DOI, "pmid": "82", "pmcid": "PMC92"},
                                                      {"title": "No identifier"}])
            out = base / "merged.json"
            ris = base / "merged.ris"
            report = json.loads(cli(norm, base, "--input", bib, "--input", sources,
                                    "--output", out, "--ris-output", ris))
            self.assertEqual(report["ris_exported"], 1)
            self.assertEqual(len(report["withheld"]), 1)
            first = read_json(out)[0]
            self.assertEqual(first["import_origins"], ["1:样片.bib#1", "2:second.json#1"])
            copy, = norm.deduplicate(norm.read_records(ris))
            for key in ("title", "authors", "year", "volume", "issue", "pages", "doi", "pmid", "pmcid"):
                self.assertEqual(copy[key], first[key], key)
            self.assertIn("TY  - JOUR", ris.read_text(encoding="utf-8"))
            self.assertEqual(copy["authors"], ["陈元", "Wang, Li"])

    def test_output_cannot_replace_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            src = write_json(base / "initial.json", [{"doi": DOI}])
            cli(norm, base, "--input", src, "--output", src, code=2)
            self.assertEqual(read_json(src), [{"doi": DOI}])
