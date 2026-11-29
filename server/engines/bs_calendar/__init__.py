"""Bikram Sambat calendar: conversion to and from AD, month bounds, fiscal years and formatting.

Port of packages/bs-calendar. AD dates are ISO 'YYYY-MM-DD' strings or datetime.date values, read as calendar dates
with no time zone; callers pass the Nepal (NPT) date.
"""
from __future__ import annotations

import re
from bisect import bisect_right
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from itertools import accumulate
from typing import Iterator

from .data import (
    ANCHOR_AD, ANCHOR_BS, BS_MONTH_DAYS, BS_MONTH_NAMES_EN, BS_MONTH_NAMES_NE, DEFAULT_WEEKLY_OFF_DAY,
    FISCAL_YEAR_START_MONTH, LIBRARY_KNOWN_ERRORS, PROJECTED_BS_YEARS,
)

__all__ = [
    'BS_MONTH_DAYS', 'BS_MONTH_NAMES_EN', 'BS_MONTH_NAMES_NE', 'FISCAL_YEAR_START_MONTH', 'DEFAULT_WEEKLY_OFF_DAY',
    'PROJECTED_BS_YEARS', 'LIBRARY_KNOWN_ERRORS', 'BsDate', 'FiscalYear', 'is_projected_bs_year',
    'supported_bs_years', 'days_in_bs_month', 'days_in_bs_year', 'is_valid_bs_date', 'parse_iso_date', 'bs_to_ad',
    'ad_to_bs', 'add_bs_days', 'bs_month_bounds', 'fiscal_year_of', 'fiscal_year', 'weekday_of',
    'to_devanagari_numerals', 'format_bs', 'parse_bs', 'all_supported_days', 'shipped_month_days', 'check_month_days',
    'use_month_days',
]


class BsRangeError(ValueError):
    """A BS or AD date outside the table, or not a real date. Mirrors the TS RangeError."""


@dataclass(frozen=True, slots=True)
class BsDate:
    year: int
    month: int
    day: int


_YEARS = sorted(BS_MONTH_DAYS)
MIN_YEAR = _YEARS[0]
MAX_YEAR = _YEARS[-1]
# The table as shipped with this release (data.py); use_month_days() may replace the one in use at run time.
_SHIPPED: dict[int, tuple[int, ...]] = dict(BS_MONTH_DAYS)

# Validate the table once at import: 12 months per year, 365/366 days, contiguous years.
for _y in range(MIN_YEAR, MAX_YEAR + 1):
    _months = BS_MONTH_DAYS.get(_y)
    if _months is None:
        raise RuntimeError(f'BS_MONTH_DAYS missing year {_y} (table must be contiguous)')
    if len(_months) != 12:
        raise RuntimeError(f'BS {_y}: expected 12 months, got {len(_months)}')
    if sum(_months) not in (365, 366):
        raise RuntimeError(f'BS {_y}: year length {sum(_months)} is not 365/366')


def is_projected_bs_year(year: int) -> bool:
    """True when the BS year's month lengths are still a projection."""
    return year in PROJECTED_BS_YEARS


def supported_bs_years() -> dict[str, int]:
    return {'min': MIN_YEAR, 'max': MAX_YEAR}


@dataclass(frozen=True, slots=True)
class _Calendar:
    """One month-length table and the day counts derived from it. use_month_days() builds a new one and swaps this
    module's single reference to it, and every conversion reads that reference once, so a conversion running in
    another thread sees the old table or the new one: never a mix of the two, nor a table half rewritten (ARC-012)."""
    month_days: dict[int, tuple[int, ...]]
    year_starts: tuple[int, ...]               # days before Baishakh 1 of each year, from Baishakh 1 of MIN_YEAR
    year_start: dict[int, int]
    month_starts: dict[int, tuple[int, ...]]   # days before each month within its year
    total_days: int
    anchor_ordinal: int                        # the ordinal of ANCHOR_BS, the official date tied to ANCHOR_AD


def _calendar(table: dict[int, tuple[int, ...]]) -> _Calendar:
    """The calendar for a checked table; BsRangeError (before anything changes) when the anchor is not in it."""
    month_days = dict(table)
    year_starts = (0, *accumulate(sum(month_days[y]) for y in _YEARS))
    year_start = dict(zip(_YEARS, year_starts))
    month_starts = {y: (0, *accumulate(month_days[y])) for y in _YEARS}
    partial = _Calendar(month_days, year_starts, year_start, month_starts, year_starts[-1], 0)
    return _Calendar(month_days, year_starts, year_start, month_starts, year_starts[-1],
                     _ordinal(BsDate(*ANCHOR_BS), partial))


