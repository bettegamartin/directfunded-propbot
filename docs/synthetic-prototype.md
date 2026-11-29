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

## Fourth iteration

v3 code paths and `research/synthetic/output/v3/` are unchanged. Every seed published before this iteration is development evidence. New ranges, not reused: holdout `80000001`–`80000256`, edge ladder `81000001`–`81000032`, policy `82000001`–`82000064`.

`challenge._positive` still rewrites the open after the low. It is labelled a biased diagnostic so the v3 challenge paths stay reproducible. `research/synthetic/causal.py` is the replacement. The open is the previous close plus a jump drawn before the bar's innovation and wicks. A non-positive open or close is pinned on that bar only. Wicks may be clipped at 1 and do not move the open or the close. Drift, persistence, jumps, and a time-varying correlation stay inside the generator. Strategies still see only completed bars.

Diagnosis now reports gross trade pnl, slippage loss (gross minus slipped price pnl), commission, net trading pnl, and net pnl per trade, and checks that those add up. Net cash remains the withdrawal-option payoff, receipts minus the 100 fee. `stalled_after_activity_paths` counts accounts that traded and were later blocked. `stranded_never_traded_paths` is only the never-traded case. Entry-block fraction, terminal capacity, and activity at 30/60/90/180 days are in the same sidecar.

The two new rules were written before the run and were not refit: `trend-cost-threshold` needs a completed 20-bar move of at least 6 ticks (about two round trips of the 14-unit base cost), and `slow-turnover` uses a 60-bar direction that changes only after 10 agreeing completed bars. Controls kept: no-trade, breakout, mean reversion, and `diversify-vol`.

A no-cost four-bar fixture with a constant +2 tick close-to-open matches `4 * 2 * 5` price pnl exactly. The activation fee still makes net cash -100 on that fixture. The analytical break-even for one round trip over a 6-bar session is `14 / (6 * 5) = 0.467` ticks per bar, before the fee. A one-bar round trip would need 2.8 ticks. On the 32-path ladder, `trend-cost-threshold` mean net trading pnl is about -648 at 0.25 ticks and about +61 at 0.5 ticks. Plain `trend-l20` is about -0.4 at 0.5 ticks and about +2000 at 1.0 tick. At 2.0 ticks both are about +5765. Net cash is -100 at every ladder edge. One contract capturing about 2 ticks a bar for six bars is on the order of 60 before the 14 round-trip cost, under the 150 qualifying-day rule, so the withdrawal option does not open. That is an account-rule bottleneck on a known synthetic edge, not a claim that the edge survives costs in a market.

On 256 causal paths, base cost, 180 days, mean net trading pnl:

| Configuration | Martingale | Challenge | Positive control (0.8 tick, not a promotion world) |
| --- | ---: | ---: | ---: |
| no-trade | 0 | 0 | 0 |
| breakout-n20 | -122 | -305 | -754 |
| diversify-vol | 0 (no trades; 24-tick entry) | -226 | +169 |
| meanrev-l20 | -1026 | -1261 | -2012 |
| trend-cost-threshold | -732 | -1163 | +1223 |
| slow-turnover | -1279 | -1322 | +1117 |

Every net-cash mean and median is -100. Generator intervals for net cash are the point -100. There are no payouts and no repeat payouts. Cost stress does not create one. The positive-control trading pnl grows with horizon (`trend-cost-threshold` about +165 / +391 / +580 / +1223 at 30/60/90/180) and net cash stays -100.

An 8-path diagnostic on already published v3 development seeds, legacy mixed, shows the same split: trading pnl negative after slippage and commission, and previously active gated accounts blocked on later entries (`diversify-vol` blocked about 85% of requested entries and stalled on all 8 paths). That file is not a new evaluation.

Policy grid, 64 new seeds, close-mark reserve 160, intraday reserve 160, and close-mark reserve 500: martingale and positive-control net cash stay -100. Changing the trailing mark or the reserve does not create a payout on these paths.

**No candidate promoted.** None had positive net trading pnl and positive expected net cash on the causal martingale and the causal challenge, at base cost and at cost stress. The injected positive control is a timing check, not a promotion world. Synthetic rank was not used to change a rule.

```bash
python3 -m unittest discover -s research/synthetic/tests -q
python3 -m unittest discover -s research/evidence/tests -q
python3 -m research.synthetic v4 --output-dir research/synthetic/output/v4
python3 -m research.evidence validate research/synthetic/output/v4/report.json
python3 -m research.evidence validate research/synthetic/output/v4/policy/close-reserve-160/report.json
python3 -m research.evidence validate research/synthetic/output/v4/policy/intraday-reserve-160/report.json
python3 -m research.evidence validate research/synthetic/output/v4/policy/close-reserve-500/report.json
```

```text
Ran 61 tests in 1.625s

OK
```

```text
Ran 29 tests in 0.386s

OK
```

The v4 command also validated each report before writing the promotion line.

```text
valid schema_version=1.1 report_id=synthetic-v4-holdout configurations=12 scenarios=36 horizons=144
valid schema_version=1.1 report_id=synthetic-v4-close-reserve-160 configurations=6 scenarios=12 horizons=48
valid schema_version=1.1 report_id=synthetic-v4-intraday-reserve-160 configurations=6 scenarios=12 horizons=48
valid schema_version=1.1 report_id=synthetic-v4-close-reserve-500 configurations=6 scenarios=12 horizons=48
```

This is not a market edge and not a reason to buy an account.

## Offline readiness

The walker is ready as an offline synthetic check only when all of the following hold:

- Signals use completed bars. An open is fixed before that bar's high, low, and close.
- Costs scale with contract count. A gap through a stop is closed before a new target and is not reserved.
- Session pnl, commissions, gross withdrawals, receipts, and cash reconcile.
- Schema 1.1 `validate` exits 0. Net trading pnl and net cash are reported separately.
- A no-edge generator has increments with conditional mean near zero, and a known strong edge matches its no-cost payoff.
- Failed or negative results stay in the output. A synthetic rank is not a promotion.

## Fifth iteration: provider readings and a local bar contract

v4 commit `29a4acd2bb335c02297033d1b7422468a391cd16` and `research/synthetic/output/v4/` are unchanged. The same v4 seeds, generators, and strategy rules were scored again. Nothing was refit. No candidate is promoted.

Public pages were retrieved on 2026-11-28. The URL, page date, and status of each rule are in `research/synthetic/output/policy/sources.json`. A rule that the page does not state is not treated as fact. This repository is a generic research prototype. It is not a Tradeify bot, it is not owned by one trader, and it must not be deployed or shared across firms. Tradeify's public guidelines require sole ownership, exclusive use inside Tradeify, no high-frequency trading, and verification. Futureify allows automation only when the account rules are followed. Those prohibitions are recorded, not encoded as a trading system.

The verified-subset profiles, both 25k, are offline readings:

