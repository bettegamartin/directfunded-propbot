# Synthetic prototype

Offline research walker for issue #7. It invents prices, runs five frozen toy strategies, and writes a schema `1.1` report. It does not place orders, connect to a broker, or read market data.

The numbers below are pipeline output on invented paths. They are not a historical result, an out-of-sample market result, or evidence of a payout.

## Pins

| Item | Commit |
| --- | --- |
| Schema 1.1 checker | `d67adfd4ba17b6567ea4c8fd0df53ec34c65fc1b` (draft PR #4, branch `cursor/evidence-validator-5af5`) |
| Strategy protocol that was read | `0e9bdb2cbae704257c3687379091397c05b4203b` (draft PR #6) |
| Prototype code and committed outputs | `d0b9437c5d4b9ff99addf5903c8f950c84880d2b` |

This branch starts at the checker commit. It does not merge PR #4 or PR #6, and it does not modify the checker. PR #6 is a plan for a later private run. This file is the public synthetic stand-in: the same four families, with the short predeclared setting frozen before the run, on invented instruments instead of listed contracts.

`main` still has no checker. Validate with this branch, not with `main`.

## What is frozen

Parameters live in `research/synthetic/spec.py`. The command line cannot change a lookback, a cost, or a seed. Nothing was refit after the run.

| Choice | Frozen value | Label |
| --- | --- | --- |
| Instruments | `SYN-A`, `SYN-B` | Invented. Tick size 1 price unit, tick value 5 currency units. Not a listed future. |
| Calendar | Weekdays from 2024-01-02, no holidays | Invented clock. Six 60-minute bars a session. |
| Paths | 16 seeds `20261128`–`20261143`, 180 calendar days | Independent invented paths. |
| Chronological starts | Stride 15 on one 360-day mixed path, seed `20261128` | 9 starts, each followed for 180 days. Dependent. |
| Slices | Earliest 50 percent, next 25 percent, remainder | One account each. Not used to choose parameters. |
| Trend | Lookback 20 | Sign of the completed close change. `SYN-A` only, or both symbols for diversification. |
| Breakout | Range 20, max hold 10 | Prior completed range, excluding the signal bar. |
| Mean reversion | Lookback 20, max hold 10 | Fade a close outside two mean absolute deviations. |
| No-trade | No orders | Reference. |
| Size | 1 contract per symbol, 2 total | Cap is applied before the fill. |
| Stop | 16 ticks from the fill | Adverse side is tested before any favorable target. |
| Base cost | Commission 2 and 1 tick of adverse slippage per fill | Doubled-cost stress multiplies both by 2. The activation fee stays 100. |
| Account | Trailing floor 2,000 under the close-equity peak, daily loss 750, fee 100 retained, trader split 80 percent, buffer 250, 5 qualifying days of 150, consistency 0.40, 14 days before a withdrawal and between withdrawals | One account. No replacement. Not a provider rule. |

A signal on a completed bar fills on the next bar's open. The session flattens at the close, so a signal that is still on pays a new entry the next session. That interaction is an invented rule, not a tuned filter.

## Account arithmetic

Trader net cash for a trial is simulated receipts minus the 100 activation fee. The denominator is every initial trial, including failures and trials with no withdrawal.

Execution commission and slippage reduce account equity. They are reported as `costs_and_fees.variable_fees`, the mean per initial trial. They are not subtracted a second time from net cash. A withdrawal pays `gross * 80 // 100` to the trader. The remainder stays with the invented counterparty.

`payout_meaning` is `simulated_eligibility`. A withdrawal in this file is not an actual cash payment. `live_evidence` is false. Uncertainty is `high`. Sampling error is `unknown`.

The floor is marked on the adverse extreme of the bar before the favorable extreme is allowed to count. A gap through a stop fills at the open, then slippage. Equity at or through the floor fails the account. The trailing peak uses the close, not the favorable wick, and a withdrawal does not lower the peak.

## Cohorts

Shared paths keep one cohort fingerprint. Schema `1.1` requires that fingerprint to be unique inside one configuration, so base cost and doubled cost are separate configurations. Both name the same cohort. `compare` rejects that pair. The rejection is the truthful result. The cohort alias was not changed to make `compare` exit 0.

| Scenario | Trials | Evidence class | Cohort | Dataset |
| --- | --- | --- | --- | --- |
| `repeat_base` | 16 | `synthetic`, or `stress` on `*-cost2x` | `cohort-repeat-mixed-v1` | `dataset-synth-mixed-repeat-v1` |
| `chrono_base` | 9 | same pattern | `cohort-chrono-mixed-v1` | `dataset-synth-mixed-chrono-v1` |
| `repeat_adverse` | 16 | `stress` | `cohort-repeat-adverse-v1` | `dataset-synth-adverse-repeat-v1` |
| `repeat_null` | 16 | `synthetic`, or `stress` on `*-cost2x` | `cohort-repeat-null-v1` | `dataset-synth-null-repeat-v1` |

`repeat_null` is a driftless random walk with independent shocks. `repeat_adverse` adds gaps against the previous session and wide wicks. `repeat_base` cycles trend, range, and volatile sessions. None of these is a calibrated distribution.

## Commands

From the repository root, on this branch:

```bash
python3 -m unittest discover -s research/synthetic/tests -v
python3 -m unittest discover -s research/evidence/tests -v
python3 -m research.synthetic run --output-dir research/synthetic/output
python3 -m research.evidence validate research/synthetic/output/report.json
python3 -m research.evidence compare research/synthetic/output/report.json --left no-trade --right trend-l20
```

There is no network call and no third-party package.

## Checks that were run

Python 3.12.3. Synthetic tests, then the pinned checker tests:

```text
Ran 35 tests in 1.049s

OK
```

```text
Ran 29 tests in 0.336s

OK
```

Validator, exit 0:

```text
valid schema_version=1.1 report_id=synthetic-prototype-v1 configurations=10 scenarios=40 horizons=160
Descriptive differences only. This output is not a profitability verdict, a payout claim, or a trading approval.
```

`compare` of `no-trade` and `trend-l20`, exit 1:

```text
rejected: 1 error(s)
- incomparable: scenario 'chrono_base' uses cohort fingerprint 'cohort-chrono-mixed-v1' on both configurations. A structural comparison is not a statistical pairing of one cohort.
```

`compare` of `trend-l20` and `trend-l20-cost2x`, exit 1:

```text
rejected: 1 error(s)
- incomparable: scenario 'chrono_base' evidence_class 'synthetic' differs from 'stress'
```

The second pair also differs in `assumptions_id`. The checker stops at the evidence class. Paired differences for that pair are in `research/synthetic/output/paired.json`.

## 180-day repeat_base results

16 independent invented paths. Net cash is per initial trial. Every mean and every median is negative.

| Configuration | Pay | Fail before | Survive | Fail after | Net mean | Net median | Gross mean | Repeat mean |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| diversify-l20 | 1 | 15 | 0 | 1 | -56.375 | -100 | 54.5625 | 0.0625 |
| trend-l20 | 1 | 15 | 0 | 1 | -65.5 | -100 | 43.1875 | 0.0625 |
| breakout-n20 | 0 | 0 | 16 | 0 | -100 | -100 | 0 | 0 |
| no-trade | 0 | 0 | 16 | 0 | -100 | -100 | 0 | 0 |
| meanrev-l20 | 0 | 8 | 8 | 0 | -100 | -100 | 0 | 0 |

The order above is the file's sanity order: higher net-cash mean, then higher repeat mean, then lower failure rate, then lower failure-after rate, then alphabetical id. It is not a strategy selection.

Read the first two rows with the median. One trial recorded a simulated withdrawal (trend on day 43, diversify on day 30). That trial is also the failure-after-payout trial by day 180. The other 15 trials failed with no withdrawal. The median net cash is the fee, -100. No trial had two withdrawals. Doubling commission and slippage removes both withdrawals: the paired mean net-cash change at 180 days is -34.5 for trend and -43.625 for diversify, and the failure-before-payout rate becomes 16/16.

Breakout and no-trade match on every sort key. Alphabetical order puts breakout first. That is not a preference. Breakout still paid about 805 of variable execution cost per trial and ended with median cushion 1,215.5, against the no-trade cushion of 2,000. Mean reversion failed 8 of 16 trials and also finished at net -100.

No-trade variable cost is 0. Trend's mean variable cost on this scenario is 1,638.875, which is most of the 2,000 trailing budget. Mean round trips are about 117 for trend, 57.5 for breakout, 90.2 for mean reversion, and 107.8 for diversify. Activity counts are in `activity.json` because schema `1.1` has no trade-count field.

## Other scenarios at 180 days

| Configuration | Scenario | Trials | Pay | Fail before | Survive | Fail after | Net mean |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| no-trade | adverse, null, chrono | 16 or 9 | 0 | 0 | all | 0 | -100 |
| trend-l20 | repeat_adverse | 16 | 0 | 16 | 0 | 0 | -100 |
| trend-l20 | repeat_null | 16 | 0 | 15 | 1 | 0 | -100 |
| trend-l20 | chrono_base | 9 | 0 | 9 | 0 | 0 | -100 |
| breakout-n20 | repeat_adverse | 16 | 0 | 1 | 15 | 0 | -100 |
| breakout-n20 | repeat_null | 16 | 0 | 0 | 16 | 0 | -100 |
| meanrev-l20 | repeat_adverse | 16 | 0 | 16 | 0 | 0 | -100 |
| meanrev-l20 | repeat_null | 16 | 0 | 5 | 11 | 0 | -100 |
| diversify-l20 | repeat_adverse | 16 | 0 | 16 | 0 | 0 | -100 |
| diversify-l20 | repeat_null | 16 | 1 | 15 | 0 | 1 | -84.25 |
| diversify-l20 | chrono_base | 9 | 0 | 9 | 0 | 0 | -100 |

The null-path diversify withdrawal is the same shape as the mixed one: one simulated receipt, then a later failure, and a negative mean. Adverse paths produce no withdrawal. Doubled costs on the adverse and null sets do not create one.

The single chronological path, split 50/25/25 into sessions `[0, 129)`, `[129, 193)`, and `[193, 258)`, never produces a withdrawal. Trend and diversify hit the floor on the development and validation slices. Trend's holdout slice does not fail and still ends at net cash -100. These slices were not used to pick a parameter.

Paired joins at every horizon are 16 or 9, with `unjoined_trials` 0. `sampling_error` is `unknown`. `statistical_test` is `not_performed`.

## Explicit unknowns

- Sampling error. The paired file says `unknown`. The checker does not estimate it.
- Actual cash payment. Scope is `not_applicable`. Eligibility in this model is not a payment record.
- Conditional median and fee-per-success, when the payout count is 0. Status is `not_applicable` with the reason `No trial had a simulated withdrawal by this horizon.`
- Real provider floors, fees, splits, and replacement terms. They are not in this repository.
- Whether an adverse wick could have been traded. The walker treats it as a breach anyway.

Known fields are filled only from the walker. A zero payout is the number 0, not an omitted field.

## Input seam

`run_trial` accepts completed `Session` bars, instrument metadata, a cost model, an account profile, and a strategy. `generate_market` is the only producer included here. An approved later adapter would build those sessions from local data. This branch does not contain that adapter, and it does not open a path, a socket, or a data file.

## Limitations

- The generator was not searched for a profitable setting. Negative rows are in the report.
- Session flattening plus a persistent signal creates a large number of round trips. That cost, not a measured edge, dominates the trailing floor.
- Chronological starts overlap on one path. Their trial count of 9 does not make them independent.
- Equal trial counts and equal cohort aliases are declarations. The checker does not see the paths.
- Bar-extreme marking can fail an account on a print that was not tradeable.
- A valid report is internally consistent. It does not show that a provider would pay, or that any rule above is a real contract.

## Next step

Review this draft. Do not merge it. Do not treat the sanity order as a candidate for an account. A later run on real bars still has to pass the protocol's review gate, and it needs a separate approval before any adapter is written.
