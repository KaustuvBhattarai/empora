"""
Pay changes of a pay run's period, as Rigo's Salary Processing shows them in its first step, "Pay Change", with its
Approved and Pending tabs (docs/rigo-parity/07-payroll-processing.md, PP-1):

- Approved: salaries that start inside the period (a pay review, or the first salary of a new join) with each head
  before and after, new joins and separations.
- Pending: salaries and exits waiting for a second HR user (people.change_requests) and resignations not yet accepted,
  effective on or before the period's last day.

Pending events block calculation (pre-flight blocker `pay_changes_pending`; HR may override it with an audited reason,
as every blocker). Calculation keeps a digest of each person's salaries and accepted exit for the days paid; a salary or
exit that differs at lock is a "new blocking event" and the run cannot be locked until it is calculated again
(assert_unchanged), as Rigo's "New blocking events detected".

Every read goes through the run's company (for_company); the run itself was read the same way.
"""
from __future__ import annotations

import hashlib
import json
from datetime import date, timedelta

from django.db.backends.postgresql.psycopg_any import DateRange
from django.db.models import Q

from empora.core.errors import ConflictError
from empora.db.models import Employee, EmployeeAssignment, EmployeeExit, ProfileChangeRequest, SalaryAssignment

# Rigo's event names (Pay Changes: "Salary Change -> Pay Review"; New Join; Separation).
PAY_REVIEW = 'Pay review'
NEW_JOIN = 'New join'
EXIT_KIND = {'resignation': 'Resignation', 'termination': 'Termination', 'retirement': 'Retirement',
             'contract_end': 'Contract end', 'death': 'Death', 'other': 'Other', 'transfer': 'Transfer'}
# Change-request lines that describe the request rather than a pay head.
_NOT_HEADS = ('structure', 'from', 'wage', 'backdated')
REQUESTS_LINK = '/employees/requests'
EXITS_LINK = '/employees/exits'
CARRIES_SALARY = ('regular', 'final_settlement')


def separation(kind: str | None) -> str:
    return f"Separation – {EXIT_KIND.get(kind or '', (kind or 'other').replace('_', ' ').capitalize())}" if kind else 'Separation'


def _placements(company_id: str, ids: list[str], on: date) -> dict[str, tuple[str | None, str | None]]:
    rows = (EmployeeAssignment.objects.for_company(company_id).filter(employee_id__in=ids, valid__contains=on)
            .values_list('employee_id', 'branch__name_en', 'org_unit__name_en'))
    return {str(e): (b, d) for e, b, d in rows}


def _amount(v) -> str | None:
    return None if v is None else str(v)


def head_changes(before: dict | None, after: dict | None) -> list[dict]:
    """Each head whose amount differs, before and after (None where the head is absent)."""
    before, after = before or {}, after or {}
    out = []
    for code in sorted(set(before) | set(after)):
        b, a = _amount(before.get(code)), _amount(after.get(code))
        if b != a:
            out.append({'code': code, 'before': b, 'after': a})
    return out


def _change_line(summary: dict, field: str) -> str | None:
    for c in (summary or {}).get('changes') or []:
        if c.get('field') == field:
            return c.get('to')
    return None