| Reading | What the retrieved pages state | What this profile refuses to invent |
| --- | --- | --- |
| Tradeify Lightning, post-2025-09-12 | EOD trail of 1000, intraday touch is a hard breach, no daily-loss limit, 1-mini cap, fresh goals 1500 then 1000, fixed gross request 1000, 90% split, consistency 20/25/30, lock at balance 26100 to floor 25100, list price 345, no reset. Idle time warns and does not close the account. | Next-session approval is a labeled processing scenario. The 10-second holding test cannot be measured on these bars, so it is omitted. Commission exclusion is quoted for consistency and assumed for the profit goal. |
| Futureify Direct | EOD trail of 1000, no daily-loss limit, one-time profit goal 1500, request range 500 to 1000, 90% split, 25% of total cash profit, lock at balance 26000 to the starting balance, list price 395, no reset. No trade for 14 calendar days warns; 21 calendar days closes the account. | A second payout cycle is not stated, so a second request is refused. The diagnostic requests the 1000 cap. Intraday touch fails even though the page does not say a recovery saves the account. No 25k contract cap was stated. |

On the 256 causal challenge paths, mean net trading pnl stays negative for every rule that trades, and there are no payouts. Mean net cash is the listed price with the sign flipped: -100 invented, -345 Tradeify, -395 Futureify. Futureify closes the no-trade paths for inactivity (256 of 256). Tradeify only records an idle warning. The injected 0.8-tick control is not a promotion world. Under that control, Tradeify `trend-cost-threshold` has 186 first payouts, no repeats, and mean net cash about +309; Futureify has 15 first payouts and mean net cash about -342.

The strong-edge ladder is the same 32 paths as v4. At 2 ticks per bar, net trading pnl is about +5765 under all three policies. Invented net cash stays -100 because the qualifying-day rule never opens. Tradeify net cash is about +4155, with a first and a repeat payout on all 32 paths. Futureify net cash is exactly 900 - 395 = 505, one payout on all 32 paths and no repeat, because the unstated second cycle is refused. That is a known synthetic drift meeting a quoted payout rule. It is not a market result and not a reason to buy an account.

`research/synthetic/adapter.py` reads only text the caller already has. It requires an offset and a named timezone, integer ticks, a contract id and roll date, and shared provenance. A bar after `as_of`, a gap, or an expired contract is rejected. No file is fetched.

```bash
python3 -m unittest discover -s research/synthetic/tests -q
python3 -m unittest discover -s research/evidence/tests -q
python3 -m research.synthetic policy --output-dir research/synthetic/output/policy
python3 -m research.evidence validate research/synthetic/output/policy/invented/report.json
python3 -m research.evidence validate research/synthetic/output/policy/tradeify/report.json
python3 -m research.evidence validate research/synthetic/output/policy/futureify/report.json
```

```text
Ran 74 tests in 1.663s

OK
```

```text
Ran 29 tests in 0.332s

OK
```

```text
valid schema_version=1.1 report_id=synthetic-policy-invented paths=causal_martingale=256,causal_challenge=256,causal_positive=256
valid schema_version=1.1 report_id=synthetic-policy-tradeify paths=causal_martingale=256,causal_challenge=256,causal_positive=256
valid schema_version=1.1 report_id=synthetic-policy-futureify paths=causal_martingale=256,causal_challenge=256,causal_positive=256
```

A future real-data adapter, which this repository does not implement beyond the local contract above, would have to:

- Read only a local, already-approved bar file. No broker session, no order route, no account identifier, and no licensed feed copied into this public repo.
- Align symbols on a shared clock, reject missing or out-of-order sessions, and refuse to fill a gap by extrapolation.
- Expose the same cost, stop, and gap semantics the walker already tests.
- Keep the evidence class, assumptions, and limitations explicit, and keep `live_evidence` false until a separate review says otherwise.

## Sixth iteration

Commit `064454b3b6aa712f9374a115cc4d6faaeaa2e676` and its outputs stay the baseline. No strategy was refit, and the 256-path policy files were not regenerated. The floor lock now refuses to move down. Those published profiles pin the floor at the first crossing, before the trail can pass that pin, so the correction does not change the saved aggregates.

The loader no longer sorts before it looks for disorder. Equal bar counts are not treated as the same clock. Duplicates, a missing interior bar, and a missing whole session are rejected. A session id comes from a synthetic calendar, not from the calendar date of the bar. Overnight, holiday, early-close, and DST fixtures are in the tests. Tick size and tick value stay on the contract and must be finite and constant. A clean roll is two segments. Their price jump is not profit. An overlapping roll is rejected. A session that `as_of` has not finished is dropped rather than closed early.

The preserved Tradeify ladder mean of 4155 is five 900 receipts minus the 345 list price. The repeat flag only means the count is at least two. Futureify's second cycle is unknown. Not simulating it is not a probability of zero. The 10-second Tradeify gate still cannot be measured, so a model approval is not verified eligibility. The payout and Direct pages were fetched again on 2026-11-28. The 25k figures and the October 17 and September 28 page dates were unchanged, and the second cycle was still unstated.

```bash
python3 -m research.synthetic accept
```

That command runs both test suites, validates the preserved v4 and policy reports, and prints the gate. This run was 82 synthetic tests and 29 checker tests, then four preserved reports validated.

| Gate | Result |
| --- | --- |
| Offline software | GO. The corrected adapter and the monotonic lock are covered by tests, and the preserved reports still validate. |
| Provider use | NO-GO. This is not a Tradeify bot. Simulated approvals are conditional on the model, not on the unevaluable 10-second rule. |
| Futureify second cycle | Unknown. |
| Private data | NO-GO. A later file would have to be local and bring its own calendar, tick value, and an explicit roll cut. Nothing here fetches one. |

No candidate is promoted. This is not a market edge and not a reason to buy an account.

## Seventh iteration

Issue #7 still says synthetic data only, frozen rules, and no claim that a simulation is a market edge. Commit `c053b4d145850d7579ca43ffa147e05742d4ab57` and every earlier output stay in place. The new files are under `research/synthetic/output/session/`.

The hypotheses are not claims. Gao, Han, Li, and Zhou, Journal of Financial Economics 129(2), 394-414 (2018), report that the first half-hour predicts the last half-hour in ETFs. The public RePEc abstract was read on 2026-11-28. Holmberg, Lönnbark, and Lundström, Finance Research Letters 10(1), 27-33 (2013), study an opening-range breakout on crude oil and assumed no costs. SSRN abstract 7428398 was not retrieved and is marked as a preprint. The futures papers cited in the request were not re-abstracted. QuantConnect's public docs say a Free organization has one backtest node and one research node, that its futures dataset is served free on their cloud for CBOT, CME, COMEX, ICE, and NYMEX, and that minute history is one trailing year. Second and tick data are not on the free tier. Nothing was signed up for, and that data was not copied here. Redistribution into this repo is not granted.

