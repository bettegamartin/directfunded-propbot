"""Schema export tests for the frozen synthetic plan."""

from __future__ import annotations

import ast
import json
import unittest
from pathlib import Path

from research.evidence.contract import ContractError, compare_configurations, validate_report
from research.synthetic.experiment import run_experiment
from research.synthetic.report import build_outputs

ROOT = Path(__file__).resolve().parents[3]
PACKAGE = ROOT / "research" / "synthetic"
# Readable Research modules live beside this package. The synthetic tree may
# import them. It still may not import a loader, a compressor, or the network.
PROJECT = {
    "qc_clock",
    "qc_constants",
    "qc_diagnose",
    "qc_history",
    "qc_hypotheses",
    "qc_report",
    "qc_session",
    "qc_variant_entry",
    "qc_variant_report",
    "qc_variant_rules",
    "qc_variant_walk",
    "research_cell",
    "research_entry",
    "variant_cell",
}
STDLIB = {
    "__future__",
    "argparse",
    "ast",
    "collections",
    "csv",
    "dataclasses",
    "datetime",
    "decimal",
    "hashlib",
    "io",
    "json",
    "math",
    "pathlib",
    "random",
    "subprocess",
    "sys",
    "types",
    "typing",
    "unittest",
    "zoneinfo",
}


class ReportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.data = run_experiment(seeds=(1, 2))
        cls.outputs = build_outputs(cls.data)
        cls.report = cls.outputs["report"]

    def test_small_plan_passes_schema_1_1(self) -> None:
        self.assertEqual(validate_report(self.report), [])
        self.assertFalse(self.report["provenance"]["live_evidence"])
        self.assertEqual(self.report["payout_meaning"], "simulated_eligibility")
        self.assertEqual(self.report["provenance"]["uncertainty"], "high")

    def test_shared_paths_keep_one_cohort_and_compare_rejects_it(self) -> None:
        cohorts = _cohorts(self.report, "repeat_base")
        self.assertEqual(len(set(cohorts.values())), 1)
        for configuration in self.report["configurations"]:
            seen = [scenario["cohort_fingerprint"] for scenario in configuration["scenarios"]]
            self.assertEqual(len(seen), len(set(seen)))
        with self.assertRaises(ContractError) as caught:
            compare_configurations(self.report, "no-trade", "trend-l20")
        self.assertIn(
            "A structural comparison is not a statistical pairing of one cohort.",
            caught.exception.errors[0],
        )

    def test_cost_stress_keeps_the_cohort_and_changes_the_assumption(self) -> None:
        base = _scenario(self.report, "trend-l20", "repeat_base")
        stressed = _scenario(self.report, "trend-l20-cost2x", "repeat_base")
        self.assertEqual(base["cohort_fingerprint"], stressed["cohort_fingerprint"])
        self.assertNotEqual(
            base["simulation"]["assumptions_id"],
            stressed["simulation"]["assumptions_id"],
        )
        self.assertEqual(stressed["evidence_class"], "stress")
        with self.assertRaises(ContractError) as caught:
            compare_configurations(self.report, "no-trade", "no-trade-cost2x")
        self.assertIn("evidence_class", caught.exception.errors[0])

    def test_paired_rows_join_every_shared_trial_and_leave_sampling_error_unknown(self) -> None:
        paired = self.outputs["paired"]
        self.assertEqual(paired["sampling_error"], "unknown")
        self.assertEqual(paired["statistical_test"], "not_performed")
        matched = [
            row
            for row in paired["rows"]
            if row["scenario_name"] == "repeat_base"
            and row["left_configuration_id"] == "no-trade"
            and row["right_configuration_id"] == "trend-l20"
            and row["horizon_days"] == 180
        ]
        self.assertEqual(len(matched), 1)
        self.assertEqual(matched[0]["joined_trials"], 2)
        self.assertEqual(matched[0]["unjoined_trials"], 0)

    def test_activity_stays_outside_the_schema_and_no_trade_is_flat(self) -> None:
        self.assertNotIn("mean_fills", json_text(self.report))
        quiet = next(
            row
            for row in self.outputs["activity"]["rows"]
            if row["configuration_id"] == "no-trade" and row["scenario_name"] == "repeat_null"
        )
        self.assertEqual(quiet["mean_fills"], 0)
        self.assertEqual(quiet["mean_round_trips"], 0)

    def test_rank_is_net_cash_not_gross_and_names_the_denominator(self) -> None:
        rank = self.outputs["rank"]
        self.assertEqual(rank["net_cash_denominator"], "per_initial_trial")
        self.assertEqual(rank["uncertainty"], "high")
        self.assertIn("not a strategy selection", rank["disclaimer"])
        gross_winner = _config("high-gross", net=-50, gross=999, failure=0, repeat=0)
        net_winner = _config("better-net", net=-1, gross=0, failure=0, repeat=0)
        order = build_rank_ids({"configurations": [gross_winner, net_winner]})
        self.assertEqual(order, ["better-net", "high-gross"])

    def test_rerunning_the_same_seeds_matches(self) -> None:
        again = build_outputs(run_experiment(seeds=(1, 2)))
        self.assertEqual(again["report"], self.report)
        self.assertEqual(again["paired"], self.outputs["paired"])

    def test_committed_report_matches_the_frozen_run(self) -> None:
        report = json.loads((ROOT / "research/synthetic/baseline/report.json").read_text(encoding="utf-8"))
        self.assertEqual(validate_report(report), [])
        self.assertEqual(len(report["configurations"]), 10)
        horizon = _horizon(report, "no-trade", "repeat_base", 180)
        self.assertEqual(horizon["trial_count"], 16)
        self.assertEqual(horizon["net_cash"]["mean"]["value"], -100.0)
        self.assertEqual(horizon["outcomes"]["surviving_without_payout"]["count"], 16)
        paid = _horizon(report, "diversify-l20", "repeat_base", 180)
        self.assertEqual(paid["outcomes"]["first_eligible_payout"]["count"], 1)
        self.assertEqual(paid["outcomes"]["failure"]["count"], 15)
        self.assertEqual(paid["outcomes"]["failure_after_payout"]["count"], 1)
        self.assertEqual(paid["net_cash"]["mean"]["value"], -56.375)
        with self.assertRaises(ContractError) as caught:
            compare_configurations(report, "no-trade", "trend-l20")
        self.assertIn(
            "A structural comparison is not a statistical pairing of one cohort.",
            caught.exception.errors[0],
        )

    def test_modules_stay_on_the_standard_library(self) -> None:
        for path in PACKAGE.rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    names = [alias.name.split(".")[0] for alias in node.names]
                elif isinstance(node, ast.ImportFrom) and node.module:
                    names = [node.module.split(".")[0]]
                else:
                    continue
                for name in names:
                    self.assertIn(name, STDLIB | {"research"} | PROJECT, path.name)

    def test_new_seed_ranges_do_not_reuse_the_baseline_chrono_seed(self) -> None:
        from research.synthetic.spec import (
            BASELINE_CHRONO_SEED,
            BASELINE_REPEAT_SEEDS,
            DEV_SEEDS,
            EVAL_CHRONO_SEED,
            EVAL_SEEDS,
        )

        self.assertIn(BASELINE_CHRONO_SEED, BASELINE_REPEAT_SEEDS)
        self.assertTrue(set(DEV_SEEDS).isdisjoint(EVAL_SEEDS))
        self.assertTrue(set(DEV_SEEDS).isdisjoint(BASELINE_REPEAT_SEEDS))
        self.assertTrue(set(EVAL_SEEDS).isdisjoint(BASELINE_REPEAT_SEEDS))
        self.assertNotIn(EVAL_CHRONO_SEED, EVAL_SEEDS)
        self.assertNotIn(EVAL_CHRONO_SEED, DEV_SEEDS)
        self.assertNotIn(BASELINE_CHRONO_SEED, EVAL_SEEDS)
        self.assertEqual(len(EVAL_SEEDS), 256)
        self.assertEqual(len(DEV_SEEDS), 32)


