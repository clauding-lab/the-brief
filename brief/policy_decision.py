"""A Bangladesh Bank rate decision that is announced but not yet in the live corridor row.

EconDelta's `policy_rate_*` rows carry the rate IN FORCE, restamped daily. Between an MPC
announcement and its effective date they are right and silent: on 25 Dec 2026 the row read
9.50% while the 23 Dec cut to 9.00% waited for 3 Jan 2027, and issue #317 told readers the
rate had been held. This module is the one place such a decision is recorded.

It never changes a printed rate: the live row stays the source of every corridor value. It
only supplies words (for the editor and the card's sub-line) and, once effective, the
last-known values the outage fallback prints.

AT THE NEXT MPC DECISION: move the current values into bb.py's `_FALLBACK_*` /
`_LAST_MPC_DECISION` constants if they are in force, then replace `LATEST` below. If the
repo rate was not cut, also fix the word "cut" in `macro._real_policy_rate`'s caption.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any, Mapping


@dataclass(frozen=True)
class PolicyDecision:
    decided: date
    effective: date
    # corridor card id -> (rate before, rate after), percent
    rates: Mapping[str, tuple[float, float]]


# 15th MPC meeting, 23 Dec 2026. Source: press reports (The Business Standard, 23 Dec 2026,
# corroborated by other outlets); bb.org.bd refused our reader, so Bangladesh Bank's own
# circular has not been read.
LATEST = PolicyDecision(
    decided=date(2026, 12, 23),
    effective=date(2027, 1, 3),
    rates={
        "bb_policy_rate": (9.50, 9.00),
        "bb_sdf": (7.50, 7.50),
        "bb_slf": (11.00, 10.00),
    },
)

CORRIDOR_NAMES = {"bb_policy_rate": "policy rate", "bb_sdf": "SDF", "bb_slf": "SLF"}


def _day(d: date) -> str:
    return f"{d:%-d %b %Y}"


def rate_in_force(metric_id: str, row_value: float, on: date, *, today: date) -> float:
    """`row_value`, unless the row carries the announced rate for a day before it applied."""
    before, after = LATEST.rates[metric_id]
    is_early = LATEST.decided <= today and on < LATEST.effective and row_value == after
    return before if is_early else row_value


def decision_for(metric_id: str, live_value: Any, today: date) -> dict[str, Any] | None:
    """What a corridor card must say about `LATEST` today, or None when the live row
    already tells the whole story (not announced yet, caught up, or moved on since)."""
    rates = LATEST.rates.get(metric_id)
    if rates is None or today < LATEST.decided:
        return None
    before, after = rates
    name = CORRIDOR_NAMES[metric_id]
    verb = "cut" if after < before else "raised"
    in_force = today >= LATEST.effective
    # Before the effective date the row may already carry the new rate. Any third
    # value means the row has moved on without us.
    if live_value not in ((before,) if in_force else (before, after)):
        return None
    if in_force and before == after:
        return None
    if before == after:
        note = f"Bangladesh Bank left the {name} unchanged at {after:.2f}% on {_day(LATEST.decided)}."
        card_sub = f"unchanged at the {LATEST.decided:%-d %b} decision"
    elif in_force:
        note = (f"Bangladesh Bank {verb} the {name} from {before:.2f}% to {after:.2f}% on "
                f"{_day(LATEST.decided)} and it took effect on {_day(LATEST.effective)}; this card "
                f"still shows the old {before:.2f}% because our data feed has not caught up.")
        card_sub = f"old rate · {after:.2f}% took effect {_day(LATEST.effective)}"
    else:
        note = (f"Bangladesh Bank {verb} the {name} from {before:.2f}% to {after:.2f}% on "
                f"{_day(LATEST.decided)}, effective {_day(LATEST.effective)}; {before:.2f}% stays in "
                "force until then.")
        card_sub = f"{after:.2f}% from {_day(LATEST.effective)} · {verb} on {LATEST.decided:%-d %b}"
    is_early = not in_force and before != after and live_value == after
    if is_early:
        note += f" This card already shows the coming {after:.2f}%."
        card_sub = f"starts {_day(LATEST.effective)} · {before:.2f}% until then"
    return {
        # Replaces "in force on <day>" on a card that shows a rate not yet in force.
        "period": f"announced, effective {_day(LATEST.effective)}" if is_early else None,
        "decided_on": LATEST.decided.isoformat(),
        "effective_on": LATEST.effective.isoformat(),
        "from_pct": before,
        "to_pct": after,
        "note": note,
        "card_sub": card_sub,
    }