The evaluation uses six 30-minute buckets: open, first half-hour, three middle bars, last half-hour. A 5-minute tape was not run. SYN-A keeps tick value 5. SYN-B uses an invented tick value of 25 so the same stop is a larger dollar risk. They are not listed futures. The planted coefficients are 0, 0.15, 0.8, and -0.5, plus a gap fill and a withheld lead. They were not fit to a paper. Development seeds `83000001`–`83000016` did not drop a rule. Evaluation seeds `84000001`–`84000256` are new. The lead world was withheld from development.

A null loss is expected. It falsifies an unconditional edge. It does not end the research, and it is not required to be positive. On 256 paths, base cost, mean net trading pnl:

| Rule | Null | Weak 0.15 | Strong 0.8 | Inverted | Own world |
| --- | ---: | ---: | ---: | ---: | ---: |
| no-trade | 0 | 0 | 0 | 0 | 0 |
| late-follow | -572 | +1033 | +4230 | -1589 | |
| late-momentum | -543 | +1703 | +4127 | -1655 | |
| gap-reversal | -78 | | +925 | -696 | gap-revert +1525 |
| lead-lag | -1243 | | -711 | | lead +3350 |
| compression-break | -19 | +26 | +234 | -132 | not planted |

Doubled costs remove the weak first-to-last trading pnl (`late-follow` about -1563, `late-momentum` about -263) and leave the strong planted effect positive. The gap fill stays positive at doubled cost (about +923). Compression has no planted low-range state, so it is not identified and not rejected. Lead-lag loses wherever the lead was not planted.

None of this is a real-world strategy. The mechanisms worth a later free-data test are `late-momentum` first, because the filter held up better than the unfiltered control and the inverted world went the other way, and `gap-reversal` second, because its own world survived doubled costs while the null did not pay. The later test has to include a trend control: the gap rule also made money in the strong trend world. Lead-lag is a method check until a leader is named in advance.

QuantConnect is not used yet. If a later free-tier run is approved, the pre-registered test is: one liquid future, minute bars, first 30 minutes versus last 30 minutes, flat in between, cost equal to one published round trip plus one tick, and a year split frozen before the second year is scored. The same split can host the gap fade. No threshold search on the test year. A sign shuffle of the first half-hour is the null. That plan does not download data now.

```bash
python3 -m research.synthetic session --output-dir research/synthetic/output/session
python3 -m research.synthetic accept
```

The session command validated `synthetic-session-dev` and `synthetic-session-eval`. The provider slice is 32 new seeds, not 256. On the strong planted world, the Tradeify reading pays more than once and the Futureify reading pays once, because a second cycle is still unknown. On the null, both stay at the listed fee with the sign flipped. Acceptance then ran 88 synthetic tests and 29 checker tests, and the preserved reports still validated.

## Eighth iteration

The coarse six-bar study is unchanged in `research/synthetic/output/session/`. Its first-bucket signal ran from the open of bar 0 to the close of bar 1, which is 60 minutes. The corrected clock is thirteen 30-minute bars. Bar 0 is the opening half-hour, measured from the prior close. Bar 12 is the last half-hour. The order is sent only after bar 11 has closed, so the fill is the next open. Positions do not carry overnight. SYN-M is an invented micro-like unit, one currency unit per tick. It is not MES. Ten of those units are a labelled mini-equivalent and are not traded. SYN-N has the same tick value. It is not the old high-tick SYN-B.

`gap-once` takes one entry, exits at half the gap or after six bars, and does not re-enter after a stop. `gap-hold` is the old hold-to-close rule on the new clock. `late-m30` is one book. `late-book` is two books. The entry needs six ticks, one round trip of the walker's commission of 2 plus one tick of slippage. The stop is eight ticks. Neither number was searched. Development seeds `86000001`–`86000016` did not include the strong control and did not drop a rule. Evaluation seeds `87000001`–`87000256` are new.

On 256 paths, mean net trading pnl, with the generator interval in brackets:

| Rule | Null | Weak | Strong control | Own contrast |
| --- | ---: | ---: | ---: | ---: |
| late-m30 | -351 [-360, -341] | -206 [-215, -196] | +527 [513, 541] | inverted -704 |
| gap-once | -121 | | | gap-revert -112, gap-continue -126 |
| gap-hold | -151 | | | gap-revert +107 [78, 136], gap-continue -294 |

Doubled costs make `gap-hold` on the 0.6 fill about -441, and `late-m30` on the weak effect about -662. The strong control is still about +57 after doubled costs. Every median net cash on the invented account is -100. Trading pnl of a few hundred units never opens the withdrawal. That is the cash option, not the trading result.

A shadow on the null, 32 paths, gives `late-m30` gross about +31 and net about -446. Flipping the signal flips the gross sign, so the small gross is not a one-sided bias. `gap-once` gross is about -143. A sign rule on the causal martingale has gross about -3. Price-floor pins on the resampled null paths are 0. A null loss is expected. A payout on a planted path would not be a payment; here there were none.

The provider slice is 64 paths, not 256, and now includes the gap worlds, the weak effect, the mixture, and a cushion gate beside the unchanged profile. Mean net cash is -345 under the Tradeify reading and -395 under the Futureify reading, including the strong control, where trading pnl is about +530 to +550 and still never reaches a 1500 goal at one unit per tick. The cushion gate does not change `late-m30`, because eight units of stop risk do not bind. Futureify closes the no-trade paths for inactivity. Its second cycle is still unknown. The Tradeify 10-second gate is still unevaluable.

The break-even planted last-bar coefficient for `late-m30` sits between 0.15 and 0.8. The break-even gap fill for `gap-hold` sits above 0.25 and does not survive doubled costs at 0.6. `gap-once` did not get the trading pnl positive. Those are sensitivities of the generator, not a market prevalence.

Free minute history on the QuantConnect free tier is one trailing year, not two. A two-year split does not fit. Inside that year the only honest pilot is chronological: about six months to inspect the frozen sign, three months as a check, and three months untouched. That is on the order of 250 sessions and is too small to confirm a half-hour effect estimated on a much longer ETF sample. Daily free files cannot see a 30-minute window. No redistributable free intraday futures tape was identified for this public repo, and none was downloaded.

Next, in order: keep `late-m30` as the empirical pilot because the strong control is cleanly signed and the null gross is cost, not edge. Keep `gap-hold` only as a cost-sensitivity case, because `gap-once` gave up the fill and doubled costs removed the rest. Do not add another threshold. Do not treat either as a strategy to trade.

```bash
python3 -m research.synthetic rth --output-dir research/synthetic/output/rth
python3 -m research.synthetic accept
```

Acceptance after this run: 92 synthetic tests and 29 checker tests. The rth command had already validated `synthetic-rth-dev` and `synthetic-rth-eval`.

