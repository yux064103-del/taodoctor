import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from taodoctor import analyze, clean_rows, diagnose_log, gini, hhi, load_rows, render_html

HERE = Path(__file__).resolve().parents[1]


class TestCleaning(unittest.TestCase):
    def test_sample_cleaning(self):
        neurons, report = clean_rows(load_rows(HERE / "examples" / "metagraph_sample.csv"))
        self.assertEqual(report.rows_in, 12)
        self.assertEqual(report.rows_out, 10)          # 1 duplicate + 1 bad row
        self.assertEqual(report.duplicates_dropped, 1)
        self.assertEqual(len(report.bad_rows), 1)
        uid8 = [n for n in neurons if n.uid == 8][0]
        self.assertEqual(uid8.hotkey, "5MinG2")        # keep last duplicate
        uid2 = [n for n in neurons if n.uid == 2][0]
        self.assertAlmostEqual(uid2.incentive, 0.42)   # "42%" coerced
        uid0 = [n for n in neurons if n.uid == 0][0]
        self.assertAlmostEqual(uid0.stake, 12400.5)    # "12,400.5" coerced

    def test_alias_columns_and_json_shape(self):
        rows = [{"neuron_uid": "3", "total_stake": "10", "is_active": "yes"}]
        neurons, _ = clean_rows(rows)
        self.assertEqual(neurons[0].uid, 3)
        self.assertTrue(neurons[0].active)


class TestMetrics(unittest.TestCase):
    def test_hhi_bounds(self):
        self.assertAlmostEqual(hhi([1, 1, 1, 1]), 0.25)
        self.assertAlmostEqual(hhi([10, 0, 0]), 1.0)
        self.assertEqual(hhi([0, 0]), 0.0)

    def test_gini_bounds(self):
        self.assertAlmostEqual(gini([5, 5, 5]), 0.0)
        self.assertGreater(gini([0, 0, 100]), 0.6)

    def test_alerts_on_sample(self):
        neurons, _ = clean_rows(load_rows(HERE / "examples" / "metagraph_sample.csv"))
        summary = analyze(neurons)
        codes = {a["code"] for a in summary["alerts"]}
        self.assertIn("STALE", codes)          # uid 6/7 far behind max block
        self.assertIn("INACTIVE", codes)
        self.assertIn("CONCENTRATION", codes)  # top miner holds 42%
        self.assertIn("LOW_TRUST", codes)
        self.assertEqual(summary["validators"], 2)

    def test_empty_export_is_critical(self):
        summary = analyze([])
        self.assertEqual(summary["alerts"][0]["severity"], "critical")


class TestDiagnosis(unittest.TestCase):
    def test_sample_log(self):
        text = (HERE / "examples" / "miner_log_sample.txt").read_text(encoding="utf-8")
        issues = {f["issue"] for f in diagnose_log(text)}
        self.assertIn("GPU out of memory", issues)
        self.assertIn("Axon/endpoint not reachable", issues)
        self.assertIn("Weight setting failed", issues)

    def test_unknown_log_fallback(self):
        findings = diagnose_log("all quiet here\n")
        self.assertEqual(findings[0]["issue"], "No known pattern matched")


class TestReport(unittest.TestCase):
    def test_html_escapes_and_contains_alerts(self):
        neurons, cleaning = clean_rows(load_rows(HERE / "examples" / "metagraph_sample.csv"))
        page = render_html(analyze(neurons), cleaning, title="<script>x</script>")
        self.assertNotIn("<script>x</script>", page)
        self.assertIn("STALE", page)


if __name__ == "__main__":
    unittest.main()
