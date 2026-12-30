"""Precision-aware triage, not verification of a study or a claim."""
import hashlib
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
import tempfile
import unittest

from tests.specialization_support import ROOT, cli, script
from tests.test_word_review import fixture, tracked

SCAN = script("statistics-audit", "scan_reporting")


def findings(text):
    return [f["check"] for f in SCAN.scan(text)["warnings"] if "location" in f]


def pair(text, **opts):
    return SCAN.scan(text, **opts)["test_pairs"][0]


class StatisticalReportChecks(unittest.TestCase):
    def test_frozen_defects_control_wordings_and_algebraic_special_cases(self):
        path = ROOT / "evals/check_reporting_triage.py"
        spec = spec_from_file_location("stats_checks", path)
        evaluator = module_from_spec(spec)
        spec.loader.exec_module(evaluator)
        summary = evaluator.evaluate()
        self.assertEqual(summary["defect_cases"],20)
        self.assertEqual(summary["exact_label_sets"],20)
        self.assertEqual(summary["found_expected_labels"],28)
        self.assertEqual(summary["control_cases"],32)
        self.assertEqual(summary["controls_flagged"],0)
        self.assertEqual(summary["compatible_pairs"],60)
        self.assertEqual(summary["detected_changes"],60)

    def test_rounding_window_crosses_threshold(self):
        row = pair("双侧 t(9) = 2.26, p < .05")
        self.assertGreater(row["p_recomputed"], .05)
        self.assertLess(row["p_range"][0], .05)
        self.assertEqual(row["status"], "compatible_at_displayed_precision")
        self.assertEqual(pair("双侧 t(9) = 2.2600, p < .05")["status"], "review_mismatch")
        self.assertEqual(pair("t(9) = 2.2600, p < .05")["status"], "not_assessed")

    def test_no_implied_direction_when_one_side_might_fit(self):
        self.assertEqual(pair("z=-2.00, P=.023")["status"], "not_assessed")
        self.assertEqual(pair("双侧 z=-2.00, P=.023")["status"], "review_mismatch")
        self.assertEqual(pair("单侧 z=-2.00, P=.023", tails="less")["status"], "compatible_at_displayed_precision")
        self.assertEqual(pair("单侧 z=-2.00, P=.023", tails="greater")["status"], "review_mismatch")
        self.assertEqual(pair("单侧 t(20)=2.4，P=.013")["status"], "not_assessed")
        self.assertEqual(pair("双侧 t(20)=2.4，P=.013", tails="less")["status"], "not_assessed")

    def test_group_adjustment_and_resampling_are_not_raw_tests(self):
        for text in ["t(9)=3.61, adjusted P=.33", "F(3, 25)=3.09, p=.31（经 Holm 校正）",
                     "所有检验均采用置换法。\nr(18)=.50, p=.33", "Spearman r(18)=.50, p=.33",
                     "All p-values are adjusted for multiple comparisons.\nt(9)=3.61, p=.33"]:
            with self.subTest(text=text):
                self.assertEqual(pair(text)["status"], "not_assessed")
                self.assertNotIn("test_p_mismatch", findings(text))

    def test_adjacent_only_and_fractional_df_uncertainty(self):
        self.assertFalse(SCAN.scan("t(20)=3.12。另一项比较 P=.91")["test_pairs"])
        self.assertEqual(pair("t(5.37)=2.99, P=.21")["status"], "not_assessed")
        self.assertEqual(pair("t = -2.01, P=.20")["status"], "not_assessed")
        self.assertEqual(pair("F(4)=8.10,p=.005")["status"], "not_assessed")
        self.assertEqual(pair("χ²(1, N=30) = 3.84，P=.050")["status"], "compatible_at_displayed_precision")

    def test_sign_and_scale(self):
        self.assertAlmostEqual(pair("t(18)=−2.10,p=.05")["p_recomputed"],.0500904057,9)
        self.assertAlmostEqual(pair("r(18)=-.40,P=.08")["p_recomputed"],.0805538721,9)
        self.assertAlmostEqual(pair("F(3,24)=4.00,P=.019")["p_recomputed"],.0192266804,9)
        self.assertEqual(pair("z=5.00，Ｐ＝5.73 × 10⁻⁷")["status"], "compatible_at_displayed_precision")

    def test_impossible_parameters(self):
        for text in ["t(0)=3, P=.1", "r(19)=1.5, p=.6", "F(2,9)=-.25, p=.5","χ²(3)=-1, p=.09"]:
            self.assertIn("test_parameters", findings(text))
        for value in ["P=-.34","p>1","P=1.4","P<0.00"]:
            self.assertIn("p_out_of_range",findings(value))
        self.assertIn("p_zero", findings("p=0.000"))
        self.assertNotIn("p_zero", findings("P<0.001"))

    def test_exponents_and_non_p_or_broken_numbers(self):
        text = r"P = 0.1; p < 2 \times 10^{-7}; p = 6 · 10^-4; p = 2e-9; P=3×10⁻³"
        self.assertEqual(len(SCAN.scan(text)["p_value_mentions"]),5)
        self.assertEqual(findings(text),[])
        self.assertFalse(SCAN.scan("ATP=41，width=2, p=2 × 10^?, P=10%，step=0.")["p_value_mentions"])
        self.assertIn("unsupported_number", findings("P=5.2e-1000000"))

    def test_intervals_and_percentages(self):
        for line, key in [
            ("均值差 = 1.2（95% CI：-0.3，0.8）","estimate_outside_interval"),
            ("RR=1.4, 95% CI [−1.0, 1.96]","negative_ratio"),
            ("95% 置信区间 [3.5 至 2.25]","ci_order"),("101% CI: 1.5 to 2.7","ci_level"),
            ("其中13/30（30%）","count_percent"), ("21/20 (105%)","count_denominator")]:
            with self.subTest(line=line):
                self.assertIn(key,findings(line))
        for line in ["均值差=-1.3 (95% CI -1.7 to -0.9)", "结果是1/3（33.3%）","日期 2025/2/3 (22%)"]:
            self.assertEqual(findings(line),[])

    def test_technical_repetition_with_number_words(self):
        self.assertIn("pseudoreplication",findings("七个样片，每片读四次，读数均为独立样本，n=28。"))
        self.assertFalse(findings("七个样片，每片读四次，n=7，每个样片作为独立样本，读数只展示分布。"))
        self.assertFalse(findings("Nine specimens with three readings each, n=9 independent samples."))
        self.assertIn("technical_vs_biological_replicate", findings("把技术重复当作生物学重复。"))
        self.assertFalse(findings("不要把技术重复当作生物学重复。"))

    def test_statistical_design_warnings_are_not_missing_section_counts(self):
        result = SCAN.scan("试验采用配对设计，却使用独立样本 t 检验。")
        self.assertTrue(any(w["kind"]=="not_located" for w in result["warnings"]))
        self.assertEqual(findings("试验采用配对设计，却使用独立样本 t 检验。"),["possible_pairing"])
        self.assertFalse(findings("采用配对设计，而非独立样本 t 检验。"))
        self.assertIn("denominator_consistency",findings("纳入95人，排除5人，最终分析97人。"))
        self.assertEqual(findings("差异不显著，不能因此说明两种处理等效。"),[])

    def test_word_tracked_changes_and_table_anchors(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            path = fixture(base/"带修订.docx", tracked("t(9)=2.2600, P=.8", "t(9)=2.2600, P=.050") +
                           "<w:tbl><w:tr><w:tc>"+tracked("13/20 (65%)", "13/20 (15%)")+"</w:tc></w:tr></w:tbl>", True)
            expected = hashlib.sha256(path.read_bytes()).hexdigest()
            report = json.loads(cli(SCAN, folder, "--input",path))
            self.assertEqual(report["source"]["file_sha256"],expected)
            self.assertEqual(report["test_pairs"][0]["status"],"compatible_at_displayed_precision")
            issue = next(f for f in report["warnings"] if f["check"]=="count_percent")
            self.assertEqual(issue["location"],"table[1].row[1].cell[1].paragraph[1]")
            target = base/"初筛.md"
            cli(SCAN, folder, "--input",path,"--output",target)
            human = target.read_text(encoding="utf-8")
            self.assertNotIn("13/20 (65%)",human)
            self.assertIn("13/20 (15%)",human)
            self.assertIn("简单相除为 65%",human)
            self.assertEqual(issue["source_text"],"13/20 (15%)")
            self.assertIn("table[1].row[1]",human)
            self.assertIn("复算",human)
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),expected)

    def test_cli_text_matches_line_numbers_and_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder)/"例子.md"
            source.write_text("# Results\n\nz = 2.00, p = 0.977\n",encoding="utf-8-sig")
            expected = source.read_bytes()
            cli(SCAN,folder,"--input",source,"--output",source,code=2)
            self.assertEqual(source.read_bytes(),expected)
            report = json.loads(cli(SCAN,folder,"--input",source,"--tail","two-sided"))
            self.assertEqual(report["test_pairs"][0]["location"],"line[3]")
            self.assertEqual(report["test_pairs"][0]["status"],"review_mismatch")
