"""Project pay distribution (docs/rigo-parity/09-payroll-reports.md PR-26; Rigo: Project Pay Distribution, an NGO feature
with no data at Hulas).

The projects are the company's projects (Timesheets). Each employee's pay is allocated to projects by share (percent)
from a BS month until a later allocation replaces it; shares add up to at most 100, and the rest is Unallocated, as is
the pay of someone with no allocation. The report splits the gross pay of locked payslips in a range of BS months by
the allocation in force in each payslip's month, so each person's allocated amounts add up to their gross pay. Gross is
as the payslip shows it (the employer's SSF inside gross where the company shows it so, PS-12).

API: GET /payroll/project-allocations (with the active projects to choose from); PUT /payroll/project-allocations;
GET /payroll/reports/project-pay?from=YYYY-MM&to=YYYY-MM&view=summary|detail&format=json|csv.
"""
from __future__ import annotations

from decimal import Decimal

from django.db import transaction
from django.db.models import F
from rest_framework import serializers

from engines.payroll.numeric import D, paisa, to_fixed

from empora.core.audit import audit
from empora.core.auth import AuthUser, company_id_of
from empora.core.bsdate import bs_month_name
from empora.core.errors import BadRequestError, NotFoundError
from empora.core.scoping import as_uuid
from empora.core.validation import plain, validate
from empora.db.models import Employee, ProjectAllocation, TimeProject

from . import ssf_presentation
from .queries import locked_payslips
from .serializers import text

UNALLOCATED = 'Unallocated'
MONTH_RE = r'^\d{4}-(0[1-9]|1[0-2])$'


class ShareIn(serializers.Serializer):
    projectId = serializers.UUIDField()
    share = serializers.DecimalField(max_digits=5, decimal_places=2, min_value=Decimal('0.01'), max_value=Decimal('100'),
                                     coerce_to_string=True)


class AllocationIn(serializers.Serializer):
    employeeId = serializers.UUIDField()
    bsYear = serializers.IntegerField(min_value=2000, max_value=2200)
    bsMonth = serializers.IntegerField(min_value=1, max_value=12)
    lines = ShareIn(many=True, max_length=20)


class AllocationQueryIn(serializers.Serializer):
    employeeId = serializers.UUIDField(required=False)


class ReportQueryIn(serializers.Serializer):
    to = text(regex=MONTH_RE, regex_message='Use YYYY-MM (BS)')
    view = serializers.ChoiceField(('summary', 'detail'), default='summary')
    format = serializers.ChoiceField(('json', 'csv'), default='json')

    def get_fields(self):
        # 'from' is a Python keyword, so it is added here.
        fields = super().get_fields()
        fields['from'] = text(regex=MONTH_RE, regex_message='Use YYYY-MM (BS)')
        return fields


def _require(user: AuthUser) -> str:
    from .services import require_payroll
    require_payroll(user)
    return company_id_of(user)


def _key(y: int, m: int) -> int:
    return y * 12 + m - 1


# ---------------------------------------------------------------- allocations

def _sets(cid: str, employee_ids=None) -> dict[str, list[dict]]:
    """{employee id: [{'from': (y, m), 'lines': [{projectId, code, name, share}]}, oldest first]}."""
    qs = ProjectAllocation.objects.for_company(cid)
    if employee_ids is not None:
        qs = qs.filter(employee_id__in=[as_uuid(e) for e in employee_ids])
    out: dict[str, dict[tuple[int, int], list[dict]]] = {}
    for r in (qs.order_by('employee_id', 'from_bs_year', 'from_bs_month', 'project__code')
              .values('employee_id', 'from_bs_year', 'from_bs_month', 'project_id', 'share', 'project__code', 'project__name')):
        lines = out.setdefault(str(r['employee_id']), {}).setdefault((r['from_bs_year'], r['from_bs_month']), [])
        if r['project_id'] is not None:
            lines.append({'projectId': str(r['project_id']), 'code': r['project__code'], 'name': r['project__name'],
                          'share': D(r['share'])})
    return {e: [{'from': k, 'lines': v} for k, v in sorted(m.items())] for e, m in out.items()}


