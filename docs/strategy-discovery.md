# Strategy discovery protocol

Public research plan for issue #5. This file defines a bounded first local run. It is a protocol and a handoff, and it contains no strategy results.

The objective is sustainable direct-funded net cash: account-level payout, failure, and cash after fees. Gross profit is recorded when a local run produces it and is not the ranking key.

## Boundary

Research planning only. No account purchase, market-data purchase, broker connection, paper order, live order, deployment, or production change is authorized.

This document lives in the public repository. Private simulator code, local bar files, account records, and research outputs stay in the private workspace. A later local run may emit a redacted aggregate that passes schema `1.1`. Publishing that aggregate is optional and is not required here.

`main` at `65295cf8b23e26d98b67214cefbe06b8b2c86add` contains `README.md`, `AGENTS.md`, and `.gitignore`. It has no bar archive, no simulator, and no evidence checker. The checker is draft PR #4, head commit `d67adfd4ba17b6567ea4c8fd0df53ec34c65fc1b`, branch `cursor/evidence-validator-5af5`. That pull request is open and unmerged. Local validation uses that commit. It does not use `main` as the source of the checker.

## Public inventory

Verified in this repository on 2026-11-28:

| Item | Public finding |
| --- | --- |
| Tracked files on `main` | `.gitignore`, `AGENTS.md`, `README.md` |
| Bar data | None tracked. `.gitignore` excludes `/data/`, `/market_data/`, `*.parquet`, `*.csv`, `*.pkl`, and database files. |
| Simulator | Not in this repository. The local feasibility simulator remains the source of trial paths. This protocol does not reimplement it. |
| Benchmarks | None tracked. Availability is a local inventory item. |
| Tick size, tick value, session template | Not in this repository. The local run reads them from the metadata the simulator already uses. |
| Schema `1.1` checker | Present only at the pinned PR #4 commit above. Contract text: `docs/evidence-contract.md` in that commit. |

Missing data stays missing. This plan does not treat an unlisted file as available, and it does not fill tick values from memory.

The outstanding local feasibility study is outside this repository. The first local run starts by identifying that study. An unreviewed study blocks new simulations. A reviewed study is cited, and this run adds only instrument and strategy pairs that the study does not already cover.

## What the first run may answer

The run may produce, for each frozen candidate and for each calendar horizon it can actually support:

- trial counts at 30, 60, 90, and 180 days
- the share of trials with a first eligible payout, the share that fail before any payout, and the share still open
- failure after payout, when the simulator records that sequence
- mean and median net cash per initial trial after all fees, with failed and unresolved trials in the mean
- repeat-payout mean and the share of trials with two or more payouts
- the same quantities under the two predeclared stresses

Those quantities are inputs to a private ranking. They become evidence only after the local run computes them. Nothing in this file is a historical, out-of-sample, stressed, or live result.

## Experiment matrix

Six micro futures are in scope, in this predeclared preference order: MES, MNQ, MYM, M2K, MCL, MGC. The order is a planning choice for a first pass through equity-index micros and then energy and metal. It is not a measured volume or liquidity ranking.

Four research families are in scope. Each family is a public rule to freeze, not a claim that the rule has an edge.

| Order | Family | Economic question | Search size |
| --- | --- | --- | --- |
| 1 | Trend | Does a slow completed-bar direction, after costs and intraday adverse excursion, leave positive expected net cash and repeat payouts at the account level? | 3 lookbacks |
| 2 | Breakout | Does a break of a prior completed range survive fill assumptions, costs, and the same account rules? | 2 range lengths |
| 3 | Mean reversion | Does fading a completed-bar stretch survive a higher trade count once commission, slippage, and intraday adverse path are charged? | 2 lookbacks |
| 4 | Diversification | Does adding one other eligible symbol, under the same trend rule and one shared drawdown budget, change account-level net cash and failure relative to the single-symbol trend account? | No extra parameter search |

Instrument status, as of this public file:

| Symbol | Public data status | Role if the local inventory finds free bars and simulator support |
| --- | --- | --- |
| MES | Unverified. No file in this repository. | First choice for the primary symbol. |
| MNQ | Unverified. | Next primary if MES is ineligible. Otherwise the first diversification partner. |
| MYM | Unverified. | Next in the preference order. |
| M2K | Unverified. | Next in the preference order. |
| MCL | Unverified. | Next after the index micros. |
| MGC | Unverified. | Last in the preference order. |

Cells that fail the eligibility rules below are left empty. The run reports the reason and does not borrow another symbol's bars.

### Candidate cap

The first run freezes at most four instrument/strategy combinations.

1. Trend on the first eligible symbol in the preference order. That symbol is the primary.
2. Breakout on the primary, when the breakout eligibility rule passes.
3. Mean reversion on the primary, when the mean-reversion eligibility rule passes.
4. One diversification account: trend on the primary plus trend on the next eligible other symbol, using the lookback already chosen for candidate 1.

An ineligible family is skipped. The run does not add a fifth family, a third symbol, or a further parameter to fill an empty slot. Fewer than four candidates is a valid outcome.

Reference rows sit outside the four. They are the simulator's existing benchmarks, when the inventory finds any, and one no-trade account when the simulator can express an account that does not trade. References are not retuned.

## First local run

Work stays in the private workspace. Paths, account identifiers, and raw bars stay there. The public artifact, if one is produced later, is a redacted schema `1.1` aggregate.

### 1. Review the existing feasibility result

Locate the outstanding local feasibility output and record whether a person has reviewed it. Record which symbols and rule families it already covers. Those pairs are not rerun. If the result cannot be found, or it is unreviewed, stop before any new simulation.

### 2. Inventory bars and simulator support

For each of MES, MNQ, MYM, M2K, MCL, MGC, record one private inventory row:

- present or absent on local disk
- bar size and timestamp convention (bar start or bar end, timezone)
- first and last timestamp
- session template name used by the simulator
- gap and early-close handling already implemented
- contract roll rule already implemented
- whether the simulator can run that symbol
- whether the series is free and already local

A series that would have to be bought, downloaded from a new paid service, or scraped is absent for this run.

Also record the simulator version string, the account rules it already implements (daily loss, trailing or static drawdown, payout eligibility, fee and replacement terms), and the names of any built-in benchmarks. `benchmarks_found: none` is an acceptable inventory result.

### 3. Map contract and session metadata

From the metadata source the simulator already uses, record for each present symbol:

- tick size
- tick value in account currency, or contract multiplier when tick value is derived
- currency
- session template and the clock that defines a trading session
- roll rule

Check the arithmetic that the simulator uses: multiplier times tick size equals tick value when both are present. A mismatch makes the symbol ineligible until the simulator's own mapping is identified. Session times and tick values are copied from that metadata. They are not transcribed into this public file.

### 4. Apply eligibility

A symbol is eligible when all of the following are true:

- free local bars exist
- the simulator can run the symbol
- tick size, tick value, currency, session template, and roll rule are present in that metadata
- a verified commission schedule is present
- the simulator scores intraday adverse excursion, either on its own path model or on bar extremes in the adverse direction
- the calendar span can support at least a development segment and an untouched holdout for one allowed horizon, using the split below

Close-only equity leaves the symbol ineligible. A missing commission schedule leaves it ineligible. A guessed tick value leaves it ineligible.

Breakout is eligible on the primary only when the simulator's fill model is the model already documented for stop or range orders. Mean reversion is eligible on the primary only when the adverse-path check uses information inside the bar, not the bar close alone. Diversification is eligible only when a second symbol is eligible and the simulator already runs two symbols in one account with one drawdown budget.

### 5. Freeze definitions before any validation result

Write a private freeze record after eligibility and before any development, validation, or holdout metric is computed. The record names:

- the eligible symbols and the ineligible symbols with reasons
- the selected candidates, at most four, with family and symbol
- the parameter menu and the statement that one setting per candidate will be chosen on development only
- the selection horizon, chosen from the calendar by the rule below
- cost model, slippage model, and account-rule version
- split dates
- trial-start stride
- dataset fingerprint alias, cohort fingerprint alias, assumptions id, and simulator version alias

