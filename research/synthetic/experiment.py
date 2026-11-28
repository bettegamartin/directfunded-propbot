"""Run the frozen synthetic plan.

Markets are built once and reused across strategies so shared paths keep one
identity. The plan does not search parameters and does not read external data.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from typing import Sequence

from research.synthetic.account import run_trial
from research.synthetic.market import generate_market, instruments_for, path_digest
from research.synthetic.spec import (
    ASSUMPTIONS_BASE,
    ASSUMPTIONS_COST2X,
    BASE_COST,
    CHRONO_CALENDAR_DAYS,
    CHRONO_SEED,
    CHRONO_STRIDE,
    COHORT_CHRONO_MIXED,
    COHORT_REPEAT_ADVERSE,
    COHORT_REPEAT_MIXED,
    COHORT_REPEAT_NULL,
    COST_MULTIPLIER,
    DATASET_CHRONO_MIXED,
    DATASET_REPEAT_ADVERSE,
    DATASET_REPEAT_MIXED,
    DATASET_REPEAT_NULL,
    HORIZONS,
    REPEAT_CALENDAR_DAYS,
    REPEAT_SEEDS,
    SERIES_START,
)
from research.synthetic.strategy import frozen_strategies
from research.synthetic.types import CostModel, Session, Strategy, TrialResult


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


SCENARIOS = (
    ScenarioSpec(
        "repeat_base",
        "mixed",
        "synthetic",
        COHORT_REPEAT_MIXED,
        DATASET_REPEAT_MIXED,
        "repeat",
    ),
    ScenarioSpec(
        "chrono_base",
        "mixed",
        "synthetic",
        COHORT_CHRONO_MIXED,
        DATASET_CHRONO_MIXED,
        "chrono",
    ),
    ScenarioSpec(
        "repeat_adverse",
        "adverse",
        "stress",
        COHORT_REPEAT_ADVERSE,
        DATASET_REPEAT_ADVERSE,
        "repeat",
    ),
    ScenarioSpec(
        "repeat_null",
        "null",
        "synthetic",
        COHORT_REPEAT_NULL,
        DATASET_REPEAT_NULL,
        "repeat",
    ),
)


def run_experiment(
    seeds: Sequence[int] = REPEAT_SEEDS,
    chrono_seed: int = CHRONO_SEED,
    strategies: Sequence[Strategy] | None = None,
) -> ExperimentData:
    """Execute the frozen plan. Tests may pass a shorter seed list."""

    chosen = tuple(frozen_strategies() if strategies is None else strategies)
    instruments = instruments_for(("SYN-A", "SYN-B"))
    repeat_markets = {
        (scenario.kind, seed): generate_market(scenario.kind, seed, REPEAT_CALENDAR_DAYS)
        for scenario in SCENARIOS
        if scenario.mode == "repeat"
        for seed in seeds
    }
    chrono = generate_market("mixed", chrono_seed, CHRONO_CALENDAR_DAYS, SERIES_START)
    starts = _chrono_starts(chrono)
    if not starts:
        raise RuntimeError("chronological path has no start that finishes 180 days")

    digests = [
        {"kind": kind, "seed": seed, "digest": path_digest(market)}
        for (kind, seed), market in sorted(repeat_markets.items(), key=lambda item: (item[0][0], item[0][1]))
    ]
    digests.append({"kind": "chrono-mixed", "seed": chrono_seed, "digest": path_digest(chrono)})

    trials: list[LabeledTrial] = []
    for strategy in chosen:
        for multiplier, assumptions_id in ((1, ASSUMPTIONS_BASE), (COST_MULTIPLIER, ASSUMPTIONS_COST2X)):
            cost = _cost(multiplier)
            configuration_id = strategy.name if multiplier == 1 else f"{strategy.name}-cost2x"
            for scenario in SCENARIOS:
                evidence = "stress" if multiplier != 1 else scenario.evidence_class
                if scenario.mode == "repeat":
                    for index, seed in enumerate(seeds):
                        result = run_trial(
                            repeat_markets[(scenario.kind, seed)],
                            instruments,
                            cost,
                            _account(),
                            strategy,
                            horizons=HORIZONS,
                            trial_id=f"{scenario.name}-{index:02d}",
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
                            _account(),
                            strategy,
                            start_session=start,
                            end_session=end,
                            horizons=HORIZONS,
                            trial_id=f"{scenario.name}-{index:02d}",
                        )
                        trials.append(
                            _label(configuration_id, scenario, evidence, assumptions_id, result)
                        )

    bounds = _slice_bounds(len(chrono))
    segments: list[SegmentRow] = []
    for strategy in chosen:
        for name, (start, end) in bounds.items():
            result = run_trial(
                chrono,
                instruments,
                _cost(1),
                _account(),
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


def _account():
    from research.synthetic.spec import ACCOUNT

    return ACCOUNT


def _cost(multiplier: int) -> CostModel:
    if multiplier == 1:
        return BASE_COST
    return BASE_COST.scaled(multiplier, "cost2x")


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