## Ninth iteration

The phase 8 files stay in `research/synthetic/output/rth/`. Its shadow read a bar and filled that same bar's open, and a position could cross the session. That function is now marked deprecated. `shadow_pending` fills the target from the previous completed bar and is flat at the session close. A hand fixture of a 4-tick move at 125 cents per tick is 500 cents gross and 150 cents net. The same path with an 8-tick stop is -1000 cents gross. The old shadow is not used for the ranks below.

Every integer in this book is one cent. One dollar is 100. The schema code remains USD because the checker requires a three-letter code. SYN-M is 125 cents per tick, an invented micro-like unit, not MES. A second book uses 1250 cents per tick, ten of those ticks, and is not a listed mini. Commission is 50 cents per micro fill and 500 cents on the wide book. Sizes 1, 2, 4, and 6 were frozen. Tradeify's quoted cap is 10 micro equivalents. Futureify's cap is unknown, so that profile uses 6 only as the study grid.

The old mixed family was not changed. The new regimes are separate: a flat martingale, a persistent weak or strong drift, an inverted continuation, an opening-range drift, and a Markov gap mixture that includes zero and adverse fills. Development seeds `90000001`–`90000016` did not include the strong or inverted controls. Evaluation is 128 paths, not 256. The shadow is 32 paths. The size and provider slices are 64 paths. The wide book is 32.

On 128 paths at one micro, mean net trading pnl in cents, with the generator interval:

| Rule | Flat | Matching world | Strong control | Doubled cost on the match |
| --- | ---: | ---: | ---: | ---: |
| late-m30 | -15523 [-17041, -14005] | late-weak +2086 [465, 3706] | +89756 [87378, 92134] | -23659 |
| gap-hold | +5143 [1114, 9171] | gap-persist +9364 [5638, 13091] | | -19175 |
| trend-break | +316 [-2830, 3462] | trend-weak +4404 [1807, 7002] | +93992, and +74104 at doubled cost | -12879 |
| orb-hold | -5067 [-7645, -2489] | orb-weak +31644 [28873, 34416] | | -12887 |
| switch | -696 [-3628, 2235] | gap-persist -465 | | -26541 |

Every median net cash at one micro is -10000 cents, the fee. No rule is a research lead. The doubled-cost test removes the weak results. The corrected shadow, with no stop, puts `gap-hold` on the flat world at about -10067 cents per contract. The same shadow with the 8-tick stop is about +4213. The account's positive null is the stop, not the signal. `orb-hold` on the inverted world is negative without the stop and positive with it. Full-horizon price-floor pins on eight flat paths are 0. A causal-martingale sign rule ends flat, and its mean gross is about 3 ticks.

Size does not create the edge. On 64 paths, `late-m30` per contract stays about -14015 cents on the flat world at 1, 2, 4, and 6. The gate-off profile is within a few hundred cents of the gate-on profile, so six micros do not use the cushion. Six micros on the weak effect produce 4 first payouts out of 64 and a mean net cash of -5589 cents. The median is still -10000. Six micros of `gap-hold` on the flat world produce a mean net cash of +35838 cents and 24 first payouts. That is the stop, scaled. It is not a signal.

On the Tradeify cents profile, one micro of `late-m30` on the strong control makes about 91937 cents and pays nothing. Four micros make about 367747 cents. All 64 paths pay, the mean receipt count is 2.69, and mean net cash is 207375 cents. Doubled costs leave 49 repeats and 12 failures. The same stop with the cushion gate cuts that to one receipt, mean net cash 55500 cents, and no repeat. Futureify pays once, mean net cash 50500 cents, and refuses the unknown second cycle. After that receipt the cushion gate leaves many of those paths idle, and the inactivity rule then closes them. The wide 1250-cent book asks for four contracts and is filled as one: the x1 and x4 `late-m30` results match. None of these receipts is a payment. The strong control is a planted coefficient of 0.8, not a market.

No finalist. The useful gap is not another threshold. `late-m30` is the empirical pilot because the null is negative, the weak effect is small and dies at doubled cost, and the strong control is signed in the no-stop shadow. `trend-break` is the second pilot only where a compression state is actually present; its weak result dies at doubled cost, and the account stop makes the inverted world look profitable. Do not scale `gap-hold`. A later free-data check, not run, stays inside one trailing minute year: six months, then three, then three. That sample cannot separate a weak half-hour effect from costs. No file was downloaded and no paper order was sent.

```bash
python3 -m research.synthetic book --output-dir research/synthetic/output/book
python3 -m research.synthetic accept
```

Acceptance after this run: 99 synthetic tests and 29 checker tests. The book command validated the development, evaluation, size, provider, and wide reports.

## Tenth iteration

Phase 9 stays in `research/synthetic/output/book/`. Those files store cents and the schema code says USD. This phase does not rewrite them and does not emit another schema report. The walker still adds in cents. Every published figure here is cents divided by 100, in `research/synthetic/output/path/`, with `schema_1_1` false. The pinned checker was not changed. Do not compare these dollars with the phase 9 schema numbers.

A 30-minute bar is six traded prints. A stop fills at the first print through it. If the print jumps past the stop, the fill is that print, not the stop. The coarse clock adds a wick the prints never traded and then fills at the stop price. On 128 zero-drift paths, gross dollars:

| Book | Long | Short | Random sign |
| --- | ---: | ---: | ---: |
| No stop | -29.65 [-141.07, 81.78] | 29.65 [-81.78, 141.07] | -2.83 [-115.21, 109.55] |
| Fine stop | 48.80 [-21.66, 119.25] | -19.91 [-85.66, 45.84] | 7.68 [-55.93, 71.28] |
| Coarse stop | 476.01 [409.99, 542.02] | 421.36 [360.54, 482.18] | 449.34 [391.76, 506.91] |

The no-stop and fine-stop intervals cover zero. The coarse stop does not. A hand gap from 100 to 90 with a stop at 95 fills at 90 on the prints and at 95 on the coarse clock. That is the phase 9 stop, and it is not used for the ranks below. Size stays one contract.

Three exits were written down before the run: `orb-wide` and `trend-wide` need a break of at least a quarter of the prior range, then a 16-tick stop, an 8-tick trail, and a 10-bar time exit. `select` takes the wide break only after a completed directional session and skips a range. `late-m30`, `orb-hold`, and `trend-break` are the references. Development did not see `jump-weak`. Evaluation is 128 paths.

On the fine clock, weak-world net dollars per trade are about -2.09 for `late-m30`, -2.57 for `orb-hold`, -1.07 for `trend-break`, -2.74 for `orb-wide`, -2.91 for `trend-wide`, and -2.73 for `select`. Doubled costs are worse. `select` trades about 0.62 times a week instead of about 5, and the path loss is smaller, but the loss per trade is not. No rule is a research lead. `trend-break` on the inverted opening path is about +144.70 with interval about +94.89 to +194.51. That world fades the opening bar. It was not the predeclared weak-continuation test, and the same rule loses about 172.82 on the zero path. It is a hypothesis for a later tape, not a promotion.