Alias fields are public-safe tokens: letters, digits, and hyphens, with no spaces, slashes, `@`, account ids, or file paths. Timestamp the freeze record. After development selection, append the chosen setting and timestamp that append before any validation metric is computed. Any later change to a symbol, family, menu, or chosen setting is a new record and a new run.

### 6. Family definitions to freeze

Signals read completed bars only. A decision at bar `t` is eligible to trade at the next bar, through the simulator's existing fill model. Flat-at-session rules already in the simulator carry over. These menus are the entire first-run search.

**Trend.** Lookback `L` is one of 20, 40, or 60 completed bars. The signal is the sign of `close[t] - close[t-L]`. A positive sign targets long, a negative sign targets short, and a zero sign targets flat. Development keeps the single `L` with the higher expected net-cash mean on the selection horizon. A tie keeps the shorter lookback.

**Breakout.** Range length `N` is one of 20 or 40 completed bars. The range is the high and low of bars `t-N` through `t-1`. A completed close above that high targets long on the next bar. A completed close below that low targets short on the next bar. The position is flat again when a completed close re-enters the range, or after 10 completed bars, whichever the simulator applies first. Development keeps the single `N` with the higher expected net-cash mean. A tie keeps the shorter range.

**Mean reversion.** Lookback `L` is one of 20 or 40 completed bars. The center is the mean of those closes. The band is that mean plus or minus twice the mean absolute deviation from it. A completed close above the upper band targets short on the next bar. A completed close below the lower band targets long on the next bar. The position is flat again when a completed close crosses the center, or after 10 completed bars. Development keeps the single `L` with the higher expected net-cash mean. A tie keeps the shorter lookback.

**Diversification.** Use the trend lookback already chosen for candidate 1 on both symbols. One account, one drawdown budget, positions from the trend rule on each symbol. There is no second lookback search.

**No-trade reference.** The account rules and fees run with no position. This row is the baseline for the validation gate and the cost-stress veto.

**Existing benchmark.** Include each benchmark the inventory found, with its definition unchanged and its own configuration id.

### 7. Costs, adverse path, and payout rules

Use the simulator's documented commission and slippage model, and record its name in `assumptions_summary`. When the simulator has a commission schedule and no documented slippage model, charge the verified commission plus one tick of adverse slippage per fill. That one-tick charge is a predeclared assumption. A verified zero commission is the number zero. An unverified cost is a stop, not a zero.

Intraday loss for account rules uses the simulator's adverse-path model when it has one. Otherwise it uses the bar extreme against the position (bar low for a long, bar high for a short), plus costs already charged. Bar-extreme marking can count an excursion that was not tradeable. Record that limitation in the report. A breach of the simulator's daily loss, trailing drawdown, or static drawdown is a failure at the first horizon that contains it.

Payout meaning for this run is `simulated_eligibility`, unless the owner is separately scoring a historical payment record. Fee disposition and replacement are the terms already implemented in the simulator. Unverified terms are `unknown` with a reason. Horizons are calendar days from each trial start: 30, 60, 90, and 180, limited to horizons the segment can finish.

### 8. Chronological split

Sort the session dates of the primary series.

- Development is the earliest 50 percent of session dates.
- Validation is the next 25 percent.
- Holdout is the last 25 percent.

A trial start is usable in a segment when its lookback lies inside available history and its full horizon window ends before the next segment begins. Holdout windows end before the sample ends. The selection horizon is the longest of 180, 90, 60, and 30 days for which development, validation, and holdout each contain at least 20 usable starts. That choice is made from the calendar and written into the freeze record before any candidate metric exists. When no horizon reaches 20 starts in each segment, the run reports the longest horizon that has at least one usable start in each segment, sets `uncertainty` to `high`, and leaves every candidate unpromoted.

Parameter choice uses development trials only. Validation is one confirmation look. Holdout is one scoring look. A horizon the segment cannot finish is omitted from the report. Schema `1.1` accepts any non-empty subset of the four horizons.

Trial starts use one stride frozen in advance: every fifth session date that is usable under the rule above. The same starts are used for every single-symbol candidate and for the no-trade reference. Overlapping horizons make those trials dependent. The private report states that dependence. Shared starts on the same symbol are one cohort.

