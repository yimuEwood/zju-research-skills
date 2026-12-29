import copy
import tempfile
import unittest
from pathlib import Path

from tests.specialization_support import cli, script, write_json, read_json

search = script("literature-search", "compare_search_strategies")
state = script("literature-monitor", "update_monitor_state")
monitor = script("literature-monitor", "build_monitor_digest")


def example():
    scope = {"years": [2018, 2025], "language": "any"}
    def run(key, records):
        return {"run_id": key, "source": "example", "query": key, "retrieved_at": "2026-12-28",
                "scope": dict(scope), "status": "completed", "records": records}
    return {"benchmark_id": "coatings", "frozen_scope": scope, "seeds": [
        {"seed_id": "S1", "doi": "10.1234/C(1)", "pmid": 100, "stratum": "method", "in_scope": True},
        {"seed_id": "S2", "pmid": "200", "stratum": "application", "in_scope": True},
        {"seed_id": "S3", "openalex_id": "W3", "stratum": "application", "in_scope": True},
        {"seed_id": "S4", "record_id": "conference", "in_scope": False}],
        "runs": [run("core", [{"doi": "https://doi.org/10.1234/c(1))."}, {"pmid": "200"}]),
                 run("new", [{"pmid": "PMID:100"}, {"openalex_id": "https://openalex.org/W3"}]),
                 run("extra", [{"pmid": "100"}, {"title": "No identifier"}, {"record_id": "conference"}])],
        "portfolios": [{"portfolio_id": "A", "run_ids": ["core"]},
                       {"portfolio_id": "B", "run_ids": ["new", "extra"]}],
        "baseline_portfolio_id": "A"}


class SearchChanges(unittest.TestCase):
    def test_equal_percent_can_hide_loss_of_a_key_paper(self):
        report = search.compare(example())
        delta = report["comparisons"][0]
        self.assertEqual(delta["seed_ids_gained"], ["S3"])
        self.assertEqual(delta["seed_ids_lost"], ["S2"])
        self.assertEqual(delta["observed_seed_recall_difference"], 0)
        self.assertEqual(delta["shared_record_count"], 1)
        self.assertEqual(report["excluded_seed_ids"], ["S4"])
        self.assertEqual(report["portfolios"][1]["observed_seed_recall"], 2/3)

    def test_what_if_a_query_is_removed(self):
        row = search.compare(example())["portfolios"][1]
        self.assertEqual(row["unique_records"], 4)
        self.assertEqual(row["strata"][0]["missed_seed_ids"], ["S2"])
        extra, new = row["leave_one_run_out"]
        self.assertEqual(extra["identity_missing_rows"], 1)
        self.assertEqual(extra["unique_seed_ids_lost_if_removed"], [])
        self.assertEqual(new["unique_seed_ids_lost_if_removed"], ["S3"])

    def test_incomplete_runs_are_not_comparable(self):
        data = example()
        data["runs"][1]["status"] = "partial"
        data["runs"][2]["scope"]["language"] = "en"
        report = search.compare(data)
        self.assertFalse(report["comparisons"][0]["comparison_ready"])
        self.assertEqual(report["portfolios"][1]["incomplete_run_ids"], ["new"])
        self.assertEqual(report["portfolios"][1]["scope_mismatch_run_ids"], ["extra"])
        self.assertEqual(report["benchmark_sha256"], search.compare(example())["benchmark_sha256"])

    def test_alias_bridge_and_collision(self):
        data = example()
        data["runs"][1]["records"].append({"pmid": "300", "doi": "10.1234/new"})
        data["runs"][2]["records"].append({"pmid": "300"})
        data["seeds"].append({"seed_id": "S5", "doi": "10.1234/new", "in_scope": True})
        self.assertEqual(search.compare(data)["portfolios"][1]["unique_records"], 5)
        data["runs"][2]["records"].append({"pmid": "200", "doi": "10.1234/new"})
        with self.assertRaisesRegex(ValueError, "different benchmark seeds"):
            search.compare(data)

    def test_invalid_config(self):
        for field, value in (("status", "failed"), ("scope", {}), ("records", [{"pmid":"not-a-number"}])):
            data = example()
            data["runs"][0][field] = value
            with self.assertRaises(ValueError):
                search.compare(data)

    def test_search_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = write_json(Path(tmp) / "检索.json", example())
            dest = src.with_name("delta.json")
            cli(search, tmp, src, "--output", dest)
            self.assertEqual(read_json(dest), search.compare(example()))


