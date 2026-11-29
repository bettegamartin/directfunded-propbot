"""Run the frozen synthetic plan.

Markets are built once and reused across strategies so shared paths keep one
identity. The plan does not search parameters and does not read external data.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from typing import Mapping, Sequence

from research.synthetic.account import run_trial
from research.synthetic.market import generate_market, instruments_for, path_digest
from research.synthetic.spec import (
    ASSUMPTIONS_BASE,
    ASSUMPTIONS_COST2X,
    BASE_COST,
    CHRONO_CALENDAR_DAYS,
    CHRONO_SEED,
    CHRONO_STRIDE,
    COST_MULTIPLIER,
    GATED_ACCOUNT,
    HORIZONS,
    REPEAT_CALENDAR_DAYS,
    REPEAT_SEEDS,
    SERIES_START,
)
from research.synthetic.strategy import frozen_strategies, gated_strategy_names
from research.synthetic.types import AccountProfile, CostModel, Session, Strategy, TrialResult


@dataclass(frozen=True)
class ScenarioSpec:
    name: str
    kind: str
    evidence_class: str
    cohort: str
    dataset: str
    mode: str


@dataclass(frozen=True)
class LabeledTrial:
    configuration_id: str
    scenario_name: str
    evidence_class: str
    cohort: str
    dataset: str
    assumptions_id: str
    kind: str
    trial_id: str
    result: TrialResult


@dataclass(frozen=True)
class SegmentRow:
    configuration_id: str
    slice_name: str
    start_session: int
    end_session: int
    start_date: str
    end_date: str
    result: TrialResult


@dataclass(frozen=True)
class ExperimentData:
    trials: tuple[LabeledTrial, ...]
    segments: tuple[SegmentRow, ...]
    digests: tuple[dict[str, object], ...]
    chrono_starts: tuple[int, ...]
    slice_bounds: dict[str, tuple[int, int]]


def named_scenarios(prefix: str, *, chrono: bool) -> tuple[ScenarioSpec, ...]:
    """Scenario identities for one plan. Prefixes keep cohorts from being aliased together."""

    rows = [
        ScenarioSpec(
            "repeat_base",
            "mixed",
            "synthetic",
            f"cohort-{prefix}-mixed",
            f"dataset-{prefix}-mixed",
            "repeat",
        ),
        ScenarioSpec(
            "repeat_adverse",
            "adverse",
            "stress",
            f"cohort-{prefix}-adverse",
            f"dataset-{prefix}-adverse",
            "repeat",
        ),
        ScenarioSpec(
            "repeat_null",
            "null",
            "synthetic",
            f"cohort-{prefix}-null",
            f"dataset-{prefix}-null",
            "repeat",
        ),
    ]
    if chrono:
        rows.insert(
            1,
            ScenarioSpec(
                "chrono_base",
                "mixed",
                "synthetic",
                f"cohort-{prefix}-chrono",
                f"dataset-{prefix}-chrono",
                "chrono",
            ),
        )
    return tuple(rows)


SCENARIOS = named_scenarios("baseline-v1", chrono=True)


def run_experiment(
    seeds: Sequence[int] = REPEAT_SEEDS,
    chrono_seed: int = CHRONO_SEED,
    strategies: Sequence[Strategy] | None = None,
    profiles: Mapping[str, AccountProfile] | None = None,
    scenarios: Sequence[ScenarioSpec] | None = None,
    include_chrono: bool = True,
    cost_multipliers: tuple[int, ...] = (1, COST_MULTIPLIER),
    market_for=None,
    assumptions_override: str | None = None,
    instruments: Mapping[str, object] | None = None,
    base_cost: CostModel | None = None,
    assumptions_for_cost: Mapping[int, str] | None = None,
) -> ExperimentData:
    """Execute one frozen plan. Tests may pass a shorter seed list.

    ``profiles`` overrides the account for named strategies. Missing names use
    the corrected close-mark account without the risk gate.
    """

    chosen = tuple(frozen_strategies() if strategies is None else strategies)
    chosen_scenarios = tuple(SCENARIOS if scenarios is None else scenarios)
    if not include_chrono:
        chosen_scenarios = tuple(item for item in chosen_scenarios if item.mode != "chrono")
    instruments = instruments_for(("SYN-A", "SYN-B")) if instruments is None else instruments
    repeat_markets = {
        (scenario.kind, seed): _load_market(market_for, scenario.kind, seed)
        for scenario in chosen_scenarios
        if scenario.mode == "repeat"
        for seed in seeds
    }
    chrono: tuple[Session, ...] = ()
    starts: tuple[int, ...] = ()
    if any(scenario.mode == "chrono" for scenario in chosen_scenarios):
        chrono = generate_market("mixed", chrono_seed, CHRONO_CALENDAR_DAYS, SERIES_START)
        starts = _chrono_starts(chrono)
        if not starts:
            raise RuntimeError("chronological path has no start that finishes 180 days")

    digests = [
        {"kind": kind, "seed": seed, "digest": path_digest(market)}
        for (kind, seed), market in sorted(repeat_markets.items(), key=lambda item: (item[0][0], item[0][1]))
    ]
    if chrono:
        digests.append({"kind": "chrono-mixed", "seed": chrono_seed, "digest": path_digest(chrono)})

    trials: list[LabeledTrial] = []
    for strategy in chosen:
        profile = _profile_for(strategy.name, profiles)
        for multiplier in cost_multipliers:
            cost = _cost(multiplier, base_cost)
            if assumptions_for_cost is not None:
                assumptions_id = assumptions_for_cost[multiplier]
            else:
                assumptions_id = (
                    assumptions_override
                    if assumptions_override is not None and multiplier == 1
                    else ASSUMPTIONS_BASE
                    if multiplier == 1
                    else ASSUMPTIONS_COST2X
                )
            configuration_id = strategy.name if multiplier == 1 else f"{strategy.name}-cost2x"
            for scenario in chosen_scenarios:
                evidence = "stress" if multiplier != 1 else scenario.evidence_class
                if scenario.mode == "repeat":
                    for index, seed in enumerate(seeds):
                        result = run_trial(
                            repeat_markets[(scenario.kind, seed)],
                            instruments,
                            cost,
                            profile,
                            strategy,
                            horizons=HORIZONS,
                            trial_id=f"{scenario.name}-{index:04d}",
                        )
                        trials.append(
                            _label(configuration_id, scenario, evidence, assumptions_id, result)
                        )
                else:
                    for index, start in enumerate(starts):
                        end = _exclusive_end(chrono, start, HORIZONS[-1])
                        result = run_trial(
                            chrono,
                            instruments,
                            cost,
                            profile,
                            strategy,
                            start_session=start,
                            end_session=end,
                            horizons=HORIZONS,
                            trial_id=f"{scenario.name}-{index:04d}",
                        )
                        trials.append(
                            _label(configuration_id, scenario, evidence, assumptions_id, result)
                        )

    bounds = _slice_bounds(len(chrono)) if chrono else {}
    segments: list[SegmentRow] = []
    if chrono:
        for strategy in chosen:
            profile = _profile_for(strategy.name, profiles)
            for name, (start, end) in bounds.items():
                result = run_trial(
                    chrono,
                    instruments,
                    _cost(1),
                    profile,
                    strategy,
                    start_session=start,
                    end_session=end,
                    horizons=(),
                    trial_id=f"segment-{name}-{strategy.name}",
                )
                segments.append(
                    SegmentRow(
                        configuration_id=strategy.name,
                        slice_name=name,
                        start_session=start,
                        end_session=end,
                        start_date=chrono[start].session_date.isoformat(),
                        end_date=chrono[end - 1].session_date.isoformat(),
                        result=result,
                    )
                )
    return ExperimentData(
        trials=tuple(trials),
        segments=tuple(segments),
        digests=tuple(digests),
        chrono_starts=starts,
        slice_bounds=bounds,
    )


def _load_market(market_for, kind: str, seed: int):
    if market_for is not None:
        return market_for(kind, seed, REPEAT_CALENDAR_DAYS)
    return generate_market(kind, seed, REPEAT_CALENDAR_DAYS)


def _profile_for(name: str, profiles: Mapping[str, AccountProfile] | None) -> AccountProfile:
    if profiles is not None and name in profiles:
        return profiles[name]
    if name in gated_strategy_names():
        return GATED_ACCOUNT
    return _account()


def _account():
    from research.synthetic.spec import ACCOUNT

    return ACCOUNT


def _cost(multiplier: int, base_cost: CostModel | None = None) -> CostModel:
    base = BASE_COST if base_cost is None else base_cost
    if multiplier == 1:
        return base
    return base.scaled(multiplier, "cost2x")


def _label(
    configuration_id: str,
    scenario: ScenarioSpec,
    evidence: str,
    assumptions_id: str,
    result: TrialResult,
) -> LabeledTrial:
    return LabeledTrial(
        configuration_id=configuration_id,
        scenario_name=scenario.name,
        evidence_class=evidence,
        cohort=scenario.cohort,
        dataset=scenario.dataset,
        assumptions_id=assumptions_id,
        kind=scenario.kind,
        trial_id=result.trial_id,
        result=result,
    )


def _chrono_starts(sessions: Sequence[Session]) -> tuple[int, ...]:
    last = sessions[-1].session_date
    starts = []
    for session in sessions:
        if session.session_index % CHRONO_STRIDE != 0:
            continue
        if session.session_date + timedelta(days=HORIZONS[-1] - 1) <= last:
            starts.append(session.session_index)
    return tuple(starts)


def _exclusive_end(sessions: Sequence[Session], start_index: int, horizon: int) -> int:
    limit = sessions[start_index].session_date + timedelta(days=horizon)
    end = start_index
    while end < len(sessions) and sessions[end].session_date < limit:
        end += 1
    if end <= start_index:
        raise RuntimeError("horizon window contains no session")
    return end


def _slice_bounds(session_count: int) -> dict[str, tuple[int, int]]:
    development = session_count // 2
    validation = development + session_count // 4
    return {
        "development": (0, development),
        "validation": (development, validation),
        "holdout": (validation, session_count),
    }