The diversification account uses the session dates on which both symbols are usable. That joint start set is its own cohort.

### 9. Multiple-testing log

The private report, and any later redacted limitations text, states:

- symbols inventoried, symbols eligible, symbols ineligible, and the reason for each exclusion
- menu sizes: 3 trend, 2 breakout, 2 mean reversion, 0 extra diversification settings
- the setting chosen for each candidate
- candidates dropped at the validation gate before holdout
- holdout evaluations: one per candidate that passed validation
- stress evaluations: the two predeclared stresses, scored after the freeze and not used to pick a lookback

Dropped menu settings count as tests. The number of ranked names is smaller than the number of tests.

### 10. Stress

Stress runs after the holdout score, on the frozen settings. Stress does not pick a new lookback.

**Execution-cost stress.** Same signals, same trial starts, same cohort fingerprint. Double the variable execution cost (commission and slippage). Leave fixed account fees at the verified amount. Give this run its own `assumptions_id`. The paired method in the next section is the comparison. `compare` also requires a matching `assumptions_id`, so this cost change stays out of that command for a second, independent reason.

**Calendar-slice stress.** Score the frozen candidate on the later half of the holdout session dates. The cut is the midpoint of that calendar and is fixed before looking at profit. This slice is a smaller trial set, so it has its own cohort fingerprint. `evidence_class` is `stress`. When the later half has no usable start, omit the slice and record the reason. The slice is a predeclared deterioration probe. It is not, by itself, a finding that the later market regime was worse.

### 11. Metrics and rank

For every produced horizon, aggregate inside the private workspace:

| Schema field | Definition for this run |
| --- | --- |
| `first_eligible_payout` | Trials with at least one eligible payout by the horizon. |
| `failure` | Trials that have failed by the horizon with no eligible payout. |
| `surviving_without_payout` | Trials that have neither paid nor failed. |
| `failure_after_payout` | Subset of paying trials that also fail by the horizon. `unknown` with a reason when the simulator does not record the sequence. |
| `net_cash.mean` | Arithmetic mean of net cash per initial trial after all fees, including failed and unresolved trials. |
| `net_cash.median` | Median of that same distribution. |
| `gross_payouts.mean_per_initial_trial` | Mean gross payout cash per initial trial, before fees. Non-paying trials contribute zero. |
| `repeated_payouts` | Mean payout count per initial trial, and the share with two or more payouts. |

The three partition counts sum to `trial_count`. Counts across horizons in one scenario use one trial count so the checker can apply its exact integer order. Trials that cannot be followed to the longest reported horizon are excluded from the cohort before the counts are written, and the exclusion is logged.

Rank only candidates that passed the validation gate and were scored once on holdout, using the base cost model and the selection horizon:

1. Higher `net_cash.mean` per initial trial.
2. Higher `repeated_payouts.mean_count_per_trial`.
3. Lower failure count divided by `trial_count`.
4. Lower `failure_after_payout` count divided by `trial_count`, when that count is known.

A candidate with `net_cash.mean` unknown is listed as unranked. Gross payout mean is reported beside the rank and is not a sort key. The rank chooses a private review order. It is not a trading approval and it is not a payout claim.

## Decision gates

Each gate is evaluated in order. A failed gate stops that candidate or the run, as specified.

| Gate | Pass condition |
| --- | --- |
| G0 Review | The outstanding feasibility result has been reviewed, and its covered pairs are excluded from this run. |
| G1 Inventory | The private inventory lists every symbol as present or absent, and lists simulator version and benchmarks found or none. |
| G2 Metadata | Every candidate symbol has verified tick, session, roll, and commission metadata. |
| G3 Freeze | The freeze record exists, holds at most four candidates, and predates every validation and holdout metric. |
| G4 Development | Each candidate has one menu setting, chosen on development trials by expected net-cash mean, and that choice is appended to the freeze record before validation metrics exist. |
| G5 Validation | On the selection horizon, development, validation, and the planned holdout each have at least 20 usable starts, and validation `net_cash.mean` is greater than the no-trade reference. A thinner sample may be exported with `uncertainty` `high` and is not promoted. Integrity failures (a signal that reads the incomplete bar, a centered window, or a missing cost) stop the candidate at this gate. |
| G6 Holdout | Each survivor is scored once. Stress is then applied. The execution-cost stress blocks promotion when its `net_cash.mean` is less than or equal to the no-trade reference. The calendar-slice stress blocks promotion when it is produced and its `net_cash.mean` is less than or equal to the no-trade reference on that slice. |

