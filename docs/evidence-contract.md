# Feasibility evidence contract

Schema version `1.0`. This document describes a public JSON contract for reviewing aggregated feasibility results. The checker is a standard-library Python 3 command-line tool. It does not simulate trading, replace a local simulator, or decide that a configuration is profitable.

Run every command from the repository root.

## Command line

Validate one report:

```bash
python -m research.evidence validate research/evidence/fixtures/positive_synthetic.json
```

Compare two configurations in one report:

```bash
python -m research.evidence compare research/evidence/fixtures/positive_synthetic.json --left cfg-alpha --right cfg-beta
```

Run the synthetic test suite:

```bash
python -m unittest discover -s research/evidence/tests -v
```

A valid report prints one summary line and this fixed disclaimer:

```text
Descriptive differences only. This output is not a profitability verdict, a payout claim, or a trading approval.
```

Comparison prints one JSON object. Rate fields include `derived_from: outcome_counts` because the tool computes those rates for display and does not write them back into the file.

## Exit codes

| Code | Meaning |
| --- | --- |
| 0 | The report is valid, or the requested pair is structurally comparable. |
| 1 | The report breaks the contract, or the comparison is incomparable. |
| 2 | The file cannot be read, is larger than 2,000,000 bytes, or is not strict JSON. |

Strict JSON rejects `NaN`, `Infinity`, and duplicate keys. Those cases use exit code 2.

## Top-level object

| Field | Required content |
| --- | --- |
| `schema_version` | The string `1.0`. |
| `report_id` | Public-safe identifier, 1 to 200 characters, without spaces, slashes, or `@`. |
| `currency` | Three uppercase letters. Shape only; the tool does not consult a currency registry. |
| `units.cash` | The same code as `currency`. |
| `units.time` | `calendar_days`. |
| `units.probability` | `fraction` on a 0 to 1 scale. |
| `payout_meaning` | `simulated_eligibility` or `actual_payment`. |
| `fee_replacement_policy` | Policy id, summary, fee disposition, and replacement flag. |
| `provenance` | Origin, live-evidence flag, uncertainty, payment scope, and limitations. |
| `configurations` | One to 50 configuration objects. |

Unknown fields fail the report. A missing number is not treated as zero.

### Provenance

| Field | Allowed values |
| --- | --- |
| `data_origin` | `synthetic_fixture` or `redacted_local_export`. |
| `live_evidence` | `false`. |
| `uncertainty` | `low`, `moderate`, `high`, or `unknown`. |
| `actual_payment_scope` | `not_applicable` with simulated eligibility, or `historical_record` with actual payment. |
| `limitations` | One to 20 phrases. Each phrase is 20 to 500 characters. |

`live_evidence` stays `false` for every accepted report. Historical records and simulations are not live evidence.

A `synthetic_fixture` uses `payout_meaning` `simulated_eligibility`. Its scenario classes are `synthetic` or `stress`. A `redacted_local_export` may use either payout meaning and may label a scenario `empirical`, `stress`, or `synthetic`.

### Fee and replacement policy

`policy_id` is a lowercase token of letters, digits, and hyphens, 1 to 64 characters.

`summary` is a phrase of at least 20 characters.

`fee_disposition` is one of:

- `retained_by_provider`
- `refunded_on_failure`
- `replaced_without_new_fee`
- `replaced_with_new_fee`
- `unknown`

`replacement_offered` is a status object with a boolean `value` when known. It is `true` for either replacement disposition, `false` for retained or refunded fees, and `unknown` when the disposition itself is `unknown`.

## Configurations, scenarios, and horizons

Each configuration has a unique public-safe `configuration_id` and 1 to 50 scenarios.

`scenario_name` is 1 to 64 characters, starts with a letter, and then uses letters, digits, `_`, or `-`. Names are unique inside a configuration.

`evidence_class` is `empirical`, `stress`, or `synthetic`. There is no live class.

Each scenario has one or more horizons. `horizon_days` is the integer 30, 60, 90, or 180. Duplicate horizons in one scenario fail. Every horizon in one scenario uses the same `trial_count`, so cumulative incidence refers to one cohort. A positive integer trial count is required. Boolean and decimal trial counts fail.

## Outcomes at a horizon

Three counts partition the cohort. They are mutually exclusive and sum to `trial_count`:

| Field | Meaning |
| --- | --- |
| `first_eligible_payout` | At least one eligible payout by the horizon. A later failure stays in this bucket. |
| `failure` | Failed by the horizon with no eligible payout. |
| `surviving_without_payout` | Neither paid nor failed by the horizon. |

`failure_after_payout` is a subset of `first_eligible_payout`, not a fourth partition member. Its count is at or below the payout count. When the payout count is 0, this field is `0`, `unknown`, or `not_applicable`. A positive count in that case fails.

The partition members are required and known. An omitted count is not stored as zero. Optional metrics elsewhere may be explicitly unknown.

`cumulative_payout_incidence` is known and equals `first_eligible_payout.count / trial_count` within absolute tolerance `1e-6`. Across horizons of one scenario, that trial share is non-decreasing. The check uses the count ratio. Horizons with different trial counts are rejected as one incomparable cohort instead of being forced through the monotonic check.

An optional `probability` on a count is the unconditional trial share `count / trial_count`, including on `failure_after_payout`. When the field is absent, the tool leaves it absent. When it is present, it matches the count ratio within `1e-6`.

## Other horizon metrics

Every metric object has `status`:

| Status | Content |
| --- | --- |
| `known` | A finite `value` or integer `count`. No `reason`. |
| `unknown` | A `reason` phrase of 12 to 500 characters. No number. |
| `not_applicable` | A `reason` phrase. No number. |

A number stored beside `unknown` or `not_applicable` fails the report.

`conditional_median_days_to_first_payout` is the median time, in calendar days, among trials that recorded a first eligible payout.

- When the payout count is positive, the status is `known` or `unknown`. A known value is greater than 0 and at or below the horizon.
- When the payout count is 0, the status is `not_applicable`. A fabricated median fails.

`costs_and_fees` has `fixed_fees`, `variable_fees`, and `total`. Each is `known` or `unknown`. A known amount is finite and at least 0. A verified fee of zero is the number 0. When all three are known, `total` equals `fixed_fees + variable_fees` within absolute tolerance `1e-6`. Refunds are described in the fee policy and in net cash.

`net_cash.median` is `known` or `unknown`. A known value is a finite number and may be negative.

`remaining_cushion.median` is `known` or `unknown`. A known value is finite and at least 0.

`repeated_payouts` has:

- `mean_count_per_trial`: finite and at least 0 when known.
- `share_with_two_or_more`: a fraction from 0 to 1 when known.

When the partition is complete:

- A payout count of 0 requires a known mean of 0 and a known repeat share of 0.
- The repeat share is at or below the first-payout trial share.
- A known mean is at least the first-payout trial share, because each paying trial contributes at least one payout.
- A known repeat share of 0 requires the mean to equal that trial share within `1e-6`.

These checks use absolute tolerance `1e-6`. They do not impute an unknown side from a known side.

## Comparison

`compare` accepts one validated report and two different configuration ids. It pairs scenarios by `scenario_name` and pairs horizons by `horizon_days`.

The command rejects the pair when any of these differ:

- the set of scenario names
- `evidence_class` for a shared scenario name
- the set of horizons for a shared scenario

Currency, units, payout meaning, and fee policy are report-level fields, so both configurations already share them. Configurations that need different currencies, payout meanings, or fee policies belong in separate reports. This tool does not compare across files.

For each paired horizon the JSON includes trial counts and right-minus-left differences. Outcome rates are derived from counts. Optional metrics appear under `metrics` when both sides are `known`. A side that is `unknown` or `not_applicable` is listed under `incomparable_metrics` with its status and reason. The tool does not fill that gap with zero and does not drop the metric silently.

Differences are rounded to 10 decimal places for display. The source file is not modified. The result has no score, winner, or approval field.

## Worked fixtures

All fixtures under `research/evidence/fixtures/` are invented. They contain no accounts, credentials, market data, or private results.

| File | Role |
| --- | --- |
| `positive_synthetic.json` | Valid synthetic report, two configurations, horizons 30/60/90/180, comparable pair `cfg-alpha` and `cfg-beta`. |
| `stress_scenario.json` | Valid stress scenario with a higher failure count and horizons 30 and 180. |
| `missing_explicit.json` | Valid report. Secondary metrics are `unknown` and stay unknown. |
| `missing_silent.json` | Invalid. Required fields are omitted or null. |
| `inconsistent.json` | Invalid. Partition subset, median, fees, cushion, repeat counts, and cumulative incidence disagree. |
| `malformed.json` | Invalid. Bad version, currency, live claim, evidence class, horizon, and identifier. |
| `incomparable.json` | Each configuration is internally valid. Their horizon sets differ, so comparison fails. |

