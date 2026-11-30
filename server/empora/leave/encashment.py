"""
Which leave days can be encashed, at year end and when the employee leaves (PR-6), from the leave type's caps as RigoHR's
Leave Types and Rules hold them (HKU: Annual Leave carries forward up to 90, pays up to 20 at year end and up to 90 on
retirement, Carry Forward first; Sick Leave 45, 45 and 45).

- Year end: a type that is not encashable, or whose year-end cap is 0, is never paid out at year end (None: "—").
  Otherwise, 'carry_first' carries up to the carry-forward cap (or max_balance; nothing when the type does not carry
  forward) and pays the rest up to the year-end cap; 'encash_first' pays up to the year-end cap first.
- On leaving: up to the separation cap ("encash on retirement"); None when the type is not encashable. Split as RigoHR's
  Cashable Leaves step shows it: the regular part (what the year-end cap would pay) and the retirement part (the rest).
- An overdrawn (negative) balance stays negative in both, as RigoHR's liability keeps it: it is recovered.

Amounts come from engines.payroll.encashment (days × salary ÷ divisor), the one rule for every screen.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Any

ZERO = Decimal(0)
CAP_FIELDS = ('encashable', 'carry_forward', 'max_balance', 'carry_forward_cap', 'year_end_encash_cap', 'separation_encash_cap',
              'year_end_order')


def _dec(v: Any) -> Decimal | None:
    return None if v is None else Decimal(str(v))


def _get(t: Any, k: str):
    return t.get(k) if isinstance(t, dict) else getattr(t, k, None)


def caps(t: Any) -> dict:
    """The encashment caps of a leave type (a model or a `.values()` row with CAP_FIELDS)."""
    return {'encashable': bool(_get(t, 'encashable')), 'carryForward': bool(_get(t, 'carry_forward')),
            'carryCap': _dec(_get(t, 'carry_forward_cap')) if _get(t, 'carry_forward_cap') is not None else _dec(_get(t, 'max_balance')),
            'yearEndCap': _dec(_get(t, 'year_end_encash_cap')), 'exitCap': _dec(_get(t, 'separation_encash_cap')),
            'order': _get(t, 'year_end_order') or 'carry_first'}


def _upto(n: Decimal, cap: Decimal | None) -> Decimal:
    return n if cap is None else min(n, cap)


def year_end_days(balance: Any, c: dict) -> Decimal | None:
    """Days paid out at the year end for this balance, None when the type is never paid out at year end."""
    if not c['encashable'] or (c['yearEndCap'] is not None and c['yearEndCap'] <= 0):
        return None
    b = Decimal(str(balance))
    if b <= 0:
        return b
    if c['order'] == 'encash_first':
        return _upto(b, c['yearEndCap'])
    carried = _upto(b, c['carryCap']) if c['carryForward'] else ZERO
    return _upto(b - carried, c['yearEndCap'])


def exit_days(balance: Any, c: dict) -> Decimal | None:
    """Days paid out when the employee leaves, None when the type is not encashable."""
    if not c['encashable']:
        return None
    b = Decimal(str(balance))
    return b if b <= 0 else _upto(b, c['exitCap'])


def split_days(days: Any, c: dict) -> dict:
    """Days paid on leaving split as RigoHR's Cashable Leaves shows them: the regular part is what the year-end cap
    would pay, the retirement part the rest. Overdrawn (negative) days are all regular."""
    d = Decimal(str(days))
    if d <= 0:
        return {'days': d, 'regular': d, 'retirement': ZERO}
    regular = ZERO if c['yearEndCap'] is not None and c['yearEndCap'] <= 0 else _upto(d, c['yearEndCap'])
    return {'days': d, 'regular': regular, 'retirement': d - regular}


def exit_split(balance: Any, c: dict) -> dict | None:
    """RigoHR's Cashable Leaves on a separation: {'days', 'regular', 'retirement'} (None when not encashable): the
    days the separation cap allows, split by split_days."""
    days = exit_days(balance, c)
    return None if days is None else split_days(days, c)