Promotion means the private evidence is worth a later owner review. Promotion does not authorize an account, an order, or a public performance claim.

When the no-trade reference cannot be run, G5 and the stress vetoes have no baseline. The run stops and records that blocker.

## Stop rules

1. Stop when the outstanding feasibility result is missing or unreviewed.
2. Stop when the private simulator cannot be found. A new simulator is out of scope.
3. Stop when no symbol is eligible.
4. Stop a symbol when commission, tick value, or session metadata is unverified.
5. Stop when intraday adverse-path drawdown cannot be computed.
6. Stop a candidate when its signal uses the current incomplete bar, a centered window, or a later bar.
7. Stop after the single holdout score and the predeclared stresses. A new lookback, family, or symbol waits for a new freeze and a new issue.
8. Stop before any paper or live order.
9. Stop a schema export that fails validation, and fix the mapping. Keep the cohort alias that names the real trial set.

## Schema 1.1 and shared cohorts

Validate redacted aggregates with the checker at commit `d67adfd4ba17b6567ea4c8fd0df53ec34c65fc1b`. Commands, from a worktree of that commit:

```bash
python -m research.evidence validate path/to/redacted.json
python -m unittest discover -s research/evidence/tests -v
```

`compare` pairs configurations inside one report. It requires matching scenario names, evidence classes, dataset fingerprints, `simulation.assumptions_id`, `simulation.simulator_version`, horizon sets, and known replacement policies. On a match it emits `comparison_kind` `structural_field_match` and `statistical_pairing` false.

Shared resampling paths keep one `cohort_fingerprint` on each configuration that followed those paths. `validate` allows that repeated alias across configurations. `compare` rejects it. The rejection text is:

```text
incomparable: scenario '<name>' uses cohort fingerprint '<alias>' on both configurations. A structural comparison is not a statistical pairing of one cohort.
```

That rejection is the expected result for a base-versus-cost-stress pair and for two families on the same starts. The local paired analysis below is the record of those comparisons.

Inside one configuration, scenario cohort aliases are unique. A repeated alias there fails validation with `duplicate cohort fingerprint`.

A later-half slice is a different trial set and carries its own cohort alias. A second symbol carries its own dataset alias. The joint diversification account carries one joint dataset alias and one joint cohort alias. Those aliases describe the trial set that was actually used.

### Local paired analysis

For two runs that share trial identifiers, join on the trial id in the private workspace and compute:

- the mean of the per-trial difference in net cash after fees
- the payout indicator rate on each run
- the failure indicator rate on each run
- the count of trials that joined and the count that did not

Store that table privately. It is the paired comparison for a shared cohort. It is not submitted to `compare`. Changing a cohort alias so that `compare` exits 0 is a false alias and is outside this protocol. The checker does not estimate sampling error, and this paired table does not add a significance claim.

`net_cash.mean` in the public schema remains the per-configuration mean. The paired mean difference stays in the private table. Unknown local metrics stay `unknown` in the JSON, with a reason of 12 to 500 characters.

Map fields by the adapter steps in `docs/evidence-contract.md` at the pinned commit. Set `data_origin` to `redacted_local_export`, `live_evidence` to false, and `payout_meaning` to `simulated_eligibility` for this simulation. Use `empirical` for the chronological historical split, `stress` for the two stresses, and `synthetic` only if a run is actually fed constructed prices.

## Paste-ready local task

Paste the following as one local Cursor task in the private workspace that already holds the simulator. Included usage only. No extra agents.