The withdrawal option, with the intrabar wick fill turned off, has median cash of -100 dollars on the invented account, -345 under the Tradeify reading, and -395 under the Futureify reading. There is no repeat payout. Futureify's cap and second cycle stay unknown. The 10-second gate was not modeled. The cushion gate is the same 16-tick distance with the gate on, and on Futureify it leaves paths idle until the inactivity rule closes them.

The stopping rule written before the run is met. The fine-print martingale gross sits inside sampling noise of zero, the weak-world net per trade fails at doubled cost, and the large zero-world gross appears only on the coarse stop. Another planted coefficient or a larger size will not add information. The next record is one trailing minute year, six months then three then three. No file was downloaded and no paper order was sent.

```bash
python3 -m research.synthetic path --output-dir research/synthetic/output/path
python3 -m research.synthetic accept
```

Acceptance after this run: 106 synthetic tests and 29 checker tests. The path command writes dollars and does not emit a schema report.

## Eleventh iteration

`fine_result` never applied a floor or a payout. The phase 10 account turned the intrabar stop off and still reserved a 16-tick stop that was not an order. Those provider dollars are not the stopped trades. The new ledger walks the same prints, places the stop on the raw entry, and charges slippage in cash. A print through the stop is the fill. A later print in the bar cannot undo a floor touch. A gap closes the old position before a new one is opened. When the floor and the gate do not bind, the ledger's net cents match the fine shadow. Six prints are not a bid and an ask, and they cannot test a 10-second hold. Futureify's cap and second payout stay unknown. This is not provider eligibility.

The paired check uses seeds `95000001`–`95000016`, the first 16 of the phase 10 evaluation, not a new holdout. No rule was changed. On the zero path, invented net dollars are about -160 for `late-m30`, -381 for `orb-hold`, and -215 for `trend-break`. Cash is those amounts minus the 100 fee. The same fills under the Tradeify reading leave cash about -505, -720, and -560. The cushion gate, reserving the stop that is actually placed, changes `orb-hold` on the zero path from about -375 to about -104 of trading pnl and still pays nothing. Futureify closes all 16 no-trade paths for inactivity. No payouts.

`trend-break` on the weak path is about +4.61 on these 16 seeds and about -95 of cash. The 128-path fine result was negative. Sixteen seeds are not a new selection. Nothing here is a profitable candidate.

The frozen shortlist, in `research/synthetic/empirical.py`, is three hypotheses to test on a later tape: `trend-break`, `late-m30`, and `orb-hold` as the comparison. `gap-hold` is only a secondary diagnostic, with the warning that a stop filled off a print is not a clean gap fade. The session window, the roll, and the 50-cent commission are provisional. The free minute year, if later authorized, is six months, then three, then three, and the last three stay unread until one primary name is declared. A negative untouched result, or an interval that covers a loss larger than one round trip, is a no-go for an account. It is not a reason to end the research.

```bash
python3 -m research.synthetic pilot --output-dir research/synthetic/output/pilot
python3 -m research.synthetic replay --csv research/synthetic/fixtures/synthetic_prints.fixture
python3 -m research.synthetic.templates.qc_synthetic_research --csv research/synthetic/fixtures/synthetic_prints.fixture
python3 -m research.synthetic accept
```

The template reads that local synthetic file only. It does not call QuantConnect, download a market, or send an order. A later file needs the user's own calendar, tick value, and roll cut, or a login the user starts. This run does not have either.

Acceptance after this run: 112 synthetic tests and 29 checker tests. The pilot file is dollars and is not a schema report. No hypothesis is a profitable candidate. The next evidence is a real session file, not another invented price.

## Twelfth iteration

No market file was requested. `AUTHORIZE_FREE_HISTORY` defaults to false. The paste-ready cell is `research/synthetic/templates/qc_free_research.py`. A phone or desktop browser is enough: free organization, Research, one cell, run it with the flag left false. It prints aggregates from invented minutes. Setting the flag true is the owner's later choice, inside their own Research session, and this run does not do that.

MES, not MNQ. The frozen half-hour hypothesis is an equity-session result, and MES is the micro contract on the S&P 500. Tick size 0.25 and 1.25 dollars per tick are the contract terms. Commission of 0.50 dollars per side is provisional. The roll is the front quarterly expiry that is still eight days away. That date is known before the session, and the price jump is not a trade.

A minute bar is four prices, not six prints. If the open has already crossed the stop, the fill is the open. If only the low or the high crosses it, the fill is that printed extreme, not the stop price in between. A missing minute drops the session. Nothing is filled forward. Twelve months split into six, three, and three. The last three stay out of the score until `release_holdout` is set, and the decision name stays `trend-break`. `late-m30` and `orb-hold` are comparisons. No payout model is applied. No minute bars are exported.

If the free minute history is not on the account, do not scrape a tape. The lawful fallback is the same notebook on a later Research session the user starts, still with no broker and no order.

```bash
python3 -m research.synthetic.templates.qc_free_research
python3 -m unittest research.synthetic.tests.test_minute_book
python3 -m research.synthetic accept
```

Acceptance after this run: 118 synthetic tests and 29 checker tests. The research cell requested no history. No hypothesis is a profitable candidate.

## Thirteenth iteration

The previous cell imported this repository and called `history` with a ticker string, so a blank notebook could not run it. The replacement is one file, `research/synthetic/templates/qc_free_research.py`. It has no repository import. With the flag false it prints dollar aggregates from invented minutes and does not construct `QuantBook`. With the flag true it builds `QuantBook`, sets the New York clock, asks for individual MES contracts, subscribes with `fill_forward` false, and requests minute history only from 2025-12-01 through 2026-08-31. September through November 2026 is not requested. Each contract is its own request. An empty result does not switch to a paid resolution. MNQ is configured and is not fetched unless `COMPARE_MNQ` is set after the MES pass. `trend-break` stays the only decision name.

A minute is still four prices. The fill is the open when the open has crossed the stop, otherwise the printed extreme. That is not a live order. The notebook was not run in QuantConnect's cloud.

Acceptance after this repair: 119 synthetic tests and 29 checker tests. The default cell requested no history. No hypothesis is a profitable candidate.

## Fourteenth iteration

The thirteenth cell could run in a blank notebook, and its decisions were not the frozen rules. A flat target did not exit, a prior session could leak into the next contract, and a naive New York stamp was labeled UTC. The same file now carries the frozen `trend-break`, `late-m30`, and `orb-hold` decisions. `late-m30` is the prior close to the first half-hour close, and only after bar 11. `trend-break` still requires a compressed prior session. `orb-hold` still exits at its target or after eight bars. A new target is filled on the next open, including a flat target and a reversal. A roll flattens at the old contract's last close and drops the prior bars.

