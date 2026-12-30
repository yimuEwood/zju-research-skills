"""Smoke and counterexample tests for the specialist tasks in round four."""
from __future__ import annotations

import copy
import json
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import httpx

from tests.specialization_support import ROOT, cli, read_json, script, write_json


CHEM = script("chemistry-databases", "lookup_pubchem")
VERIFY_CHEM = script("chemistry-databases", "validate_chemistry_records")
DISCLOSURE = script("paper-to-patent", "compare_disclosures")
PACK = script("data-availability", "package_inventory")
TRACE = script("research-integrity", "trace_changes")
ETHANOL = ROOT / "examples/pubchem/ethanol.json"
KEY = "LFQSCWFLJHTTHZ-UHFFFAOYSA-N"


def examples(skill, file):
    source = (ROOT / "skills" / ("zju-" + skill) / "references" / (file + ".md")).read_text(encoding="utf-8")
    return [json.loads(s) for s in re.findall(r"```json\n(.*?)\n```", source, re.S)]


class ChemicalLookup(unittest.TestCase):
    def setUp(self):
        self.snapshot = read_json(ETHANOL)

    def test_replay_saved_ethanol_record_and_measurement_origin(self):
        result = CHEM.normalize(self.snapshot, expected_key=KEY)
        self.assertEqual(result["identifier_consistency"], "match")
        self.assertEqual(result["matching_cids"], [702])
        self.assertEqual(result["entities"][0]["identity_status"], "provisional")
        self.assertEqual(result["records"][0]["evidence_type"], "computed")
        self.assertEqual(result["records"][0]["unit"], "g/mol")
        self.assertTrue(VERIFY_CHEM.validate(result)["valid"])

    def test_a_name_alone_does_not_resolve_a_sample(self):
        self.assertEqual(CHEM.normalize(self.snapshot)["identifier_consistency"], "not_verified")
        with self.assertRaisesRegex(ValueError, "differs"):
            CHEM.normalize(self.snapshot, {"namespace":"cid","term":"702"})

    def test_truncation_is_not_a_conflict(self):
        other = "X" + KEY[1:]
        self.assertEqual(CHEM.normalize(self.snapshot, expected_key=other)["identifier_consistency"], "conflict")
        self.snapshot["candidate_cids"].append(12345)
        result = CHEM.normalize(self.snapshot, expected_key=other)
        self.assertEqual(result["identifier_consistency"], "not_verified")
        self.assertEqual(result["lookup_status"], "partial")
        self.assertEqual(result["entities"][0]["identity_status"], "ambiguous")

    def test_different_stereo_and_components_are_flagged(self):
        self.snapshot["properties"][0].update(CovalentUnitCount=2, Charge=-1, UndefinedAtomStereoCount=1, IsotopeAtomCount=1)
        flags = CHEM.normalize(self.snapshot)["entities"][0]["review_flags"]
        self.assertIn("undefined_atomic_stereo", flags)
        self.assertIn("multiple_components_check_salt_or_solvate", flags)
        self.assertIn("isotopic_label", flags)
        self.assertIn("nonzero_net_charge", flags)

    def test_invalid_or_mismatched_cids_are_not_cross_assigned(self):
        self.snapshot["properties"][0]["CID"] = 0
        with self.assertRaises(ValueError):
            CHEM.normalize(self.snapshot)
        for arg in [("cid", "702,703"), ("name", "../test"), ("inchikey", KEY[:14])]:
            with self.assertRaises(ValueError):
                CHEM.query(*arg)

    def test_get_by_name_and_cid_are_different_requests(self):
        requests = []

        def handle(request):
            requests.append(request)
            if request.url.path.endswith("/cids/JSON"):
                return httpx.Response(200, json={"IdentifierList":{"CID":[702]}})
            return httpx.Response(200, json={"PropertyTable":{"Properties":self.snapshot["properties"]}})

        with patch.object(CHEM.time, "sleep"), httpx.Client(transport=httpx.MockTransport(handle)) as client:
            capture = CHEM.retrieve(CHEM.query("name", "ethyl alcohol"), client)
        self.assertEqual(requests[0].url.params["name_type"], "complete")
        self.assertEqual(requests[0].url.host, "pubchem.ncbi.nlm.nih.gov")
        self.assertIn("cid/702/property/", requests[1].url.path)
        self.assertEqual(CHEM.normalize(capture)["entities"][0]["inchi_key"], KEY)

    def test_empty_result_not_confused_with_server_failure(self):
        with httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(
                404, json={"Fault":{"Code":"PUGREST.NotFound"}}))) as client:
            out = CHEM.retrieve(CHEM.query("name", "missing"), client)
            self.assertEqual(CHEM.normalize(out)["lookup_status"], "no_match")
        with httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(503))) as client:
            with self.assertRaises(httpx.HTTPStatusError):
                CHEM.retrieve(CHEM.query("name", "ethanol"), client)

    def test_replay_cli(self):
        with tempfile.TemporaryDirectory() as folder:
            dest = Path(folder) / "out.json"
            cli(CHEM, folder, "--replay", ETHANOL, "--output", dest, "--expect-key", KEY)
            self.assertEqual(read_json(dest)["matching_cids"], [702])