```text
Execute the first local run of the public strategy-discovery protocol for direct-funded research. Read docs/strategy-discovery.md from git commit on branch cursor/strategy-discovery-protocol-bfae in the public repository bettegamartin/directfunded-propbot (the draft pull request for issue 5). Follow that file. Do not merge it, and do not merge PR 4.

Work only in the private research workspace. Use the existing feasibility simulator. Do not reimplement it, do not modify the public repository, and do not copy bars, account ids, paths, or results into the public repository.

Before any new simulation, locate the outstanding local feasibility result. If it is missing or unreviewed, stop and report that blocker. If it is reviewed, cite it and skip symbol/family pairs it already covers.

Inventory local free bars and simulator support for MES, MNQ, MYM, M2K, MCL, MGC. Record absent series as absent. Map tick size, tick value, currency, session template, and roll rule from the metadata the simulator already uses. Apply the protocol eligibility rules, then freeze at most four candidates using the protocol's fill order (trend on the first eligible symbol, breakout on that symbol, mean reversion on that symbol, one two-symbol trend account). Write the freeze record before computing development, validation, or holdout metrics.

Use causal completed-bar signals, the protocol parameter menus, verified commissions, the simulator slippage model or the protocol's one-tick adverse fallback, and intraday adverse-path drawdown. Use a chronological development/validation/holdout split with the embargo in the protocol. Keep the holdout untouched until the validation gate passes. Disclose every menu setting examined.

Rank holdout survivors by expected net cash after fees, then repeat payouts, then lower failure, then lower failure-after-payout. Leave gross payouts out of the sort key. Run the two predeclared stresses after the freeze. Apply the protocol gates and stop rules. Promotion is a review recommendation only. Do not buy data, do not connect a broker, and do not place a paper or live order.

Emit any redacted aggregate in schema 1.1 and validate it with the checker at commit d67adfd4ba17b6567ea4c8fd0df53ec34c65fc1b (draft PR 4, branch cursor/evidence-validator-5af5). Check that commit out in a separate worktree. Do not take the checker from main. Example:

git fetch origin d67adfd4ba17b6567ea4c8fd0df53ec34c65fc1b
git worktree add --detach ../directfunded-propbot-validator d67adfd4ba17b6567ea4c8fd0df53ec34c65fc1b
python -m research.evidence validate path/to/redacted.json

Shared resampling paths keep one cohort_fingerprint. When compare rejects that repeated alias with "A structural comparison is not a statistical pairing of one cohort.", keep the alias and write the private paired trial-id table defined in the protocol. Never change an alias so compare exits 0.

Do not publish private results. Stop when a gate stops the run, or when the redacted file validates and the private rank and paired table are written. Report the inventory, the freeze timestamp, the candidate list, the gate outcomes, and the checker exit code.
```

## Synthetic freeze sketch

The following object illustrates the freeze record's public fields. Counts, prices, and cash are absent on purpose. It is not a simulator output.

```json
{
  "record_type": "strategy_discovery_freeze",
  "protocol": "docs/strategy-discovery.md",
  "status": "not_run",
  "primary_symbol": null,
  "candidates": [],
  "benchmarks_found": null,
  "selection_horizon_days": null,
  "cohort_note": "Identical trial starts share one cohort_fingerprint. Paired differences stay in the private table."
}
```

The invented counts under `research/evidence/fixtures/` at the pinned validator commit are contract examples. They are not benchmarks for these families and they are not results of this protocol.

## Limitations

- This repository did not contain bar data, a simulator, or a benchmark on the inventoried `main` commit, so this plan names no ready-to-run candidate.
- Tick values and session hours are intentionally unset until the local metadata is read.
- Family menus are predeclared search limits. They are not optimized parameters and they are not a statement about expected profit.
- Bar-extreme adverse marking, when used, can treat an untradeable print as a breach.
- Overlapping trial horizons are dependent. Schema `1.1` comparison output stays a structural field match, with statistical pairing false.
- A valid redacted file shows internal consistency of the aggregate. Provider payment, current provider terms, and live-account behavior remain outside what the file establishes. The 20-start floor is a predeclared promotion limit, and a sample that clears it can still be too small for a stable probability.
- Provider terms used for fees, replacement, and drawdown are whatever the existing simulator already implements, and unverified terms stay unknown.
- No live evidence is claimed. `live_evidence` remains false on any schema `1.1` export.
