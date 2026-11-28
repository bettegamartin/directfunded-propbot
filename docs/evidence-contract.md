# Feasibility evidence contract

Schema version `1.1`. This document describes a public JSON contract for reviewing aggregated feasibility results. The checker is a standard-library Python 3 command-line tool. It does not simulate trading, replace a local simulator, or decide that a configuration is profitable.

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

Comparison prints one JSON object with `comparison_kind` `structural_field_match` and `statistical_pairing` `false`. Rate fields include `derived_from: outcome_counts` because the tool computes those rates for display and does not write them back into the file. The result is a match of declared fields. It is not a statistical pairing of trials.

## Exit codes

| Code | Meaning |
| --- | --- |
| 0 | The report is valid, or the requested pair is structurally comparable. |
| 1 | The report breaks the contract, or the comparison is incomparable. |
| 2 | The file cannot be read, is larger than 2,000,000 bytes, nests deeper than 32 levels, or is not strict JSON. |

Strict JSON rejects `NaN`, `Infinity`, duplicate keys, integers longer than 16 digits, and numbers outside the signed 53-bit integer range (`2**53 - 1`). Exponent overflow such as `1e309` is a controlled parse error. Those cases use exit code 2 and do not print a traceback.

## Top-level object

| Field | Required content |
| --- | --- |
| `schema_version` | The string `1.1`. |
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

Each scenario also carries public-safe aliases:

| Field | Role |
| --- | --- |
| `cohort_fingerprint` | Declared alias for the trial set followed across that scenario's horizons. Unique inside one configuration. |
| `dataset_fingerprint` | Declared alias for the input dataset. |
| `simulation.assumptions_id` | Declared alias for the assumption set. |
| `simulation.simulator_version` | Declared version alias. |
| `simulation.assumptions_summary` | Phrase of at least 20 characters. |

These aliases are labels supplied by the producer. The checker does not resolve them to files, accounts, or hidden trial lists. An equal `trial_count` does not prove that two horizons, or two configurations, contain the same paths. The fingerprint is the declared identity, and it is not verified against private data.

Each scenario has one or more horizons. `horizon_days` is the integer 30, 60, 90, or 180. Duplicate horizons in one scenario fail. Count monotonicity is checked only when every horizon in the scenario uses the same positive integer `trial_count`. Boolean, decimal, and oversized trial counts fail. Sharing that count is a numeric condition for the check. It is not proof of one cohort.

## Outcomes at a horizon

Three counts partition the cohort. They are mutually exclusive and sum to `trial_count`:

| Field | Meaning |
| --- | --- |
| `first_eligible_payout` | At least one eligible payout by the horizon. A later failure stays in this bucket. |
| `failure` | Failed by the horizon with no eligible payout. |
| `surviving_without_payout` | Neither paid nor failed by the horizon. |

`failure_after_payout` is a subset of `first_eligible_payout`, not a fourth partition member. Its count is at or below the payout count. When the payout count is 0, this field is `0`, `unknown`, or `not_applicable`. A positive count in that case fails.

The partition members are required and known. An omitted count is not stored as zero. Optional metrics elsewhere may be explicitly unknown.

`cumulative_payout_incidence` is known and equals `first_eligible_payout.count / trial_count` within absolute tolerance `1e-6`.

When horizons in one scenario share one `trial_count`, these count comparisons are exact integers, with no tolerance:

- `first_eligible_payout` is non-decreasing.
- `failure` (failure before any payout) is non-decreasing.
- `surviving_without_payout` is non-increasing.
- `failure_after_payout` is non-decreasing when both horizons have a known count. An `unknown` side is left unknown and is not compared.

Different trial counts skip those comparisons and fail the scenario. The error states that an equal trial count would still not prove the paths are the same.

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

`gross_payouts.denominator` is `per_initial_trial`. `gross_payouts.mean_per_initial_trial` is the arithmetic mean of gross payout cash across every initial trial, before fees. Trials with no payout contribute zero. The field is `known` or `unknown`. A known value is at least 0, and it is 0 when the payout count is 0.

`expected_fee_cost_per_success.denominator` is `per_first_eligible_payout`. Its `mean` is the expected fee cost among trials that recorded a first eligible payout, not among all initial trials. When the payout count is positive, the status is `known` or `unknown` and a known value is at least 0. When the payout count is 0, the status is `not_applicable`.