class DisclosureMapping(unittest.TestCase):
    def setUp(self):
        self.claims, self.sources = examples("paper-to-patent", "disclosure-comparison")

    def test_mappings_cannot_be_pooled_across_documents(self):
        result = DISCLOSURE.compare(self.claims, self.sources)
        self.assertEqual(result["single_record_review_queue"], [{"claim_id":"C1", "record_id":"A"}])
        row = result["comparisons"][-1]
        self.assertEqual(row["claim_id"], "C2")
        self.assertEqual(row["required_feature_ids"], ["F1", "F2"])
        self.assertEqual(row["not_mapped"], ["F1"])

    def test_undated_and_same_day_do_not_count_as_prior_location(self):
        row = self.sources["candidate_records"][0]
        row["publication_date"] = self.sources["critical_date"]
        self.assertEqual(DISCLOSURE.compare(self.claims, self.sources)["single_record_review_queue"], [])
        row.update(publication_date=None, declared_lane="date_unresolved")
        self.assertEqual(DISCLOSURE.compare(self.claims, self.sources)["single_record_review_queue"], [])

    def test_declared_match_without_exact_location(self):
        row = self.sources["candidate_records"][0]
        row["feature_evidence"] = {}
        result = DISCLOSURE.compare(self.claims, self.sources)
        self.assertEqual(result["comparisons"][0]["unlocated_matches"], ["F1"])
        row["matched_feature_ids"] = ["F-UNKNOWN"]
        with self.assertRaises(ValueError):
            DISCLOSURE.compare(self.claims, self.sources)

    def test_duplicate_grandparent_feature_is_not_new(self):
        self.claims["claims"].append({"claim_id":"C3", "role":"dependent",
                                      "parent_claim_ids":["C2"], "feature_ids":["F1"]})
        with self.assertRaisesRegex(ValueError, "limiting feature"):
            DISCLOSURE.compare(self.claims, self.sources)