class MonitorChanges(unittest.TestCase):
    def setUp(self):
        self.targets = [
            {"target_id": "P1", "target_type": "seed_record", "source_identity": "doi:10.1234/c(1)"},
            {"target_id": "C1", "target_type": "claim", "depends_on": ["P1"]},
            {"target_id": "H1", "target_type": "hypothesis", "depends_on": ["C1"]},
            {"target_id": "C2", "target_type": "claim"}]
        old = state.update({"profile_id": "profile"}, [{"doi":"10.1234/C(1)", "retraction_status":"未撤稿"}], "Jan")
        self.changed = state.update(old["state"], [
            {"doi": "doi:10.1234/c(1)).", "notice_id":"N1", "retraction_status":"已撤稿"},
            {"doi": "10.1234/test", "hypothesis_ids":["H1"]}], "Dec")

    def test_chinese_titles_keep_non_latin_words(self):
        records = [{"title":t, "year":2025} for t in ("涂层耐久性", "光学耐久性", "涂层耐久性。")]
        updated = state.update({}, records, "date")
        self.assertEqual(updated["counts"]["new"], 2)
        self.assertEqual(updated["counts"]["duplicate"], 1)
        self.assertEqual(len(monitor.build_digest(updated, [])["unresolved"]), 3)

    def test_priority_path_and_multiple_updates(self):
        original = copy.deepcopy(self.changed)
        out = monitor.build_digest(self.changed, self.targets)
        self.assertEqual(self.changed, original)
        self.assertEqual(out["counts"]["updated"], 1)
        rows = {r["target_id"]: r for r in out["review_queue"]}
        self.assertEqual(set(rows), {"P1","C1","H1"})
        self.assertEqual(rows["H1"]["urgency"], "critical")
        self.assertEqual(rows["H1"]["triggers"][0]["path"], ["P1","C1","H1"])
        self.assertEqual(rows["H1"]["triggers"][0]["notice_id"], "N1")
        self.assertTrue(rows["H1"]["triggers"][1]["direct"])

    def test_cycles_and_unknown_links(self):
        self.targets[0]["depends_on"] = ["H1"]
        self.assertEqual(len(monitor.build_digest(self.changed, self.targets)["review_queue"]), 3)
        self.targets[0]["depends_on"] = ["absent"]
        with self.assertRaisesRegex(ValueError, "unknown upstream"):
            monitor.build_digest(self.changed, self.targets)
        self.assertIn("unknown_target", {r["reason"] for r in monitor.build_digest(self.changed, [])["unresolved"]})

    def test_unrelated_and_duplicate_updates(self):
        report = state.update(self.changed["state"], [{"doi": "10.1234/test"}], "later")
        self.assertEqual(monitor.build_digest(report, self.targets)["review_queue"], [])

    def test_profile_cli_and_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = write_json(Path(tmp)/"update.json", self.changed)
            doc = {"profile_id": "profile", "watch_targets": self.targets}
            profile = write_json(Path(tmp)/"profile.json", doc)
            dest = src.with_name("digest.json")
            cli(monitor, tmp, src, "--profile", profile, "--output", dest)
            self.assertEqual(read_json(dest), monitor.build_digest(self.changed, self.targets))
            write_json(profile, {**doc,"profile_id":"unrelated"})
            cli(monitor, tmp, src, "--profile", profile, "--output", dest, code=2)
