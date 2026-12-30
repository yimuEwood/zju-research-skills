from __future__ import annotations

import copy
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "skills/zju-literature-search/scripts/citation_neighborhood.py"
FIXTURE = ROOT / "evals/fixtures/citation-neighborhood/semantic-scholar.json"
A, B, C = "a" * 40, "b" * 40, "c" * 40


class CitationNeighborhoodTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location("citation_neighborhood_test", SCRIPT)
        cls.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.module)
        cls.fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))

    def run_snapshot(self, wrapper=None, **kwargs):
        if wrapper is None:
            return self.module.run(seeds=["10.5555/seed"], snapshot=FIXTURE, page_size=2, **kwargs)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "snapshot.json"
            path.write_text(json.dumps(wrapper), encoding="utf-8")
            return self.module.run(seeds=["10.5555/seed"], snapshot=path, page_size=2, **kwargs)

    def test_backward_and_forward_edges_share_citing_to_cited_orientation(self):
        result = self.run_snapshot()
        self.assertFalse(result["execution"]["partial"])
        self.assertEqual(result["failures"], [])
        self.assertEqual(len(result["records"]), 3)
        self.assertEqual([(edge["from_record_id"], edge["to_record_id"]) for edge in result["edges"]],
                         [("S2:" + A, "S2:" + B), ("S2:" + C, "S2:" + A)])
        self.assertIn("not reproduced", result["edges"][1]["contexts"][0])
        self.assertTrue(all(edge["relation"] == "cites" for edge in result["edges"]))
        self.assertTrue(all(len(edge["provenance"][0]["response_sha256"]) == 64 for edge in result["edges"]))

    def test_search_and_lookup_are_separate_from_graph_expansion(self):
        search = self.module.run(mode="search", query="interfacial charge transport", snapshot=FIXTURE, page_size=2)
        self.assertEqual(len(search["records"]), 2)
        self.assertEqual(search["edges"], [])
        self.assertEqual(search["coverage"][0]["count_basis"], "search_approximate")
        lookup = self.run_snapshot(mode="lookup")
        self.assertEqual(len(lookup["records"]), 1)
        self.assertEqual(lookup["execution"]["requests_succeeded"], 1)

    def test_replay_is_byte_stable_and_never_constructs_a_network_client(self):
        with patch.object(self.module._transport, "BoundedHttpClient", side_effect=AssertionError("network constructed")):
            first = self.run_snapshot()
            second = self.run_snapshot()
        self.assertEqual(json.dumps(first, sort_keys=True), json.dumps(second, sort_keys=True))

    def test_dedup_preserves_contexts_and_reports_unique_count(self):
        wrapper = copy.deepcopy(self.fixture)
        duplicate = copy.deepcopy(wrapper["requests"][1]["response"]["data"][0])
        duplicate["contexts"] = ["Additional citation context."]
        wrapper["requests"][1]["response"]["data"].append(duplicate)
        result = self.run_snapshot(wrapper, direction="backward")
        self.assertEqual(len(result["edges"]), 1)
        self.assertEqual(len(result["edges"][0]["contexts"]), 2)
        self.assertEqual(result["coverage"][0]["duplicate_rows"], 1)
        self.assertEqual(result["coverage"][0]["rows_retrieved"], 2)
        self.assertEqual(result["coverage"][0]["unique_records"], 1)

    def multi_seed_snapshot(self, earlier_neighbor):
        wrapper = copy.deepcopy(self.fixture)
        wrapper["requests"][0]["endpoint"] = self.module.BASE + "/" + A
        wrapper["requests"][1]["response"]["data"] = [{"citedPaper": earlier_neighbor}]
        wrapper["requests"].extend([
            {"endpoint": self.module.BASE + "/DOI:10.5555%2Fprior", "parameters": {"fields": self.module.FIELDS},
             "response": {"paperId": B, "title": "Synthetic prior method", "year": 2024,
                          "authors": [{"name": "Later Metadata Author"}], "abstract": "Detailed abstract.",
                          "externalIds": {"DOI": "10.5555/prior"}, "referenceCount": 0, "citationCount": 0}},
            {"endpoint": self.module.BASE + "/" + B + "/references",
             "parameters": {"fields": self.module.EDGE_FIELDS, "offset": 0, "limit": 2},
             "response": {"offset": 0, "data": []}},
        ])
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "multi-seed.json"
            path.write_text(json.dumps(wrapper), encoding="utf-8")
            return self.module.run(seeds=[A, "10.5555/prior"], snapshot=path, page_size=2, direction="backward")

    def test_later_seed_lookup_enriches_previously_seen_sparse_neighbor(self):
        result = self.multi_seed_snapshot({"paperId": B, "title": "Synthetic prior method"})
        record = next(item for item in result["records"] if item["semantic_scholar_id"] == B)
        self.assertEqual(record["doi"], "10.5555/prior")
        self.assertEqual(record["year"], 2024)
        self.assertEqual(record["authors"], ["Later Metadata Author"])
        self.assertEqual(record["abstract"], "Detailed abstract.")
        self.assertEqual(record["reference_count"], 0)
        self.assertEqual(record["cited_by_count"], 0)
        self.assertEqual(len(record["provenance"]), 2)
        self.assertEqual(record["metadata_conflicts"], [])
        self.assertEqual(result["execution"]["metadata_conflict_count"], 0)
        self.assertFalse(result["execution"]["partial"])

    def test_conflicting_multi_seed_metadata_keeps_both_values_and_field_sources(self):
        result = self.multi_seed_snapshot({"paperId": B, "title": "Earlier title", "year": 2023,
                                          "externalIds": {"DOI": "10.5555/old"}, "referenceCount": 2})
        record = next(item for item in result["records"] if item["semantic_scholar_id"] == B)
        conflicts = {item["field"]: item for item in record["metadata_conflicts"]}
        self.assertEqual(set(conflicts), {"title", "year", "doi", "reference_count"})
        self.assertEqual(conflicts["doi"]["retained_value"], "10.5555/old")
        self.assertEqual([item["value"] for item in conflicts["doi"]["observations"]], ["10.5555/old", "10.5555/prior"])
        self.assertEqual([item["value"] for item in conflicts["reference_count"]["observations"]], [2, 0])
        self.assertTrue(conflicts["doi"]["observations"][0]["provenance"][0]["endpoint"].endswith("/references"))
        self.assertTrue(conflicts["doi"]["observations"][1]["provenance"][0]["endpoint"].endswith("/DOI:10.5555%2Fprior"))
        self.assertEqual(record["authors"], ["Later Metadata Author"])
        self.assertEqual(result["execution"]["metadata_conflict_count"], 4)
        self.assertTrue(result["execution"]["partial"])
        self.assertEqual(result, self.multi_seed_snapshot({"paperId": B, "title": "Earlier title", "year": 2023,
                                                         "externalIds": {"DOI": "10.5555/old"}, "referenceCount": 2}))

    def test_next_offset_is_followed_without_guessing_from_page_size(self):
        wrapper = copy.deepcopy(self.fixture)
        wrapper["requests"][0]["response"]["referenceCount"] = 2
        wrapper["requests"][1]["response"]["next"] = 7
        later = copy.deepcopy(wrapper["requests"][1])
        later["parameters"]["offset"] = 7
        later["response"] = {"offset": 7, "data": [{"citedPaper": {"paperId": C, "title": "Second reference"}}]}
        wrapper["requests"].append(later)
        result = self.run_snapshot(wrapper, direction="backward", pages=2)
        self.assertFalse(result["execution"]["partial"])
        self.assertEqual(len(result["edges"]), 2)
        self.assertEqual(result["coverage"][0]["pages_retrieved"], 2)
        self.assertIsNone(result["coverage"][0]["next_offset"])

    def test_bounded_walk_exposes_resume_offset_and_never_claims_exhaustion(self):
        wrapper = copy.deepcopy(self.fixture)
        wrapper["requests"][1]["response"]["next"] = 1
        result = self.run_snapshot(wrapper, direction="backward")
        self.assertTrue(result["execution"]["partial"])
        self.assertEqual(result["coverage"][0]["status"], "bounded")
        self.assertEqual(result["coverage"][0]["next_offset"], 1)
        self.assertEqual(result["failures"], [])

    def test_null_neighbor_is_retained_as_unresolved_not_fabricated_as_paper(self):
        wrapper = copy.deepcopy(self.fixture)
        wrapper["requests"][1]["response"]["data"].append({"citedPaper": {"paperId": None, "title": "Unresolved reference"}})
        result = self.run_snapshot(wrapper, direction="backward")
        self.assertTrue(result["execution"]["partial"])
        self.assertEqual(len(result["unresolved_records"]), 1)
        self.assertEqual(result["coverage"][0]["status"], "unresolved_records")
        self.assertEqual(len(result["records"]), 2)

    def test_reported_total_disagreement_is_explicit_but_metadata_missing_is_not_zero(self):
        wrapper = copy.deepcopy(self.fixture)
        wrapper["requests"][0]["response"]["referenceCount"] = 10
        result = self.run_snapshot(wrapper, direction="backward")
        self.assertEqual(result["coverage"][0]["status"], "count_mismatch")
        self.assertTrue(result["execution"]["partial"])
        del wrapper["requests"][0]["response"]["referenceCount"]
        result = self.run_snapshot(wrapper, direction="backward")
        self.assertIsNone(result["coverage"][0]["reported_total"])
        self.assertEqual(result["coverage"][0]["status"], "exhausted")

    def test_failed_later_live_page_preserves_earlier_results_and_other_direction(self):
        calls = []
        def handler(request):
            calls.append(request)
            path = request.url.path
            if path.endswith("/references") and request.url.params["offset"] == "1":
                return httpx.Response(429, json={"message": "rate limited"})
            for item in self.fixture["requests"]:
                if httpx.URL(item["endpoint"]).path == path:
                    payload = copy.deepcopy(item["response"])
                    if path.endswith("/references"):
                        payload["next"] = 1
                    return httpx.Response(200, json=payload)
            return httpx.Response(404)
        with patch.object(os, "environ", {**os.environ, "ZJU_RESEARCH_LIVE_API": "1", "S2_API_KEY": "sentinel-secret"}):
            result = self.module.run(seeds=["10.5555/seed"], live=True, pages=2, page_size=2, transport=httpx.MockTransport(handler))
        self.assertEqual(len(result["edges"]), 2)
        self.assertTrue(result["execution"]["partial"])
        self.assertEqual(result["failures"][0]["code"], "http_status")
        self.assertTrue(result["failures"][0]["retryable"])
        self.assertEqual([row["status"] for row in result["coverage"]], ["failed", "exhausted"])
        self.assertTrue(all(request.headers["x-api-key"] == "sentinel-secret" for request in calls))
        self.assertNotIn("sentinel-secret", json.dumps(result))

    def test_malformed_page_is_atomic_and_http_200_error_is_not_empty_search(self):
        for malformed in ({"offset": 0, "data": [{"citedPaper": {"paperId": B}}, "bad"]},
                          {"offset": 0, "next": 0, "data": []}, {"error": "not indexed"}):
            wrapper = copy.deepcopy(self.fixture)
            wrapper["requests"][1]["response"] = malformed
            result = self.run_snapshot(wrapper, direction="backward")
            self.assertTrue(result["execution"]["partial"])
            self.assertEqual(result["edges"], [])
            self.assertEqual(result["coverage"][0]["rows_retrieved"], 0)

    def test_snapshot_request_identity_is_required(self):
        wrapper = copy.deepcopy(self.fixture)
        wrapper["requests"][1]["parameters"]["limit"] = 50
        result = self.run_snapshot(wrapper, direction="backward")
        self.assertEqual(result["failures"][0]["code"], "snapshot_request_missing_or_duplicate")

    def test_seed_identity_mismatch_does_not_expand_the_wrong_paper(self):
        wrapper = copy.deepcopy(self.fixture)
        wrapper["requests"][0]["response"]["externalIds"]["DOI"] = "10.5555/other"
        result = self.run_snapshot(wrapper)
        self.assertEqual(result["records"], [])
        self.assertEqual(result["coverage"], [])
        self.assertEqual(result["failures"][0]["code"], "seed_identity_mismatch")

    def test_doi_suffix_and_arxiv_revision_are_preserved_without_inventing_a_version(self):
        identifier = self.module.normalize_seed("10.1234/(example)")
        self.assertEqual(identifier, "DOI:10.1234/(example)")
        record = self.module.parse_paper({"paperId": A, "externalIds": {"DOI": "10.1234/(example)", "ArXiv": "2501.00001"}})
        self.module._check_seed_identity(identifier, record)
        self.module._check_seed_identity("ARXIV:2501.00001v2", record)
        self.assertEqual(record["doi"], "10.1234/(example)")
        self.assertEqual(record["arxiv_id"], "2501.00001")

    def test_doi_parentheses_survive_provider_to_normalizer_handoff(self):
        spec = importlib.util.spec_from_file_location("citation_handoff_normalizer", SCRIPT.with_name("normalize_records.py"))
        normalizer = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(normalizer)
        for value, expected in (("https://doi.org/10.1234/(Example)", "10.1234/(example)"),
                                ("10.1234/(Example)).", "10.1234/(example)"),
                                ("10.1234/ABC).", "10.1234/abc")):
            self.assertEqual(self.module._transport._doi(value), expected)
            self.assertEqual(normalizer.normalize_doi(value), expected)

    def test_seed_normalization_and_invalid_requests(self):
        self.assertEqual(self.module.normalize_seed("https://doi.org/10.5555/SEED"), "DOI:10.5555/seed")
        self.assertEqual(self.module.normalize_seed("pmid:1234"), "PMID:1234")
        for bad in ("paper title", "https://example.com/a", "PMID:abc", None):
            with self.assertRaises(self.module.ProviderError):
                self.module.normalize_seed(bad)
        for kwargs in ({"pages": 4}, {"page_size": True}, {"mode": "unknown"}):
            with self.assertRaises(self.module.ProviderError):
                self.module.run(seeds=["10.5555/seed"], snapshot=FIXTURE, **kwargs)
        with patch.object(os, "environ", {}), self.assertRaises(self.module.ProviderError):
            self.module.run(seeds=["10.5555/seed"], live=True)

    def test_recorded_live_roundtrip_and_seed_alias_do_not_repeat_graph_walk(self):
        def handler(request):
            path = request.url.path
            for item in self.fixture["requests"]:
                if httpx.URL(item["endpoint"]).path == path:
                    return httpx.Response(200, json=item["response"])
            if path.endswith("/" + A):
                return httpx.Response(200, json=self.fixture["requests"][0]["response"])
            return httpx.Response(404)
        with tempfile.TemporaryDirectory() as directory, patch.object(os, "environ", {**os.environ, "ZJU_RESEARCH_LIVE_API": "1"}):
            snapshot = Path(directory) / "new.json"
            live = self.module.run(seeds=["10.5555/seed", A], live=True, page_size=2,
                                   transport=httpx.MockTransport(handler), record_snapshot=snapshot)
            recorded = self.module.run(seeds=["10.5555/seed", A], snapshot=snapshot, page_size=2)
        self.assertEqual(live["records"], recorded["records"])
        self.assertEqual(live["edges"], recorded["edges"])
        self.assertEqual(len(live["coverage"]), 2)
        self.assertEqual(len(live["seeds"]), 2)

    def test_cli_works_from_unrelated_directory_with_utf8_output(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "引文图.json"
            result = subprocess.run([sys.executable, str(SCRIPT), "--seed", "10.5555/seed", "--snapshot", str(FIXTURE),
                                     "--page-size", "2", "--output", str(output)], cwd=directory, capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(len(json.loads(output.read_text(encoding="utf-8"))["edges"]), 2)


if __name__ == "__main__":
    unittest.main()
