"""Issues found by replaying the small-sample field trial, plus changed-scale checks."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from scipy import stats

from tests.specialization_support import script, read_json, write_json
from tests.test_observation_pipeline import trial

log = script("experiment-log", "build_log")
reduce = script("statistics-audit", "aggregate_readings")
fit = script("statistics-audit", "execute_analysis")
draw = script("scientific-figure", "render_from_registry")


class MeasurementReplay(unittest.TestCase):
    def test_profile_reports_duplicates_missingness_and_raw_hash(self):
        profiler = script("statistics-audit", "profile_dataset")
        path = self.root/"export.csv"
        path.write_text("sample,value\nfilm1,2.1\nfilm2,\nfilm1,2.1\nfilm4,nd\n", encoding="utf-8")
        summary = profiler.profile(path)
        self.assertEqual(summary["source"]["sha256"], fit.sha256_file(path))
        self.assertEqual(summary["duplicate_full_rows"], 1)
        column = summary["column_profiles"][1]
        self.assertEqual(column["missing"],1)
        self.assertEqual(column["non_numeric_nonmissing"],1)
        self.assertNotIn("numeric_summary", column)

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.raw, self.plan, self.intake, *_ = trial(self.root)
        self.raw.write_text(
            "id,arm,read,signal,time\n" + "".join(
                f"{group}{i},{arm},{j},{value},24h\n"
                for group, arm, pairs in (
                    ("A", "Ref", ((90.0,90.4), (89.8,90.2), (90.2,90.6), (90.1,90.3))),
                    ("B", "Coat", ((91.0,91.2), (90.6,91.0), (91.2,91.6), (90.9,91.3))))
                for i, pair in enumerate(pairs, 1) for j, value in enumerate(pair, 1)), encoding="utf-8")
        self.intake["technical_readings"].update(expected_readings=2, unit="%")
        self.intake["repeats"]["technical_replicate_definition"] = "two instrument readings per film"
        self.contract = read_json(self.plan)
        self.execution = self.contract["analyses"][0]["execution"]
        self.execution.update(unit="%", effect_unit="个百分点")

    def execute(self):
        write_json(self.plan, self.contract)
        self.intake["analysis_contract"]["sha256"] = fit.sha256_file(self.plan)
        handoff = log.handoff(self.intake, self.root)
        data = reduce.aggregate(fit.load_rows(self.raw), handoff, fit.sha256_file(self.raw))
        units = write_json(self.root/"units.json", data)
        reg, run = fit.execute(units, self.plan)
        return data, reg["results"][0], run

    def test_decimal_ties_count_and_rank_correction(self):
        for agg in ("mean", "median"):
            self.execution["technical_replicate_aggregation"] = agg
            self.intake["repeats"]["technical_replicate_aggregation"] = agg
            data, result, run = self.execute()
            a, b = [90.2,90.0,90.4,90.2], [91.1,90.8,91.4,91.1]
            self.assertEqual([r["signal"] for r in data["rows"]], a+b)
            signals = next(c for c in run["dataset_profile"]["column_profiles"] if c["column"] == "signal")
            self.assertEqual(signals["unique_nonmissing"], 6)
            mw = stats.mannwhitneyu(b, a, alternative="two-sided", method="asymptotic")
            self.assertAlmostEqual(result["sensitivity_analyses"][0]["p_value"], mw.pvalue, 12)
            self.assertAlmostEqual(result["p_value"], stats.ttest_ind(b, a, equal_var=False).pvalue, 12)

    def test_measurement_and_difference_units(self):
        _, result, _ = self.execute()
        self.assertEqual(result["measurement_unit"], "%")
        self.assertEqual(result["unit"], "个百分点")
        self.assertAlmostEqual(result["estimate"], 0.9)
        del self.execution["effect_unit"]
        self.assertEqual(self.execute()[1]["effect_unit"], "percentage points")
        self.execution["effect_unit"] = "%"
        with self.assertRaisesRegex(ValueError, "percentage points"):
            self.execute()

    def test_not_a_unit_converter(self):
        self.intake["technical_readings"].update(unit="mV")
        self.execution.update(unit="mV", effect_unit="V")
        with self.assertRaisesRegex(ValueError, "convert values"):
            self.execute()

    def test_no_unit_hidden_behind_mean_and_no_vertical_jitter(self):
        data, result, _ = self.execute()
        plt = draw.configure_matplotlib()
        fig, ax = plt.subplots()
        self.addCleanup(plt.close, fig)
        spec = {**result["execution_binding"], "group_order":["Ref","Coat"],
                "group_labels":{"Ref":"A", "Coat":"B"}}
        details = draw.render_group_comparison(ax, data["rows"], spec, result)
        self.assertEqual(details["point_layout"]["crowded_observations"], 0)
        self.assertEqual(details["group_labels"], {"Ref":"A","Coat":"B"})
        dots = [c for c in ax.collections if len(c.get_offsets()) == 4]
        self.assertEqual(len(dots), 2)
        for i, group in enumerate(("Ref","Coat")):
            pts = dots[i].get_offsets().tolist()
            self.assertEqual(len({tuple(p) for p in pts}), 4)
            self.assertEqual([p[1] for p in pts], sorted(r["signal"] for r in data["rows"] if r["arm"] == group))
            self.assertTrue(all(p[0] < i + 0.1 for p in pts))

    def test_too_many_ties_are_flagged(self):
        coords, crowded = draw.point_lanes([3.0] * 50, 10)
        self.assertEqual(crowded, 50-len(set(coords)))
        self.assertGreater(crowded, 0)
        with self.assertRaisesRegex(ValueError, "distinct"):
            draw.group_labels({"group_labels":{"A":"same","B":"same"}}, ["A","B"])

    def test_equal_paired_changes_are_tied_before_ranking(self):
        analysis = self.contract["analyses"][0]
        settings = {**self.execution, "method": "paired_ttest", "_run_index":0}
        cases = [(0.1,0.2), (0.2,0.3), (0.4,0.5), (0.6,0.7), (1.2,1.1), (0.8,0.6)]
        rows = [{"arm":arm, "id":str(i), "signal":val} for i, pair in enumerate(cases)
                for arm, val in zip(("Ref","Coat"), pair)]
        result, _ = fit.execute_paired(rows, analysis, settings)
        expected = stats.wilcoxon([0.1,0.1,0.1,0.1,-0.1,-0.2])
        self.assertEqual(result["sensitivity_analyses"][0]["statistic"], expected.statistic)
        self.assertEqual(result["group_summaries"]["Coat"]["n"], 6)
        with self.assertRaisesRegex(ValueError, "identical"):
            fit.execute_paired(rows[:8], analysis, settings)

    def test_wrong_but_constant_time(self):
        self.intake["technical_readings"]["expected_constants"] = {"time":"72h"}
        with self.assertRaisesRegex(ValueError, "endpoint"):
            self.execute()
