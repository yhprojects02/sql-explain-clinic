import json
import unittest

from app.analyzer import analyze_plan
from app.presets import get_presets


class TestSqlExplainClinic(unittest.TestCase):
    def setUp(self) -> None:
        self.presets = {p.id: p for p in get_presets()}

    def test_presets_count(self) -> None:
        self.assertEqual(len(self.presets), 4)

    def test_einvoice_seq_scan_triggers_critical(self) -> None:
        p = self.presets["einvoice-seq-scan"]
        res = analyze_plan(p.label, p.planJson)
        self.assertEqual(res.verdict, "CRITICAL_SLOW")
        rules = {f.rule for f in res.findings}
        self.assertIn("SEQ_SCAN_LARGE_FILTER", rules)
        self.assertIn("ROW_ESTIMATE_DRIFT", rules)
        self.assertIn("LOW_BUFFER_HIT_RATIO", rules)
        self.assertIn("CREATE INDEX CONCURRENTLY", res.remediationSql)
        self.assertIn("ANALYZE einvoice_submissions;", res.remediationSql)

    def test_property_disk_sort_spill_detected(self) -> None:
        p = self.presets["property-disk-sort"]
        res = analyze_plan(p.label, p.planJson)
        self.assertEqual(res.verdict, "CRITICAL_SLOW")
        rules = {f.rule for f in res.findings}
        self.assertIn("DISK_SORT_SPILL", rules)
        self.assertIn("SET LOCAL work_mem = '64MB';", res.remediationSql)
        self.assertLess(res.healthScore, 50)

    def test_webhook_nested_loop_and_heap_fetches(self) -> None:
        p = self.presets["webhook-nested-loop"]
        res = analyze_plan(p.label, p.planJson)
        rules = {f.rule for f in res.findings}
        self.assertIn("NESTED_LOOP_AMPLIFICATION", rules)
        self.assertIn("INDEX_ONLY_HEAP_FETCHES", rules)
        self.assertIn("VACUUM (ANALYZE) webhook_endpoints;", res.remediationSql)

    def test_optimal_plan_returns_optimal(self) -> None:
        p = self.presets["optimal-covering-index"]
        res = analyze_plan(p.label, p.planJson)
        self.assertEqual(res.verdict, "OPTIMAL_PLAN")
        self.assertEqual(res.healthScore, 100)
        self.assertEqual(len(res.findings), 0)
        self.assertGreater(res.metrics.bufferHitPct, 99.0)

    def test_hash_batch_spill_detection(self) -> None:
        raw = json.dumps(
            {
                "Plan": {
                    "Node Type": "Hash Join",
                    "Actual Total Time": 120.0,
                    "Actual Loops": 1,
                    "Plan Rows": 1000,
                    "Actual Rows": 1000,
                    "Plans": [
                        {
                            "Node Type": "Hash",
                            "Hash Batches": 8,
                            "Actual Total Time": 55.0,
                            "Actual Loops": 1,
                            "Plan Rows": 1000,
                            "Actual Rows": 1000,
                        }
                    ],
                },
                "Execution Time": 120.0,
            }
        )
        res = analyze_plan("Hash Spill Test", raw)
        self.assertEqual(res.verdict, "NEEDS_TUNING")
        self.assertTrue(any(f.rule == "HASH_BATCH_SPILL" for f in res.findings))

    def test_invalid_json_raises_value_error(self) -> None:
        with self.assertRaises(ValueError):
            analyze_plan("Bad JSON", "{not-json")

    def test_missing_plan_key_raises_value_error(self) -> None:
        with self.assertRaises(ValueError):
            analyze_plan("Missing Plan", "{}")


if __name__ == "__main__":
    unittest.main()