A compact valid horizon, matching the opening row of `positive_synthetic.json`, looks like this:

```json
{
  "horizon_days": 30,
  "trial_count": 1000,
  "outcomes": {
    "first_eligible_payout": {"status": "known", "count": 200, "probability": 0.2},
    "failure": {"status": "known", "count": 500, "probability": 0.5},
    "surviving_without_payout": {"status": "known", "count": 300, "probability": 0.3},
    "failure_after_payout": {"status": "known", "count": 20, "probability": 0.02}
  },
  "conditional_median_days_to_first_payout": {"status": "known", "value": 12},
  "cumulative_payout_incidence": {"status": "known", "value": 0.2}
}
```

The remaining cost, cash, cushion, and repeat fields are required in a full horizon. See the fixture for the complete object.

## Assumptions

- Horizons are calendar days and use only the four allowed lengths.
- The three partition counts describe one cohort followed to each listed horizon.
- Cumulative payout incidence is the first-eligible-payout trial share.
- That share is comparable across horizons only when `trial_count` is the same.
- `failure_after_payout` counts trials that both paid and later failed by the horizon.
- A conditional median exists only when the payout count is positive, and it cannot exceed the horizon.
- Fees are non-negative amounts in the report currency. A verified zero is numeric. An unverified fee is `unknown`.
- Optional probabilities, when present, are unconditional trial shares.
- Absolute tolerance for probability, fee sums, and repeat-count checks is `1e-6`.
- Comparison differences are descriptive arithmetic on paired rates and known medians.
- The checker applies no profitability, payout, or approval threshold.
- Identifiers in a public file are aliases. They are not account numbers or filesystem paths.

## Local adapter mapping

Keep any adapter in the private workspace that already holds the simulator. This repository does not read that workspace and does not ship an adapter for it.

Map a local run into this contract as follows:

1. Aggregate inside the private workspace. Emit counts and summary metrics, not orders, prices, account identifiers, or file paths.
2. Choose a public alias for each configuration and a stable `scenario_name` for each named case.
3. For each of 30, 60, 90, and 180 calendar days that the local run actually produced, classify every trial in one shared cohort into exactly one of `first_eligible_payout`, `failure`, or `surviving_without_payout`.
4. Count `failure_after_payout` only from trials that paid and also failed by that horizon. If the local run did not record that sequence, emit `unknown` with a reason.
5. Compute `conditional_median_days_to_first_payout` on the paying subset only. Use `not_applicable` when that subset is empty. Use `unknown` with a reason when timestamps were not recorded.
6. Copy fees, net cash, remaining cushion, and repeat-payout summaries only when the local run calculated them. Leave the others `unknown` with a reason that says what was absent.
7. Set `currency`, `units`, `payout_meaning`, and `fee_replacement_policy` from the terms used for that local run. Use `unknown` for a fee disposition that was not verified, and say so in `limitations`.
8. Set `data_origin` to `redacted_local_export` for a redacted local summary. Use `empirical` for historical or out-of-sample inputs, `stress` for stressed inputs, and `synthetic` for constructed inputs.
9. Set `live_evidence` to `false`. Use `actual_payment` only for a historical payment record, with `actual_payment_scope` `historical_record`. Simulated eligibility stays `simulated_eligibility` and `not_applicable`.
10. Validate the redacted JSON with `python -m research.evidence validate` before a person reviews it.

The adapter's job ends at a redacted aggregate. The local simulator remains the source of the counts.

## Limitations

- Passing validation means the JSON is internally consistent. It does not mean a simulator, a provider rule, or a payout is correct.
- The tool does not estimate sampling error and does not declare a difference meaningful.
- It compares configurations only inside one report, and only when scenario names, evidence classes, and horizon sets match.
- It accepts schema `1.0` only.
- A file above 2,000,000 bytes, or a report above 50 configurations or 50 scenarios per configuration, is rejected.
- Currency codes are checked for shape, not against an external registry.
- `actual_payment` records a claimed historical label. The checker still requires `live_evidence` to be `false`.
- The committed fixtures are synthetic examples for this contract. They are not evidence of an edge.