History, when the flag is on, is a typed `TradeBar` request from local midnight to the next local midnight. The official history tables stamp 09:31 and 16:00, so that stamp is the bar close. `end_time` is used when the bar has one. A bar with no end stamp is dropped. September 2026 is not requested. Inspect is December 2025 through May 2026. The check is June through August 2026. Each segment reports gross, costs, net, doubled cost, trades per week, a conservative intraday drawdown, and a sampling interval. An empty request is `request_failed`, not a no-trade result. MNQ uses 0.50 dollars per tick and is scored only when `COMPARE_MNQ` is true. The cloud runtime is still not verified.

## Fifteenth iteration

The owner's free-history smoke returned an iterable of bars and a frame that mixes trade OHLC with quote columns. The cell now reads both, including a .NET-style iterable that is not a list. A missing trade price is dropped. A missing quote stays missing. Duplicate ends are counted once. A QuoteBar request is added only when the trade payload has no bid and ask. The printed preflight is counts and contract identities, not prices.

REQUEST_MODE stays "smoke", which asks only for 2026-08-17 through 2026-08-21. "full" is 2025-12-01 through 2026-08-31. September through November are not requested. An incomplete window is marked partial and fail-closed. The fixed-cost net is unchanged. When a prior minute has a valid bid and ask, a separate quote net replaces the one-tick slip with half that spread and does not add the two.

Acceptance after this repair: 130 synthetic tests and 29 checker tests. The default cell requested no history. The invented late-m30 fixed-cost smoke is still 5.00 dollars gross and 1.50 net. No hypothesis is a profitable candidate. QuantConnect was not called from this run.

## Sixteenth iteration

The free account's contract list was empty, and direct symbol construction worked. When the chain is empty, the cell now calls the documented `SymbolRepresentation.parse_future_symbol("MESZ25")` for the four index codes already found: Z25, H26, M26, and U26. `Symbol.create_future(ticker, Market.CME, expiry)` is not given an invented date. June 19, 2026 is a Friday and a holiday, so a third Friday is not assumed. Two bars with the same end and different prices reject the session. A missing weekday is not treated as the prior close.

A last stamp of 2026-08-28 17:00 does not include Monday 2026-08-31. 17:00 is the futures day-session break in the QuantConnect hours model, not the 16:00 cash close. Cash 09:31-16:00 remains the MES and MNQ window. That coverage is not complete. `research/synthetic/expansion_plan.py` locks MES trend-break as the only confirmatory name. The other seventeen of the eighteen symbol-rule pairs stay unread. Gold and crude do not inherit the equity session.

Acceptance after this pass: 134 synthetic tests and 29 checker tests. The default cell still requests no history. Monday 2026-08-31 stays unconfirmed. No hypothesis is a profitable candidate.

```bash
python3 research/synthetic/templates/qc_free_research.py
python3 -m unittest research.synthetic.tests.test_qc_cell
python3 -m research.synthetic accept
```

## Seventeenth iteration

The notebook at `33757635dc497688ff057ca0008b07fa22bf1d67` is unchanged. `research/synthetic/candidate_gate.py` refuses an empty or partial slice instead of calling it zero trades. December through May is development. June through August is validation. September through November are refused. A fixture or a smoke is not market evidence. MES trend-break is the only confirmatory name. The uncertainty interval resamples sessions in blocks.

`research/synthetic/minute_account.py` repeats the pinned minute fill order on fictional prices. The unconstrained shadow matches that notebook. A floor crossed by the minute's adverse extreme stays failed when the close recovers. A pending entry that does not fit the cushion is refused. A withdrawal uses the existing payout rule and is labeled a hypothetical fixture, not provider eligibility.

Acceptance after this pass: 143 synthetic tests and 29 checker tests. The pinned notebook was not edited. No hypothesis is a profitable candidate.

```bash
python3 -m unittest research.synthetic.tests.test_candidate_gate
python3 -m research.synthetic accept
```

## Eighteenth iteration

The owner's smoke selected `MES18U26` and `MNQ18U26`, expiry 2026-09-18, and returned 2250 trade rows and 2250 quote rows for each symbol. The session gate compared that value with `MESU26` and `MNQU26`, so all five dates were dropped before a strategy ran. The same gate also rebuilt expiries from third Fridays, which disagrees with a holiday-adjusted expiry such as June 18, 2026.

History selection and session assembly now share the expiry on the symbol. `MES18U26` and `MESU26` are the same contract only when the month, year, and any day agree with that expiry. The stored session id is the compact code. The raw symbol and expiry stay on the diagnostics. A wrong root, month, year, day, or roll is counted and dropped. A one-digit day, a three-digit day, and a three-digit year are unknown. The eight-day roll is unchanged: June 10, 2026 is still the June 18 contract, and June 11 is the next contract. A missing weekday still does not supply the prior close.

The file flags are unchanged: `AUTHORIZE_FREE_HISTORY` is false, `COMPARE_MNQ` is false, and `REQUEST_MODE` is `smoke`. An authorized smoke of August 17–21, 2026 should keep 390 cash minutes on each of five days, for both MES and MNQ, and print six strategy rows. The futures session's 16:01–17:00 bars are not traded. Monday, August 31, 2026 stays unconfirmed. Full mode still ends at September 1, 2026 00:00 New York, exclusive. No September through November history is requested.

Acceptance after this pass: 146 synthetic tests and 29 checker tests. The invented late-m30 smoke is still 5.00 dollars gross and 1.50 net. That is a hand fixture, not a market result. No hypothesis is a profitable candidate.

```bash
python3 research/synthetic/templates/qc_free_research.py
python3 -m unittest research.synthetic.tests.test_qc_cell research.synthetic.tests.test_candidate_gate
python3 -m research.synthetic accept
```

## Nineteenth iteration

The Phase 18 cell at `88f0e741badaac62c6d2a3c3fee91346108f6cb1` is unchanged. New candidate work is `research/synthetic/templates/qc_develop.py`. It embeds that cell and checks the digest before using the fetcher, the session gate, or the fill order.

`AUTHORIZE_DEVELOPMENT` stays false. A default run scores an invented December 2025 fixture and does not construct QuantBook. An authorized run requests only 2025-12-01 through 2026-05-31. The exclusive end is 2026-06-01 00:00 America/New_York. June through August are not loaded, because those months were already used by the frozen rules and are not an independent check. September through November stay locked.

The frozen MES and MNQ pairs of trend-break, late-m30, and orb-hold stay as they are. No bounded variant of them is registered, because no market aggregate was available to diagnose one. The predeclared slate is four mechanisms, with the stop at 8 ticks and a 6-tick threshold that sits above the round-trip cost (2.8 MES ticks, 4 MNQ ticks):

