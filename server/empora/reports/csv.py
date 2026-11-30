"""
CSV for Excel (port of apps/api/src/modules/reports/csv.ts and sendTable in reports/routes.ts), written by Python's csv
module through empora.web.csv. Every module's CSV export goes through csv_cell, which neutralises spreadsheet formulas.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Iterable

from django.http import HttpResponse

from empora.core.bsdate import bs_iso
from empora.core.numbers import to_fixed
from empora.core.clock import NPT
from empora.web import csv as web_csv


@dataclass(frozen=True)
class Column:
    key: str
    header: str
    type: str | None = None  # 'text' | 'number' | 'date' | 'bool'; dates are shown in Bikram Sambat

    def to_dict(self) -> dict:
        d = {'key': self.key, 'header': self.header}
        if self.type:
            d['type'] = self.type
        return d


def cols(*specs) -> list[Column]:
    """cols(('emp_code', 'Emp code'), ('join_date', 'Join date', 'date'))."""
    return [s if isinstance(s, Column) else Column(*s) for s in specs]


@dataclass
class Table:
    """A report's result: columns and rows for the screen, or CSV."""
    columns: list[Column]
    rows: list[dict]
    filename: str = 'report'
    extra: dict = field(default_factory=dict)
    day: date | str | None = None   # the day of a one-day report (the daily register): its CSV writes it on each row

    def to_dict(self) -> dict:
        return {'columns': [c.to_dict() for c in self.columns], 'rows': self.rows, **self.extra}


def _text(v: Any) -> Any:
    """A report value as CSV text: booleans true/false, instants ISO UTC with milliseconds, whole floats without .0,
    JSON values compact (what the TS export wrote). None stays None (an empty cell)."""
    if v is None or isinstance(v, str):
        return v
    if isinstance(v, bool):
        return 'true' if v else 'false'
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    if isinstance(v, (dict, list)):
        return json.dumps(v, ensure_ascii=False, separators=(',', ':'), default=str)
    if isinstance(v, (datetime, date)):
        return v                       # empora.web.csv writes dates ISO and instants in UTC with milliseconds
    return str(v)


def csv_cell(v: Any) -> str:
    """One RFC 4180 cell (the csv module). A text cell starting with = + - @ tab or CR would be evaluated by Excel, so
    it gets a leading apostrophe; plain numbers (including negatives) are left alone."""
    return web_csv.csv_cell(_text(v))


def to_csv(columns: Iterable[Column | dict], rows: Iterable[dict]) -> str:
    """CSV with a UTF-8 BOM so Excel opens Devanagari correctly, CRLF line ends."""
    cs = [c.to_dict() if isinstance(c, Column) else c for c in columns]
    return web_csv.to_csv(cs, ({c['key']: _text(r.get(c['key'])) for c in cs} for r in rows))


def csv_response(filename: str, columns, rows) -> HttpResponse:
    res = HttpResponse(to_csv(columns, rows), content_type='text/csv; charset=utf-8')
    res['Content-Disposition'] = f'attachment; filename="{filename}.csv"'
    return res


def send_report(fmt: str | None, filename: str, columns, rows):
    """CSV download when fmt == 'csv', else a Table for the page."""
    if fmt == 'csv':
        return csv_response(filename, columns, rows)
    return Table(cols(*columns), list(rows), filename)


def _ad_day(v: Any) -> str | None:
    """The AD day of a date, an instant (its Nepal day) or an ISO text, as 'YYYY-MM-DD'."""
    if not v:
        return None
    if isinstance(v, datetime):
        return v.astimezone(NPT).date().isoformat()
    if isinstance(v, date):
        return v.isoformat()
    return str(v)[:10]


def dual_dates(columns: Iterable[Column], rows: Iterable[dict], keys) -> tuple[list[Column], list[dict]]:
    """Each date column twice, as RigoHR shows them: '<label> (BS)' as a BS yyyy-mm-dd and '<label> (AD)' as ISO, both
    sorting correctly as text in Excel."""
    keys = set(keys)
    out_cols: list[Column] = []
    for c in columns:
        out_cols += ([Column(f'{c.key}__bs', f'{c.header} (BS)'), Column(f'{c.key}__ad', f'{c.header} (AD)')]
                     if c.key in keys else [c])
    out_rows = []
    for r in rows:
        x = dict(r)
        for k in keys:
            day = _ad_day(x.get(k))
            x[f'{k}__bs'], x[f'{k}__ad'] = (bs_iso(day) or '') if day else '', day or ''
        out_rows.append(x)
    return out_cols, out_rows


def table_csv(table: Table) -> tuple[list[Column], list[dict]]:
    """Columns and rows as the CSV shows them: each date column in BS and in AD, yes/no columns as Yes/No. Hidden row
    values (employee_id) are not columns, so they stay out of the file."""
    bool_keys = [c.key for c in table.columns if c.type == 'bool']
    rows = []
    for r in table.rows:
        x = dict(r)
        for k in bool_keys:
            x[k] = '' if x.get(k) is None else ('Yes' if x[k] else 'No')
        rows.append(x)
    return dual_dates(table.columns, rows, [c.key for c in table.columns if c.type == 'date'])


def table_response(table: Table) -> HttpResponse:
    """sendTable's CSV: dates in BS and AD, Yes/No, and a file name made safe."""
    name = re.sub(r'[^a-zA-Z0-9._-]', '_', table.filename)
    return csv_response(name, *table_csv(table))


def attendance_csv(table: Table) -> HttpResponse:
    """Attendance CSVs keep their values as stored and add the BS day next to each date: a `local_date` column, or the
    day of a one-day report (`table.day`). The inspector register already has its two date columns."""
    columns, rows = list(table.columns), table.rows
    if table.day and not any(c.key == 'local_date' for c in columns):
        columns = [Column('local_date', 'Date'), *columns]
        rows = [{**r, 'local_date': table.day} for r in rows]
    keys = [c.key for c in columns if c.key == 'local_date' or c.type == 'date']
    return csv_response(table.filename, *dual_dates(columns, rows, keys))


def send_table(fmt: str | None, table: Table):
    return table_response(table) if fmt == 'csv' else table


def npt_hhmm(d: datetime | None) -> str:
    """'HH:MM' in Nepal time for an instant, or ''."""
    if not d:
        return ''
    return d.astimezone(NPT).strftime('%H:%M')


def hours(minutes) -> str:
    """Minutes as hours with two decimals ('0.00' for none)."""
    if not minutes:
        return '0.00'
    return to_fixed(float(minutes) / 60, 2)