`horizon_replacement_policy` restates the fee disposition and replacement flag that apply inside that horizon. It uses the same disposition enum and the same consistency rule as the report-level policy. A horizon may state a different disposition from the report policy. Comparison requires the paired horizons to carry the same known disposition and the same known replacement flag.

`net_cash.denominator` is `per_initial_trial`. Both `median` and `mean` are required and each may be `known` or `unknown`.

- `mean` is the arithmetic mean of net cash per initial trial. The average includes failed trials, unresolved trials, and all fees. It is not a mean over successes only.
- `median` is the median of that same per-initial-trial distribution.
- A known value may be negative. The checker does not copy the median into the mean, or the reverse.

`remaining_cushion.median` is `known` or `unknown`. A known value is finite and at least 0.

`repeated_payouts` has:

- `mean_count_per_trial`: finite and at least 0 when known.
- `share_with_two_or_more`: a fraction from 0 to 1 when known.

When the partition is complete:

- A payout count of 0 requires a known mean of 0 and a known repeat share of 0.
- The repeat share is at or below the first-payout trial share.
- A known mean is at least the first-payout trial share, because each paying trial contributes at least one payout.
- When the mean and the repeat share are both known, the mean is at least the first-payout trial share plus the repeat share. A trial with one payout contributes one, and a trial with two or more contributes at least two.
- A known repeat share of 0 requires the mean to equal that trial share within `1e-6`.

These float checks use absolute tolerance `1e-6`. Count monotonicity does not. The checker does not impute an unknown side from a known side.

## Comparison

`compare` accepts one validated report and two different configuration ids. It pairs scenarios by `scenario_name` and pairs horizons by `horizon_days`.

The command rejects the pair when any of these differ:

- the set of scenario names
- `evidence_class` for a shared scenario name
- `dataset_fingerprint`
- `simulation.assumptions_id`
- `simulation.simulator_version`
- the set of horizons for a shared scenario
- the known horizon replacement disposition or replacement flag

It also rejects a pair that reuses one `cohort_fingerprint` on both configurations. That alias declares one cohort, and a cross-configuration comparison is not a statistical pairing of that cohort.

`comparison_kind` is `structural_field_match`. `statistical_pairing` is `false`. The `cohort_note` says that equal trial counts do not prove the trials are the same paths.

Currency, units, payout meaning, and the report-level fee policy are shared because they live on the report. Configurations that need different currencies, payout meanings, or fee policies belong in separate reports. This tool does not compare across files.

For each paired horizon the JSON includes trial counts, cohort aliases, dataset alias, and right-minus-left differences. Outcome rates are derived from counts. `net_cash.mean`, `gross_payouts.mean_per_initial_trial`, and `expected_fee_cost_per_success.mean` are included when both sides are known. Optional metrics appear under `metrics` when both sides are `known`. A side that is `unknown` or `not_applicable` is listed under `incomparable_metrics` with its status and reason. The tool does not fill that gap with zero and does not drop the metric silently.

Differences are rounded to 10 decimal places for display. Subtraction or division that would overflow is a controlled comparison error. The source file is not modified. The result has no score, winner, or approval field.

## Worked fixtures

All fixtures under `research/evidence/fixtures/` are invented. They contain no accounts, credentials, market data, or private results.

| File | Role |
| --- | --- |
| `positive_synthetic.json` | Valid synthetic report, two configurations, horizons 30/60/90/180, comparable pair `cfg-alpha` and `cfg-beta`. |
| `stress_scenario.json` | Valid stress scenario with a higher failure count and horizons 30 and 180. |
| `missing_explicit.json` | Valid report. Secondary metrics are `unknown` and stay unknown. |
| `missing_silent.json` | Invalid. Required fields are omitted or null. |
| `inconsistent.json` | Invalid. Partition subset, median, fees, cushion, repeat counts, and exact payout-count order disagree. |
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

A full horizon also requires costs, gross payouts, expected fee cost per success, the horizon replacement policy, net-cash median and mean, cushion, and repeat payouts. See `positive_synthetic.json` for the complete object. The 30-day row uses denominator `per_initial_trial` for net cash and gross payouts, and `per_first_eligible_payout` for the fee mean.

## Assumptions