class DataPackage(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name)
        self.inventory = self.base / "inventory.json"
        self.output = self.base / "review.zip"
        self.data = self.base / "data.csv"
        self.data.write_text("film,angle\nF1,78\nF2,NA\n", encoding="utf-8")
        self.payload, = examples("data-availability", "local-archive")
        self.record = self.payload["artifacts"][0]

    def build(self):
        return PACK.package(write_json(self.inventory, self.payload), self.output)

    def test_reopen_byte_stable_subset_and_dictionary(self):
        self.payload["artifacts"].append({**self.record, "artifact_id": "D2", "access_route": "controlled_access",
                                          "current_location": "private.csv"})
        first = self.build()
        self.assertFalse(first["uploaded"])
        self.assertFalse(first["identifier_and_license_checks_passed"])
        self.assertEqual(first["artifact_count"], 1)
        second = PACK.package(self.inventory, self.base / "copy.zip")
        self.assertEqual(first["archive_sha256"], second["archive_sha256"])
        with zipfile.ZipFile(self.output) as z:
            self.assertEqual(set(z.namelist()), {"files/data.csv", "MANIFEST.json", "data-dictionary.csv", "README.md"})
            self.assertIn("接触角,°,NA", z.read("data-dictionary.csv").decode("utf-8-sig"))
            self.assertNotIn("private.csv", z.read("MANIFEST.json").decode())
            self.assertEqual(z.read("files/data.csv"), self.data.read_bytes())

    def test_zip_tamper_or_unlisted_material_is_detected(self):
        self.build()
        for mode in ("file", "extra"):
            bad = self.base / (mode + ".zip")
            with zipfile.ZipFile(self.output) as src, zipfile.ZipFile(bad, "w") as dest:
                for name in src.namelist():
                    dest.writestr(name, b"changed" if mode == "file" and name == "files/data.csv" else src.read(name))
                if mode == "extra":
                    dest.writestr("extra-file.txt", b"should not be present")
            with self.assertRaises(ValueError):
                PACK.verify(bad)

    def test_wrong_hash_bad_dictionary_or_restricted_data_blocks_assembly(self):
        for entry in ({"sha256":"0"*64}, {"access_route":"justified_request"}, {"columns":{}},
                      {"current_location":"../outside.csv"}, {"derived_from":["D1"]}, {"derived_from":["missing"]}):
            with self.subTest(entry=entry):
                self.payload["artifacts"] = [{**self.record, **entry}]
                with self.assertRaises(ValueError):
                    self.build()
                self.assertFalse(self.output.exists())

    def test_ragged_delimited_file(self):
        self.data.write_text("film,angle\nF1\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "field count"):
            self.build()

    def test_archive_commands_do_not_depend_on_working_directory(self):
        cli(PACK, ROOT, "--inventory", write_json(self.inventory, self.payload), "--output", self.output)
        self.assertTrue(json.loads(cli(PACK, ROOT, "--verify", self.output))["valid"])


class TraceImpacts(unittest.TestCase):
    def setUp(self):
        self.a = {"artifacts":[
            {"artifact_id":"D", "sha256":"0"*64},
            {"artifact_id":"R", "sha256":"1"*64, "derived_from":["D"], "supports_results":["RES1"]},
            {"artifact_id":"F", "sha256":"2"*64, "derived_from":["R"], "supports_claims":["C1"]},
            {"artifact_id":"P", "sha256":"3"*64},
            {"artifact_id":"NEW", "sha256":"0"*64}],
            "links":[{"from_id":"P", "relation":"uses", "to_id":"F"}]}
        self.b = copy.deepcopy(self.a)

    def test_downstream_trace_and_unaffected_outputs(self):
        self.b["artifacts"][0]["sha256"] = "5"*64
        out = TRACE.trace(self.a, self.b)
        self.assertEqual(out["changed_artifact_ids"], ["D"])
        self.assertEqual(out["inspect"][-1]["paths"], [["D", "R", "F", "P"]])
        self.assertEqual(out["claim_ids_to_recheck"], ["C1"])
        self.assertEqual(out["result_ids_to_recheck"], ["RES1"])
        self.assertEqual(out["unaffected_by_declared_links"], ["NEW"])

    def test_link_removal_and_cycles(self):
        self.b["links"] = []
        self.assertEqual(TRACE.trace(self.a, self.b)["changed_artifact_ids"], ["P"])
        self.b["links"].append({"from_id":"F", "relation":"feeds", "to_id":"D"})
        self.assertLessEqual(len(TRACE.trace(self.a, self.b)["inspect"]), 5)

    def test_missing_hash_not_implicitly_trusted(self):
        self.a["artifacts"][0].pop("sha256")
        self.assertIn("D", TRACE.trace(self.a, self.a)["changed_artifact_ids"])

    def test_unknown_dependency_fails_clearly(self):
        self.b["artifacts"][2]["derived_from"].append("unknown")
        with self.assertRaisesRegex(ValueError, "unresolved"):
            TRACE.trace(self.a, self.b)