def pay_events(company_id: str, run: dict, *, period: dict | None = None, emps: list[dict] | None = None) -> dict:
    """{'approved': [...], 'pending': [...]} for the people of the run, each row: employeeId, empCode, name, branch,
    department, event, effectiveDate (ISO), changes [{code, before, after}], status, link. Pre-flight passes the days
    paid and the run's people it has already read."""
    from .runs import active_employees, get_period, pay_period
    p = period or pay_period(company_id, run, get_period(company_id, run['period_id']))
    start, end = date.fromisoformat(p['start_ad']), date.fromisoformat(p['end_ad'])
    emps = active_employees(company_id, p, run) if emps is None else emps
    by_id = {e['id']: e for e in emps}
    ids = list(by_id)
    if not ids:
        return {'approved': [], 'pending': [], 'period': {'bsYear': p['bs_year'], 'bsMonth': p['bs_month']}}
    places = _placements(company_id, ids, end)

    def row(eid: str, event: str, effective, status: str, link: str | None, changes=(), **extra) -> dict:
        e = by_id[eid]
        branch, dept = places.get(eid, (None, None))
        return {'employeeId': eid, 'empCode': e['emp_code'], 'name': e['name_en'], 'branch': branch, 'department': dept,
                'event': event, 'effectiveDate': effective.isoformat() if isinstance(effective, date) else effective,
                'changes': list(changes), 'status': status, 'link': link, **extra}

    approved: list[dict] = []
    joined_with_salary: set[str] = set()
    starting = (SalaryAssignment.objects.for_company(company_id)
                .filter(employee_id__in=ids, valid__startswith__gte=start, valid__startswith__lte=end)
                .order_by('employee_id', 'valid__startswith').values_list('employee_id', 'valid', 'base_amounts'))
    for eid, valid, amounts in starting:
        eid = str(eid)
        prev = (SalaryAssignment.objects.for_company(company_id)
                .filter(employee_id=eid, valid__contains=valid.lower - timedelta(days=1)).values_list('base_amounts', flat=True).first())
        join = by_id[eid]['join_date']
        joiner = bool(join) and p['start_ad'] <= join <= p['end_ad'] and prev is None
        if joiner:
            joined_with_salary.add(eid)
        approved.append(row(eid, NEW_JOIN if joiner else PAY_REVIEW, valid.lower, 'approved', None, head_changes(prev, amounts)))
    for eid, e in by_id.items():
        if e['join_date'] and p['start_ad'] <= e['join_date'] <= p['end_ad'] and eid not in joined_with_salary:
            approved.append(row(eid, NEW_JOIN, e['join_date'], 'approved', None))
    leavers = [eid for eid, e in by_id.items() if e['exit_date'] and p['start_ad'] <= e['exit_date'] <= p['end_ad']]
    if leavers:
        kinds = {}
        for eid, kind in (EmployeeExit.objects.for_company(company_id)
                          .filter(employee_id__in=leavers, status__in=(EmployeeExit.Status.ACCEPTED, EmployeeExit.Status.COMPLETED))
                          .order_by('employee_id', '-decided_at').values_list('employee_id', 'kind')):
            kinds.setdefault(str(eid), kind)
        for eid in leavers:
            approved.append(row(eid, separation(kinds.get(eid)), by_id[eid]['exit_date'], 'approved', EXITS_LINK))

    pending: list[dict] = []
    with_salary = run.get('run_type') in CARRIES_SALARY or run.get('run_type') is None
    waiting = (ProfileChangeRequest.objects.for_company(company_id)
               .filter(employee_id__in=ids, status=ProfileChangeRequest.Status.PENDING)
               .filter(Q(section='salary') | Q(section='exit') | Q(section='career', summary__kind='separation'))
               .order_by('created_at').values_list('id', 'employee_id', 'section', 'summary'))
    for rid, eid, section, summary in waiting:
        eid, summary = str(eid), summary or {}
        if section == 'salary':
            if not with_salary:
                continue
            on = _change_line(summary, 'from')
            changes = [{'code': c.get('field'), 'before': c.get('from'), 'after': c.get('to')}
                       for c in summary.get('changes') or [] if c.get('field') not in _NOT_HEADS]
            event, link = PAY_REVIEW, REQUESTS_LINK
        else:
            on = _change_line(summary, 'lastWorkingDay') if section == 'exit' else _change_line(summary, 'effectiveDate')
            changes, event, link = [], separation(summary.get('kind') if section == 'exit' else None), REQUESTS_LINK
        if on and str(on) > p['end_ad']:
            continue
        pending.append(row(eid, event, on, 'pending', link, changes, requestId=str(rid)))
    resignations = (EmployeeExit.objects.for_company(company_id)
                    .filter(employee_id__in=ids, status=EmployeeExit.Status.PENDING, proposed_lwd__lte=end)
                    .values_list('id', 'employee_id', 'kind', 'proposed_lwd'))
    for xid, eid, kind, lwd in resignations:
        pending.append(row(str(eid), separation(kind), lwd, 'pending', EXITS_LINK, exitId=str(xid)))

    key = lambda r: (r['empCode'], r['effectiveDate'] or '')  # noqa: E731
    return {'approved': sorted(approved, key=key), 'pending': sorted(pending, key=key),
            'period': {'bsYear': p['bs_year'], 'bsMonth': p['bs_month']}}


