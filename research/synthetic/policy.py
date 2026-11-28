"""Offline readings of public provider pages. Not a provider rulebook.

Pages were retrieved on 2026-11-28. A rule is applied only when the page
states it. A missing rule stays fail-closed or is labeled as an assumption.
This module does not place an order, buy an account, or connect to a broker.

The public repository is a generic research prototype. It is not a Tradeify
bot. Tradeify's public guidelines require sole ownership, exclusive use inside
Tradeify, no high-frequency trading, and verification before algorithmic use.
Nothing here may be deployed, shared across firms, or treated as compliance.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Callable

from research.synthetic.types import AccountProfile

RETRIEVED_ON = "2026-11-28"
SCALE = 1_000_000

TRADEIFY_PAYOUT = "https://help.tradeify.co/en/articles/10495932-lightning-funded-account-payout-policy"
TRADEIFY_ACCOUNT = "https://help.tradeify.co/en/articles/10495938-lightning-funded-accounts"
TRADEIFY_PRICE = "https://help.tradeify.co/en/articles/14369021-tradeify-pricing-reference"
TRADEIFY_GUIDE = "https://help.tradeify.co/en/articles/10468318-guidelines-for-traders"
TRADEIFY_DRAWDOWN = "https://help.tradeify.co/en/articles/10495897-rules-trailing-max-drawdowns"
TRADEIFY_CONSISTENCY = "https://help.tradeify.co/en/articles/10468320-rules-consistency-rule"
FUTUREIFY_PAYOUT = "https://futureify.com/faqs/direct-plan/direct-plan-payout-policy/"
FUTUREIFY_PARAMS = "https://futureify.com/faqs/general-rules/funded-account-parameters-overview/"
FUTUREIFY_FEE = "https://futureify.com/faqs/billing/what-is-futureify-account-payment-structure/"
FUTUREIFY_EA = "https://futureify.com/faqs/general-rules/can-i-use-eas-expert-advisors-to-trade/"
FUTUREIFY_IDLE = "https://futureify.com/faqs/general-rules/what-is-futureify-inactivity-policy/"
FUTUREIFY_MLL = "https://futureify.com/faqs/general-rules/what-is-the-maximum-loss-limit-mll/"
FUTUREIFY_CONSISTENCY = "https://futureify.com/faqs/general-rules/what-are-futureify-consistency-rules/"


@dataclass(frozen=True)
class PolicySpec:
    """Numeric subset used by the walker. ``status`` says what is quoted."""

    policy_id: str
    listed_fee: int
    split_percent: int
    request_gross: int
    request_basis: str
    goals: tuple[int, ...]
    consistency_millionths: tuple[int, ...]
    profit_basis: str
    reset_cycle: bool
    subsequent: str
    lock_balance: int
    lock_floor: int
    lock_on: str
    inactivity: str
    assumptions: tuple[str, ...]


def source_catalog() -> dict[str, object]:
    """URL, page date, retrieval date, and status. Status is not a contract."""

    return {
        "retrieved_on": RETRIEVED_ON,
        "not_a_contract": True,
        "not_a_deployable_bot": True,
        "pages": [
            _page("Tradeify", TRADEIFY_PAYOUT, "2026-10-17", (
                _rule("fresh_profit_goal", "verified", "25k post-2025-09-12 08:00 ET: first fresh-profit goal 1500, later goals 1000. Leftover profit does not carry."),
                _rule("fixed_request", "verified", "25k gross request is fixed at 1000. Minimum and maximum are both 1000."),
                _rule("split", "verified", "Trader receives 90 percent of the amount requested."),
                _rule("no_minimum_days", "verified", "No minimum trading-day count."),
                _rule("pending_denial", "verified", "A request can be denied if the account fails or falls below the payout thresholds before it is processed."),
                _rule("debit_on_approval", "verified", "The account is debited when the request is approved, not when it is submitted."),
                _rule("one_open_request", "verified", "Another request cannot be submitted until the open one is approved or denied."),
                _rule("processing_time", "not_stated", "Business-hour timing is described. The next-session approval used here is a labeled scenario, not a quoted clock."),
            )),
            _page("Tradeify", TRADEIFY_ACCOUNT, "updated this week as of the 2026-11-28 retrieval", (
                _rule("eod_trail", "verified", "25k Lightning trailing max drawdown is 1000 and updates from the end-of-day balance."),
                _rule("intraday_touch", "verified", "Net liquidation that touches the current floor fails immediately, even if the close recovers."),
                _rule("no_dll", "verified", "25k Lightning daily loss limit is None. No soft breach is modeled."),
                _rule("contract_cap", "verified", "1 mini or 10 micros, combined at 10 micros = 1 mini. This simulator has no micro instrument, so the cap is 1 invented contract."),
                _rule("hedge_groups", "not_applied", "Opposing positions in one instrument are already impossible on a net quantity. SYN-A and SYN-B are not a quoted product group, so they are not treated as a hedge."),
            )),
            _page("Tradeify", TRADEIFY_DRAWDOWN, "2026-10-15", (
                _rule("floor_direction", "verified", "The floor follows the highest end-of-day balance and does not move down."),
                _rule("equality", "verified", "Dropping to or below the floor is a hard breach."),
                _rule("lock", "verified", "Sim-funded lock when the end-of-day balance reaches 26100, or immediately on a payout request. The locked floor is 25100 and does not rise again."),
            )),
            _page("Tradeify", TRADEIFY_CONSISTENCY, "2026-10-17", (
                _rule("consistency", "verified", "Post-2025-09-12 Lightning: 20 percent, then 25 percent, then 30 percent. Equality passes. The denominator is total profit in the cycle. Commissions are excluded. The cycle resets after an approved payout."),
                _rule("goal_commission", "assumption", "The payout page does not repeat the commission exclusion for the profit goal. This profile uses the same commission-excluded profit for the goal."),
            )),
            _page("Tradeify", TRADEIFY_PRICE, "updated this week as of the 2026-11-28 retrieval", (
                _rule("list_price", "verified", "Lightning 25k list price is 345. No separate activation fee and no reset. Simulated net cash subtracts 345 from receipts."),
            )),
            _page("Tradeify", TRADEIFY_GUIDE, "2026-10-17", (
                _rule("exclusive_bot", "verified", "A bot must be solely owned, used only inside Tradeify, and must not be high-frequency. This repository is none of those things."),
                _rule("inactivity", "verified_not_automatic", "At least one trade per Monday-Friday week. Missing it may mark the account inactive after a message. This profile counts a warning and does not close the account."),
                _rule("ten_second", "unevaluable", "Funded payouts also need the 10-second holding test. Bar data cannot measure it, so these payouts omit that gate."),
            )),
            _page("Futureify", FUTUREIFY_PAYOUT, "2026-09-28", (
                _rule("goal", "verified", "25k Direct overall profit goal is 1500. The page does not say this goal resets."),
                _rule("amount", "verified", "Minimum 500 and cap 1000 on a 25k Direct account. The page does not say the request is always the cap."),
                _rule("cap_choice", "assumption", "The diagnostic requests the 1000 cap when the verified range allows it."),
                _rule("split", "verified", "90 percent of the requested amount. The worked example debits the gross amount."),
                _rule("subsequent", "not_stated", "A second-cycle goal or reset is not stated. The verified-subset profile refuses a second request."),
            )),
            _page("Futureify", FUTUREIFY_MLL, "2026-09-28", (
                _rule("eod_trail", "verified", "25k Direct maximum loss is 1000 and trails the highest end-of-day balance. It does not move down."),
                _rule("lock", "verified", "The floor locks at the starting balance when profit equals the 1000 cushion, balance 26000, or when a payout is processed."),
                _rule("equality", "verified", "Balance falling to or below the threshold deactivates the account."),
                _rule("intraday_touch", "fail_closed", "The page does not say whether a touch that recovers before the close survives. This profile fails the touch."),
            )),
            _page("Futureify", FUTUREIFY_CONSISTENCY, "2026-09-28", (
                _rule("consistency", "verified", "25 percent of total returns. The worked example treats exactly 25 percent as eligible. No reset is stated. Commission exclusion is not stated, so cash profit is used."),
            )),
            _page("Futureify", FUTUREIFY_PARAMS, "2026-09-28", (
                _rule("no_dll", "verified", "25k Direct has no daily loss limit."),
                _rule("contract_cap", "not_stated", "No 25k Direct contract cap was on the retrieved pages. The simulator keeps its existing one-contract-per-symbol cap and does not call that a Futureify rule."),
            )),
            _page("Futureify", FUTUREIFY_FEE, "2026-09-28", (
                _rule("list_price", "verified", "25k Direct list price is 395. No reset. Simulated net cash subtracts 395."),
            )),
            _page("Futureify", FUTUREIFY_IDLE, "2026-09-28", (
                _rule("inactivity", "verified", "One trade every 14 calendar days, then a 7-calendar-day grace, then the account is closed. This profile warns at 14 days and closes at 21."),
            )),
            _page("Futureify", FUTUREIFY_EA, "2026-11-04", (
                _rule("automation", "verified", "EAs are allowed only if they follow the account rules. Latency arbitrage, microscalping, glitches, and news hedging are prohibited. Those prohibitions are not encoded as numeric tests."),
            )),
        ],
    }


def _page(provider: str, url: str, page_date: str, rules: tuple[dict[str, str], ...]) -> dict[str, object]:
    return {
        "provider": provider,
        "url": url,
        "page_date": page_date,
        "retrieved_on": RETRIEVED_ON,
        "rules": list(rules),
    }


def _rule(rule_id: str, status: str, text: str) -> dict[str, str]:
    return {"id": rule_id, "status": status, "text": text}


def tradeify_spec() -> PolicySpec:
    return PolicySpec(
        policy_id="tradeify-lightning-25k",
        listed_fee=345,
        split_percent=90,
        request_gross=1000,
        request_basis="quoted_fixed_1000",
        goals=(1500, 1000),
        consistency_millionths=(200_000, 250_000, 300_000),
        profit_basis="price",
        reset_cycle=True,
        subsequent="verified",
        lock_balance=26_100,
        lock_floor=25_100,
        lock_on="request",
        inactivity="tradeify_warn",
        assumptions=(
            "Profit goal uses commission-excluded price pnl, carried over from the consistency article.",
            "A request is submitted at the session reconciliation when the quoted tests pass.",
            "An open request is approved at the next session if those tests still pass.",
            "Profit earned while a request is open does not count toward the next cycle.",
            "A floor lock never lowers a floor that is already higher.",
        "An approval does not open another request on the same session.",
        "A simulated approval is a conditional model step. The 10-second gate is unevaluable, so it is not verified eligibility.",
        ),
    )


def futureify_spec() -> PolicySpec:
    return PolicySpec(
        policy_id="futureify-direct-25k",
        listed_fee=395,
        split_percent=90,
        request_gross=1000,
        request_basis="scenario_cap",
        goals=(1500,),
        consistency_millionths=(250_000,),
        profit_basis="cash",
        reset_cycle=False,
        subsequent="blocked",
        lock_balance=26_000,
        lock_floor=25_000,
        lock_on="processed",
        inactivity="futureify_close",
        assumptions=(
            "The request uses the 1000 cap. The quoted range is 500 to 1000.",
            "Intraday touch fails the account. The page does not say a recovery saves it.",
            "A request is submitted at the session reconciliation and approved next session if still eligible.",
            "Contract size is the simulator cap, not a quoted Futureify cap.",
            "A second cycle is unknown. Refusing to simulate one is not a probability of zero.",
        ),
    )


def futureify_conditional_spec() -> PolicySpec:
    """Unverified repeat. Tests only. The diagnostic does not use it."""

    base = futureify_spec()
    return PolicySpec(
        policy_id="futureify-direct-25k-conditional-repeat",
        listed_fee=base.listed_fee,
        split_percent=base.split_percent,
        request_gross=base.request_gross,
        request_basis="scenario_cap_and_unverified_repeat",
        goals=base.goals,
        consistency_millionths=base.consistency_millionths,
        profit_basis=base.profit_basis,
        reset_cycle=False,
        subsequent="conditional",
        lock_balance=base.lock_balance,
        lock_floor=base.lock_floor,
        lock_on=base.lock_on,
        inactivity=base.inactivity,
        assumptions=base.assumptions + (
            "A later request is not stated. This conditional profile allows one when lifetime cash profit, consistency, and the floor still fit.",
        ),
    )


def cents_spec(spec: PolicySpec) -> PolicySpec:
    """Same quoted rules, with every dollar stored as 100 cents.

    This does not add a provider rule. The original spec is unchanged.
    """

    return PolicySpec(
        policy_id=f"{spec.policy_id}-cents",
        listed_fee=spec.listed_fee * 100,
        split_percent=spec.split_percent,
        request_gross=spec.request_gross * 100,
        request_basis=spec.request_basis,
        goals=tuple(goal * 100 for goal in spec.goals),
        consistency_millionths=spec.consistency_millionths,
        profit_basis=spec.profit_basis,
        reset_cycle=spec.reset_cycle,
        subsequent=spec.subsequent,
        lock_balance=spec.lock_balance * 100,
        lock_floor=spec.lock_floor * 100,
        lock_on=spec.lock_on,
        inactivity=spec.inactivity,
        assumptions=spec.assumptions + (
            "Every quoted dollar in this copy is 100 cents. No rule was added.",
        ),
    )


def spec_for(policy_id: str) -> PolicySpec:
    specs = {
        tradeify_spec().policy_id: tradeify_spec(),
        futureify_spec().policy_id: futureify_spec(),
        futureify_conditional_spec().policy_id: futureify_conditional_spec(),
    }
    for base in (tradeify_spec(), futureify_spec()):
        scaled = cents_spec(base)
        specs[scaled.policy_id] = scaled
    if policy_id not in specs:
        raise KeyError(policy_id)
    return specs[policy_id]


def provider_profile(spec: PolicySpec, *, stop_ticks: int = 16) -> AccountProfile:
    """Account numbers the walker already understands, plus the policy id.

    ``retained_cushion`` stays at 1 because the provider payout path does not
    use it. ``max_contracts_total`` is 1 only for the quoted Tradeify cap.
    """

    total = 1 if spec.policy_id == "tradeify-lightning-25k" else 2
    return AccountProfile(
        name=spec.policy_id,
        starting_equity=25_000,
        floor_mode="trailing",
        drawdown=1_000,
        lock_at_start=False,
        daily_loss_limit=0,
        qualifying_day_profit=0,
        qualifying_days_required=10_000,
        consistency_ratio=1.0,
        payout_buffer=0,
        min_withdrawal=0,
        min_days_before_first=0,
        min_days_between=0,
        trader_split_percent=spec.split_percent,
        activation_fee=spec.listed_fee,
        stop_ticks=stop_ticks,
        max_contracts_per_symbol=1,
        max_contracts_total=total,
        trail_mark="close",
        retained_cushion=1,
        risk_gate=False,
        policy_id=spec.policy_id,
        daily_loss_enabled=False,
    )


def note_inactivity(book: object, session_date: date, start_date: date, policy_id: str) -> None:
    spec = spec_for(policy_id)
    anchor = book.last_fill_date or start_date
    gap = (session_date - anchor).days
    if spec.inactivity == "futureify_close":
        if gap >= 14:
            book.idle_warnings += 1
        if gap >= 21:
            book.failed = True
            book.failure_reason = "inactivity"
        return
    if spec.inactivity == "tradeify_warn" and _weekdays_after(anchor, session_date) >= 5:
        book.idle_warnings += 1


def settle_session(
    book: object,
    profile: AccountProfile,
    session_date: date,
    start_date: date,
    update_peak: Callable[..., None],
) -> None:
    """End-of-day floor, then the open request, then a new request."""

    spec = spec_for(profile.policy_id)
    _note_day(book, spec)
    if not book.floor_locked:
        if book.cash >= spec.lock_balance:
            _lock(book, spec)
        else:
            update_peak(book, book.cash, profile)
    if book.cash <= book.floor:
        book.failed = True
        book.failure_reason = "floor"
        if book.pending_gross:
            book.payout_denied += 1
            book.pending_gross = 0
            book.pending_on = None
        return
    if book.pending_gross and book.pending_on is not None and session_date > book.pending_on:
        if _eligible(book, spec):
            _approve(book, profile, spec, session_date, start_date)
        else:
            book.payout_denied += 1
            book.pending_gross = 0
            book.pending_on = None
        # The day's profit was already counted in the cycle that just closed.
        # Do not open another request on this same session.
        return
    if book.failed or book.pending_gross:
        return
    if _eligible(book, spec):
        book.pending_gross = spec.request_gross
        book.pending_on = session_date
        if spec.lock_on == "request":
            _lock(book, spec)
            if book.cash <= book.floor:
                book.failed = True
                book.failure_reason = "floor"
                book.payout_denied += 1
                book.pending_gross = 0
                book.pending_on = None


def _note_day(book: object, spec: PolicySpec) -> None:
    if spec.profit_basis == "price":
        day = book.price_pnl - book.day_price_pnl
    else:
        day = book.cash - book.day_start_equity
    if day > book.cycle_best:
        book.cycle_best = day


def _fresh(book: object, spec: PolicySpec) -> int:
    if spec.profit_basis == "price":
        return book.price_pnl - book.cycle_price
    return (book.cash + book.gross_withdrawn) - book.cycle_cash_basis


def _eligible(book: object, spec: PolicySpec) -> bool:
    number = len(book.payouts) + 1
    if spec.subsequent == "blocked" and number > 1:
        return False
    fresh = _fresh(book, spec)
    goal = spec.goals[min(number, len(spec.goals)) - 1]
    if fresh < goal:
        return False
    ratio = spec.consistency_millionths[min(number, len(spec.consistency_millionths)) - 1]
    if book.cycle_best * SCALE > ratio * fresh:
        return False
    return book.cash - spec.request_gross > book.floor


def _approve(
    book: object,
    profile: AccountProfile,
    spec: PolicySpec,
    session_date: date,
    start_date: date,
) -> None:
    gross = book.pending_gross
    if book.cash - gross <= book.floor:
        book.payout_denied += 1
        book.pending_gross = 0
        book.pending_on = None
        return
    receipt = gross * profile.trader_split_percent // 100
    book.cash -= gross
    book.gross_withdrawn += gross
    book.pending_gross = 0
    book.pending_on = None
    book.payouts.append(_payout(gross, receipt, session_date, start_date))
    if spec.lock_on == "processed":
        _lock(book, spec)
    if spec.reset_cycle:
        book.cycle_price = book.price_pnl
        book.cycle_cash_basis = book.cash + book.gross_withdrawn
        book.cycle_best = 0
    if book.cash <= book.floor:
        book.failed = True
        book.failure_reason = "floor"


def _payout(gross: int, receipt: int, session_date: date, start_date: date) -> object:
    from research.synthetic.account import _Payout

    return _Payout(
        day_index=(session_date - start_date).days + 1,
        session_date=session_date,
        gross=gross,
        receipt=receipt,
    )


def _lock(book: object, spec: PolicySpec) -> None:
    """Stop the trail. Never lower a floor that is already higher."""

    if spec.lock_floor > book.floor:
        book.floor = spec.lock_floor
    book.floor_locked = True


def acceptance_lines() -> tuple[str, ...]:
    """Software gate and the separate provider-compliance blockers.

    The preserved Tradeify ladder mean of 4155 is five 900 receipts minus the
    345 list price. A repeat flag only means the count is at least two.
    """

    return (
        "OFFLINE SOFTWARE: GO. The adapter rejects disordered, duplicate, offset, partial, and unrolled-stitch input, and the floor lock cannot move down.",
        "PROVIDER USE: NO-GO. This repository is not a Tradeify bot. The 10-second gate is unevaluable, so a simulated approval is not verified eligibility.",
        "FUTUREIFY SECOND CYCLE: unknown. Refusing to simulate a second request is not a probability of zero.",
        "PRESERVED LADDER: mean net cash 4155 equals five 900 receipts minus the 345 list price. The published repeat flag does not say five.",
        "PRIVATE DATA: NO-GO. A later local file would need its own calendar, tick value, and an explicit roll cut. This program does not fetch one.",
        "V5 OUTPUTS: not regenerated. The lock change cannot lower a floor, and these profiles lock before the trail can pass the quoted pin.",
    )


def _weekdays_after(start: date, end: date) -> int:
    count = 0
    day = start
    while day < end:
        day += timedelta(days=1)
        if day.weekday() < 5:
            count += 1
    return count