- `open-continue` follows the opening half-hour into the next two hours. The fill is the next open.
- `failed-break` fades a break of the prior session that closes back inside. It does not require compression.
- `gap-continue` takes one trade when the overnight gap clears the round-trip cost. The gap print itself is not the fill.
- `midday-persist` enters only after four agreeing half-hours and holds to the close.

M2K and MYM share the equity cash session, so they could host the same mechanisms later. They are not requested. MGC and MCL are not equity-session hypotheses and are not requested. MNQ is scored only when `COMPARE_MNQ` is set after the MES pass.

The fixture's active rules have zero gross and a -3.50 dollar net on MES. That is cost, on invented prices. It is not a market result and not a profit. Diagnostics split commission from slippage, name the exit, and keep every predeclared rule in the printout. A minute extreme is not a tick path inside the bar.

A later fresh check is a period this runner has not requested. Reusing June through August would be faster and would not be independent. The evidence lock, written before any of that data is loaded, requires positive gross, positive net, non-negative doubled-cost net, a block-interval low above zero, between one trade every two weeks and one trade a day, and no month with more than half the trades. Meeting it on December through May would still not be a payout or a reason to buy an account.

The evidence gate now binds the Phase 18 notebook commit and digest as one pair, and the development runner introduced at `af894097d481b1dceef9917d0e2a3df763623fb0` as a different pair. A Phase 16 commit with the Phase 18 digest is refused. An invented digest is refused. A complete slice must keep every expected session, and net must equal gross minus costs.

Acceptance after this pass: 152 synthetic tests and 29 checker tests.

```bash
python3 research/synthetic/templates/qc_develop.py
python3 -m unittest research.synthetic.tests.test_develop research.synthetic.tests.test_candidate_gate
python3 -m research.synthetic accept
```

## Twentieth iteration

The Phase 18 notebook and the Phase 19 runner commit stay where they are. The development cell that Mia pastes is now `research/synthetic/templates/qc_develop_compact.py`. It is 34,788 characters. The uncompressed package is 99,298 bytes, sha256 `605829b11c1665cb122f951a0cbc767306993d38a7c7f109c800971d4a766ccf`. Inside it, the Phase 18 source still hashes to `1e7bceff491ec28854f18cfca0ac55526874c6d3c8f1eacf0761f627199c602e`. The inspectable source is `research/synthetic/templates/qc_develop.py`, 40,460 characters, introduced at `490bc7640cc37c30f9fdaab8fa95488a07046e8a`.

A development run is complete only when the kept sessions are exactly the 124 cash weekdays from December 1, 2025 through May 29, 2026. That list uses the Phase 18 holiday calendar. A missing day, a missing month, a date before December, a date in June through August, or a date in September through November is partial. Partial rows stay unscored, and they still print the expected count of 124. The session ordinal is the place in that calendar, so a missing weekday does not become the prior close. Frozen-rule dollars match the Phase 18 walker on a stop, a contract roll, a skipped weekday, and the December 24 early close. A mismatch is not scored.

The evidence lines are computed. Each rule prints the checks it fails. `selected=False` on every row, and `qualified_trading_candidates=0`. The four names and the frozen three are unchanged. Monthly lines include the aggregate net. Direction and exit nets are aggregates. No session price is printed.

Acceptance after this pass: 155 synthetic tests and 29 checker tests.

```bash
python3 research/synthetic/templates/qc_develop_compact.py
python3 -m unittest research.synthetic.tests.test_develop research.synthetic.tests.test_candidate_gate
python3 -m research.synthetic accept
```

## Twenty-first iteration

The compact cell remains the Phase 20 artifact. The Research workflow that replaces it is the ordinary project in `qc_research/`. Each module is source text with a normal import. None of them calls `exec`, `eval`, `compile`, or `__import__`. None of them decompresses or fetches code. `AlgorithmImports` is imported only inside `fetch_free_history`'s helper, and only when a history request runs. Importing the project prints nothing and does not construct `QuantBook`.

QuantConnect's Research Engine documents `from helpers import add` for a project file. The free organization file limit on the project-files page is 32 KB per file and 25 files. These nine modules are each under 25,000 characters. The notebook cell is four lines. After a file edit, stop the research node from the Resources tab so the project reloads.

Create a new Research project. Leave Project 1 alone. Add these files to the project root under the same names: `qc_constants.py`, `qc_clock.py`, `qc_history.py`, `qc_session.py`, `qc_hypotheses.py`, `qc_diagnose.py`, `qc_report.py`, and `research_entry.py`. Do not add `research_cell.py`. Paste its `CELL` into one notebook cell and read the files before running. Leave `AUTHORIZE_DEVELOPMENT` and `COMPARE_MNQ` false. That run prints the invented fixture, `calendar=124`, and `history_requested=False`. Set `AUTHORIZE_DEVELOPMENT` true only for December 1, 2025 through May 31, 2026. The exclusive end is June 1, 2026 00:00 America/New_York. June through November are not requested. `COMPARE_MNQ` stays false until the MES coverage line says `status=complete`.

The seven rules, the 8-tick stop, the contract identity, the eight-day roll, and the evidence screen are the Phase 20 definitions. The default fixture matches that runner line for line. Stops, rolls, a missing weekday, and the December 24 early close match the Phase 18 walker. A partial calendar stays unscored and still prints `expected_sessions=124`. Every row has `selected=False`.

| File | Characters | SHA256 |
| --- | ---: | --- |
| `qc_clock.py` | 7044 | `f12f68935bcbffe8097db0e67938003268837128cda3a377bdf4b05c030a760c` |
| `qc_constants.py` | 2266 | `9414ea5dc50bfc7942f3d54ce1f51ed3dcb0e51fb3f8a985bb1e18b7a3e64364` |
| `qc_diagnose.py` | 14613 | `29379a7fe149c4a50be8e58a223c8e579deb5de8b71c3a8e1131d63a4593cd1a` |
| `qc_history.py` | 21146 | `2490a3ece0f06069d20ed99b443d6fdc981cd017470dd7059c6077fe5bac8a13` |
| `qc_hypotheses.py` | 7446 | `e3431ea195aa8b006b34a0e26e8d087e14ab0923041cc248fa537ae7849b58b5` |
| `qc_report.py` | 18527 | `2eb07eae230c015ca23be918bafdbd5844c0139c047b073638f90305cc31adf2` |
| `qc_session.py` | 22154 | `ccded7fc494d033242663d8528f0efeb8bb8fad9e410385ab76d9985815e25da` |
| `research_cell.py` | 467 | `ffb0f0e34b5504d386ef0db412af2c868aca21d22d75fa099edeceb0f2b8ec09` |
| `research_entry.py` | 546 | `58de2e6ed082c43a9349bf262475b4ab68ce9a6e3afe93a7cf73e52232c45a23` |

