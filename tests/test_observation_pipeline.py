import copy
import hashlib
import tempfile
import unittest
from pathlib import Path

import yaml
from scipy import stats
from tests.specialization_support import cli, script, write_json, read_json

log = script("experiment-log", "build_log")
reduce = script("statistics-audit", "aggregate_readings")
fit = script("statistics-audit", "execute_analysis")
rules = script("hypothesis-design", "apply_decision_table")


def trial(folder, paired=False, aggregation="mean"):
    raw = folder / "样品.csv"
    ctrl, coat = [12, 11, 14, 10], [16, 19, 17, 18]
    data = ["id,arm,read,signal,time"]
    for prefix, arm, values in (("S", "Ref", ctrl), ("S" if paired else "T", "Coat", coat)):
        for j, val in enumerate(values, 1):
            for k, n in enumerate([val-1, val, val+1], 1):
                data.append(f"{prefix}{j},{arm},{k},{n},24h")
    raw.write_text("\n".join(data)+"\n", encoding="utf-8")
    spec = {"method":"paired_ttest" if paired else "welch_ttest", "unit":"mV",
            "technical_replicate_aggregation":aggregation, "experimental_unit_column":"id",
            "group_column":"arm", "value_column":"signal", "reference_group":"Ref",
            "comparison_group":"Coat","result_id":"RES-1"}
    analysis = {"analysis_id":"A1", "outcome_ids":["Y1"], "analysis_population":"all",
                "effect_measure":"mean_difference","multiplicity_family":"primary","execution":spec}
    contract = write_json(folder/"ac.json", {"contract_id":"AC","study_id":"ST","design_stage":"frozen",
                          "design":{"repeated_measures":paired},"outcomes":[{"outcome_id":"Y1"}],"analyses":[analysis]})
    intake = {"schema_version":"2.0","experiment_id":"E","study_id":"ST","design_stage":"frozen",
              "experimental_unit":"film","observational_unit":"reading","repeated_measures":paired,
              "repeats":{"biological_replicate_definition":"not_applicable","technical_replicate_definition":"triplicates",
                         "technical_replicate_aggregation":aggregation},
              "randomization":{"assignment":"not_recorded"},"outcome_ids":["Y1"],
              "hierarchy":{"group_structure":"two","blocking_or_nesting":"none"},
              "source_files":[raw.name],
              "data_lineage":[{"artifact_id":"RAW","role":"raw_data","derived_from":[],"path":raw.name}],
              "analysis_contract":{"contract_id":"AC","status":"frozen","path":"ac.json",
                                    "sha256":hashlib.sha256(contract.read_bytes()).hexdigest()},
              "technical_readings":{"experimental_unit_column":"id","group_column":"arm","reading_id_column":"read",
                                    "value_column":"signal","artifact_id":"RAW","outcome_id":"Y1","groups":["Ref","Coat"],
                                    "design":"paired" if paired else "independent","unit":"mV","expected_readings":3,
                                    "constant_columns":["time"]}}
    return raw, contract, intake, ctrl, coat


def decision_inputs():
    table = {"rule_id":"R1","outcome_id":"Y1","kind":"interval","unit":"mV","confidence_level":0.95,
             "analysis_id":"A1","reference_group":"Ref","comparison_group":"Coat",
             "regions":[{"region_id":"positive","lower":1,"include_lower":False,
                         "hypotheses":{"H1":"consistent","H2":"weakened"},"next_action":"Check second endpoint"},
                        {"region_id":"small","lower":-1,"upper":1,
                         "hypotheses":{"H1":"weakened","H2":"consistent"},"next_action":"Check sensitivity"}]}
    return ({"study_id":"ST","design_stage":"frozen","experiments":[{"experiment_id":"E","hypothesis_ids":["H1","H2"],
              "decision_table":table}]}, {"experiment_id":"E","rule_id":"R1","source_anchor":"run#1",
              "manipulation_check":"passed","result_id":"RES-1"})