def _year_months(year: int, cal: _Calendar) -> tuple[int, ...]:
    months = cal.month_days.get(year)
    if months is None:
        raise BsRangeError(f'BS year {year} is outside the supported range {MIN_YEAR}-{MAX_YEAR}')
    return months


def _month_length(year: int, month: int, cal: _Calendar) -> int:
    months = _year_months(year, cal)
    if not isinstance(month, int) or month < 1 or month > 12:
        raise BsRangeError(f'BS month {month} out of range 1-12')
    return months[month - 1]


def _is_valid(bs: BsDate, cal: _Calendar) -> bool:
    try:
        return isinstance(bs.day, int) and 1 <= bs.day <= _month_length(bs.year, bs.month, cal)
    except BsRangeError:
        return False


def _ordinal(bs: BsDate, cal: _Calendar) -> int:
    """Days from Baishakh 1 of MIN_YEAR to the given BS date."""
    if not _is_valid(bs, cal):
        raise BsRangeError(f'Invalid BS date {format_bs(bs)}')
    return cal.year_start[bs.year] + cal.month_starts[bs.year][bs.month - 1] + bs.day - 1


def _bs_to_ad(bs: BsDate, cal: _Calendar) -> date:
    return ANCHOR_AD + timedelta(days=_ordinal(bs, cal) - cal.anchor_ordinal)


def _ad_to_bs(d: date, cal: _Calendar) -> BsDate:
    n = (d - ANCHOR_AD).days + cal.anchor_ordinal
    if n < 0:
        raise BsRangeError(f'AD date {d.isoformat()} is before supported BS range')
    if n >= cal.total_days:
        raise BsRangeError(f'AD date {d.isoformat()} is after supported BS range')
    i = bisect_right(cal.year_starts, n) - 1
    year = _YEARS[i]
    n -= cal.year_starts[i]
    starts = cal.month_starts[year]
    month = bisect_right(starts, n)
    return BsDate(year, month, n - starts[month - 1] + 1)


_CAL = _calendar(BS_MONTH_DAYS)


def days_in_bs_month(year: int, month: int) -> int:
    return _month_length(year, month, _CAL)


def days_in_bs_year(year: int) -> int:
    return sum(_year_months(year, _CAL))


def is_valid_bs_date(bs: BsDate) -> bool:
    return _is_valid(bs, _CAL)


def shipped_month_days() -> dict[int, tuple[int, ...]]:
    """The month lengths shipped with this release (data.py), whatever table is in use."""
    return dict(_SHIPPED)


def check_month_days(table: dict[int, tuple[int, ...] | list[int]]) -> dict[int, tuple[int, ...]]:
    """A month-length table in the engine's form, or BsRangeError: the years Empora ships, 12 months of 29 to 32 days
    each, 365 or 366 days a year."""
    new = {int(y): tuple(int(d) for d in months) for y, months in table.items()}
    if sorted(new) != _YEARS:
        raise BsRangeError(f'a calendar table must cover BS {MIN_YEAR}-{MAX_YEAR}, the years Empora ships')
    for y, months in new.items():
        if len(months) != 12 or not all(29 <= d <= 32 for d in months) or sum(months) not in (365, 366):
            raise BsRangeError(f'BS {y}: 12 months of 29 to 32 days, 365 or 366 days in all (got {list(months)})')
    return new


def use_month_days(table: dict[int, tuple[int, ...] | list[int]]) -> None:
    """
    Use these month lengths from now on in this process: a calendar correction approved in the application
    (hajiri/core/bs_months.py loads them from the bs_calendar_month table). See check_month_days for what a table must
    be. The anchor (ANCHOR_BS = ANCHOR_AD, an official date) stays where it is, so a corrected month moves the AD dates
    after it, or before it when it precedes the anchor.

    Threads of this process may be converting dates meanwhile: the whole new calendar is built (and checked) first and
    then swapped in with one assignment (see _Calendar). BS_MONTH_DAYS, which other modules hold, is then updated in
    place; its years never change, so it is never without one.
    """
    global _CAL
    cal = _calendar(check_month_days(table))
    _CAL = cal
    BS_MONTH_DAYS.update(cal.month_days)
# [0-9] and fullmatch, as in the JS /^(\d{4})-(\d{2})-(\d{2})$/: Python's \d also matches other scripts' digits
# and its $ also matches before a trailing newline.
_ISO = re.compile(r'([0-9]{4})-([0-9]{2})-([0-9]{2})')


