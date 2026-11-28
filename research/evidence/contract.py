"""Feasibility evidence contract, schema 1.1.

A report is an aggregated JSON summary. This module checks that summary.
It never fills in a missing number, and it never emits a trading verdict.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Callable, Mapping

SCHEMA_VERSION = "1.1"
MAX_BYTES = 2_000_000
MAX_CONFIGURATIONS = 50
MAX_SCENARIOS = 50
MAX_LIMITATIONS = 20
MAX_ABS_INTEGER = 2**53 - 1
MAX_INTEGER_DIGITS = 16
MAX_NUMBER_TOKEN_LENGTH = 64
MAX_JSON_DEPTH = 32
PROBABILITY_TOLERANCE = 1e-6
MONEY_TOLERANCE = 1e-6
RATE_TOLERANCE = 1e-6
DENOMINATOR_PER_INITIAL_TRIAL = "per_initial_trial"
DENOMINATOR_PER_SUCCESS = "per_first_eligible_payout"
COMPARISON_KIND = "structural_field_match"
COHORT_NOTE = (
    "This comparison matches declared scenario names, horizons, dataset fingerprints, "
    "and simulation identifiers. It is not a statistical pairing. "
    "Equal trial counts do not prove the trials are the same paths."
)

ALLOWED_HORIZONS = (30, 60, 90, 180)
EVIDENCE_CLASSES = ("empirical", "stress", "synthetic")
DATA_ORIGINS = ("synthetic_fixture", "redacted_local_export")
PAYOUT_MEANINGS = ("simulated_eligibility", "actual_payment")
PAYMENT_SCOPES = ("not_applicable", "historical_record")
UNCERTAINTY_LEVELS = ("low", "moderate", "high", "unknown")
FEE_DISPOSITIONS = (
    "retained_by_provider",
    "refunded_on_failure",
    "replaced_without_new_fee",
    "replaced_with_new_fee",
    "unknown",
)
REPLACEMENT_DISPOSITIONS = ("replaced_without_new_fee", "replaced_with_new_fee")
RETAINED_DISPOSITIONS = ("retained_by_provider", "refunded_on_failure")

STATUS_KNOWN = "known"
STATUS_UNKNOWN = "unknown"
STATUS_NOT_APPLICABLE = "not_applicable"
STATUSES = (STATUS_KNOWN, STATUS_UNKNOWN, STATUS_NOT_APPLICABLE)

DISCLAIMER = (
    "Descriptive differences only. This output is not a profitability verdict, "
    "a payout claim, or a trading approval."
)

_REPORT_KEYS = {
    "schema_version",
    "report_id",
    "currency",
    "units",
    "payout_meaning",
    "fee_replacement_policy",
    "provenance",
    "configurations",
}
_UNITS_KEYS = {"cash", "time", "probability"}
_PROVENANCE_KEYS = {
    "data_origin",
    "live_evidence",
    "uncertainty",
    "actual_payment_scope",
    "limitations",
}
_POLICY_KEYS = {"policy_id", "summary", "fee_disposition", "replacement_offered"}
_CONFIGURATION_KEYS = {"configuration_id", "scenarios"}
_SCENARIO_KEYS = {
    "scenario_name",
    "evidence_class",
    "cohort_fingerprint",
    "dataset_fingerprint",
    "simulation",
    "horizons",
}
_SIMULATION_KEYS = {"assumptions_id", "simulator_version", "assumptions_summary"}
_HORIZON_POLICY_KEYS = {"summary", "fee_disposition", "replacement_offered"}
_HORIZON_KEYS = {
    "horizon_days",
    "trial_count",
    "outcomes",
    "conditional_median_days_to_first_payout",
    "costs_and_fees",
    "gross_payouts",
    "expected_fee_cost_per_success",
    "horizon_replacement_policy",
    "net_cash",
    "remaining_cushion",
    "repeated_payouts",
    "cumulative_payout_incidence",
}
_OUTCOME_KEYS = {
    "first_eligible_payout",
    "failure",
    "surviving_without_payout",
    "failure_after_payout",
}
_PARTITION_KEYS = (
    "first_eligible_payout",
    "failure",
    "surviving_without_payout",
)
_COST_KEYS = {"fixed_fees", "variable_fees", "total"}
_NET_CASH_KEYS = {"denominator", "median", "mean"}
_GROSS_KEYS = {"denominator", "mean_per_initial_trial"}
_FEE_PER_SUCCESS_KEYS = {"denominator", "mean"}
_SINGLE_VALUE_KEYS = {"median"}
_REPEATED_KEYS = {"mean_count_per_trial", "share_with_two_or_more"}

Check = Callable[[Any], str | None]


class ContractError(Exception):
    """A report or comparison cannot be used."""

    def __init__(self, errors: list[str]):
        self.errors = list(errors)
        super().__init__("\n".join(self.errors))


class UsageError(ContractError):
    """The input could not be read as a JSON report."""


def load_report_text(text: str) -> Any:
    try:
        _reject_deep_nesting(text)
        return json.loads(
            text,
            object_pairs_hook=_reject_duplicate_keys,
            parse_constant=_reject_non_finite,
            parse_int=_parse_int,
            parse_float=_parse_float,
        )
    except json.JSONDecodeError as exc:
        raise UsageError(
            [f"JSON parse error: {exc.msg} at line {exc.lineno} column {exc.colno}"]
        ) from exc
    except RecursionError as exc:
        raise UsageError(["JSON parse error: nesting limit exceeded"]) from exc
    except (ValueError, OverflowError, ArithmeticError) as exc:
        raise UsageError([f"JSON parse error: {exc}"]) from exc


def load_report_path(path: Path) -> Any:
    try:
        size = path.stat().st_size
    except OSError as exc:
        raise UsageError([f"{path}: {exc.strerror or exc}"]) from exc
    if size > MAX_BYTES:
        raise UsageError([f"{path}: file exceeds {MAX_BYTES} bytes"])
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise UsageError([f"{path}: {exc.strerror or exc}"]) from exc
    except UnicodeError as exc:
        raise UsageError([f"{path}: file is not UTF-8 ({exc})"]) from exc
    return load_report_text(text)


def validate_report(report: Any) -> list[str]:
    """Return contract errors. An empty list means the report is valid.

    The report object is not modified. Missing numbers stay missing.
    """

    errors: list[str] = []
    _validate_report(report, errors)
    return errors


def compare_configurations(report: Any, left_id: str, right_id: str) -> dict[str, Any]:
    """Compare two configurations that share scenario names and horizons.

    Raises ContractError when the report is invalid or the pair is not comparable.
    A successful result lists numeric deltas and, separately, metrics that stay
    incomparable because a side is unknown or not applicable.
    """

    errors = validate_report(report)
    if errors:
        raise ContractError(["report failed validation", *errors])
    return _compare(report, left_id, right_id)


def _reject_deep_nesting(text: str) -> None:
    depth = 0
    in_string = False
    escape = False
    for character in text:
        if in_string:
            if escape:
                escape = False
            elif character == "\\":
                escape = True
            elif character == '"':
                in_string = False
            continue
        if character == '"':
            in_string = True
            continue
        if character in "{[":
            depth += 1
            if depth > MAX_JSON_DEPTH:
                raise ValueError(f"JSON nesting exceeds {MAX_JSON_DEPTH}")
        elif character in "}]":
            depth -= 1


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj: dict[str, Any] = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"duplicate key {key!r}")
        obj[key] = value
    return obj


def _reject_non_finite(name: str) -> None:
    raise ValueError(f"non-finite number {name}")


def _parse_int(text: str) -> int:
    body = text[1:] if text.startswith("-") else text
    if len(body) > MAX_INTEGER_DIGITS:
        raise ValueError(f"integer exceeds {MAX_INTEGER_DIGITS} digits")
    try:
        value = int(text, 10)
    except (ValueError, OverflowError) as exc:
        raise ValueError("invalid integer") from exc
    if abs(value) > MAX_ABS_INTEGER:
        raise ValueError(f"integer magnitude exceeds {MAX_ABS_INTEGER}")
    return value


def _parse_float(text: str) -> float:
    if len(text) > MAX_NUMBER_TOKEN_LENGTH:
        raise ValueError("number token is too long")
    try:
        value = float(text)
    except (ValueError, OverflowError) as exc:
        raise ValueError("numeric overflow") from exc
    if not math.isfinite(value) or abs(value) > MAX_ABS_INTEGER:
        raise ValueError(f"non-finite or out-of-range number {text[:32]}")
    return value


def _validate_report(report: Any, errors: list[str]) -> None:
    if not isinstance(report, dict):
        errors.append("$: expected a JSON object")
        return
    _forbid_unknown(report, _REPORT_KEYS, "$", errors)
    if report.get("schema_version") != SCHEMA_VERSION:
        errors.append(f"$.schema_version: expected {SCHEMA_VERSION!r}")
    _require_public_id(report.get("report_id"), "$.report_id", errors)

    currency = report.get("currency")
    if not _is_currency(currency):
        errors.append("$.currency: expected a three-letter uppercase currency code")
        currency = None
    _validate_units(report.get("units"), currency, errors)

    payout_meaning = report.get("payout_meaning")
    if payout_meaning not in PAYOUT_MEANINGS:
        errors.append(
            "$.payout_meaning: expected 'simulated_eligibility' or 'actual_payment'"
        )
        payout_meaning = None

    _validate_policy(report.get("fee_replacement_policy"), errors)
    origin = _validate_provenance(report.get("provenance"), payout_meaning, errors)
    if origin == "synthetic_fixture" and payout_meaning == "actual_payment":
        errors.append(
            "$.payout_meaning: synthetic_fixture reports use simulated_eligibility"
        )
    _validate_configurations(report.get("configurations"), origin, errors)


def _validate_units(units: Any, currency: str | None, errors: list[str]) -> None:
    if not isinstance(units, dict):
        errors.append("$.units: expected an object")
        return
    _forbid_unknown(units, _UNITS_KEYS, "$.units", errors)
    if currency is not None and units.get("cash") != currency:
        errors.append("$.units.cash: expected the report currency")
    if units.get("time") != "calendar_days":
        errors.append("$.units.time: expected 'calendar_days'")
    if units.get("probability") != "fraction":
        errors.append("$.units.probability: expected 'fraction' on a 0 to 1 scale")


def _validate_policy(policy: Any, errors: list[str]) -> None:
    path = "$.fee_replacement_policy"
    if not isinstance(policy, dict):
        errors.append(f"{path}: expected an object")
        return
    _forbid_unknown(policy, _POLICY_KEYS, path, errors)
    if not _is_policy_id(policy.get("policy_id")):
        errors.append(
            f"{path}.policy_id: expected a lowercase identifier using letters, digits, and hyphens"
        )
    if not _is_phrase(policy.get("summary"), 20):
        errors.append(f"{path}.summary: expected a phrase of at least 20 characters")

    disposition = policy.get("fee_disposition")
    if disposition not in FEE_DISPOSITIONS:
        errors.append(
            f"{path}.fee_disposition: expected one of {', '.join(FEE_DISPOSITIONS)}"
        )
        disposition = None

    status, value = _parse_metric(
        policy.get("replacement_offered"),
        f"{path}.replacement_offered",
        errors,
        allowed=set(STATUSES),
        value_name="value",
        check=_bool_check,
    )
    _check_replacement_consistency(disposition, status, value, path, errors)


def _expect_known_bool(
    status: str | None,
    value: Any,
    expected: bool,
    path: str,
    disposition: str,
    errors: list[str],
) -> None:
    if status is None:
        return
    if status != STATUS_KNOWN:
        errors.append(
            f"{path}.replacement_offered.status: expected 'known' "
            f"when fee_disposition is {disposition}"
        )
        return
    if value is not expected:
        word = "true" if expected else "false"
        errors.append(
            f"{path}.replacement_offered.value: expected {word} "
            f"when fee_disposition is {disposition}"
        )


def _validate_provenance(
    provenance: Any, payout_meaning: str | None, errors: list[str]
) -> str | None:
    path = "$.provenance"
    if not isinstance(provenance, dict):
        errors.append(f"{path}: expected an object")
        return None
    _forbid_unknown(provenance, _PROVENANCE_KEYS, path, errors)

    origin = provenance.get("data_origin")
    if origin not in DATA_ORIGINS:
        errors.append(f"{path}.data_origin: expected one of {', '.join(DATA_ORIGINS)}")
        origin = None
    if provenance.get("live_evidence") is not False:
        errors.append(f"{path}.live_evidence: expected false")
    if provenance.get("uncertainty") not in UNCERTAINTY_LEVELS:
        errors.append(
            f"{path}.uncertainty: expected one of {', '.join(UNCERTAINTY_LEVELS)}"
        )

    scope = provenance.get("actual_payment_scope")
    if scope not in PAYMENT_SCOPES:
        errors.append(
            f"{path}.actual_payment_scope: expected one of {', '.join(PAYMENT_SCOPES)}"
        )
    elif payout_meaning == "simulated_eligibility" and scope != "not_applicable":
        errors.append(
            f"{path}.actual_payment_scope: expected 'not_applicable' "
            "when payout_meaning is simulated_eligibility"
        )
    elif payout_meaning == "actual_payment" and scope != "historical_record":
        errors.append(
            f"{path}.actual_payment_scope: expected 'historical_record' "
            "when payout_meaning is actual_payment"
        )

    limitations = provenance.get("limitations")
    if not isinstance(limitations, list) or not limitations:
        errors.append(f"{path}.limitations: expected a non-empty list of phrases")
    elif len(limitations) > MAX_LIMITATIONS:
        errors.append(f"{path}.limitations: expected at most {MAX_LIMITATIONS} phrases")
    else:
        for index, item in enumerate(limitations):
            if not _is_phrase(item, 20):
                errors.append(
                    f"{path}.limitations[{index}]: expected a phrase of at least 20 characters"
                )
    return origin


def _validate_configurations(configs: Any, origin: str | None, errors: list[str]) -> None:
    if not isinstance(configs, list) or not configs:
        errors.append("$.configurations: expected a non-empty list")
        return
    if len(configs) > MAX_CONFIGURATIONS:
        errors.append(
            f"$.configurations: expected at most {MAX_CONFIGURATIONS} configurations"
        )
        return

    seen: set[str] = set()
    for index, config in enumerate(configs):
        path = f"$.configurations[{index}]"
        if not isinstance(config, dict):
            errors.append(f"{path}: expected an object")
            continue
        _forbid_unknown(config, _CONFIGURATION_KEYS, path, errors)
        config_id = config.get("configuration_id")
        if not _is_public_id(config_id):
            errors.append(
                f"{path}.configuration_id: expected a public-safe identifier "
                "(no spaces, slashes, or '@')"
            )
        elif config_id in seen:
            errors.append(f"{path}.configuration_id: duplicate identifier {config_id!r}")
        else:
            seen.add(config_id)
        _validate_scenarios(config.get("scenarios"), f"{path}.scenarios", origin, errors)


def _validate_scenarios(
    scenarios: Any, path: str, origin: str | None, errors: list[str]
) -> None:
    if not isinstance(scenarios, list) or not scenarios:
        errors.append(f"{path}: expected a non-empty list")
        return
    if len(scenarios) > MAX_SCENARIOS:
        errors.append(f"{path}: expected at most {MAX_SCENARIOS} scenarios")
        return

    seen: set[str] = set()
    seen_cohorts: set[str] = set()
    for index, scenario in enumerate(scenarios):
        spath = f"{path}[{index}]"
        if not isinstance(scenario, dict):
            errors.append(f"{spath}: expected an object")
            continue
        _forbid_unknown(scenario, _SCENARIO_KEYS, spath, errors)
        name = scenario.get("scenario_name")
        if not _is_scenario_name(name):
            errors.append(
                f"{spath}.scenario_name: expected 1 to 64 characters starting with a "
                "letter and then using letters, digits, '_' or '-'"
            )
        elif name in seen:
            errors.append(f"{spath}.scenario_name: duplicate name {name!r}")
        else:
            seen.add(name)

        evidence = scenario.get("evidence_class")
        if evidence not in EVIDENCE_CLASSES:
            errors.append(
                f"{spath}.evidence_class: expected one of {', '.join(EVIDENCE_CLASSES)}"
            )
        elif origin == "synthetic_fixture" and evidence == "empirical":
            errors.append(
                f"{spath}.evidence_class: synthetic_fixture reports use 'synthetic' or 'stress'"
            )
        fingerprint = scenario.get("cohort_fingerprint")
        if not _is_public_id(fingerprint):
            errors.append(
                f"{spath}.cohort_fingerprint: expected a public-safe alias "
                "(no spaces, slashes, or '@')"
            )
            fingerprint = None
        elif fingerprint in seen_cohorts:
            errors.append(
                f"{spath}.cohort_fingerprint: duplicate cohort fingerprint {fingerprint!r}"
            )
        else:
            seen_cohorts.add(fingerprint)
        if not _is_public_id(scenario.get("dataset_fingerprint")):
            errors.append(
                f"{spath}.dataset_fingerprint: expected a public-safe alias "
                "(no spaces, slashes, or '@')"
            )
        _validate_simulation(scenario.get("simulation"), f"{spath}.simulation", errors)
        _validate_horizons(
            scenario.get("horizons"),
            f"{spath}.horizons",
            fingerprint if isinstance(fingerprint, str) else None,
            errors,
        )


def _validate_simulation(node: Any, path: str, errors: list[str]) -> None:
    if not isinstance(node, dict):
        errors.append(f"{path}: expected an object")
        return
    _forbid_unknown(node, _SIMULATION_KEYS, path, errors)
    if not _is_public_id(node.get("assumptions_id")):
        errors.append(f"{path}.assumptions_id: expected a public-safe alias")
    if not _is_public_id(node.get("simulator_version")):
        errors.append(f"{path}.simulator_version: expected a public-safe version alias")
    if not _is_phrase(node.get("assumptions_summary"), 20):
        errors.append(f"{path}.assumptions_summary: expected a phrase of at least 20 characters")


def _validate_horizons(
    horizons: Any, path: str, fingerprint: str | None, errors: list[str]
) -> None:
    if not isinstance(horizons, list) or not horizons:
        errors.append(f"{path}: expected a non-empty list")
        return

    parsed: list[dict[str, Any]] = []
    seen_days: set[int] = set()
    for index, horizon in enumerate(horizons):
        point = _validate_horizon(horizon, f"{path}[{index}]", errors)
        if point is None:
            continue
        day = point["day"]
        if day in seen_days:
            errors.append(f"{path}[{index}].horizon_days: duplicate horizon {day}")
            continue
        seen_days.add(day)
        parsed.append(point)

    if len(parsed) < 2:
        return
    trial_counts = {item["trials"] for item in parsed}
    declared = fingerprint if fingerprint is not None else "(missing)"
    if len(trial_counts) != 1:
        detail = ", ".join(
            f"{item['day']}:{item['trials']}" for item in sorted(parsed, key=lambda item: item["day"])
        )
        errors.append(
            f"{path}: trial_count differs across horizons that declare cohort fingerprint "
            f"{declared!r} ({detail}). Count monotonicity is checked only when those "
            "horizons share one trial count. An equal trial count does not prove the "
            "paths are the same."
        )
        return

    ordered = sorted(parsed, key=lambda item: item["day"])
    for earlier, later in zip(ordered, ordered[1:]):
        _reject_count_decrease(
            path,
            "first_eligible_payout",
            earlier,
            later,
            earlier["payout"],
            later["payout"],
            errors,
        )
        _reject_count_decrease(
            path,
            "failure",
            earlier,
            later,
            earlier["failure"],
            later["failure"],
            errors,
        )
        if later["surviving"] > earlier["surviving"]:
            errors.append(
                f"{path}: surviving_without_payout count increased from {earlier['surviving']} "
                f"at {earlier['day']} days to {later['surviving']} at {later['day']} days"
            )
        if (
            earlier["after_status"] == STATUS_KNOWN
            and later["after_status"] == STATUS_KNOWN
            and isinstance(earlier["after_count"], int)
            and isinstance(later["after_count"], int)
            and later["after_count"] < earlier["after_count"]
        ):
            errors.append(
                f"{path}: failure_after_payout count decreased from {earlier['after_count']} "
                f"at {earlier['day']} days to {later['after_count']} at {later['day']} days"
            )


def _reject_count_decrease(
    path: str,
    label: str,
    earlier: Mapping[str, Any],
    later: Mapping[str, Any],
    earlier_count: int,
    later_count: int,
    errors: list[str],
) -> None:
    if later_count < earlier_count:
        errors.append(
            f"{path}: {label} count decreased from {earlier_count} "
            f"at {earlier['day']} days to {later_count} at {later['day']} days"
        )


def _validate_horizon(horizon: Any, path: str, errors: list[str]) -> dict[str, Any] | None:
    if not isinstance(horizon, dict):
        errors.append(f"{path}: expected an object")
        return None
    _forbid_unknown(horizon, _HORIZON_KEYS, path, errors)

    day = horizon.get("horizon_days")
    day_ok = isinstance(day, int) and not isinstance(day, bool) and day in ALLOWED_HORIZONS
    if not day_ok:
        allowed = ", ".join(str(item) for item in ALLOWED_HORIZONS)
        errors.append(f"{path}.horizon_days: expected one of {allowed}")

    trials = horizon.get("trial_count")
    trial_problem = _trial_count_problem(trials)
    trials_ok = trial_problem is None
    if trial_problem is not None:
        errors.append(f"{path}.trial_count: {trial_problem}")
        trials = None

    outcomes = _validate_outcomes(horizon.get("outcomes"), f"{path}.outcomes", trials, errors)
    incidence = _validate_incidence(
        horizon.get("cumulative_payout_incidence"),
        f"{path}.cumulative_payout_incidence",
        outcomes,
        trials,
        errors,
    )
    _validate_median(
        horizon.get("conditional_median_days_to_first_payout"),
        f"{path}.conditional_median_days_to_first_payout",
        outcomes,
        day if day_ok else None,
        errors,
    )
    _validate_costs(horizon.get("costs_and_fees"), f"{path}.costs_and_fees", errors)
    _validate_gross_payouts(
        horizon.get("gross_payouts"),
        f"{path}.gross_payouts",
        outcomes,
        errors,
    )
    _validate_fee_per_success(
        horizon.get("expected_fee_cost_per_success"),
        f"{path}.expected_fee_cost_per_success",
        outcomes,
        errors,
    )
    _validate_horizon_policy(
        horizon.get("horizon_replacement_policy"),
        f"{path}.horizon_replacement_policy",
        errors,
    )
    _validate_net_cash(horizon.get("net_cash"), f"{path}.net_cash", errors)
    _validate_single_metric(
        horizon.get("remaining_cushion"),
        f"{path}.remaining_cushion",
        errors,
        minimum=0,
    )
    _validate_repeated(
        horizon.get("repeated_payouts"),
        f"{path}.repeated_payouts",
        outcomes,
        trials,
        errors,
    )

    if (
        day_ok
        and trials_ok
        and outcomes is not None
        and outcomes["partition_complete"]
        and incidence is not None
        and isinstance(outcomes.get("payout"), int)
        and isinstance(outcomes.get("failure"), int)
        and isinstance(outcomes.get("surviving"), int)
    ):
        return {
            "day": int(day),
            "trials": int(trials),
            "payout": outcomes["payout"],
            "failure": outcomes["failure"],
            "surviving": outcomes["surviving"],
            "after_status": outcomes.get("after_status"),
            "after_count": outcomes.get("after_count"),
        }
    return None


def _validate_outcomes(
    outcomes: Any, path: str, trials: int | None, errors: list[str]
) -> dict[str, Any] | None:
    if not isinstance(outcomes, dict):
        errors.append(f"{path}: expected an object")
        return None
    _forbid_unknown(outcomes, _OUTCOME_KEYS, path, errors)

    counts: dict[str, int | None] = {}
    for key in _PARTITION_KEYS:
        counts[key] = _parse_required_count(
            outcomes,
            key,
            path,
            errors,
            allowed={STATUS_KNOWN},
            trials=trials,
        )

    if "failure_after_payout" not in outcomes:
        errors.append(
            f"{path}.failure_after_payout: missing required field; "
            "refusing to treat the omission as zero"
        )
        after_status, after_count = None, None
    else:
        after_status, after_count = _parse_metric(
            outcomes.get("failure_after_payout"),
            f"{path}.failure_after_payout",
            errors,
            allowed=set(STATUSES),
            value_name="count",
            check=_count_check,
            allow_probability=True,
            trials=trials,
        )

    payout = counts.get("first_eligible_payout")
    if (
        after_status == STATUS_KNOWN
        and isinstance(after_count, int)
        and isinstance(payout, int)
        and after_count > payout
    ):
        errors.append(
            f"{path}.failure_after_payout.count: expected a count at or below "
            f"first_eligible_payout ({payout})"
        )
    if after_status == STATUS_KNOWN and payout == 0 and after_count not in (0, None):
        errors.append(
            f"{path}.failure_after_payout.count: expected 0 when first_eligible_payout is 0"
        )
    if after_status == STATUS_NOT_APPLICABLE and payout not in (0, None):
        errors.append(
            f"{path}.failure_after_payout.status: 'not_applicable' is valid only "
            "when first_eligible_payout is 0"
        )

    parts = [counts[key] for key in _PARTITION_KEYS]
    partition_complete = trials is not None and all(isinstance(part, int) for part in parts)
    if partition_complete:
        total = sum(int(part) for part in parts)
        if total != trials:
            rendered = "+".join(str(part) for part in parts)
            errors.append(
                f"{path}: outcome counts {rendered} sum to {total}, expected trial_count {trials}"
            )
            partition_complete = False

    return {
        "payout": payout if isinstance(payout, int) else None,
        "failure": counts["failure"] if isinstance(counts["failure"], int) else None,
        "surviving": (
            counts["surviving_without_payout"]
            if isinstance(counts["surviving_without_payout"], int)
            else None
        ),
        "after_status": after_status,
        "after_count": after_count if after_status == STATUS_KNOWN else None,
        "partition_complete": partition_complete,
    }


def _parse_required_count(
    outcomes: Mapping[str, Any],
    key: str,
    path: str,
    errors: list[str],
    *,
    allowed: set[str],
    trials: int | None,
) -> int | None:
    field = f"{path}.{key}"
    if key not in outcomes:
        errors.append(f"{field}: missing required field; refusing to treat the omission as zero")
        return None
    status, count = _parse_metric(
        outcomes.get(key),
        field,
        errors,
        allowed=allowed,
        value_name="count",
        check=_count_check,
        allow_probability=True,
        trials=trials,
    )
    if status == STATUS_KNOWN and isinstance(count, int):
        return count
    return None


def _validate_incidence(
    node: Any,
    path: str,
    outcomes: dict[str, Any] | None,
    trials: int | None,
    errors: list[str],
) -> float | None:
    if node is None:
        errors.append(f"{path}: missing required field; refusing to treat the omission as zero")
        return None
    status, value = _parse_metric(
        node,
        path,
        errors,
        allowed={STATUS_KNOWN},
        value_name="value",
        check=lambda item: _number_check(item, minimum=0, maximum=1),
    )
    payout = None if outcomes is None else outcomes.get("payout")
    if (
        status != STATUS_KNOWN
        or not isinstance(value, (int, float))
        or isinstance(value, bool)
        or not isinstance(payout, int)
        or trials is None
    ):
        return None
    rate = payout / trials
    if abs(float(value) - rate) > PROBABILITY_TOLERANCE:
        errors.append(
            f"{path}.value: expected the first_eligible_payout trial share "
            f"within {PROBABILITY_TOLERANCE}"
        )
        return None
    if outcomes is None or not outcomes.get("partition_complete"):
        return None
    return rate


def _validate_median(
    node: Any,
    path: str,
    outcomes: dict[str, Any] | None,
    day: int | None,
    errors: list[str],
) -> None:
    payout = None if outcomes is None else outcomes.get("payout")
    if payout == 0:
        allowed = {STATUS_NOT_APPLICABLE}
    elif isinstance(payout, int) and payout > 0:
        allowed = {STATUS_KNOWN, STATUS_UNKNOWN}
    else:
        allowed = {STATUS_UNKNOWN}

    if node is None:
        errors.append(f"{path}: missing required field; refusing to invent a median")
        return

    def check(value: Any) -> str | None:
        problem = _number_check(value, exclusive_minimum=0)
        if problem:
            return problem
        if day is not None and float(value) > day:
            return f"expected a value at or below the {day}-day horizon"
        return None

    status, _value = _parse_metric(
        node,
        path,
        errors,
        allowed=allowed,
        value_name="value",
        check=check,
    )
    if payout == 0 and status not in (None, STATUS_NOT_APPLICABLE):
        errors.append(
            f"{path}.status: expected 'not_applicable' when first_eligible_payout is 0"
        )


def _validate_gross_payouts(
    node: Any, path: str, outcomes: dict[str, Any] | None, errors: list[str]
) -> None:
    if not isinstance(node, dict):
        errors.append(f"{path}: expected an object")
        return
    _forbid_unknown(node, _GROSS_KEYS, path, errors)
    _require_denominator(node.get("denominator"), path, DENOMINATOR_PER_INITIAL_TRIAL, errors)
    if "mean_per_initial_trial" not in node:
        errors.append(
            f"{path}.mean_per_initial_trial: missing required field; refusing to invent a mean"
        )
        return
    status, value = _parse_metric(
        node.get("mean_per_initial_trial"),
        f"{path}.mean_per_initial_trial",
        errors,
        allowed={STATUS_KNOWN, STATUS_UNKNOWN},
        value_name="value",
        check=lambda item: _number_check(item, minimum=0),
    )
    payout = None if outcomes is None else outcomes.get("payout")
    if (
        payout == 0
        and status == STATUS_KNOWN
        and isinstance(value, (int, float))
        and not isinstance(value, bool)
        and abs(float(value)) > RATE_TOLERANCE
    ):
        errors.append(
            f"{path}.mean_per_initial_trial.value: expected 0 when no trial paid out"
        )


def _validate_fee_per_success(
    node: Any, path: str, outcomes: dict[str, Any] | None, errors: list[str]
) -> None:
    if not isinstance(node, dict):
        errors.append(f"{path}: expected an object")
        return
    _forbid_unknown(node, _FEE_PER_SUCCESS_KEYS, path, errors)
    _require_denominator(node.get("denominator"), path, DENOMINATOR_PER_SUCCESS, errors)
    payout = None if outcomes is None else outcomes.get("payout")
    if payout == 0:
        allowed = {STATUS_NOT_APPLICABLE}
    elif isinstance(payout, int) and payout > 0:
        allowed = {STATUS_KNOWN, STATUS_UNKNOWN}
    else:
        allowed = {STATUS_UNKNOWN}
    if "mean" not in node:
        errors.append(f"{path}.mean: missing required field; refusing to invent a fee")
        return
    _parse_metric(
        node.get("mean"),
        f"{path}.mean",
        errors,
        allowed=allowed,
        value_name="value",
        check=lambda item: _number_check(item, minimum=0),
    )


def _validate_horizon_policy(node: Any, path: str, errors: list[str]) -> None:
    if not isinstance(node, dict):
        errors.append(f"{path}: expected an object")
        return
    _forbid_unknown(node, _HORIZON_POLICY_KEYS, path, errors)
    if not _is_phrase(node.get("summary"), 20):
        errors.append(f"{path}.summary: expected a phrase of at least 20 characters")
    disposition = node.get("fee_disposition")
    if disposition not in FEE_DISPOSITIONS:
        errors.append(f"{path}.fee_disposition: expected one of {', '.join(FEE_DISPOSITIONS)}")
        disposition = None
    status, value = _parse_metric(
        node.get("replacement_offered"),
        f"{path}.replacement_offered",
        errors,
        allowed=set(STATUSES),
        value_name="value",
        check=_bool_check,
    )
    _check_replacement_consistency(disposition, status, value, path, errors)


def _validate_net_cash(node: Any, path: str, errors: list[str]) -> None:
    if not isinstance(node, dict):
        errors.append(f"{path}: expected an object")
        return
    _forbid_unknown(node, _NET_CASH_KEYS, path, errors)
    _require_denominator(node.get("denominator"), path, DENOMINATOR_PER_INITIAL_TRIAL, errors)
    for key in ("median", "mean"):
        if key not in node:
            errors.append(f"{path}.{key}: missing required field; refusing to invent a {key}")
            continue
        _parse_metric(
            node.get(key),
            f"{path}.{key}",
            errors,
            allowed={STATUS_KNOWN, STATUS_UNKNOWN},
            value_name="value",
            check=lambda item: _number_check(item),
        )


def _require_denominator(value: Any, path: str, expected: str, errors: list[str]) -> None:
    if value != expected:
        errors.append(f"{path}.denominator: expected {expected!r}")


def _check_replacement_consistency(
    disposition: str | None,
    status: str | None,
    value: Any,
    path: str,
    errors: list[str],
) -> None:
    if disposition == "unknown":
        if status not in (None, STATUS_UNKNOWN):
            errors.append(
                f"{path}.replacement_offered.status: expected 'unknown' "
                "when fee_disposition is unknown"
            )
    elif disposition in REPLACEMENT_DISPOSITIONS:
        _expect_known_bool(status, value, True, path, disposition, errors)
    elif disposition in RETAINED_DISPOSITIONS:
        _expect_known_bool(status, value, False, path, disposition, errors)


def _validate_costs(node: Any, path: str, errors: list[str]) -> None:
    if not isinstance(node, dict):
        errors.append(f"{path}: expected an object")
        return
    _forbid_unknown(node, _COST_KEYS, path, errors)
    parsed: dict[str, tuple[str | None, Any]] = {}
    for key in ("fixed_fees", "variable_fees", "total"):
        if key not in node:
            errors.append(
                f"{path}.{key}: missing required field; refusing to treat the omission as zero"
            )
            parsed[key] = (None, None)
            continue
        parsed[key] = _parse_metric(
            node.get(key),
            f"{path}.{key}",
            errors,
            allowed={STATUS_KNOWN, STATUS_UNKNOWN},
            value_name="value",
            check=lambda item: _number_check(item, minimum=0),
        )

    fixed_status, fixed = parsed["fixed_fees"]
    variable_status, variable = parsed["variable_fees"]
    total_status, total = parsed["total"]
    if (
        fixed_status == STATUS_KNOWN
        and variable_status == STATUS_KNOWN
        and total_status == STATUS_KNOWN
        and isinstance(fixed, (int, float))
        and isinstance(variable, (int, float))
        and isinstance(total, (int, float))
        and abs(float(total) - float(fixed) - float(variable)) > MONEY_TOLERANCE
    ):
        errors.append(f"{path}.total.value: expected fixed_fees + variable_fees")


def _validate_single_metric(
    node: Any, path: str, errors: list[str], *, minimum: float | None
) -> None:
    if not isinstance(node, dict):
        errors.append(f"{path}: expected an object")
        return
    _forbid_unknown(node, _SINGLE_VALUE_KEYS, path, errors)
    if "median" not in node:
        errors.append(f"{path}.median: missing required field; refusing to invent a median")
        return
    _parse_metric(
        node.get("median"),
        f"{path}.median",
        errors,
        allowed={STATUS_KNOWN, STATUS_UNKNOWN},
        value_name="value",
        check=lambda item: _number_check(item, minimum=minimum),
    )


def _validate_repeated(
    node: Any,
    path: str,
    outcomes: dict[str, Any] | None,
    trials: int | None,
    errors: list[str],
) -> None:
    if not isinstance(node, dict):
        errors.append(f"{path}: expected an object")
        return
    _forbid_unknown(node, _REPEATED_KEYS, path, errors)

    if "mean_count_per_trial" not in node:
        errors.append(
            f"{path}.mean_count_per_trial: missing required field; "
            "refusing to treat the omission as zero"
        )
        mean_status, mean = None, None
    else:
        mean_status, mean = _parse_metric(
            node.get("mean_count_per_trial"),
            f"{path}.mean_count_per_trial",
            errors,
            allowed={STATUS_KNOWN, STATUS_UNKNOWN},
            value_name="value",
            check=lambda item: _number_check(item, minimum=0),
        )

    if "share_with_two_or_more" not in node:
        errors.append(
            f"{path}.share_with_two_or_more: missing required field; "
            "refusing to treat the omission as zero"
        )
        share_status, share = None, None
    else:
        share_status, share = _parse_metric(
            node.get("share_with_two_or_more"),
            f"{path}.share_with_two_or_more",
            errors,
            allowed={STATUS_KNOWN, STATUS_UNKNOWN},
            value_name="value",
            check=lambda item: _number_check(item, minimum=0, maximum=1),
        )

    payout = None if outcomes is None else outcomes.get("payout")
    if not isinstance(payout, int) or trials is None or not outcomes or not outcomes.get(
        "partition_complete"
    ):
        return
    rate = payout / trials
    mean_known = mean_status == STATUS_KNOWN and isinstance(mean, (int, float)) and not isinstance(
        mean, bool
    )
    share_known = (
        share_status == STATUS_KNOWN
        and isinstance(share, (int, float))
        and not isinstance(share, bool)
    )

    if payout == 0:
        if mean_known and abs(float(mean) - 0) > RATE_TOLERANCE:
            errors.append(f"{path}.mean_count_per_trial.value: expected 0 when no trial paid out")
        if share_known and abs(float(share) - 0) > RATE_TOLERANCE:
            errors.append(f"{path}.share_with_two_or_more.value: expected 0 when no trial paid out")
        return

    if share_known and float(share) - RATE_TOLERANCE > rate:
        errors.append(
            f"{path}.share_with_two_or_more.value: expected a share at or below "
            "the first-payout trial share"
        )
    if mean_known and share_known and abs(float(share)) <= RATE_TOLERANCE:
        if abs(float(mean) - rate) > RATE_TOLERANCE:
            errors.append(
                f"{path}.mean_count_per_trial.value: expected the first-payout trial share "
                "when no trial has two or more payouts"
            )
    elif mean_known and float(mean) + RATE_TOLERANCE < rate:
        errors.append(
            f"{path}.mean_count_per_trial.value: expected a mean at or above "
            "the first-payout trial share"
        )
    if mean_known and share_known and float(mean) + RATE_TOLERANCE < rate + float(share):
        errors.append(
            f"{path}.mean_count_per_trial.value: expected a mean at or above "
            "the first-payout trial share plus the repeat share"
        )


def _parse_metric(
    node: Any,
    path: str,
    errors: list[str],
    *,
    allowed: set[str],
    value_name: str,
    check: Check,
    allow_probability: bool = False,
    trials: int | None = None,
) -> tuple[str | None, Any]:
    if not isinstance(node, dict):
        errors.append(f"{path}: expected an object with an explicit status")
        return None, None

    keys = {"status", "reason", value_name}
    if allow_probability:
        keys.add("probability")
    _forbid_unknown(node, keys, path, errors)

    status = node.get("status")
    if status not in allowed:
        choices = ", ".join(sorted(allowed))
        errors.append(f"{path}.status: expected one of: {choices}")
        return None, None

    if status == STATUS_KNOWN:
        if "reason" in node:
            errors.append(f"{path}.reason: not used when status is known")
        if value_name not in node:
            errors.append(f"{path}.{value_name}: required when status is known")
            return None, None
        value = node[value_name]
        problem = check(value)
        if problem:
            errors.append(f"{path}.{value_name}: {problem}")
            return None, None
        if allow_probability and "probability" in node:
            _check_probability(node["probability"], value, trials, path, errors)
        return STATUS_KNOWN, value

    if value_name in node or (allow_probability and "probability" in node):
        errors.append(
            f"{path}: number fields are not allowed when status is {status}; "
            "refusing to keep an unused number"
        )
    reason = node.get("reason")
    if not _is_phrase(reason, 12):
        errors.append(
            f"{path}.reason: expected an explicit phrase of at least 12 characters "
            f"when status is {status}"
        )
    return status, None


def _check_probability(probability: Any, count: Any, trials: int | None, path: str, errors: list[str]) -> None:
    problem = _number_check(probability, minimum=0, maximum=1)
    if problem:
        errors.append(f"{path}.probability: {problem}")
        return
    if isinstance(count, int) and not isinstance(count, bool) and trials:
        if abs(float(probability) - (count / trials)) > PROBABILITY_TOLERANCE:
            errors.append(
                f"{path}.probability: expected the trial share count/trial_count "
                f"within {PROBABILITY_TOLERANCE}"
            )


def _compare(report: Mapping[str, Any], left_id: str, right_id: str) -> dict[str, Any]:
    if left_id == right_id:
        raise ContractError(["incomparable: refusing to compare a configuration with itself"])

    configs = {
        item["configuration_id"]: item
        for item in report["configurations"]
        if isinstance(item, dict) and isinstance(item.get("configuration_id"), str)
    }
    missing = [name for name in (left_id, right_id) if name not in configs]
    if missing:
        available = ", ".join(sorted(configs)) or "(none)"
        raise ContractError(
            [
                "incomparable: unknown configuration_id "
                + ", ".join(repr(name) for name in missing)
                + f"; available ids: {available}"
            ]
        )

    left = _scenario_index(configs[left_id])
    right = _scenario_index(configs[right_id])
    if set(left) != set(right):
        only_left = sorted(set(left) - set(right))
        only_right = sorted(set(right) - set(left))
        raise ContractError(
            [
                "incomparable: scenario names differ; "
                f"only left has {only_left}; only right has {only_right}"
            ]
        )

    pairs: list[dict[str, Any]] = []
    for name in sorted(left):
        left_scenario = left[name]
        right_scenario = right[name]
        if left_scenario["evidence_class"] != right_scenario["evidence_class"]:
            raise ContractError(
                [
                    f"incomparable: scenario {name!r} evidence_class "
                    f"{left_scenario['evidence_class']!r} differs from "
                    f"{right_scenario['evidence_class']!r}"
                ]
            )
        _require_matching_input(
            name,
            "dataset_fingerprint",
            left_scenario["dataset_fingerprint"],
            right_scenario["dataset_fingerprint"],
        )
        _require_matching_input(
            name,
            "simulation.assumptions_id",
            left_scenario["simulation"]["assumptions_id"],
            right_scenario["simulation"]["assumptions_id"],
        )
        _require_matching_input(
            name,
            "simulation.simulator_version",
            left_scenario["simulation"]["simulator_version"],
            right_scenario["simulation"]["simulator_version"],
        )
        if left_scenario["cohort_fingerprint"] == right_scenario["cohort_fingerprint"]:
            raise ContractError(
                [
                    f"incomparable: scenario {name!r} uses cohort fingerprint "
                    f"{left_scenario['cohort_fingerprint']!r} on both configurations. "
                    "A structural comparison is not a statistical pairing of one cohort."
                ]
            )
        left_horizons = _horizon_index(left_scenario)
        right_horizons = _horizon_index(right_scenario)
        if set(left_horizons) != set(right_horizons):
            raise ContractError(
                [
                    f"incomparable: scenario {name!r} horizons {sorted(left_horizons)} "
                    f"differ from {sorted(right_horizons)}"
                ]
            )
        for day in sorted(left_horizons):
            _require_matching_replacement(name, day, left_horizons[day], right_horizons[day])
            pairs.append(
                _compare_horizon(
                    name,
                    left_scenario["evidence_class"],
                    day,
                    left_scenario["cohort_fingerprint"],
                    right_scenario["cohort_fingerprint"],
                    left_scenario["dataset_fingerprint"],
                    left_horizons[day],
                    right_horizons[day],
                )
            )

    units = report["units"]
    policy = report["fee_replacement_policy"]
    return {
        "schema_version": SCHEMA_VERSION,
        "comparison": "paired_named_scenarios_at_shared_horizons",
        "comparison_kind": COMPARISON_KIND,
        "statistical_pairing": False,
        "cohort_note": COHORT_NOTE,
        "left_configuration_id": left_id,
        "right_configuration_id": right_id,
        "currency": report["currency"],
        "units": {
            "cash": units["cash"],
            "time": units["time"],
            "probability": units["probability"],
        },
        "payout_meaning": report["payout_meaning"],
        "fee_policy_id": policy["policy_id"],
        "fee_disposition": policy["fee_disposition"],
        "structurally_comparable": True,
        "disclaimer": DISCLAIMER,
        "pairs": pairs,
    }


def _require_matching_input(scenario_name: str, label: str, left: Any, right: Any) -> None:
    if left != right:
        raise ContractError(
            [
                f"incomparable: scenario {scenario_name!r} {label} {left!r} differs from {right!r}"
            ]
        )


def _require_matching_replacement(
    scenario_name: str,
    day: int,
    left: Mapping[str, Any],
    right: Mapping[str, Any],
) -> None:
    left_policy = left["horizon_replacement_policy"]
    right_policy = right["horizon_replacement_policy"]
    left_signature = _replacement_signature(left_policy)
    right_signature = _replacement_signature(right_policy)
    if left_signature is None or right_signature is None or left_signature != right_signature:
        raise ContractError(
            [
                f"incomparable: scenario {scenario_name!r} horizon {day} replacement policy "
                "is not a matched known input"
            ]
        )


def _replacement_signature(policy: Mapping[str, Any]) -> tuple[str, bool] | None:
    offered = policy.get("replacement_offered")
    disposition = policy.get("fee_disposition")
    if not isinstance(offered, Mapping) or offered.get("status") != STATUS_KNOWN:
        return None
    if not isinstance(disposition, str) or not isinstance(offered.get("value"), bool):
        return None
    return disposition, offered["value"]


def _scenario_index(config: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    return {scenario["scenario_name"]: scenario for scenario in config["scenarios"]}


def _horizon_index(scenario: Mapping[str, Any]) -> dict[int, Mapping[str, Any]]:
    return {horizon["horizon_days"]: horizon for horizon in scenario["horizons"]}


def _compare_horizon(
    name: str,
    evidence_class: str,
    day: int,
    left_cohort: str,
    right_cohort: str,
    dataset_fingerprint: str,
    left: Mapping[str, Any],
    right: Mapping[str, Any],
) -> dict[str, Any]:
    metrics: dict[str, Any] = {
        "first_eligible_payout_rate": _rate_metric(left, right, "first_eligible_payout"),
        "failure_rate": _rate_metric(left, right, "failure"),
        "surviving_without_payout_rate": _rate_metric(left, right, "surviving_without_payout"),
    }
    incomparable: list[dict[str, Any]] = []
    _add_count_rate(
        metrics,
        incomparable,
        "failure_after_payout_rate",
        left["outcomes"]["failure_after_payout"],
        left["trial_count"],
        right["outcomes"]["failure_after_payout"],
        right["trial_count"],
    )
    _add_numeric(
        metrics,
        incomparable,
        "conditional_median_days_to_first_payout",
        left["conditional_median_days_to_first_payout"],
        right["conditional_median_days_to_first_payout"],
    )
    _add_numeric(
        metrics,
        incomparable,
        "costs_and_fees.total",
        left["costs_and_fees"]["total"],
        right["costs_and_fees"]["total"],
    )
    _add_numeric(
        metrics,
        incomparable,
        "gross_payouts.mean_per_initial_trial",
        left["gross_payouts"]["mean_per_initial_trial"],
        right["gross_payouts"]["mean_per_initial_trial"],
    )
    _add_numeric(
        metrics,
        incomparable,
        "expected_fee_cost_per_success.mean",
        left["expected_fee_cost_per_success"]["mean"],
        right["expected_fee_cost_per_success"]["mean"],
    )
    _add_numeric(
        metrics,
        incomparable,
        "net_cash.median",
        left["net_cash"]["median"],
        right["net_cash"]["median"],
    )
    _add_numeric(
        metrics,
        incomparable,
        "net_cash.mean",
        left["net_cash"]["mean"],
        right["net_cash"]["mean"],
    )
    _add_numeric(
        metrics,
        incomparable,
        "remaining_cushion.median",
        left["remaining_cushion"]["median"],
        right["remaining_cushion"]["median"],
    )
    _add_numeric(
        metrics,
        incomparable,
        "repeated_payouts.mean_count_per_trial",
        left["repeated_payouts"]["mean_count_per_trial"],
        right["repeated_payouts"]["mean_count_per_trial"],
    )
    _add_numeric(
        metrics,
        incomparable,
        "repeated_payouts.share_with_two_or_more",
        left["repeated_payouts"]["share_with_two_or_more"],
        right["repeated_payouts"]["share_with_two_or_more"],
    )
    return {
        "scenario_name": name,
        "evidence_class": evidence_class,
        "horizon_days": day,
        "left_cohort_fingerprint": left_cohort,
        "right_cohort_fingerprint": right_cohort,
        "dataset_fingerprint": dataset_fingerprint,
        "left_trial_count": left["trial_count"],
        "right_trial_count": right["trial_count"],
        "aggregation_note": (
            "net_cash and gross_payouts use per_initial_trial. "
            "expected_fee_cost_per_success uses per_first_eligible_payout. "
            "Equal trial counts are not a statistical pairing."
        ),
        "metrics": metrics,
        "incomparable_metrics": incomparable,
    }


def _rate_metric(left: Mapping[str, Any], right: Mapping[str, Any], key: str) -> dict[str, Any]:
    left_count = left["outcomes"][key]["count"]
    right_count = right["outcomes"][key]["count"]
    left_trials = left["trial_count"]
    right_trials = right["trial_count"]
    left_rate = _safe_rate(left_count, left_trials)
    right_rate = _safe_rate(right_count, right_trials)
    return {
        "left_count": left_count,
        "left_trials": left_trials,
        "right_count": right_count,
        "right_trials": right_trials,
        "left_rate": round(left_rate, 10),
        "right_rate": round(right_rate, 10),
        "right_minus_left": _safe_delta(right_rate, left_rate),
        "derived_from": "outcome_counts",
    }


def _add_count_rate(
    metrics: dict[str, Any],
    incomparable: list[dict[str, Any]],
    name: str,
    left_node: Mapping[str, Any],
    left_trials: int,
    right_node: Mapping[str, Any],
    right_trials: int,
) -> None:
    if left_node.get("status") == STATUS_KNOWN and right_node.get("status") == STATUS_KNOWN:
        left_count = left_node["count"]
        right_count = right_node["count"]
        left_rate = _safe_rate(left_count, left_trials)
        right_rate = _safe_rate(right_count, right_trials)
        metrics[name] = {
            "left_count": left_count,
            "left_trials": left_trials,
            "right_count": right_count,
            "right_trials": right_trials,
            "left_rate": round(left_rate, 10),
            "right_rate": round(right_rate, 10),
            "right_minus_left": _safe_delta(right_rate, left_rate),
            "derived_from": "outcome_counts",
        }
        return
    incomparable.append(_gap(name, left_node, right_node))


def _add_numeric(
    metrics: dict[str, Any],
    incomparable: list[dict[str, Any]],
    name: str,
    left_node: Mapping[str, Any],
    right_node: Mapping[str, Any],
) -> None:
    if left_node.get("status") == STATUS_KNOWN and right_node.get("status") == STATUS_KNOWN:
        left_value = left_node["value"]
        right_value = right_node["value"]
        metrics[name] = {
            "left": left_value,
            "right": right_value,
            "right_minus_left": _safe_delta(right_value, left_value),
        }
        return
    incomparable.append(_gap(name, left_node, right_node))


def _gap(name: str, left_node: Mapping[str, Any], right_node: Mapping[str, Any]) -> dict[str, Any]:
    gap = {
        "metric": name,
        "left_status": left_node.get("status"),
        "right_status": right_node.get("status"),
    }
    if left_node.get("status") != STATUS_KNOWN and isinstance(left_node.get("reason"), str):
        gap["left_reason"] = left_node["reason"]
    if right_node.get("status") != STATUS_KNOWN and isinstance(right_node.get("reason"), str):
        gap["right_reason"] = right_node["reason"]
    return gap


def _forbid_unknown(obj: Mapping[str, Any], allowed: set[str], path: str, errors: list[str]) -> None:
    for key in sorted(obj):
        if key not in allowed:
            errors.append(f"{path}.{key}: unknown field")


def _is_currency(value: Any) -> bool:
    return isinstance(value, str) and len(value) == 3 and value.isalpha() and value.isupper()


def _require_public_id(value: Any, path: str, errors: list[str]) -> None:
    if not _is_public_id(value):
        errors.append(
            f"{path}: expected a public-safe identifier (no spaces, slashes, or '@')"
        )


def _is_public_id(value: Any) -> bool:
    if not isinstance(value, str) or not 1 <= len(value) <= 200 or value != value.strip():
        return False
    return not any(character.isspace() or ord(character) < 32 or character in "/\\@" for character in value)


def _is_policy_id(value: Any) -> bool:
    if not isinstance(value, str) or not 1 <= len(value) <= 64 or value.endswith("-"):
        return False
    first = value[0]
    if not (first.islower() or first.isdigit()):
        return False
    return all(character.islower() or character.isdigit() or character == "-" for character in value)


def _is_scenario_name(value: Any) -> bool:
    if not isinstance(value, str) or not 1 <= len(value) <= 64 or not value[0].isalpha():
        return False
    return all(character.isalnum() or character in "_-" for character in value)


def _is_phrase(value: Any, minimum: int) -> bool:
    if not isinstance(value, str) or value != value.strip() or not minimum <= len(value) <= 500:
        return False
    return not any(ord(character) < 32 for character in value)


def _safe_rate(count: Any, trials: Any) -> float:
    try:
        rate = count / trials
    except (OverflowError, ZeroDivisionError, ArithmeticError, TypeError) as exc:
        raise ContractError(["comparison overflow: refusing to divide outcome counts"]) from exc
    if isinstance(rate, bool) or not isinstance(rate, (int, float)) or not math.isfinite(float(rate)):
        raise ContractError(["comparison overflow: refusing to emit a non-finite rate"])
    return float(rate)


def _safe_delta(right: Any, left: Any) -> float:
    try:
        delta = float(right) - float(left)
    except (OverflowError, ValueError, ArithmeticError, TypeError) as exc:
        raise ContractError(["comparison overflow: refusing to subtract unbounded values"]) from exc
    if not math.isfinite(delta):
        raise ContractError(["comparison overflow: refusing to emit a non-finite difference"])
    return round(delta, 10)


def _trial_count_problem(value: Any) -> str | None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        return "expected a positive integer"
    if value > MAX_ABS_INTEGER:
        return f"expected an integer at or below {MAX_ABS_INTEGER}"
    return None


def _is_positive_int(value: Any) -> bool:
    return _trial_count_problem(value) is None


def _bool_check(value: Any) -> str | None:
    if not isinstance(value, bool):
        return "expected a boolean"
    return None


def _count_check(value: Any) -> str | None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return "expected a non-negative integer"
    if value > MAX_ABS_INTEGER:
        return f"expected an integer at or below {MAX_ABS_INTEGER}"
    return None


def _number_check(
    value: Any,
    *,
    minimum: float | None = None,
    maximum: float | None = None,
    exclusive_minimum: float | None = None,
) -> str | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return "expected a finite number"
    if isinstance(value, int) and abs(value) > MAX_ABS_INTEGER:
        return f"expected a finite number at or below {MAX_ABS_INTEGER} in magnitude"
    try:
        numeric = float(value)
    except (OverflowError, ValueError, ArithmeticError):
        return "expected a finite number"
    if not math.isfinite(numeric) or abs(numeric) > MAX_ABS_INTEGER:
        return f"expected a finite number at or below {MAX_ABS_INTEGER} in magnitude"
    if exclusive_minimum is not None and numeric <= exclusive_minimum:
        return f"expected a value > {exclusive_minimum}"
    if minimum is not None and numeric < minimum:
        return f"expected a value >= {minimum}"
    if maximum is not None and numeric > maximum:
        return f"expected a value <= {maximum}"
    return None
