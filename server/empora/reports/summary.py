"""
Summaries in the report builder (RP-5): RigoHR's Employee Count. A definition with a `summary` counts its rows, after
the same scope and filters a run applies, by one or two columns ("Count people by Branch, then by Level"), optionally
split into columns by a third ("Split columns by Gender"), with a subtotal row per first-level group and a grand total.
The measure is a count, or the sum or average of a number column. The result is a Table, so the screen, the CSV and
saved reports use it as they use any other.
"""
from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Callable

from empora.core.bsdate import bs_iso
from empora.core.errors import BadRequestError
from empora.db.models import Employee, EmployeeAssignment

from .adhoc import Group, grouped
from .csv import Column, Table

#: A pivot makes one column per value: at most this many.
MAX_PIVOT = 20
NOT_RECORDED = 'Not recorded'
TOTAL = 'Total'

#: Code columns shown by their words.
WORDS = {
    'gender': dict(Employee.Gender.choices),
    'employee_status': dict(Employee.Status.choices),
    'employment_type': dict(EmployeeAssignment.EmploymentType.choices),
    'marital_status': {**dict(Employee.MaritalStatus.choices), 'married': 'Married'},
}


def _label(column: Column, v: Any) -> str:
    """A group's value as the table shows it: words for codes, Yes/No, a BS date, a number without trailing zeros."""
    if v is None or v == '':
        return NOT_RECORDED
    if isinstance(v, bool):
        return 'Yes' if v else 'No'
    if isinstance(v, date):
        return bs_iso(v.isoformat()) or v.isoformat()
    if isinstance(v, Decimal):
        v = v.normalize()
        return f'{v:f}'
    return str(WORDS.get(column.key, {}).get(v, v))


def _order(v: Any) -> tuple:
    """Groups in the order of their values, the ones with none last."""
    if v is None or v == '':
        return (1, '')
    return (0, v.lower() if isinstance(v, str) else v)


class _Cell:
    """What a cell adds up: rows counted, and the sum and count of the measured values."""
    __slots__ = ('n', 'total', 'measured')

    def __init__(self):
        self.n, self.total, self.measured = 0, Decimal(0), 0

    def add(self, g: Group) -> None:
        self.n += g.n
        if g.total is not None:
            self.total += Decimal(g.total)
        self.measured += g.measured

    def value(self, measure: str):
        if measure == 'count':
            return self.n
        if measure == 'sum':
            return _number(self.total) if self.measured else None
        return _number(self.total / self.measured) if self.measured else None


def _number(d: Decimal):
    q = d.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    return int(q) if q == q.to_integral_value() else float(q)


def summarise(d: dict, company_id: str, today: str, filename: str = 'summary',
              allowed: Callable[[str], bool] = lambda module: True) -> Table:
    s = d['summary']
    rows, pivot, measure, of = list(dict.fromkeys(s['rows'])), s.get('pivot'), s.get('measure') or 'count', s.get('of')
    if pivot in rows:
        raise BadRequestError('split the columns by a column you are not already counting by')
    if measure == 'count':
        of = None
    elif not of:
        raise BadRequestError('choose the number column to add up or average')
    keys = rows + ([pivot] if pivot else [])
    columns, groups = grouped(d, company_id, today, keys, of, allowed)
    by = {c.key: c for c in columns}
    # The pivot's values, in order; a column per value, then the total.
    pivots: list[Any] = []
    if pivot:
        pivots = sorted({g.values[-1] if g.values[-1] != '' else None for g in groups}, key=_order)
        if len(pivots) > MAX_PIVOT:
            raise BadRequestError(f'{by[pivot].header} has {len(pivots)} values: choose a column with fewer values '
                                  f'(at most {MAX_PIVOT}) to split the columns by')
    measured = {'count': 'Count', 'sum': f'Sum of {by[of].header.lower()}' if of else '',
                'avg': f'Average {by[of].header.lower()}' if of else ''}[measure]
    pcols = [Column(f'p{i}', _label(by[pivot], v), 'number') for i, v in enumerate(pivots)]
    out_cols = [Column(k, by[k].header, 'text') for k in rows] + pcols + [Column('total', TOTAL if pivot else measured, 'number')]

    def cells(selected: list[Group]) -> dict:
        per = {i: _Cell() for i in range(len(pivots))}
        whole = _Cell()
        for g in selected:
            whole.add(g)
            if pivot:
                v = g.values[-1] if g.values[-1] != '' else None
                per[pivots.index(v)].add(g)
        return {**{f'p{i}': c.value(measure) for i, c in per.items()}, 'total': whole.value(measure)}

    def norm(v):
        return None if v == '' else v

    out: list[dict] = []
    firsts = sorted({norm(g.values[0]) for g in groups}, key=_order)
    for first in firsts:
        in_first = [g for g in groups if norm(g.values[0]) == first]
        head = _label(by[rows[0]], first)
        if len(rows) == 1:
            out.append({rows[0]: head, **cells(in_first), 'rowKind': 'group'})
            continue
        for second in sorted({norm(g.values[1]) for g in in_first}, key=_order):
            out.append({rows[0]: head, rows[1]: _label(by[rows[1]], second),
                        **cells([g for g in in_first if norm(g.values[1]) == second]), 'rowKind': 'group'})
        out.append({rows[0]: head, rows[1]: TOTAL, **cells(in_first), 'rowKind': 'subtotal'})
    out.append({rows[0]: TOTAL, **({rows[1]: ''} if len(rows) > 1 else {}), **cells(groups), 'rowKind': 'total'})
    counted = sum(g.n for g in groups)
    return Table(out_cols, out, filename, extra={
        'summary': {'rows': [by[k].header for k in rows], 'pivot': by[pivot].header if pivot else None, 'measure': measured},
        'counted': counted, 'total': len(out), 'limited': False})
