"""Local research template. It does not call QuantConnect and it does not trade.

A later authorized run can point the same column layout at a research node.
This file reads a local print CSV only. The decision timestamp is the row
with decision_close=1. Every other row is an execution print. There is no
live feed here.

Do not sign up, do not download a market, and do not submit a paper order
from this template.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from research.synthetic.empirical import SHORTLIST
from research.synthetic.printbook import load_prints, run_print_dollars
from research.synthetic.types import AccountProfile, StrategyView


class _Flat:
    def targets(self, history: dict, view: StrategyView) -> dict[str, int]:
        del history, view
        return {}


def _profile() -> AccountProfile:
    return AccountProfile(
        "template-synthetic",
        1_000_000,
        "static",
        900_000,
        False,
        0,
        10_000,
        99,
        1.0,
        0,
        1,
        0,
        0,
        80,
        0,
        8,
        1,
        1,
        retained_cushion=1,
        risk_gate=False,
        daily_loss_enabled=False,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Replay a local synthetic print file")
    parser.add_argument("--csv", type=Path, required=True)
    args = parser.parse_args(argv)
    tape = load_prints(args.csv)
    result = run_print_dollars(tape, _Flat(), _profile(), stop_ticks=8)
    print(
        "unit=USD schema_1_1=false "
        f"hypotheses={','.join(item['name'] for item in SHORTLIST['ready_to_test'])} "
        f"net_usd={result['net_usd']}"
    )
    print("not a qualified strategy and not a provider approval")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
