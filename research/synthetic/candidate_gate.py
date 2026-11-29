"""Evidence gate for a later MES/MNQ minute study. It does not request data.

An empty or partial slice is not a zero-trade result and not a positive
result. A fixture is not the market. Smoke is not validation. Only MES
trend-break can be confirmatory, and only after a locked full validation
that this module does not run.
"""

from __future__ import annotations

import hashlib
import math
import random
from datetime import date
from pathlib import Path

PHASE16_COMMIT = "33757635dc497688ff057ca0008b07fa22bf1d67"
PHASE18_COMMIT = "88f0e741badaac62c6d2a3c3fee91346108f6cb1"
PHASE18_SHA256 = "1e7bceff491ec28854f18cfca0ac55526874c6d3c8f1eacf0761f627199c602e"
PHASE19_COMMIT = "af894097d481b1dceef9917d0e2a3df763623fb0"
PHASE19_SHA256 = "6af655603f6b46c4180affb2aeb5a32cc6389c024be0f8ad6042807e61028d50"
PHASE20_COMMIT = "490bc7640cc37c30f9fdaab8fa95488a07046e8a"
PHASE20_SHA256 = "186050a7b4096577499678ce25757824f4e06951f3ba0545e18cf7b8c94002a4"
COMPACT_SHA256 = "94c0a7d3336d8243cd8d83bc8233d8e3f8d95f958ea099d180639e2a6dfb795c"
FROZEN_COMMIT = PHASE18_COMMIT
NOTEBOOK = Path("research/synthetic/templates/qc_free_research.py")
RUNNER = Path("research/synthetic/templates/qc_develop.py")
COMPACT = Path("research/synthetic/templates/qc_develop_compact.py")
BINDINGS = (
    {
        "name": "phase18-notebook",
        "commit": PHASE18_COMMIT,
        "path": NOTEBOOK.as_posix(),
        "sha256": PHASE18_SHA256,
    },
    {
        "name": "phase19-runner",
        "commit": PHASE19_COMMIT,
        "path": RUNNER.as_posix(),
        "sha256": PHASE19_SHA256,
    },
    {
        "name": "phase20-runner",
        "commit": PHASE20_COMMIT,
        "path": RUNNER.as_posix(),
        "sha256": PHASE20_SHA256,
    },
    {
        "name": "phase20-compact",
        "commit": PHASE20_COMMIT,
        "path": COMPACT.as_posix(),
        "sha256": COMPACT_SHA256,
    },
)
PRIMARY = ("MES", "trend-break")
EXPLORATORY_COMBINATIONS = 18
DEVELOPMENT = ((2025, 12), (2026, 1), (2026, 2), (2026, 3), (2026, 4), (2026, 5))
VALIDATION = ((2026, 6), (2026, 7), (2026, 8))
HOLDOUT = ((2026, 9), (2026, 10), (2026, 11))
BLOCK = 5
DRAWS = 200


def source_identity(path: Path | None = None) -> dict[str, str]:
    """Bind a file to its expected commit and digest.

    The digest is the file on disk. A matching commit with a different
    digest, or a stale commit with this file's digest, is not bound.
    """

    target = path or NOTEBOOK
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    posix = target.as_posix()
    binding = None
    for item in BINDINGS:
        if posix.endswith(item["path"]) and item["sha256"] == digest:
            binding = item
            break
    if binding is None:
        return {"commit": "", "path": posix, "sha256": digest, "bound": "false", "name": ""}
    return {
        "commit": binding["commit"],
        "path": binding["path"],
        "sha256": digest,
        "bound": "true",
        "name": binding["name"],
    }


def block_interval(values: list[float], *, block: int = BLOCK, draws: int = DRAWS, seed: int = 1) -> tuple[float, float] | None:
    """Moving-block bootstrap of the session-mean. Independent draws are not used.

    The block keeps neighboring sessions together so a streak is not treated
    as independent evidence. Fewer than two sessions has no interval.
    """

    count = len(values)
    if count < 2:
        return None
    width = max(1, min(block, count))
    rng = random.Random(seed)
    means = []
    for _draw in range(draws):
        sample: list[float] = []
        while len(sample) < count:
            start = rng.randrange(0, count - width + 1)
            sample.extend(values[start:start + width])
        sample = sample[:count]
        means.append(sum(sample) / count)
    means.sort()
    low = means[int(0.025 * (draws - 1))]
    high = means[min(draws - 1, int(0.975 * (draws - 1)))]
    return low, high


