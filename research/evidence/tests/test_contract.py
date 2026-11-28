"""Synthetic contract tests for the feasibility evidence validator."""

from __future__ import annotations

import ast
import copy
import json
import subprocess
import sys
import unittest
from pathlib import Path

from research.evidence import contract as evidence_contract
from research.evidence.contract import (
    DISCLAIMER,
    SCHEMA_VERSION,
    ContractError,
    compare_configurations,
    load_report_text,
    validate_report,
)

ROOT = Path(__file__).resolve().parents[3]
FIXTURES = ROOT / "research" / "evidence" / "fixtures"
LIBRARY = [
    ROOT / "research" / "evidence" / "contract.py",
    ROOT / "research" / "evidence" / "cli.py",
    ROOT / "research" / "evidence" / "__main__.py",
    ROOT / "research" / "evidence" / "__init__.py",
]
STDLIB_ROOTS = {
    "__future__",
    "argparse",
    "json",
    "math",
    "pathlib",
    "sys",
    "typing",
}


def load_fixture(name: str):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "research.evidence", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )


class ValidatorTests(unittest.TestCase):
    def test_positive_fixture_is_valid_and_unmodified(self) -> None:
        report = load_fixture("positive_synthetic.json")
        before = json.dumps(report, sort_keys=True)
        self.assertEqual(validate_report(report), [])
        self.assertEqual(json.dumps(report, sort_keys=True), before)
        self.assertEqual(report["schema_version"], SCHEMA_VERSION)
        self.assertFalse(report["provenance"]["live_evidence"])
        days = {
            horizon["horizon_days"]
            for config in report["configurations"]
            for scenario in config["scenarios"]
            for horizon in scenario["horizons"]
        }
        self.assertEqual(days, {30, 60, 90, 180})
        for config in report["configurations"]:
            for scenario in config["scenarios"]:
                self.assertEqual(scenario["evidence_class"], "synthetic")
                rates = [
                    horizon["outcomes"]["first_eligible_payout"]["count"] / horizon["trial_count"]
                    for horizon in scenario["horizons"]
                ]
                self.assertEqual(rates, sorted(rates))

    def test_positive_cli_validate(self) -> None:
        result = run_cli("validate", "research/evidence/fixtures/positive_synthetic.json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        self.assertIn(
            f"valid schema_version={SCHEMA_VERSION} report_id=synth-positive configurations=2 scenarios=2 horizons=8",
            result.stdout,
        )
        self.assertIn(DISCLAIMER, result.stdout)

    def test_positive_compare_matches_counts(self) -> None:
        report = load_fixture("positive_synthetic.json")
        result = compare_configurations(report, "cfg-alpha", "cfg-beta")
        self.assertTrue(result["structurally_comparable"])
        self.assertEqual(result["disclaimer"], DISCLAIMER)
        self.assertEqual(result["comparison_kind"], "structural_field_match")
        self.assertIs(result["statistical_pairing"], False)
        self.assertIn("not a statistical pairing", result["cohort_note"])
        self.assertIn("Equal trial counts", result["cohort_note"])
        self.assertNotIn("verdict", result)
        self.assertEqual(len(result["pairs"]), 4)
        alpha = {item["horizon_days"]: item for item in report["configurations"][0]["scenarios"][0]["horizons"]}
        beta = {item["horizon_days"]: item for item in report["configurations"][1]["scenarios"][0]["horizons"]}
        for pair in result["pairs"]:
            self.assertEqual(pair["incomparable_metrics"], [])
            self.assertEqual(pair["evidence_class"], "synthetic")
            day = pair["horizon_days"]
            for key, metric_name in (
                ("first_eligible_payout", "first_eligible_payout_rate"),
                ("failure", "failure_rate"),
                ("surviving_without_payout", "surviving_without_payout_rate"),
            ):
                left_rate = alpha[day]["outcomes"][key]["count"] / alpha[day]["trial_count"]
                right_rate = beta[day]["outcomes"][key]["count"] / beta[day]["trial_count"]
                metric = pair["metrics"][metric_name]
                self.assertEqual(metric["derived_from"], "outcome_counts")
                self.assertEqual(metric["left_rate"], round(left_rate, 10))
                self.assertEqual(metric["right_rate"], round(right_rate, 10))
                self.assertEqual(metric["right_minus_left"], round(right_rate - left_rate, 10))

    def test_positive_compare_cli(self) -> None:
        result = run_cli(
            "compare",
            "research/evidence/fixtures/positive_synthetic.json",
            "--left",
            "cfg-alpha",
            "--right",
            "cfg-beta",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["disclaimer"], DISCLAIMER)
        flat_keys = " ".join(_keys(payload))
        for banned in ("verdict", "winner", "score", "approved", "edge"):
            self.assertNotIn(banned, flat_keys)
        self.assertNotIn("recommend", result.stdout.lower())
        self.assertNotIn("ready to trade", result.stdout.lower())

    def test_stress_fixture(self) -> None:
        report = load_fixture("stress_scenario.json")
        self.assertEqual(validate_report(report), [])
        self.assertEqual(report["configurations"][0]["scenarios"][0]["evidence_class"], "stress")
        self.assertEqual(report["provenance"]["data_origin"], "synthetic_fixture")
        self.assertFalse(report["provenance"]["live_evidence"])
        result = run_cli("validate", "research/evidence/fixtures/stress_scenario.json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("report_id=synth-stress", result.stdout)

    def test_explicit_missing_data_is_valid_and_stays_unknown(self) -> None:
        report = load_fixture("missing_explicit.json")
        self.assertEqual(validate_report(report), [])
        horizon = report["configurations"][0]["scenarios"][0]["horizons"][0]
        unknown_nodes = [
            horizon["outcomes"]["failure_after_payout"],
            horizon["conditional_median_days_to_first_payout"],
            horizon["costs_and_fees"]["variable_fees"],
            horizon["costs_and_fees"]["total"],
            horizon["net_cash"]["median"],
            horizon["net_cash"]["mean"],
            horizon["gross_payouts"]["mean_per_initial_trial"],
            horizon["expected_fee_cost_per_success"]["mean"],
            horizon["repeated_payouts"]["share_with_two_or_more"],
        ]
        for node in unknown_nodes:
            self.assertEqual(node["status"], "unknown")
            self.assertNotIn("value", node)
            self.assertNotIn("count", node)
            self.assertGreaterEqual(len(node["reason"]), 12)

    def test_explicit_missing_metric_is_incomparable(self) -> None:
        report = load_fixture("positive_synthetic.json")
        report["configurations"][1]["scenarios"][0]["horizons"][0]["net_cash"]["median"] = {
            "status": "unknown",
            "reason": "Net cash was not computed for this arm.",
        }
        result = compare_configurations(report, "cfg-alpha", "cfg-beta")
        first = result["pairs"][0]
        names = [item["metric"] for item in first["incomparable_metrics"]]
        self.assertIn("net_cash.median", names)
        gap = next(item for item in first["incomparable_metrics"] if item["metric"] == "net_cash.median")
        self.assertEqual(gap["left_status"], "known")
        self.assertEqual(gap["right_status"], "unknown")
        self.assertNotIn("right", first["metrics"].get("net_cash.median", {}))
        self.assertNotIn("net_cash.median", first["metrics"])

    def test_silent_missing_data_is_rejected(self) -> None:
        errors = validate_report(load_fixture("missing_silent.json"))
        self.assertTrue(errors)
        joined = "\n".join(errors)
        self.assertIn("failure", joined)
        self.assertIn("refusing to treat the omission as zero", joined)
        self.assertIn("conditional_median_days_to_first_payout", joined)
        self.assertIn("cumulative_payout_incidence", joined)
        self.assertIn("limitations", joined)
        result = run_cli("validate", "research/evidence/fixtures/missing_silent.json")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")

    def test_inconsistent_fixture_reports_each_contradiction(self) -> None:
        errors = validate_report(load_fixture("inconsistent.json"))
        joined = "\n".join(errors)
        for snippet in (
            "failure_after_payout.count",
            "conditional_median",
            "fixed_fees + variable_fees",
            "remaining_cushion",
            "mean_count_per_trial",
            "share_with_two_or_more",
            "first-payout trial share plus the repeat share",
            "first_eligible_payout count decreased",
            "failure_after_payout count decreased",
        ):
            self.assertIn(snippet, joined, joined)
        result = run_cli("validate", "research/evidence/fixtures/inconsistent.json")
        self.assertEqual(result.returncode, 1)
        self.assertGreaterEqual(len(errors), 7)

    def test_malformed_fixture_fails_closed(self) -> None:
        errors = validate_report(load_fixture("malformed.json"))
        joined = "\n".join(errors)
        for snippet in (
            "schema_version",
            "currency",
            "fraction",
            "payout_meaning",
            "live_evidence",
            "evidence_class",
            "horizon_days",
            "trial_count",
            "public-safe",
        ):
            self.assertIn(snippet, joined, joined)
        result = run_cli("validate", "research/evidence/fixtures/malformed.json")
        self.assertEqual(result.returncode, 1)

    def test_incomparable_horizons_are_rejected(self) -> None:
        report = load_fixture("incomparable.json")
        self.assertEqual(validate_report(report), [])
        with self.assertRaises(ContractError) as caught:
            compare_configurations(report, "cfg-alpha", "cfg-beta")
        self.assertIn("horizons", caught.exception.errors[0])
        result = run_cli(
            "compare",
            "research/evidence/fixtures/incomparable.json",
            "--left",
            "cfg-alpha",
            "--right",
            "cfg-beta",
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn("incomparable", result.stderr)
        self.assertEqual(result.stdout, "")

    def test_incomparable_scenario_names_and_evidence_classes(self) -> None:
        renamed = load_fixture("positive_synthetic.json")
        renamed["configurations"][1]["scenarios"][0]["scenario_name"] = "alternate"
        self.assertEqual(validate_report(renamed), [])
        with self.assertRaises(ContractError) as caught:
            compare_configurations(renamed, "cfg-alpha", "cfg-beta")
        self.assertIn("scenario names differ", caught.exception.errors[0])

        reclassed = load_fixture("positive_synthetic.json")
        reclassed["configurations"][1]["scenarios"][0]["evidence_class"] = "stress"
        self.assertEqual(validate_report(reclassed), [])
        with self.assertRaises(ContractError) as caught:
            compare_configurations(reclassed, "cfg-alpha", "cfg-beta")
        self.assertIn("evidence_class", caught.exception.errors[0])

    def test_compare_rejects_missing_and_identical_ids(self) -> None:
        report = load_fixture("stress_scenario.json")
        with self.assertRaises(ContractError) as missing:
            compare_configurations(report, "cfg-stress", "cfg-missing")
        self.assertIn("unknown configuration_id", missing.exception.errors[0])
        with self.assertRaises(ContractError) as same:
            compare_configurations(report, "cfg-stress", "cfg-stress")
        self.assertIn("itself", same.exception.errors[0])

    def test_compare_of_invalid_report_does_not_emit_deltas(self) -> None:
        report = load_fixture("inconsistent.json")
        with self.assertRaises(ContractError) as caught:
            compare_configurations(report, "cfg-inconsistent", "cfg-inconsistent")
        self.assertEqual(caught.exception.errors[0], "report failed validation")

    def test_probability_must_match_counts_when_present(self) -> None:
        report = load_fixture("stress_scenario.json")
        payout = report["configurations"][0]["scenarios"][0]["horizons"][0]["outcomes"][
            "first_eligible_payout"
        ]
        original = copy.deepcopy(report)
        del payout["probability"]
        self.assertEqual(validate_report(report), [])
        self.assertNotIn("probability", payout)

        report = original
        payout = report["configurations"][0]["scenarios"][0]["horizons"][0]["outcomes"][
            "first_eligible_payout"
        ]
        payout["probability"] = 0.9
        errors = validate_report(report)
        self.assertTrue(any("probability" in error for error in errors))

    def test_zero_successes_require_not_applicable_median(self) -> None:
        report = _one_horizon()
        horizon = report["configurations"][0]["scenarios"][0]["horizons"][0]
        horizon["trial_count"] = 100
        horizon["outcomes"]["first_eligible_payout"] = {
            "status": "known",
            "count": 0,
            "probability": 0,
        }
        horizon["outcomes"]["failure"] = {"status": "known", "count": 80, "probability": 0.8}
        horizon["outcomes"]["surviving_without_payout"] = {
            "status": "known",
            "count": 20,
            "probability": 0.2,
        }
        horizon["outcomes"]["failure_after_payout"] = {
            "status": "not_applicable",
            "reason": "No trial recorded a payout.",
        }
        horizon["conditional_median_days_to_first_payout"] = {
            "status": "not_applicable",
            "reason": "No trial recorded a first eligible payout.",
        }
        horizon["cumulative_payout_incidence"] = {"status": "known", "value": 0}
        horizon["repeated_payouts"]["mean_count_per_trial"] = {"status": "known", "value": 0}
        horizon["repeated_payouts"]["share_with_two_or_more"] = {"status": "known", "value": 0}
        horizon["gross_payouts"]["mean_per_initial_trial"] = {"status": "known", "value": 0}
        horizon["expected_fee_cost_per_success"]["mean"] = {
            "status": "not_applicable",
            "reason": "No trial recorded a first eligible payout.",
        }
        self.assertEqual(validate_report(report), [])

        invented = copy.deepcopy(report)
        invented["configurations"][0]["scenarios"][0]["horizons"][0][
            "conditional_median_days_to_first_payout"
        ] = {"status": "known", "value": 5}
        errors = validate_report(invented)
        self.assertTrue(any("conditional_median" in error for error in errors))

    def test_partition_cannot_be_unknown_or_short(self) -> None:
        report = _one_horizon()
        outcomes = report["configurations"][0]["scenarios"][0]["horizons"][0]["outcomes"]
        outcomes["failure"] = {
            "status": "unknown",
            "reason": "Failure was not broken out.",
        }
        errors = validate_report(report)
        self.assertTrue(any("failure" in error and "known" in error for error in errors))

        report = _one_horizon()
        outcomes = report["configurations"][0]["scenarios"][0]["horizons"][0]["outcomes"]
        outcomes["surviving_without_payout"]["count"] = 19
        outcomes["surviving_without_payout"]["probability"] = 0.19
        errors = validate_report(report)
        self.assertTrue(any("sum to" in error for error in errors))

    def test_monotonicity_and_shared_cohort(self) -> None:
        report = load_fixture("stress_scenario.json")
        later = report["configurations"][0]["scenarios"][0]["horizons"][1]
        later["outcomes"]["first_eligible_payout"] = {
            "status": "known",
            "count": 10,
            "probability": 0.02,
        }
        later["outcomes"]["failure"] = {"status": "known", "count": 480, "probability": 0.96}
        later["outcomes"]["surviving_without_payout"] = {
            "status": "known",
            "count": 10,
            "probability": 0.02,
        }
        later["outcomes"]["failure_after_payout"] = {
            "status": "known",
            "count": 2,
            "probability": 0.004,
        }
        later["cumulative_payout_incidence"] = {"status": "known", "value": 0.02}
        later["repeated_payouts"]["mean_count_per_trial"] = {"status": "known", "value": 0.02}
        later["repeated_payouts"]["share_with_two_or_more"] = {"status": "known", "value": 0}
        errors = validate_report(report)
        self.assertTrue(any("decreased" in error for error in errors), errors)

        shifted = load_fixture("stress_scenario.json")
        later = shifted["configurations"][0]["scenarios"][0]["horizons"][1]
        later["trial_count"] = 400
        later["outcomes"]["first_eligible_payout"] = {
            "status": "known",
            "count": 40,
            "probability": 0.1,
        }
        later["outcomes"]["failure"] = {"status": "known", "count": 350, "probability": 0.875}
        later["outcomes"]["surviving_without_payout"] = {
            "status": "known",
            "count": 10,
            "probability": 0.025,
        }
        later["outcomes"]["failure_after_payout"] = {
            "status": "known",
            "count": 15,
            "probability": 0.0375,
        }
        later["cumulative_payout_incidence"] = {"status": "known", "value": 0.1}
        later["repeated_payouts"]["mean_count_per_trial"] = {"status": "known", "value": 0.1}
        later["repeated_payouts"]["share_with_two_or_more"] = {"status": "known", "value": 0}
        errors = validate_report(shifted)
        self.assertTrue(any("does not prove" in error for error in errors), errors)
        self.assertFalse(any("decreased" in error for error in errors), errors)

    def test_schema_currency_and_live_claims(self) -> None:
        report = _one_horizon()
        report["schema_version"] = "0.9"
        self.assertTrue(any("schema_version" in error for error in validate_report(report)))

        report = _one_horizon()
        report["currency"] = "usd"
        self.assertTrue(any("currency" in error for error in validate_report(report)))

        report = _one_horizon()
        report["units"]["probability"] = "percent"
        self.assertTrue(any("fraction" in error for error in validate_report(report)))

        report = _one_horizon()
        report["provenance"]["live_evidence"] = True
        self.assertTrue(any("live_evidence" in error for error in validate_report(report)))

        report = _one_horizon()
        report["configurations"][0]["scenarios"][0]["evidence_class"] = "empirical"
        errors = validate_report(report)
        self.assertTrue(any("synthetic_fixture" in error for error in errors))

        report = _one_horizon()
        report["payout_meaning"] = "actual_payment"
        report["provenance"]["actual_payment_scope"] = "historical_record"
        errors = validate_report(report)
        self.assertTrue(any("simulated_eligibility" in error for error in errors))

    def test_redacted_historical_payment_shape_is_allowed(self) -> None:
        report = _one_horizon()
        report["report_id"] = "shape-actual-payment"
        report["payout_meaning"] = "actual_payment"
        report["provenance"]["data_origin"] = "redacted_local_export"
        report["provenance"]["actual_payment_scope"] = "historical_record"
        report["provenance"]["live_evidence"] = False
        report["configurations"][0]["scenarios"][0]["evidence_class"] = "empirical"
        report["provenance"]["limitations"] = [
            "In-memory shape check with invented counts. No historical payments are stored here."
        ]
        self.assertEqual(validate_report(report), [])

    def test_extra_field_duplicate_id_and_nonfinite_inputs(self) -> None:
        report = _one_horizon()
        report["notes"] = "not part of the contract"
        self.assertTrue(any("unknown field" in error for error in validate_report(report)))

        report = _one_horizon()
        report["configurations"].append(copy.deepcopy(report["configurations"][0]))
        errors = validate_report(report)
        self.assertTrue(any("duplicate identifier" in error for error in errors))

        report = _one_horizon()
        report["configurations"][0]["scenarios"][0]["horizons"][0]["horizon_days"] = 30.0
        self.assertTrue(any("horizon_days" in error for error in validate_report(report)))

        report = _one_horizon()
        report["configurations"][0]["scenarios"][0]["horizons"][0]["net_cash"]["median"]["value"] = float(
            "inf"
        )
        self.assertTrue(any("finite" in error for error in validate_report(report)))

        with self.assertRaises(ContractError) as duplicate:
            load_report_text('{"schema_version": "1.0", "schema_version": "1.0"}')
        self.assertIn("duplicate key", duplicate.exception.errors[0])

        with self.assertRaises(ContractError) as non_finite:
            load_report_text('{"value": NaN}')
        self.assertIn("non-finite", non_finite.exception.errors[0])

    def test_fee_policy_consistency(self) -> None:
        report = _one_horizon()
        policy = report["fee_replacement_policy"]
        policy["fee_disposition"] = "replaced_with_new_fee"
        policy["replacement_offered"] = {"status": "known", "value": False}
        errors = validate_report(report)
        self.assertTrue(any("replacement_offered" in error for error in errors))

        report = _one_horizon()
        policy = report["fee_replacement_policy"]
        policy["fee_disposition"] = "unknown"
        policy["replacement_offered"] = {"status": "known", "value": False}
        errors = validate_report(report)
        self.assertTrue(any("unknown" in error and "replacement_offered" in error for error in errors))

    def test_usage_errors_and_help(self) -> None:
        missing = run_cli("validate", "research/evidence/fixtures/does-not-exist.json")
        self.assertEqual(missing.returncode, 2)
        self.assertIn("rejected", missing.stderr)

        bad_path = Path("/tmp/evidence-not-json.json")
        bad_path.write_text("{", encoding="utf-8")
        try:
            parsed = run_cli("validate", str(bad_path))
        finally:
            bad_path.unlink(missing_ok=True)
        self.assertEqual(parsed.returncode, 2, parsed.stderr)
        self.assertIn("JSON parse error", parsed.stderr)

        help_result = run_cli("--help")
        self.assertEqual(help_result.returncode, 0)
        self.assertIn("validate", help_result.stdout)
        self.assertIn("compare", help_result.stdout)

    def test_library_imports_stay_in_the_standard_library(self) -> None:
        for path in LIBRARY:
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    modules = [alias.name.split(".")[0] for alias in node.names]
                elif isinstance(node, ast.ImportFrom):
                    if node.module is None:
                        continue
                    modules = [node.module.split(".")[0]]
                else:
                    continue
                for module in modules:
                    self.assertIn(module, STDLIB_ROOTS | {"research"}, f"{path.name} imports {module}")

    def test_count_monotonicity_and_repeat_bound(self) -> None:
        report = load_fixture("stress_scenario.json")
        later = report["configurations"][0]["scenarios"][0]["horizons"][1]
        later["outcomes"]["failure"] = {"status": "known", "count": 390, "probability": 0.78}
        later["outcomes"]["surviving_without_payout"] = {
            "status": "known",
            "count": 70,
            "probability": 0.14,
        }
        errors = validate_report(report)
        self.assertTrue(any("failure count decreased" in error for error in errors), errors)

        report = load_fixture("stress_scenario.json")
        later = report["configurations"][0]["scenarios"][0]["horizons"][1]
        later["outcomes"]["first_eligible_payout"] = {
            "status": "known",
            "count": 20,
            "probability": 0.04,
        }
        later["outcomes"]["failure"] = {"status": "known", "count": 400, "probability": 0.8}
        later["outcomes"]["surviving_without_payout"] = {
            "status": "known",
            "count": 80,
            "probability": 0.16,
        }
        later["cumulative_payout_incidence"] = {"status": "known", "value": 0.04}
        later["outcomes"]["failure_after_payout"] = {
            "status": "known",
            "count": 5,
            "probability": 0.01,
        }
        later["repeated_payouts"]["mean_count_per_trial"] = {"status": "known", "value": 0.04}
        later["repeated_payouts"]["share_with_two_or_more"] = {"status": "known", "value": 0}
        errors = validate_report(report)
        self.assertTrue(
            any("surviving_without_payout count increased" in error for error in errors),
            errors,
        )

        report = load_fixture("stress_scenario.json")
        later = report["configurations"][0]["scenarios"][0]["horizons"][1]
        later["outcomes"]["failure_after_payout"] = {
            "status": "known",
            "count": 1,
            "probability": 0.002,
        }
        errors = validate_report(report)
        self.assertTrue(
            any("failure_after_payout count decreased" in error for error in errors),
            errors,
        )

        report = load_fixture("stress_scenario.json")
        later = report["configurations"][0]["scenarios"][0]["horizons"][1]
        later["repeated_payouts"]["mean_count_per_trial"] = {"status": "known", "value": 0.085}
        errors = validate_report(report)
        self.assertTrue(any("plus the repeat share" in error for error in errors), errors)
        self.assertFalse(any("count decreased" in error for error in errors), errors)

    def test_comparable_inputs_are_declared_aliases(self) -> None:
        report = load_fixture("positive_synthetic.json")
        beta = report["configurations"][1]["scenarios"][0]
        beta["dataset_fingerprint"] = "dataset-other-arm"
        self.assertEqual(validate_report(report), [])
        with self.assertRaises(ContractError) as caught:
            compare_configurations(report, "cfg-alpha", "cfg-beta")
        self.assertIn("dataset_fingerprint", caught.exception.errors[0])

        report = load_fixture("positive_synthetic.json")
        beta = report["configurations"][1]["scenarios"][0]
        beta["simulation"]["simulator_version"] = "fixture-other"
        with self.assertRaises(ContractError) as caught:
            compare_configurations(report, "cfg-alpha", "cfg-beta")
        self.assertIn("simulator_version", caught.exception.errors[0])

        report = load_fixture("positive_synthetic.json")
        beta = report["configurations"][1]["scenarios"][0]
        beta["cohort_fingerprint"] = report["configurations"][0]["scenarios"][0]["cohort_fingerprint"]
        with self.assertRaises(ContractError) as caught:
            compare_configurations(report, "cfg-alpha", "cfg-beta")
        self.assertIn("statistical pairing", caught.exception.errors[0])

        report = load_fixture("positive_synthetic.json")
        copied = copy.deepcopy(report["configurations"][0]["scenarios"][0])
        copied["scenario_name"] = "other_case"
        report["configurations"][0]["scenarios"].append(copied)
        errors = validate_report(report)
        self.assertTrue(any("duplicate cohort fingerprint" in error for error in errors), errors)

    def test_net_cash_mean_stays_explicit(self) -> None:
        report = _one_horizon()
        horizon = report["configurations"][0]["scenarios"][0]["horizons"][0]
        del horizon["net_cash"]["mean"]
        errors = validate_report(report)
        self.assertTrue(any("refusing to invent a mean" in error for error in errors), errors)
        self.assertNotIn("mean", horizon["net_cash"])

        report = _one_horizon()
        horizon = report["configurations"][0]["scenarios"][0]["horizons"][0]
        horizon["net_cash"]["denominator"] = "per_success"
        horizon["gross_payouts"]["denominator"] = "per_success"
        errors = validate_report(report)
        self.assertTrue(any("per_initial_trial" in error for error in errors), errors)

        report = _one_horizon()
        horizon = report["configurations"][0]["scenarios"][0]["horizons"][0]
        horizon["net_cash"]["mean"] = {
            "status": "unknown",
            "reason": "Expected net cash was not computed.",
        }
        self.assertEqual(validate_report(report), [])
        self.assertNotIn("value", horizon["net_cash"]["mean"])

    def test_adversarial_numbers_reject_without_traceback(self) -> None:
        with self.assertRaises(ContractError) as huge:
            load_report_text('{"n": %s}' % ("9" * 40))
        self.assertTrue(any("digit" in error or "magnitude" in error for error in huge.exception.errors))

        for payload in ('{"n": 1e309}', '{"n": -1e309}', '{"n": 1e100000}', '{"n": NaN}'):
            with self.assertRaises(ContractError) as caught:
                load_report_text(payload)
            self.assertTrue(caught.exception.errors)
            self.assertNotIn("Traceback", "\n".join(caught.exception.errors))

        with self.assertRaises(ContractError) as nested:
            load_report_text("[" * 2000 + "]" * 2000)
        self.assertTrue(any("nesting" in error or "JSON parse error" in error for error in nested.exception.errors))

        report = _one_horizon()
        report["configurations"][0]["scenarios"][0]["horizons"][0]["trial_count"] = 10**20
        errors = validate_report(report)
        self.assertTrue(any("trial_count" in error and "integer" in error for error in errors), errors)

        report = _one_horizon()
        horizon = report["configurations"][0]["scenarios"][0]["horizons"][0]
        horizon["net_cash"]["mean"]["value"] = 10**30
        errors = validate_report(report)
        self.assertTrue(any("finite" in error or "magnitude" in error for error in errors), errors)

        with self.assertRaises(ContractError) as overflow:
            evidence_contract._safe_delta(10**400, 0)
        self.assertIn("overflow", overflow.exception.errors[0])

        bad_path = Path("/tmp/evidence-overflow.json")
        bad_path.write_text('{"value": 1e309}', encoding="utf-8")
        try:
            result = run_cli("validate", str(bad_path))
        finally:
            bad_path.unlink(missing_ok=True)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("rejected", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_fixtures_are_public_safe(self) -> None:
        for path in FIXTURES.glob("*.json"):
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("@", text, path.name)
            self.assertNotRegex(text, r"\d{8,}", path.name)
            for marker in ("password", "api_key", "secret", "broker", "account_number"):
                self.assertNotIn(marker, text.lower(), path.name)


def _one_horizon():
    report = load_fixture("stress_scenario.json")
    scenario = report["configurations"][0]["scenarios"][0]
    scenario["horizons"] = [scenario["horizons"][0]]
    return report


def _keys(value):
    if isinstance(value, dict):
        for key, item in value.items():
            yield str(key)
            yield from _keys(item)
    elif isinstance(value, list):
        for item in value:
            yield from _keys(item)


if __name__ == "__main__":
    unittest.main()
