import math
import tempfile
import unittest
from pathlib import Path

from tests.specialization_support import cli, read_json, script, write_json

pooling = script("evidence-synthesis", "pool_effects")
forest = script("scientific-figure", "render_forest")


def example(scale="identity"):
    common = {"analysis_scale":scale,"estimand":"coated vs uncoated","outcome":"transmission","time_point":"day 1",
              "effect_measure":{"identity":"mean_difference","log":"risk_ratio","fisher_z":"correlation"}[scale]}
    return {**common,"independent_estimates":True, "tau_squared_estimator":"reml","random_effects_inference":"hartung_knapp_modified",
            "sensitivity_models":[{"tau_squared_estimator":"dersimonian_laird","random_effects_inference":"normal"}],
            "effects":[{**common,"effect_estimate":estimate,"standard_error":se,"study_id":f"S{i}",
                        "label":f"Study {i}","source_anchor":f"P{i} Table 2"}
                       for i,(estimate,se) in enumerate([(0.15,.1),(.26,.12),(-.85,.06),(.16,.1)],1)]}


class Robustness(unittest.TestCase):
    def test_refit_matches_separate_subset(self):
        data = example()
        result = pooling.sensitivity(data)
        no3 = result["sensitivity"]["leave_one_out"][2]
        self.assertEqual(no3["omitted_study_id"],"S3")
        self.assertGreater(no3["estimate"],0)
        self.assertLess(result["random_effects"]["estimate"],0)
        data["effects"].pop(2)
        trial = pooling.pool(data)
        self.assertAlmostEqual(no3["estimate"],trial["random_effects"]["estimate"])
        self.assertAlmostEqual(no3["tau_squared"],trial["random_effects"]["tau_squared"])
        self.assertEqual(len(result["sensitivity"]["model_comparisons"]),1)

    def test_two_cannot_be_refit_with_one(self):
        data = example()
        data["effects"] = data["effects"][:2]
        result = pooling.sensitivity(data)
        self.assertEqual(result["sensitivity"]["leave_one_out"],[])
        self.assertIn("requires", result["sensitivity"]["leave_one_out_status"])

    def test_model_substitution_cannot_change_observations(self):
        data = example()
        data["sensitivity_models"][0]["effects"] = []
        with self.assertRaisesRegex(ValueError,"model options"):
            pooling.sensitivity(data)

    def test_asymmetric_ci_not_silently_inverted(self):
        data = example()
        item = data["effects"][0]
        del item["standard_error"]
        item.update(ci_lower=-1,ci_upper=3)
        with self.assertRaisesRegex(ValueError,"asymmetric"):
            pooling.pool(data)
        item.update(ci_lower=-.05,ci_upper=.35)
        self.assertEqual(pooling.pool(data)["study_estimates"][0]["se_source"], "inverted_normal_ci")

    def test_axis_and_transform_correspond_to_estimates(self):
        for scale,transform in [("log",math.exp),("fisher_z",math.tanh),("identity",float)]:
            result = pooling.sensitivity(example(scale))
            series = forest.series(result)
            self.assertAlmostEqual(series["studies"][2]["estimate"], transform(-.85))
            self.assertAlmostEqual(series["pooled"]["estimate"],transform(result["random_effects"]["estimate"]))
            self.assertEqual(series["null"],transform(0.0))
            self.assertEqual(series["axis"],"log" if scale=="log" else "linear")
            self.assertAlmostEqual(sum(s["weight"] for s in series["studies"]),1)

    def test_wrong_weights_and_missing_rows(self):
        result = pooling.pool(example())
        result["study_estimates"][0]["random_weight"] = 0
        with self.assertRaises(ValueError):
            forest.series(result)
        result["study_estimates"].pop(0)
        with self.assertRaises(ValueError):
            forest.series(result)

    def test_actual_vector_raster_and_reopen(self):
        from PIL import Image
        import pymupdf
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)
            src = write_json(dest/"input.json",example("log"))
            pool = dest/"pooled.json"
            cli(pooling,tmp,src,"--sensitivity","--output",pool)
            cli(forest,tmp,"--pool",pool,"--output-dir",dest,"--dpi","150")
            report = read_json(dest/"forest-manifest.json")
            self.assertEqual(len(report["exports"]),3)
            with Image.open(dest/"forest.png") as img:
                self.assertEqual(img.width,1260)
            with pymupdf.open(dest/"forest.pdf") as pdf:
                self.assertEqual(len(pdf),1)
                self.assertIn("Random effects",pdf[0].get_text())
            svg = (dest/"forest.svg").read_text(encoding="utf-8")
            for s in ["Study 1","Study 2","Study 3","Study 4","Random effects"]:
                self.assertIn(s,svg)
            self.assertEqual(report["manual_inspection"],"required")