def preflight_blocker(events: dict) -> dict | None:
    """The pre-flight blocker for pay changes still waiting for a decision."""
    pending = events['pending']
    if not pending:
        return None
    return {'code': 'pay_changes_pending', 'count': len(pending), 'to': REQUESTS_LINK,
            'employees': [f"{r['empCode']}: {r['event'].lower()}" + (f" from {r['effectiveDate']}" if r['effectiveDate'] else '')
                          for r in pending],
            'message': 'Pay changes waiting for approval affect this period. Decide them first (Employees > Requests, or '
                       'Exits), or override with a reason'}


def _digest(rows) -> str:
    return hashlib.sha1(json.dumps(rows, sort_keys=True, default=str).encode()).hexdigest()[:16]


def fingerprint(company_id: str, run: dict, ids: list[str]) -> dict[str, list[str]]:
    """{employee id: [salary digest, exit digest]}: the salaries covering the days the run pays and the accepted exits
    in them, as they were when the run was calculated (kept in the run's pre-flight as `payBasis`)."""
    from .runs import get_period, pay_period
    if run.get('run_type') not in CARRIES_SALARY or not ids:
        return {}
    p = pay_period(company_id, run, get_period(company_id, run['period_id']))
    window = DateRange(date.fromisoformat(p['start_ad']), date.fromisoformat(p['end_ad']), '[]')
    salary: dict[str, list] = {str(i): [] for i in ids}
    for eid, valid, amounts, basis, rate, version in (
            SalaryAssignment.objects.for_company(company_id).filter(employee_id__in=ids, valid__overlap=window)
            .order_by('employee_id', 'valid__startswith')
            .values_list('employee_id', 'valid', 'base_amounts', 'wage_basis', 'wage_rate', 'structure_version_id')):
        salary[str(eid)].append([valid.lower, valid.upper, amounts, basis, rate, version])
    exits: dict[str, list] = {str(i): [] for i in ids}
    for eid, lwd in (EmployeeExit.objects.for_company(company_id)
                     .filter(employee_id__in=ids, accepted_lwd__lte=p['end_ad'],
                             status__in=(EmployeeExit.Status.ACCEPTED, EmployeeExit.Status.COMPLETED))
                     .order_by('employee_id', 'accepted_lwd').values_list('employee_id', 'accepted_lwd')):
        exits[str(eid)].append(lwd)
    return {eid: [_digest(salary[eid]), _digest(exits[eid])] for eid in salary}


def changed_since_compute(company_id: str, run: dict) -> list[str]:
    """'<code>: <what>' for each person in a calculated run whose salary for the days it pays, or whose accepted exit,
    changed after the run was calculated."""
    basis = (run.get('preflight') or {}).get('payBasis')
    if not run.get('computed_at') or not isinstance(basis, dict) or not basis:
        return []
    now = fingerprint(company_id, run, list(basis))
    found = {}
    for eid, (sal, ext) in basis.items():
        cur = now.get(eid) or ['', '']
        what = [w for w, changed in (('salary changed', cur[0] != sal), ('separation', cur[1] != ext)) if changed]
        if what:
            found[eid] = ' and '.join(what)
    if not found:
        return []
    codes = {str(i): c for i, c in Employee.objects.for_company(company_id).filter(pk__in=list(found)).values_list('id', 'emp_code')}
    return sorted(f'{codes.get(e, e)}: {w}' for e, w in found.items())


def assert_unchanged(company_id: str, run: dict) -> None:
    """Lock: refused while someone's pay changed after the calculation."""
    changed = changed_since_compute(company_id, run)
    if changed:
        raise ConflictError(f"Pay changed after calculation: recalculate ({'; '.join(changed)})",
                            {'code': 'pay_changed_after_calculation', 'employees': changed})
