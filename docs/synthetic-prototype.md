# Synthetic prototype

Offline research walker for issue #7, with a correctness pass on the same draft. It invents prices, runs frozen toy strategies, and writes schema `1.1` reports. It does not place orders, connect to a broker, or read market data.

The numbers below are pipeline output on invented paths. They are not a historical result, an out-of-sample market result, or evidence of a payout. A higher rank is not a reason to buy an account.

## Pins

| Item | Commit or path |
| --- | --- |
| Schema 1.1 checker | `d67adfd4ba17b6567ea4c8fd0df53ec34c65fc1b` (draft PR #4) |
| Strategy protocol that was read | `0e9bdb2cbae704257c3687379091397c05b4203b` (draft PR #6, not merged) |
| Labelled baseline outputs | `research/synthetic/baseline/` from walker 1 at `d0b9437c5d4b9ff99addf5903c8f950c84880d2b` |
| Corrected outputs | `research/synthetic/output/` |

This branch starts at the checker commit. It does not modify the checker.

## Correctness rules

The walker now checks the floor and the daily loss after every cash-changing fill, including stop fills that leave the account flat and the session-flatten commission, before any payout or snapshot. Reductions and exits are filled before increases, one contract at a time, so a symbol transfer cannot hold more contracts than the cap. Commission and slippage dollars are multiplied by the contract count. Realized P&L uses the signed quantity and the fill price.

A withdrawal must leave `retained_cushion` (160 in the frozen account: two contracts times a 16-tick stop times a tick value of 5) above the floor. It no longer leaves a single currency unit. The trader's net cash is still receipts minus the 100 activation fee. The account is debited the gross withdrawal. Receipts are `gross * 80 // 100`.

`trail_mark` `close` is the reported run: the trailing floor moves with close equity, and a favorable wick does not raise it. `intraday` is implemented and unit-tested. It tests the adverse extreme against the prior floor, and only then may the favorable extreme raise the floor. The 256-path run does not use intraday trailing.

The risk gate, used only by the gated and volatility-aware variants, refuses an added contract when modeled stop distance plus entry and exit costs do not fit in equity minus floor minus the reserve. A gap beyond the stop is not reserved and can lose more. With a one-contract cap the gate is an entry switch; a unit test shows a two-contract request stopping at one when only one fits.

Signals still see only completed bars. Generator regime labels are applied after the trial for the regime table. They are not inputs.

## Seeds

| Range | Seeds | Role |
| --- | --- | --- |
| Baseline repeat | `20261128`–`20261143` (16) | Original paths. The chrono seed `20261128` sits inside this range. Kept only for the regression. |
| Development | `30000001`–`30000032` (32) | Predeclared comparison. Not used to change a parameter. |
| Evaluation | `40000001`–`40000256` (256 per market model) | Untouched. |
| Evaluation chrono | `39000001` | One 360-day path. Not in the 256. |

Path digests on the 16 baseline seeds match the stored baseline. Across 160 regression rows, net-cash means, payout counts, and failure counts did not change. Those one-contract paths did not hit the multi-contract, cap-transfer, or reserve-binding cases. The unit tests cover those cases.

## Frozen comparison

Controls, unchanged: no-trade, 20-bar breakout, 20-bar mean reversion.

| Variant | Rule | Account |
| --- | --- | --- |
| `trend-l20`, `diversify-l20` | Fixed one-contract trend | Close-mark account, risk gate off |
| `trend-gated`, `diversify-gated` | Same signal | Risk gate on |
| `trend-vol`, `diversify-vol` | Trend, but a new entry or a flip needs a completed move of at least 24 ticks | Risk gate on |

The 24-tick threshold and the gate were written down before the development and evaluation runs. The development mean for `diversify-vol` was positive. That result was not used to drop, resize, or refit anything. Every variant was scored on the 256 untouched paths.

## Commands

From the repository root, on this branch. Python 3.12.3. No network and no third-party package.

```bash
python3 -m unittest discover -s research/synthetic/tests -v
python3 -m unittest discover -s research/evidence/tests -v
python3 -m research.synthetic run --output-dir research/synthetic/output
python3 -m research.evidence validate research/synthetic/output/evaluation/report.json
python3 -m research.evidence validate research/synthetic/output/regression/report.json
python3 -m research.evidence validate research/synthetic/output/development/report.json
```

## Checks

```text
Ran 47 tests in 1.524s

OK
```

```text
Ran 29 tests in 0.327s

OK
```

Each of the three reports validated with exit 0. The evaluation line was:

```text
valid schema_version=1.1 report_id=synthetic-eval-v2 configurations=18 scenarios=72 horizons=288
Descriptive differences only. This output is not a profitability verdict, a payout claim, or a trading approval.
```

`compare` of `no-trade` and `trend-l20` on that report exits 1 because both use cohort `cohort-evaluation-chrono`. The alias was not changed. Doubled-cost `compare` exits 1 on evidence class. Paired differences are in `evaluation/paired.json`. Sampling intervals are in `evaluation/uncertainty.json` because schema `1.1` has no interval field. They are conditional on this generator, not a market confidence interval.

The run used 32 development paths and 256 evaluation paths per repeat market model, plus 9 dependent starts on the evaluation chrono path.

## Evaluation at 180 days, mixed paths, 256 trials

Net cash is per initial trial and includes the 100 fee. Every mean and every median is negative. `payout_meaning` is `simulated_eligibility`.

| Configuration | Pay | Fail before | Survive | Fail after | Net mean | Median | Mean interval |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| diversify-vol | 15 | 3 | 238 | 0 | -46.648 | -100 | -74.844 to -18.453 |
| trend-vol | 13 | 0 | 243 | 0 | -63.262 | -100 | -85.258 to -41.265 |
| diversify-gated | 5 | 7 | 244 | 0 | -80.305 | -100 | -98.570 to -62.040 |
| diversify-l20 | 5 | 251 | 0 | 5 | -80.305 | -100 | same mean as the gate |
| meanrev-l20 | 7 | 118 | 131 | 3 | -85.703 | -100 | -96.555 to -74.852 |
| trend-gated | 4 | 0 | 252 | 0 | -86.785 | -100 | -100.462 to -73.109 |
| trend-l20 | 4 | 246 | 6 | 2 | -86.785 | -100 | same mean as the gate |
| no-trade | 0 | 0 | 256 | 0 | -100 | -100 | degenerate at -100 |
| breakout-n20 | 0 | 0 | 249 | 7 | -100 | -100 | degenerate at -100 |

The order is the file's sanity sort. It is not a selection. `diversify-vol` leads only because its mean is less negative. The median is still the fee. Its 2.5 to 97.5 percentile of path net cash runs from -100 to about 826, so a few paths withdraw and most do not. The mean interval stays below zero. Repeat-withdrawal share is 1/256 for `diversify-vol` and 4/256 for `trend-vol`.

The gate does not change the net-cash mean versus the fixed twin on this sample. It does change survival: fixed trend fails 246 trials before payout and 2 after, while the gated trend fails none. That is fewer blown accounts, not a positive edge. Mean round trips on these 256 paths are about 111 for fixed trend, 98 for gated trend, and 86 for the volatility filter.

Doubled commission and slippage removes the fixed trend and fixed diversify withdrawals (net -100, with 255 and 256 failures). The volatility variants still show 3 and 2 withdrawals, with means -94.305 and -93.316. Still negative.

## Other evaluation regimes at 180 days

Adverse paths: every base-cost configuration above has mean net cash -100. `diversify-vol` fails 40 of 256 before any withdrawal and pays none. Null paths: `diversify-vol` mean -88.035 (interval -96.488 to -79.582), `trend-vol` mean -87.965. No-trade and breakout stay at -100 on null and adverse. No adverse or null mean is positive.

Development, 32 mixed paths, is not the evaluation. `diversify-vol` mean there was +10.219 with median -100. The untouched 256-path mean is -46.648 and the generator interval does not cover zero. The positive development mean was reported and then left alone.

## What the schema cannot say

- A sampling interval. It lives in `uncertainty.json`.
- Trade counts. They live in `activity.json`. Terminal failure reasons there include failures after a withdrawal, so they can exceed the schema's pre-payout failure count.
- Per-regime session pnl. It lives in `regimes.json` and uses the generator label after the fact.
- That a gap is protected by the stop. It is not.
- That close-mark and intraday trailing are the same. Only close-mark is in these reports.

## Next step

Review the draft. Do not merge it. Do not treat the sanity order, the development mean, or the generator interval as a market edge or a purchase signal.

## Third iteration

v2 outputs are copied unchanged under `research/synthetic/v2/`. Every seed used before this iteration, including `40000001`–`40000256`, is development evidence. The new development seeds are `50000001`–`50000032`. The holdout seeds are `60000001`–`60000256`.

Fills are now checked one at a time. An open that is already through a stop is closed before any new target. After an intraday wick raises the floor, the close is marked against that new floor. Several entries keep exact lots instead of a rounded average price. The risk gate uses the tighter of the trailing floor and the daily-loss line, and existing risk is the distance from the current mark to the stop. Horizon coverage looks only at the supplied `end_session` slice. A gap of more than three days inside that slice is rejected. Session pnl, commissions, gross withdrawals, and cash are reconciled on every trial.

The frozen set is no-trade, breakout, mean reversion, the v2 `diversify-vol` reference, plus hysteresis trend, selective range reversion, and a completed-bar regime allocation. Nothing was dropped or resized after the development run or the holdout.

On 256 legacy mixed paths, pre-cost trade pnl is small and price pnl after slippage is largely negative (about -827 for `diversify-vol`, -923 for hysteresis, -491 for selective reversion). Simulated net cash stays negative. Fewer failures are not the same thing as earning back the 100 fee. Median net cash is -100. `diversify-vol` mean is -31.18 with a generator interval about -65.5 to +3.1. That interval is not a robust positive expectation.

| Model (256 paths) | What the means did |
| --- | --- |
| legacy null, legacy adverse, martingale | At or next to -100. The martingale has no injected drift. |
| positive control | The built-in 0.8-tick momentum did not produce a positive net-cash mean after costs. |
| challenge | Breakout and `diversify-vol` means are positive. A non-negative price floor can ratchet a crashed bar upward. That residual bias is not a market edge and was not tuned away after the fact. |

Policy grid, 64 paths, not 256: intraday trailing and a 500-unit reserve do not turn the legacy-mixed means positive. The wider reserve removes the small hysteresis payouts.

```bash
python3 -m unittest discover -s research/synthetic/tests -q
python3 -m unittest discover -s research/evidence/tests -q
python3 -m research.synthetic v3 --output-dir research/synthetic/output/v3
python3 -m research.evidence validate research/synthetic/output/v3/holdout/report.json
```

```text
Ran 57 tests in 1.665s

OK
```

```text
Ran 29 tests in 0.368s

OK
```

```text
valid schema_version=1.1 report_id=synthetic-v3-holdout configurations=14 scenarios=84 horizons=336
Descriptive differences only. This output is not a profitability verdict, a payout claim, or a trading approval.
```

Development, intraday-reserve, and close-reserve reports also validate. No result here is a riskless or robust positive expectation, and none of it is a reason to buy an account.

