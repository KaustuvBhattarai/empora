"""Defined pay matrix (docs/rigo-parity/08-payroll-setup.md PS-25; Rigo: Defined Pay Matrix, Defined Pay Matrix Changes).

A head's amount for each level and grade, kept in versions: a version is the whole grid from a date, and the version in
force on a day is the latest one from that day or before. An employee whose salary assignment takes a head from the
matrix (matrix_codes) is paid the cell for their level and grade (the employee record's Level and Grade) in the version
in force on the period's last day; a missing cell stops the calculation with the people and cells to fill in.

Arrears (PP-21) work out a locked month again with the matrix too: the heads the salary in force now takes from the
matrix are the cells of the version in force on that month's last day, for the level the month's payslip was paid
under (its saved placement; else the employee's level now) and the employee's grade (a grade is not dated).

API: GET /payroll/pay-matrix (every version, newest first, optionally of one head); PUT /payroll/pay-matrix (a version:
head, date and cells, replacing a version of the same date); DELETE /payroll/pay-matrix?componentCode=&validFrom= (a
version no locked pay used).
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date

from django.db import transaction
from django.db.models import Max
from rest_framework import serializers

from engines.payroll.numeric import D, to_fixed

from empora.core.audit import audit
from empora.core.auth import AuthUser, company_id_of
from empora.core.errors import BadRequestError, ConflictError, NotFoundError
from empora.core.validation import IsoDateField, plain, validate
from empora.db.models import PayMatrixCell, PayrollRun, SalaryComponent

from .serializers import CODE_RE, text


class CellIn(serializers.Serializer):
    level = text(min=1, max=40, trim=True)
    grade = text(min=1, max=40, trim=True)
    amount = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=D(0), coerce_to_string=True)


class VersionIn(serializers.Serializer):
    componentCode = text(regex=CODE_RE)
    validFrom = IsoDateField()
    cells = CellIn(many=True, allow_empty=False, max_length=2000)


class MatrixQueryIn(serializers.Serializer):
    componentCode = text(regex=CODE_RE, required=False)


class VersionRefIn(serializers.Serializer):
    componentCode = text(regex=CODE_RE)
    validFrom = IsoDateField()


def _require(user: AuthUser) -> str:
    from .services import require_payroll
    require_payroll(user)
    return company_id_of(user)


def _sort_key(v: str):
    """Levels and grades in natural order: numbers by value, then text."""
    return (0, float(v), v) if v.replace('.', '', 1).isdigit() else (1, 0.0, v)


def matrix(user: AuthUser, query: dict) -> dict:
    cid = _require(user)
    q = plain(validate(MatrixQueryIn, query))
    qs = PayMatrixCell.objects.for_company(cid)
    if q.get('componentCode'):
        qs = qs.filter(component_code=q['componentCode'])
    groups: dict[tuple[str, date], list[dict]] = defaultdict(list)
    for c in qs.values('component_code', 'valid_from', 'level', 'grade', 'amount'):
        groups[(c['component_code'], c['valid_from'])].append(c)
    today = date.today()
    in_force = {}
    for (code, vf) in groups:
        if vf <= today and (code not in in_force or vf > in_force[code]):
            in_force[code] = vf
    versions = []
    for (code, vf), cells in sorted(groups.items(), key=lambda kv: (kv[0][0], kv[0][1]), reverse=True):
        versions.append({'componentCode': code, 'validFrom': vf.isoformat(), 'inForce': in_force.get(code) == vf,
                         'upcoming': vf > today,
                         'levels': sorted({c['level'] for c in cells}, key=_sort_key),
                         'grades': sorted({c['grade'] for c in cells}, key=_sort_key),
                         'cells': [{'level': c['level'], 'grade': c['grade'], 'amount': to_fixed(D(c['amount']), 2)} for c in cells]})
    heads = list(SalaryComponent.objects.for_company(cid).filter(type=SalaryComponent.Type.EARNING, active=True, formula__isnull=True,
                                                                  statutory=False).order_by('sort_order', 'code')
                 .values('code', 'name_en'))
    return {'versions': versions, 'heads': heads}


@transaction.atomic
def put_version(user: AuthUser, body: dict) -> dict:
    cid = _require(user)
    b = plain(validate(VersionIn, body))
    code, vf = b['componentCode'], date.fromisoformat(b['validFrom'])
    head = SalaryComponent.objects.for_company(cid).filter(code=code).values('type', 'formula', 'statutory').first()
    if not head:
        raise NotFoundError('component not found')
    if head['type'] != SalaryComponent.Type.EARNING or head['formula'] or head['statutory']:
        raise BadRequestError('only earnings paid by an amount can come from the pay matrix')
    keys = [(c['level'], c['grade']) for c in b['cells']]
    if len(set(keys)) != len(keys):
        raise BadRequestError('each level and grade once')
    _refuse_locked(cid, code, vf, 'change')
    here = PayMatrixCell.objects.for_company(cid).filter(component_code=code, valid_from=vf)
    before = list(here.values('level', 'grade', 'amount'))
    here.delete()
    PayMatrixCell.objects.bulk_create([PayMatrixCell(company_id=cid, component_code=code, valid_from=vf, level=c['level'],
                                                     grade=c['grade'], amount=c['amount'], created_by_id=user.id)
                                       for c in b['cells']])
    audit('update', 'pay_matrix', actor_id=user.id, row_id=f'{code}:{vf.isoformat()}',
          before={'cells': [{**x, 'amount': str(x['amount'])} for x in before]} if before else None,
          after={'cells': b['cells']})
    return {'ok': True, 'componentCode': code, 'validFrom': vf.isoformat(), 'cells': len(b['cells'])}


@transaction.atomic
def delete_version(user: AuthUser, query: dict) -> dict:
    cid = _require(user)
    q = plain(validate(VersionRefIn, query))
    vf = date.fromisoformat(q['validFrom'])
    here = PayMatrixCell.objects.for_company(cid).filter(component_code=q['componentCode'], valid_from=vf)
    if not here.exists():
        raise NotFoundError('pay matrix version not found')
    _refuse_locked(cid, q['componentCode'], vf, 'delete')
    n = here.count()
    here.delete()
    audit('delete', 'pay_matrix', actor_id=user.id, row_id=f"{q['componentCode']}:{q['validFrom']}", after={'cells': n})
    return {'ok': True}


def _refuse_locked(cid: str, code: str, vf: date, what: str) -> None:
    """A version that locked pay may already have used cannot change: pay from a later date in a new version."""
    last = (PayrollRun.objects.for_company(cid).filter(locked_at__isnull=False).aggregate(m=Max('period__end_ad'))['m'])
    if last and vf <= last:
        raise ConflictError(f'pay up to {last.isoformat()} is locked, so a version from {vf.isoformat()} cannot {what}; '
                            'add a version from a later date')


# ---------------------------------------------------------------- runs

def amounts_for(cid: str, wanted: dict[str, tuple[list[str], str | None, str | None, str]], on: date) -> tuple[dict, list[str]]:
    """{employee id: {code: amount}} for the heads each person takes from the matrix, and the problems (a head with no
    version in force, or no cell for the person's level and grade). `wanted`: {employee id: (codes, level, grade, code)}."""
    codes = {c for cs, _, _, _ in wanted.values() for c in cs}
    if not codes:
        return {}, []
    qs = PayMatrixCell.objects.for_company(cid).filter(component_code__in=codes, valid_from__lte=on)
    latest = dict(qs.values('component_code').annotate(m=Max('valid_from')).values_list('component_code', 'm'))
    cells = {(c['component_code'], c['level'], c['grade']): D(c['amount'])
             for c in qs.filter(valid_from__in=set(latest.values())).values('component_code', 'valid_from', 'level', 'grade', 'amount')
             if latest.get(c['component_code']) == c['valid_from']}
    out: dict[str, dict[str, str]] = {}
    problems: list[str] = []
    for eid, (cs, level, grade, who) in wanted.items():
        for code in cs:
            if code not in latest:
                problems.append(f'{code} has no pay matrix version from {on.isoformat()} or before')
                continue
            amt = cells.get((code, level or '', grade or ''))
            if amt is None:
                problems.append(f"{who}: no {code} cell for level {level or '(none)'}, grade {grade or '(none)'}")
                continue
            out.setdefault(eid, {})[code] = to_fixed(amt, 2)
    return out, problems


def month_cells(cid: str, employee_id: str, codes, end_ad, paid_level: str | None) -> tuple[dict[str, str], list[str]]:
    """The matrix amounts of one person's heads for a past month (arrears): the version in force on the month's last
    day, the level the month was paid under (else the person's level now) and the person's grade. ({code: amount},
    problems)."""
    from empora.db.models import Employee
    codes = sorted(set(codes or []))
    if not codes:
        return {}, []
    level, grade, who = (Employee.objects.for_company(cid).filter(pk=employee_id).values_list('job_level', 'grade', 'emp_code')
                         .first() or (None, None, ''))
    on = end_ad if isinstance(end_ad, date) else date.fromisoformat(str(end_ad))
    found, problems = amounts_for(cid, {str(employee_id): (codes, paid_level or level, grade, who)}, on)
    return found.get(str(employee_id), {}), problems