class UnitPipeline(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.raw, self.ac, self.data, self.ctrl, self.coat = trial(self.root)
        self.handoff = log.handoff(self.data, self.root)
        self.rows = fit.load_rows(self.raw)
        self.digest = fit.sha256_file(self.raw)

    def test_cli_chain_and_scipy_reference(self):
        subdir = self.root/"isolated"
        subdir.mkdir()
        src = write_json(self.root/"intake.json", self.data)
        packet, md = self.root/"design.json", self.root/"log.md"
        cli(log, subdir, "--input", src, "--output", md, "--handoff-output", packet)
        header = yaml.safe_load(md.read_text(encoding="utf-8").split("---")[1])
        self.assertEqual(header["source_files"][0]["sha256"], self.digest)
        self.assertEqual(read_json(packet), self.handoff)
        units = self.root/"units.json"
        cli(reduce, subdir, "--data", self.raw, "--handoff", packet, "--output", units)
        self.assertEqual(read_json(units)["counts"], {"raw_rows":24,"experimental_units":8,"analysis_rows":8,"missing_readings":0})
        registry, run = fit.execute(units, self.ac)
        res = registry["results"][0]
        self.assertAlmostEqual(res["estimate"], 5.75)
        self.assertEqual(res["n"]["experimental_units"], 8)
        expected = stats.ttest_ind(self.coat, self.ctrl, equal_var=False)
        self.assertAlmostEqual(res["p_value"], expected.pvalue, places=12)
        self.assertAlmostEqual(res["ci"]["lower"], expected.confidence_interval().low, places=10)
        self.assertEqual(run["unit_preparation"]["data_sha256"], self.digest)
        plan, obs = decision_inputs()
        out = subdir/"verdict.json"
        cli(rules, subdir, "--plan", write_json(subdir/"plan.json",plan),"--observation", write_json(subdir/"obs.json",obs),
            "--registry",write_json(subdir/"results.json", registry),"--output",out)
        self.assertEqual(read_json(out)["region_id"],"positive")
        for key, value in (("unit","V"), ("comparison_group","Ref"), ("analysis_id","A2")):
            other = copy.deepcopy(plan)
            other["experiments"][0]["decision_table"][key] = value
            with self.assertRaises(ValueError):
                rules.evaluate(other, obs, registry)

    def test_paired_not_independent(self):
        raw, contract, data, ctrl, coat = trial(self.root, paired=True)
        packet = reduce.aggregate(fit.load_rows(raw), log.handoff(data,self.root), fit.sha256_file(raw))
        self.assertEqual(packet["counts"]["experimental_units"], 4)
        registry, _ = fit.execute(write_json(self.root/"table.json", packet), contract)
        self.assertAlmostEqual(registry["results"][0]["p_value"], stats.ttest_rel(coat,ctrl).pvalue)
        with self.assertRaisesRegex(ValueError,"incomplete pair"):
            reduce.aggregate(fit.load_rows(raw)[3:], log.handoff(data,self.root), fit.sha256_file(raw))

    def test_replicate_identifiers_and_undeclared_time(self):
        for field, value in (("id",None),("read",2),("arm","Coat"),("signal",True),("time","72h")):
            rows = copy.deepcopy(self.rows)
            rows[0][field] = value
            with self.assertRaises(ValueError):
                reduce.aggregate(rows, self.handoff, self.digest)

    def test_median_and_missing_policy(self):
        self.rows[0]["signal"] = None
        with self.assertRaisesRegex(ValueError,"usable"):
            reduce.aggregate(self.rows, self.handoff, self.digest)
        self.handoff["technical_readings"]["minimum_readings"] = 2
        self.handoff["repeats"]["technical_replicate_aggregation"] = "median"
        self.rows[5]["signal"] = 1000
        packet = reduce.aggregate(self.rows,self.handoff,self.digest)
        self.assertEqual(packet["rows"][1]["signal"],11)
        self.assertEqual(packet["counts"]["missing_readings"],1)
        self.assertEqual([v["record"] for v in packet["lineage"][0]["readings"]], [1,2,3])

    def test_stale_data_contract_and_direction(self):
        with self.assertRaisesRegex(ValueError, "raw data"):
            reduce.aggregate(self.rows, self.handoff, "other")
        table = reduce.aggregate(self.rows,self.handoff,self.digest)
        table["effect_order"]["reference"] = "Coat"
        path = write_json(self.root/"table.json",table)
        with self.assertRaisesRegex(ValueError, "contrast"):
            fit.execute(path,self.ac)
        self.ac.write_bytes(self.ac.read_bytes()+b"\n")
        with self.assertRaisesRegex(ValueError, "exact frozen"):
            fit.execute(path,self.ac)

    def test_no_overwriting_a_measurement_in_cli(self):
        src = write_json(self.root/"in.json",self.data)
        cli(log,self.root,"--input",src,"--output",self.raw,code=2)
        self.assertEqual(fit.sha256_file(self.raw), self.digest)

    def test_large_samples_are_not_truncated_to_the_lowest_tail(self):
        result = fit._shapiro(fit.np.arange(6012), "sorted")
        self.assertEqual(result["n"], 6012)
        self.assertEqual(result["result"], "not_assessed")
        self.assertNotIn("p_value", result)

    def test_undefined_small_sample_diagnostic_does_not_break_json(self):
        subset = [dict(id=str(i), arm="Ref" if i < 2 else "Coat", signal=v)
                  for i,v in enumerate([2,4,5,7])]
        src = write_json(self.root/"two.json", subset)
        registry, run = fit.execute(src, self.ac)
        paths = fit.write_outputs(registry, run, self.root)
        result = read_json(paths["registry"])["results"][0]
        self.assertIsNone(result["diagnostics"][-1]["p_value"])
        self.assertEqual(result["diagnostics"][-1]["result"], "not_estimable")


class Decisions(unittest.TestCase):
    def setUp(self):
        self.plan, self.obs = decision_inputs()
        self.table = self.plan["experiments"][0]["decision_table"]
        self.obs.pop("result_id")
        self.obs.update(outcome_id="Y1", unit="mV", estimate=1.4, ci={"level":0.95,"lower":0.4,"upper":2.1})

    def test_interval_overlaps_more_than_one_prediction(self):
        res = rules.evaluate(self.plan, self.obs)
        self.assertEqual(res["status"],"inconclusive")
        self.assertEqual(len(res["candidate_region_ids"]),2)
        self.assertEqual(set(res["hypotheses"].values()), {"unresolved"})

    def test_invalid_measurement_not_negative_evidence(self):
        for flag in ["failed","unknown"]:
            res = rules.evaluate(self.plan,{**self.obs,"manipulation_check":flag})
            self.assertEqual(res["status"],"measurement_unresolved")
            self.assertEqual(set(res["hypotheses"].values()), {"unresolved"})

    def test_endpoint_membership_and_overlap_guard(self):
        self.obs["ci"].update(upper=1)
        self.obs["estimate"] = 1
        self.assertEqual(rules.evaluate(self.plan,self.obs)["region_id"], "small")
        self.table["regions"][0]["include_lower"] = True
        with self.assertRaisesRegex(ValueError,"overlapping"):
            rules.evaluate(self.plan,self.obs)

    def test_category_and_missing_outcome(self):
        self.table["kind"] = "categorical"
        self.table["regions"] = [{"code":"blue","region_id":"B","hypotheses":{"H1":"consistent","H2":"weakened"},
                                  "next_action":"replicate"}]
        for k in ["estimate","ci","unit"]:
            self.obs.pop(k)
        self.assertEqual(rules.evaluate(self.plan,{**self.obs,"code":"blue"})["region_id"],"B")
        self.assertEqual(rules.evaluate(self.plan,{**self.obs,"code":"grey"})["status"],"inconclusive")

    def test_malformed_interval_and_units(self):
        for change in ({"unit":"V"},{"estimate":False},{"estimate":99},{"outcome_id":"another"}):
            with self.assertRaises(ValueError):
                rules.evaluate(self.plan,{**self.obs,**change})