def in_force(sets: list[dict], y: int, m: int) -> list[dict]:
    """The allocation in force in a BS month: the latest set from that month or before (none: unallocated)."""
    found: list[dict] = []
    for s in sets:
        if _key(*s['from']) <= _key(y, m):
            found = s['lines']
    return found


def allocations(user: AuthUser, query: dict) -> dict:
    cid = _require(user)
    q = plain(validate(AllocationQueryIn, query))
    sets = _sets(cid, [q['employeeId']] if q.get('employeeId') else None)
    emps = {str(e['id']): e for e in Employee.objects.for_company(cid).filter(pk__in=[as_uuid(i) for i in sets])
            .values('id', 'emp_code', 'name_en')}
    rows = []
    for eid, ss in sets.items():
        e = emps.get(eid) or {}
        for s in ss:
            total = sum((ln['share'] for ln in s['lines']), D(0))
            rows.append({'employeeId': eid, 'empCode': e.get('emp_code'), 'name': e.get('name_en'), 'bsYear': s['from'][0],
                         'bsMonth': s['from'][1], 'from': bs_month_name(*s['from']),
                         'lines': [{**ln, 'share': to_fixed(ln['share'], 2)} for ln in s['lines']],
                         'allocated': to_fixed(total, 2), 'unallocated': to_fixed(D(100) - total, 2)})
    rows.sort(key=lambda r: (r['empCode'] or '', -_key(r['bsYear'], r['bsMonth'])))
    projects = [{'id': str(p['id']), 'code': p['code'], 'name': p['name']}
                for p in TimeProject.objects.for_company(cid).filter(status='active').order_by('code').values('id', 'code', 'name')]
    return {'allocations': rows, 'projects': projects}


@transaction.atomic
def set_allocation(user: AuthUser, body: dict) -> dict:
    """PUT: the employee's allocation from a BS month, replacing any set from that same month. No lines: unallocated
    from that month on."""
    cid = _require(user)
    b = plain(validate(AllocationIn, body))
    if not Employee.objects.for_company(cid).filter(pk=as_uuid(b['employeeId'])).exists():
        raise NotFoundError('employee not found')
    ids = [ln['projectId'] for ln in b['lines']]
    if len(set(ids)) != len(ids):
        raise BadRequestError('each project once')
    found = TimeProject.objects.for_company(cid).filter(pk__in=[as_uuid(i) for i in ids], status='active').count()
    if found != len(ids):
        raise BadRequestError('one or more projects are not active projects of this company')
    total = sum((D(ln['share']) for ln in b['lines']), D(0))
    if total > 100:
        raise BadRequestError(f'shares add up to {to_fixed(total, 2)}%; at most 100%')
    here = ProjectAllocation.objects.for_company(cid).filter(employee_id=as_uuid(b['employeeId']), from_bs_year=b['bsYear'],
                                                            from_bs_month=b['bsMonth'])
    before = [{'projectId': str(x['project_id']) if x['project_id'] else None, 'share': str(x['share'])}
              for x in here.values('project_id', 'share')]
    here.delete()
    # An empty set is kept as one row with no project, so "unallocated from this month" replaces an earlier set.
    rows = [ProjectAllocation(company_id=cid, employee_id=b['employeeId'], from_bs_year=b['bsYear'], from_bs_month=b['bsMonth'],
                              project_id=ln['projectId'], share=ln['share']) for ln in b['lines']] or [
        ProjectAllocation(company_id=cid, employee_id=b['employeeId'], from_bs_year=b['bsYear'], from_bs_month=b['bsMonth'],
                          project_id=None, share=0)]
    ProjectAllocation.objects.bulk_create(rows)
    audit('update', 'project_allocation', actor_id=user.id, row_id=str(b['employeeId']), before={'lines': before},
          after={'bsYear': b['bsYear'], 'bsMonth': b['bsMonth'], 'lines': b['lines']})
    return {'ok': True, 'allocated': to_fixed(total, 2)}


# ---------------------------------------------------------------- report

