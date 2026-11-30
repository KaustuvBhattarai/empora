"""
One leave encashment rule (PR-6): the amount for encashed leave days is days × salary ÷ divisor, to the paisa (half
up). The final settlement (LEAVE_ENCASH), the payroll leave liability and the HR leave-balances report all use it, so
the same days and salary give the same amount everywhere.

The divisor is the company's payroll setting `encashmentDivisor`: 'fixed_30' divides by 30 (RigoHR at HKU: "days ×
salary ÷ 30"), 'bs_days' by the days of the BS month, and a number typed into the setting by that number.
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation, localcontext
from typing import Any

from .numeric import ENGINE_CONTEXT, D, paisa

FIXED_30 = 'fixed_30'
BS_DAYS = 'bs_days'


def encashment_divisor(setting: Any, days_in_month: int) -> int | float:
    """The divisor for a month: 30 for 'fixed_30' (and when nothing is set, the default), the month's days for
    'bs_days', a positive number typed into the setting as it is; anything else falls back to the month's days."""
    if setting is None or setting == '' or setting == FIXED_30:
        return 30
    if setting == BS_DAYS:
        return int(days_in_month)
    if isinstance(setting, bool):
        return int(days_in_month)
    try:
        n = Decimal(str(setting).strip())
    except (InvalidOperation, ValueError):
        return int(days_in_month)
    if not n.is_finite() or n <= 0:
        return int(days_in_month)
    return int(n) if n == n.to_integral_value() else float(n)


def encashment_amount(days: Any, salary: Any, divisor: Any) -> Decimal:
    """days × salary ÷ divisor, to the paisa (half up). Negative days (an overdrawn balance) give a negative amount."""
    with localcontext(ENGINE_CONTEXT):
        return paisa(D(days) * D(salary) / D(divisor))