def _cohorts(report: dict, scenario_name: str) -> dict[str, str]:
    found = {}
    for configuration in report["configurations"]:
        if configuration["configuration_id"].endswith("-cost2x"):
            continue
        scenario = _scenario(report, configuration["configuration_id"], scenario_name)
        found[configuration["configuration_id"]] = scenario["cohort_fingerprint"]
    return found


def _scenario(report: dict, configuration_id: str, scenario_name: str) -> dict:
    configuration = next(
        item for item in report["configurations"] if item["configuration_id"] == configuration_id
    )
    return next(item for item in configuration["scenarios"] if item["scenario_name"] == scenario_name)


def _horizon(report: dict, configuration_id: str, scenario_name: str, day: int) -> dict:
    scenario = _scenario(report, configuration_id, scenario_name)
    return next(item for item in scenario["horizons"] if item["horizon_days"] == day)


def _config(name: str, net: float, gross: float, failure: int, repeat: float) -> dict:
    return {
        "configuration_id": name,
        "scenarios": [
            {
                "scenario_name": "repeat_base",
                "horizons": [
                    {
                        "horizon_days": 180,
                        "trial_count": 10,
                        "outcomes": {
                            "first_eligible_payout": {"count": 0},
                            "failure": {"count": failure},
                            "surviving_without_payout": {"count": 10 - failure},
                            "failure_after_payout": {"count": 0},
                        },
                        "net_cash": {
                            "mean": {"value": net},
                            "median": {"value": net},
                        },
                        "repeated_payouts": {"mean_count_per_trial": {"value": repeat}},
                        "gross_payouts": {"mean_per_initial_trial": {"value": gross}},
                    }
                ],
            }
        ],
    }


def build_rank_ids(report: dict) -> list[str]:
    from research.synthetic.report import build_rank

    return [row["configuration_id"] for row in build_rank(report)["order"]]


def json_text(report: dict) -> str:
    return json.dumps(report)


if __name__ == "__main__":
    unittest.main()