- Horizons are calendar days and use only the four allowed lengths.
- A scenario's `cohort_fingerprint` is the producer's public alias for the trial set. The checker does not prove that the alias matches a real set of paths.
- Equal `trial_count` is required before count monotonicity runs. It does not prove the paths are the same.
- Cumulative payout incidence is the first-eligible-payout trial share.
- `failure_after_payout` counts trials that both paid and later failed by the horizon.
- `net_cash.mean` and `gross_payouts.mean_per_initial_trial` use every initial trial as the denominator, including failed and unresolved trials.
- `expected_fee_cost_per_success.mean` uses only trials with a first eligible payout as the denominator.
- `net_cash` is after all fees. Gross payouts are before fees. The checker does not rebuild one from the other.
- A conditional median exists only when the payout count is positive, and it cannot exceed the horizon.
- Fees are non-negative amounts in the report currency. A verified zero is numeric. An unverified fee is `unknown`.
- Optional probabilities, when present, are unconditional trial shares.
- Absolute tolerance for probability, fee sums, and repeat-count float checks is `1e-6`. Count monotonicity uses exact integers.
- Integers and JSON numbers must stay within the signed 53-bit range. Nesting deeper than 32 levels is rejected.
- Comparison differences are descriptive arithmetic on paired rates and known values. `statistical_pairing` stays false.
- The checker applies no profitability, payout, or approval threshold.
- Identifiers in a public file are aliases. They are not account numbers or filesystem paths.

## Local adapter mapping

Keep any adapter in the private workspace that already holds the simulator. This repository does not read that workspace and does not ship an adapter for it.

Map a local run into this contract as follows:

1. Aggregate inside the private workspace. Emit counts and summary metrics, not orders, prices, account identifiers, or file paths.
2. Choose a public alias for each configuration, a stable `scenario_name`, a `cohort_fingerprint`, a `dataset_fingerprint`, an `assumptions_id`, and a `simulator_version`. Keep those aliases free of account ids and file paths.
3. For each of 30, 60, 90, and 180 calendar days that the local run actually produced, classify every initial trial in the declared cohort into exactly one of `first_eligible_payout`, `failure`, or `surviving_without_payout`. Use one trial count for those horizons.
4. Count `failure_after_payout` only from trials that paid and also failed by that horizon. If the local run did not record that sequence, emit `unknown` with a reason.
5. Compute `conditional_median_days_to_first_payout` on the paying subset only. Use `not_applicable` when that subset is empty. Use `unknown` with a reason when timestamps were not recorded.
6. Copy fees, gross payouts, expected fee cost per success, net-cash median, expected net-cash mean, remaining cushion, and repeat-payout summaries only when the local run calculated them. The expected net-cash mean is the arithmetic mean per initial trial after all fees, with failed and unresolved trials included. Leave anything the run did not calculate as `unknown` with a reason. Set the denominator fields to `per_initial_trial` or `per_first_eligible_payout` as specified above. State the horizon replacement policy explicitly.
7. Set `currency`, `units`, `payout_meaning`, and `fee_replacement_policy` from the terms used for that local run. Use `unknown` for a fee disposition that was not verified, and say so in `limitations`.
8. Set `data_origin` to `redacted_local_export` for a redacted local summary. Use `empirical` for historical or out-of-sample inputs, `stress` for stressed inputs, and `synthetic` for constructed inputs.
9. Set `live_evidence` to `false`. Use `actual_payment` only for a historical payment record, with `actual_payment_scope` `historical_record`. Simulated eligibility stays `simulated_eligibility` and `not_applicable`.
10. Validate the redacted JSON with `python -m research.evidence validate` before a person reviews it.

The adapter's job ends at a redacted aggregate. The local simulator remains the source of the counts.

## Limitations

- Passing validation means the JSON is internally consistent. It does not mean a simulator, a provider rule, or a payout is correct.
- The tool does not estimate sampling error and does not declare a difference meaningful.
- It compares configurations only inside one report, and only when scenario names, evidence classes, dataset fingerprints, simulation identifiers, horizon sets, and known horizon replacement policies match. That match is structural. It is not a statistical pairing.
- It accepts schema `1.1` only.
- A file above 2,000,000 bytes, or a report above 50 configurations or 50 scenarios per configuration, is rejected.
- Currency codes are checked for shape, not against an external registry.
- `actual_payment` records a claimed historical label. The checker still requires `live_evidence` to be `false`.
- The committed fixtures are synthetic examples for this contract. They are not evidence of an edge.