def parse_iso_date(ad: str) -> date:
    m = _ISO.fullmatch(ad)
    if not m:
        raise BsRangeError(f'AD date must be YYYY-MM-DD, got {ad}')
    try:
        return date(int(m[1]), int(m[2]), int(m[3]))
    except ValueError:
        raise BsRangeError(f'Invalid AD date {ad}') from None


def _as_date(ad: str | date) -> date:
    if isinstance(ad, str):
        return parse_iso_date(ad)
    # A datetime is read by its own calendar date, like the TS version reads a Date as a UTC calendar date.
    return ad.date() if isinstance(ad, datetime) else ad


def bs_to_ad(bs: BsDate) -> str:
    """BS -> AD as 'YYYY-MM-DD'."""
    return _bs_to_ad(bs, _CAL).isoformat()


def ad_to_bs(ad: str | date) -> BsDate:
    """AD ('YYYY-MM-DD', date or datetime) -> BS."""
    return _ad_to_bs(_as_date(ad), _CAL)


def add_bs_days(bs: BsDate, days: int) -> BsDate:
    cal = _CAL
    return _ad_to_bs(_bs_to_ad(bs, cal) + timedelta(days=days), cal)


def bs_month_bounds(year: int, month: int) -> dict[str, str | int]:
    """First and last AD dates of a BS month, plus its length. Used for payroll periods and accrual jobs."""
    cal = _CAL
    days = _month_length(year, month, cal)
    return {'startAd': _bs_to_ad(BsDate(year, month, 1), cal).isoformat(),
            'endAd': _bs_to_ad(BsDate(year, month, days), cal).isoformat(), 'days': days}


@dataclass(frozen=True, slots=True)
class FiscalYear:
    start_year: int
    label: str
    start_ad: str
    end_ad: str
    # True when the following BS year is not in the table yet: end_ad is then start_ad + 364 days (verify each Chaitra).
    approximate: bool


def fiscal_year_of(bs: BsDate) -> FiscalYear:
    """Fiscal year containing a BS date, e.g. Bhadra 2083 -> FY 2083/84."""
    return fiscal_year(bs.year if bs.month >= FISCAL_YEAR_START_MONTH else bs.year - 1)


def fiscal_year(start_year: int) -> FiscalYear:
    end_year = start_year + 1
    end_month = FISCAL_YEAR_START_MONTH - 1
    cal = _CAL
    start_ad = _bs_to_ad(BsDate(start_year, FISCAL_YEAR_START_MONTH, 1), cal).isoformat()
    known = end_year in cal.month_days
    end_ad = (_bs_to_ad(BsDate(end_year, end_month, _month_length(end_year, end_month, cal)), cal).isoformat() if known
              else (parse_iso_date(start_ad) + timedelta(days=364)).isoformat())
    return FiscalYear(start_year, f'{start_year}/{str(end_year)[-2:]}', start_ad, end_ad, not known)


def weekday_of(ad: str | date) -> int:
    """0 = Sunday ... 6 = Saturday (the JS convention the schema stores), for an AD date."""
    return (_as_date(ad).weekday() + 1) % 7


_DEVANAGARI = str.maketrans('0123456789', '०१२३४५६७८९')


def to_devanagari_numerals(s: str) -> str:
    return s.translate(_DEVANAGARI)


def format_bs(bs: BsDate, numerals: str = 'latin', separator: str = '-') -> str:
    s = f'{bs.year}{separator}{bs.month:02d}{separator}{bs.day:02d}'
    return to_devanagari_numerals(s) if numerals == 'devanagari' else s


def parse_bs(s: str) -> BsDate:
    m = _ISO.fullmatch(s)
    if not m:
        raise BsRangeError(f'BS date must be YYYY-MM-DD, got {s}')
    bs = BsDate(int(m[1]), int(m[2]), int(m[3]))
    if not is_valid_bs_date(bs):
        raise BsRangeError(f'Invalid BS date {s}')
    return bs


def all_supported_days() -> Iterator[tuple[BsDate, str]]:
    """Every supported day as (bs, ad), for seeding the bs_calendar table."""
    cal = _CAL
    d = _bs_to_ad(BsDate(MIN_YEAR, 1, 1), cal)
    for year in range(MIN_YEAR, MAX_YEAR + 1):
        for month, n in enumerate(cal.month_days[year], start=1):
            for day in range(1, n + 1):
                yield BsDate(year, month, day), d.isoformat()
                d += timedelta(days=1)