The lengths and hashes are also in `qc_research/MANIFEST.md`. The source pin is `27196075145fde758e43a78ab1c40449ece7058d`. The entry point is https://raw.githubusercontent.com/bettegamartin/directfunded-propbot/27196075145fde758e43a78ab1c40449ece7058d/qc_research/research_entry.py and the cell text is https://raw.githubusercontent.com/bettegamartin/directfunded-propbot/27196075145fde758e43a78ab1c40449ece7058d/qc_research/research_cell.py. Copy the reviewed source into the project. Do not download a file and execute it. This run did not execute the project inside QuantConnect. Nothing here is a profitable candidate or a reason to buy an account.

Acceptance after this pass: 165 synthetic tests and 29 checker tests.

```bash
PYTHONPATH=qc_research python3 -c "import research_entry; research_entry.main()"
python3 -m unittest research.synthetic.tests.test_qc_project
python3 -m research.synthetic accept
```

## Twenty-second iteration

`prepare_sessions` already skips a `CLOSED` date before it builds a cash session. `assess_coverage` was still treating every raw New York date outside the 124-day calendar as unexpected, so a print on a known closure inside December 1, 2025 through May 31, 2026 failed a complete kept set. Those in-window closures are now counted as `ignored_closed` and left out of the eligibility test. They are not sessions. The calendar stays 124 days. `CLOSED`, `EARLY_CLOSE`, the ordinals, the fills, the costs, and the seven rules are unchanged.

A closure outside that window still fails, including June 19 and July 3. A weekend fails. A kept session on a closure fails. A missing day, a rejection, and a request failure still fail, and those rows still print `expected_sessions=124`. MNQ is still requested only after the MES coverage status is `complete`. The default fixture still requests no history and still matches the Phase 20 runner. The other six project modules keep the Phase 21 bytes from `27196075145fde758e43a78ab1c40449ece7058d`.

On a phone or desktop browser, replace only `qc_diagnose.py` and `qc_report.py` in the Research project. Leave the other six files as they are. Stop the research node from the Resources tab after the replace so the project reloads. Leave both flags false and run the cell. That run is still the invented fixture.

| File | Characters | Bytes | SHA256 |
| --- | ---: | ---: | --- |
| `qc_clock.py` | 7044 | 7044 | `f12f68935bcbffe8097db0e67938003268837128cda3a377bdf4b05c030a760c` |
| `qc_constants.py` | 2266 | 2266 | `9414ea5dc50bfc7942f3d54ce1f51ed3dcb0e51fb3f8a985bb1e18b7a3e64364` |
| `qc_diagnose.py` | 15424 | 15424 | `a187256f0be1d26db2beae8c6625ba64f77a6e34353bb6218f8669ff0f0a2002` |
| `qc_history.py` | 21146 | 21146 | `2490a3ece0f06069d20ed99b443d6fdc981cd017470dd7059c6077fe5bac8a13` |
| `qc_hypotheses.py` | 7446 | 7446 | `e3431ea195aa8b006b34a0e26e8d087e14ab0923041cc248fa537ae7849b58b5` |
| `qc_report.py` | 18836 | 18836 | `72d70a0fbdf292e0958fbc3d64f2346e64dfb44c03aaf0ae18f608bb917a026e` |
| `qc_session.py` | 22154 | 22154 | `ccded7fc494d033242663d8528f0efeb8bb8fad9e410385ab76d9985815e25da` |
| `research_entry.py` | 546 | 546 | `58de2e6ed082c43a9349bf262475b4ab68ce9a6e3afe93a7cf73e52232c45a23` |

The coverage line prints `ignored_closed`, the dates, and `ignored_closed_minutes`. The changed files are pinned at `310ce139d2107fa4516a13a5f1431e0d3e0b9c09`: https://raw.githubusercontent.com/bettegamartin/directfunded-propbot/310ce139d2107fa4516a13a5f1431e0d3e0b9c09/qc_research/qc_diagnose.py and https://raw.githubusercontent.com/bettegamartin/directfunded-propbot/310ce139d2107fa4516a13a5f1431e0d3e0b9c09/qc_research/qc_report.py. Copy those two reviewed files over the copies in the project. QuantConnect's cloud was not used. Nothing here is a profitable candidate or a reason to buy an account.

Acceptance after this pass: 167 synthetic tests and 29 checker tests.

```bash
PYTHONPATH=qc_research python3 -c "import research_entry; research_entry.main()"
python3 -m unittest research.synthetic.tests.test_qc_project
python3 -m research.synthetic accept
```

## Twenty-third iteration

Three MES development variants are preregistered in `qc_research/qc_variant_rules.py`. They were written before any history request. No threshold was searched.

`failed-break-stop` uses the frozen failed-break targets. That exit is `current.bar_index < 8`. `bar_index` is the half-hour index in the session, not the number of bars since the fill. A signal at bar 6 is still held at bar 7 and goes flat at bar 8. `orb-hold-stop` uses the frozen orb-hold targets, and those do count `view.bars_open`. Neither variant changes the signal or the exit. The only change is the protective stop.

The stop is one tick beyond the completed structure, measured from the entry open. For failed-break that structure is the failed excursion. For orb-hold it is the far side of the opening bar. For gap-fade it is the opening bar's extreme in the gap direction. The distance is rounded up to a tick and is not moved later. Four MES round trips are 14 dollars, which is 12 ticks. A wider stop is skipped. An open that is already through the structure is skipped.

`gap-fade` waits for the opening half-hour to close back toward the prior close, and the next open must still leave at least the frozen 6 ticks of room to that close. A bar that closes with the gap is not a trade. One entry, no re-entry, target at the prior close. It is not gap-continue, gap-hold, gap-once, or the six-bucket gap-reversal.

The 8-tick arm of each rule is a matched comparison, not a candidate. The evidence screen is unchanged and does not select. MNQ is deferred. June through August are not an independent check. September through November stay sealed until a separate approval. The Phase 22 module bytes are unchanged. The default cell requests no history.

Add `qc_variant_rules.py`, `qc_variant_walk.py`, `qc_variant_report.py`, and `qc_variant_entry.py` to the project root. Paste the `CELL` from `variant_cell.py` into a new notebook cell. Leave `AUTHORIZE_DEVELOPMENT` false. The variant source is pinned at `39f4bd55e66e8a0ca8e5741d7f532250bb62ec4e`: https://raw.githubusercontent.com/bettegamartin/directfunded-propbot/39f4bd55e66e8a0ca8e5741d7f532250bb62ec4e/qc_research/qc_variant_entry.py. Copy the reviewed source. QuantConnect's cloud was not used. Nothing here is a profitable candidate or a reason to buy an account.

Acceptance after this pass: 176 synthetic tests and 29 checker tests.

```bash
PYTHONPATH=qc_research python3 -c "import qc_variant_entry; qc_variant_entry.main()"
python3 -m unittest research.synthetic.tests.test_qc_variants
python3 -m research.synthetic accept
```