def evaluate(record: dict) -> dict[str, object]:
    """Score one slice or refuse it. Refused slices do not publish a net."""

    identity = record.get("source_identity") or {}
    reasons = []
    pair = (identity.get("commit"), identity.get("sha256"))
    known = {(item["commit"], item["sha256"]) for item in BINDINGS}
    if pair not in known or identity.get("bound") != "true":
        reasons.append("source commit and digest are not a bound pair")
    if not identity.get("sha256"):
        reasons.append("source hash is missing")
    kind = record.get("data_kind")
    mode = record.get("request_mode")
    segment = record.get("segment")
    symbol = record.get("symbol")
    rule = record.get("rule")
    coverage = record.get("coverage") or {}
    months = tuple(record.get("months") or ())
    if any(_month(item) in HOLDOUT for item in months):
        reasons.append("September through November are not read")
    status = coverage.get("status")
    if status in {None, "empty", "partial", "incomplete", "request_failed"}:
        reasons.append("coverage is not complete")
    if status == "complete":
        expected = coverage.get("expected")
        kept = coverage.get("kept")
        if type(expected) is not int or type(kept) is not int or expected < 1 or expected != kept:
            reasons.append("coverage is not the expected session count")
    if record.get("family") == "development_slate" and any(
        _month(item) in VALIDATION or _month(item) in HOLDOUT for item in months
    ):
        reasons.append("June through August are not an independent check for a new rule")
    if kind not in {"fixture", "authorized_history"}:
        reasons.append("data kind is not fixture or authorized history")
    if segment == "development" and not _months_in(months, DEVELOPMENT):
        reasons.append("development months are not December through May")
    if segment == "validation" and not _months_in(months, VALIDATION):
        reasons.append("validation months are not June through August")
    if segment == "validation" and not record.get("selection_locked"):
        reasons.append("selection was not locked before validation")
    required = ("gross_usd", "costs_usd", "net_usd", "quote_net_usd", "cost2x_net_usd", "round_trips", "max_drawdown_usd")
    if any(not _finite(record.get(name)) for name in required):
        reasons.append("a required money or activity field is missing")
    elif abs(float(record["net_usd"]) - (float(record["gross_usd"]) - float(record["costs_usd"]))) > 1e-9:
        reasons.append("net is not gross minus costs")
    sessions = record.get("session_nets")
    if not isinstance(sessions, list):
        reasons.append("session nets are missing")
    role = "confirmatory" if (symbol, rule) == PRIMARY else "exploratory"
    if reasons:
        return _refused(reasons, role, kind, mode, segment)
    interval = block_interval([float(item) for item in sessions])
    quote_fills = int(record.get("quote_fills") or 0)
    quote_fallbacks = int(record.get("quote_fallbacks") or 0)
    quote_seen = quote_fills + quote_fallbacks
    monthly = record.get("monthly_trades") or {}
    total_trades = sum(int(value) for value in monthly.values()) if monthly else int(record["round_trips"])
    busiest = max((int(value) for value in monthly.values()), default=0)
    if kind == "fixture" or mode in {"synthetic", "smoke"} or segment == "smoke":
        label = "not_market_evidence"
    elif role == "exploratory":
        label = "exploratory_only"
    elif segment == "development":
        label = "development_only"
    else:
        label = "validation_reported"
    return {
        "status": label,
        "scored": True,
        "role": role,
        "symbol": symbol,
        "rule": rule,
        "segment": segment,
        "data_kind": kind,
        "request_mode": mode,
        "gross_usd": record["gross_usd"],
        "costs_usd": record["costs_usd"],
        "net_usd": record["net_usd"],
        "quote_net_usd": record["quote_net_usd"],
        "cost2x_net_usd": record["cost2x_net_usd"],
        "round_trips": record["round_trips"],
        "max_drawdown_usd": record["max_drawdown_usd"],
        "quote_coverage": (quote_fills / quote_seen) if quote_seen else None,
        "busiest_month_share": (busiest / total_trades) if total_trades else None,
        "interval_low": None if interval is None else interval[0],
        "interval_high": None if interval is None else interval[1],
        "multiplicity": EXPLORATORY_COMBINATIONS,
        "source_commit": identity.get("commit"),
        "source_sha256": identity.get("sha256"),
        "payout": "not_applied",
        "selection_changed": False,
        "note": _note(label, record["net_usd"]),
    }


def next_action(verdict: dict[str, object]) -> str:
    """What to do when a full slice arrives. This does not select a rule."""

    status = verdict.get("status")
    if status == "not_scored":
        return "Do not tune. Repair the missing sessions or leave the slice unscored."
    if status == "not_market_evidence":
        return "Keep the slice labeled as a fixture or a smoke. Do not select from it."
    net = verdict.get("net_usd")
    if status == "development_only" and isinstance(net, (int, float)) and net < 0:
        return (
            "Do not scale a negative development net. A cost, size, or exit change "
            "needs its own preregistered variant, development-only tests, and a fresh validation."
        )
    if status == "development_only":
        return (
            "Development can name a weakness. It cannot change the frozen primary. "
            "Quote-cost coverage, drawdown, and trade counts are the only clues, and a new variant stays locked out of validation until it is preregistered."
        )
    if status == "exploratory_only":
        return "Leave MNQ and the other rules exploratory. Eighteen correlated looks do not promote a name."
    return "Validation is reported and the selection stays the one locked before it. Do not refit."


def _refused(reasons: list[str], role: str, kind: object, mode: object, segment: object) -> dict[str, object]:
    return {
        "status": "not_scored",
        "scored": False,
        "role": role,
        "data_kind": kind,
        "request_mode": mode,
        "segment": segment,
        "reasons": reasons,
        "net_usd": None,
        "payout": "not_applied",
        "selection_changed": False,
        "note": "Refused slices are not zeros and not positive evidence.",
    }


def _note(label: str, net: object) -> str:
    if label == "not_market_evidence":
        return "This slice is a fixture or a smoke. It is not a market result."
    if isinstance(net, (int, float)) and net < 0:
        return "A negative net is not improved by trading more contracts."
    return "The reported net is not a payout and not an account approval."


def _finite(value: object) -> bool:
    return type(value) in (int, float) and math.isfinite(value)


def _month(value: object) -> tuple[int, int] | None:
    if isinstance(value, date):
        return value.year, value.month
    text = str(value)
    parts = text.split("-")
    if len(parts) < 2:
        return None
    return int(parts[0]), int(parts[1])


def _months_in(months: tuple, allowed: tuple[tuple[int, int], ...]) -> bool:
    found = [_month(item) for item in months]
    return bool(found) and all(item in allowed for item in found)