def split(gross: Decimal, lines: list[dict]) -> list[tuple[str, str, Decimal, Decimal]]:
    """[(project code, name, share, amount)]: gross by share to the paisa. With 100% allocated the last project takes the
    rounding; otherwise the rest is Unallocated. The amounts always add up to gross."""
    out: list[tuple[str, str, Decimal, Decimal]] = []
    left = gross
    total_share = sum((ln['share'] for ln in lines), D(0))
    for i, ln in enumerate(lines):
        last = i == len(lines) - 1 and total_share == 100
        amt = left if last else paisa(gross * ln['share'] / D(100))
        out.append((ln['code'], ln['name'], ln['share'], amt))
        left = left - amt
    if left != 0 or not lines:
        out.append(('', UNALLOCATED, D(100) - total_share, left))
    return out


SUMMARY_COLUMNS = [{'key': 'project', 'header': 'Project'}, {'key': 'code', 'header': 'Code'},
                   {'key': 'employees', 'header': 'Employees'}, {'key': 'amount', 'header': 'Amount'}]
DETAIL_COLUMNS = [{'key': k, 'header': h} for k, h in (
    ('project', 'Project'), ('code', 'Code'), ('empCode', 'Employee code'), ('name', 'Name'), ('month', 'Month'),
    ('gross', 'Gross'), ('share', 'Share %'), ('amount', 'Amount'))]


def _month(v: str) -> tuple[int, int]:
    y, m = v.split('-')
    return int(y), int(m)


def report(user: AuthUser, query: dict) -> dict:
    cid = _require(user)
    q = plain(validate(ReportQueryIn, query))
    (fy, fm), (ty, tm) = _month(q['from']), _month(q['to'])
    if _key(fy, fm) > _key(ty, tm):
        raise BadRequestError('from is after to')
    slips = list(locked_payslips().filter(run__company_id=cid)
                 .annotate(k=F('run__period__bs_year') * 12 + F('run__period__bs_month') - 1)
                 .filter(k__gte=_key(fy, fm), k__lte=_key(ty, tm))
                 .order_by('employee__emp_code', 'run__period__bs_year', 'run__period__bs_month', 'run__locked_at')
                 .values('id', 'employee_id', 'gross', 'total_deductions', 'employer_statutory', emp_code=F('employee__emp_code'),
                         name=F('employee__name_en'), bs_year=F('run__period__bs_year'), bs_month=F('run__period__bs_month')))
    slips = ssf_presentation.present_rows(cid, slips)
    sets = _sets(cid, {str(s['employee_id']) for s in slips})
    detail: list[dict] = []
    by_project: dict[tuple[str, str], dict] = {}
    for s in slips:
        gross = D(s['gross'])
        for code, name, share, amt in split(gross, in_force(sets.get(str(s['employee_id']), []), s['bs_year'], s['bs_month'])):
            detail.append({'project': name, 'code': code, 'empCode': s['emp_code'], 'name': s['name'],
                           'month': bs_month_name(s['bs_year'], s['bs_month']), 'gross': to_fixed(gross, 2),
                           'share': to_fixed(share, 2), 'amount': to_fixed(amt, 2)})
            p = by_project.setdefault((code, name), {'project': name, 'code': code, 'people': set(), 'amount': D(0)})
            p['people'].add(str(s['employee_id']))
            p['amount'] = p['amount'] + amt
    summary = [{'project': p['project'], 'code': p['code'], 'employees': len(p['people']), 'amount': to_fixed(p['amount'], 2)}
               for p in sorted(by_project.values(), key=lambda p: (p['code'] == '', p['code']))]
    unallocated = sorted({(d['empCode'], d['name']) for d in detail if d['project'] == UNALLOCATED})
    view = q['view']
    if q['format'] == 'csv':
        audit('export', 'project_pay', actor_id=user.id, after={'from': q['from'], 'to': q['to'], 'view': view})
    return {'format': q['format'], 'filename': f"project-pay-{view}-{q['from']}-{q['to']}",
            'columns': SUMMARY_COLUMNS if view == 'summary' else DETAIL_COLUMNS,
            'rows': summary if view == 'summary' else detail,
            'total': to_fixed(sum((D(r['amount']) for r in summary), D(0)), 2),
            'unallocated': [{'empCode': c, 'name': n} for c, n in unallocated],
            'from': bs_month_name(fy, fm), 'to': bs_month_name(ty, tm)}
