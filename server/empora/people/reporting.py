"""
Managers and Reporting (CH-7, RigoHR's Managers and Reporting): who reports to whom today, and manager changes for
many people at once.

A change of manager for a list of people (Add reports, Remove manager, Replace a manager, Upload) is ONE request:
with people.policy.makerChecker on it waits as one maker-checker request (section 'reporting', approval type
'manager_change') listing every person, and a different HR user approves it; otherwise it is applied at once. Either
way it is applied as one career event (manager change) per person, in one transaction, through the career module
(record_career_event -> split_assignment), so each person's Employment history shows the new manager from the date.
Nobody becomes their own manager and no reporting loop is closed.
"""
from __future__ import annotations

import csv
import io
from datetime import date

from django.db import transaction
from django.db.models import Count, F, IntegerField, OuterRef, Q, Subquery
from django.db.models.functions import Coalesce
from rest_framework import serializers

from empora.core.audit import audit
from empora.core.auth import AuthUser, company_id_of, has_role
from empora.core.clock import npt_today
from empora.core.errors import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from empora.core.validation import IsoDateField, plain, validate
from empora.db.models import Employee, EmployeeAssignment, OrgUnit, ProfileChangeRequest

from . import career as career_mod
from .change_requests import accounts_of, create_change_request, pending_requests
from .serializers import opt_text
from .service import ACTIVE, _flag, people_policy, with_current_assignment

SECTION = 'reporting'
MAX_PEOPLE = 2000
TABS = ('with', 'without', 'managers')


class ReportingQuery(serializers.Serializer):
    tab = serializers.ChoiceField(choices=TABS, required=False, default='with')
    q = opt_text(100)
    branchId = serializers.UUIDField(required=False)
    orgUnitId = serializers.UUIDField(required=False)
    # The Managers drawer: the direct reports of one manager.
    managerId = serializers.UUIDField(required=False)


class BulkIn(serializers.Serializer):
    employeeIds = serializers.ListField(child=serializers.UUIDField(), min_length=1, max_length=MAX_PEOPLE)
    # null: remove the manager.
    managerId = serializers.UUIDField(allow_null=True)
    effectiveDate = IsoDateField()
    note = opt_text(500)


class ReplaceIn(serializers.Serializer):
    fromManagerId = serializers.UUIDField()
    toManagerId = serializers.UUIDField()
    effectiveDate = IsoDateField()
    note = opt_text(500)


class UploadIn(serializers.Serializer):
    csv = serializers.CharField(max_length=2_000_000, trim_whitespace=False)
    # Check first: the rows as they would be applied, and every problem, without writing anything.
    check = serializers.BooleanField(required=False, default=False)
    note = opt_text(500)


def _hr(user: AuthUser) -> None:
    if not has_role(user, 'hr'):
        raise ForbiddenError('requires role hr')


def _units_below(company_id: str, unit_id: str) -> list[str]:
    children: dict[str, list[str]] = {}
    for uid, parent in OrgUnit.objects.for_company(company_id).values_list('id', 'parent_id'):
        if parent:
            children.setdefault(str(parent), []).append(str(uid))
    out, todo = set(), [str(unit_id)]
    while todo:
        u = todo.pop()
        if u not in out:
            out.add(u)
            todo.extend(children.get(u, ()))
    return list(out)


def _people(company_id: str, today: date, q: dict):
    qs = with_current_assignment(Employee.objects.for_company(company_id).filter(status=ACTIVE), today)
    if q.get('branchId'):
        qs = qs.filter(a__branch_id=q['branchId'])
    if q.get('orgUnitId'):
        qs = qs.filter(a__org_unit_id__in=_units_below(company_id, q['orgUnitId']))
    if q.get('q'):
        s = q['q']
        qs = qs.filter(Q(name_en__icontains=s) | Q(emp_code__icontains=s) | Q(designation__icontains=s))
    return qs


_COLS = ('id', 'emp_code', 'name_en', 'designation', 'has_avatar', 'branch_id', 'branch_name', 'org_unit_id', 'unit_name')


def _rows(qs, *extra: str) -> list[dict]:
    rows = (qs.annotate(has_avatar=_flag(Q(avatar_file__isnull=False)), branch_id=F('a__branch_id'), branch_name=F('a__branch__name_en'),
                        org_unit_id=F('a__org_unit_id'), unit_name=F('a__org_unit__name_en'))
            .order_by('name_en', 'id').values(*_COLS, *extra))
    out = []
    for r in rows:
        for k in ('id', 'branch_id', 'org_unit_id', 'manager_id'):
            if r.get(k) is not None:
                r[k] = str(r[k])
        out.append(r)
    return out


def _since(company_id: str, ids: list[str], today: date) -> dict[str, str]:
    """When each person's current manager started: the start of the unbroken run of periods with that manager."""
    out: dict[str, str] = {}
    last: dict[str, tuple] = {}
    periods = (EmployeeAssignment.objects.for_company(company_id).filter(employee_id__in=ids, valid__startswith__lte=today)
               .order_by('employee_id', '-valid__startswith').values_list('employee_id', 'valid', 'manager_id'))
    for emp, valid, manager in periods:
        e = str(emp)
        prev = last.get(e)
        if prev is None:
            if valid.upper is None or valid.upper > today:
                last[e] = (valid.lower, manager)
                out[e] = valid.lower.isoformat()
            else:
                last[e] = (None, None)
            continue
        lower, mgr = prev
        if lower is not None and manager == mgr and valid.upper == lower:
            last[e] = (valid.lower, manager)
            out[e] = valid.lower.isoformat()
        else:
            last[e] = (None, None)
    return out


def _report_count(company_id: str, today: date):
    n = (EmployeeAssignment.objects.for_company(company_id)
         .filter(manager_id=OuterRef('pk'), valid__contains=today, employee__status=ACTIVE)
         .values('manager_id').annotate(n=Count('*')).values('n'))
    return Coalesce(Subquery(n, output_field=IntegerField()), 0)


def listing(user: AuthUser, query: dict | None = None) -> dict:
    """GET /people/reporting?tab=with|without|managers&q=&branchId=&orgUnitId=&managerId= -> {tab, counts, rows}."""
    _hr(user)
    q = plain(validate(ReportingQuery, query or {}))
    company_id = company_id_of(user)
    today = npt_today()
    base = _people(company_id, today, q)
    with_m = base.filter(a__manager_id__isnull=False)
    if q.get('managerId'):
        with_m = with_m.filter(a__manager_id=q['managerId'])
    without = base.filter(a__manager_id__isnull=True)
    managers = base.annotate(reports=_report_count(company_id, today)).filter(reports__gt=0)
    counts = {'with': with_m.count(), 'without': without.count(), 'managers': managers.count()}
    tab = q['tab']
    if tab == 'with':
        rows = _rows(with_m.annotate(manager_id=F('a__manager_id'), manager_name=F('a__manager__name_en'),
                                     manager_code=F('a__manager__emp_code')), 'manager_id', 'manager_name', 'manager_code')
        since = _since(company_id, [r['id'] for r in rows], today)
        for r in rows:
            r['since'] = since.get(r['id'])
    elif tab == 'without':
        rows = _rows(without)
    else:
        rows = _rows(managers, 'reports')
    return {'tab': tab, 'date': today.isoformat(), 'counts': counts, 'rows': rows}


# ---------------------------------------------------------------- checks

def _active(company_id: str, ids) -> dict[str, dict]:
    return {str(r['id']): r for r in Employee.objects.for_company(company_id).filter(pk__in=list(ids), status=ACTIVE)
            .values('id', 'emp_code', 'name_en')}


def _managers_on(company_id: str, day: date) -> dict[str, str | None]:
    return {str(e): (str(m) if m else None) for e, m in EmployeeAssignment.objects.for_company(company_id)
            .filter(valid__contains=day, employee__status=ACTIVE).values_list('employee_id', 'manager_id')}


def check_items(company_id: str, items: list[dict]) -> list[str]:
    """The problems with a set of changes ([{employeeId, managerId or None, effectiveDate}]), as sentences; empty when
    it can be applied: unknown or departed people, one person twice, someone as their own manager, a loop."""
    errors: list[str] = []
    ids = [i['employeeId'] for i in items]
    mids = {i['managerId'] for i in items if i.get('managerId')}
    found = _active(company_id, set(ids) | mids)
    for e in dict.fromkeys(x for j, x in enumerate(ids) if ids.index(x) != j):
        errors.append(f"{found.get(e, {}).get('name_en', 'Someone')} is listed more than once")
    for i in items:
        if i['employeeId'] not in found:
            errors.append('an employee in the list is not an active employee of this company')
        if i.get('managerId') and i['managerId'] not in found:
            errors.append('the new manager is not an active employee of this company')
        if i.get('managerId') == i['employeeId']:
            errors.append(f"{found.get(i['employeeId'], {}).get('name_en', 'Someone')} cannot be their own manager")
    if errors:
        return list(dict.fromkeys(errors))
    joined = {str(k): v for k, v in Employee.objects.for_company(company_id).filter(pk__in=ids).values_list('id', 'join_date')}
    for i in items:
        jd = joined.get(i['employeeId'])
        if jd and career_mod._d(i['effectiveDate']) < jd:
            errors.append(f"{found[i['employeeId']]['name_en']}: the date is before they joined")
    # Loops: on each date, today's lines with every change due by then.
    for day in sorted({career_mod._d(i['effectiveDate']) for i in items}):
        lines = _managers_on(company_id, day)
        for i in items:
            if career_mod._d(i['effectiveDate']) <= day:
                lines[i['employeeId']] = i.get('managerId')
        for i in items:
            m, seen = i.get('managerId'), set()
            while m and m not in seen:
                if m == i['employeeId']:
                    errors.append(f"{found[i['employeeId']]['name_en']} would end up reporting to someone who reports to them")
                    break
                seen.add(m)
                m = lines.get(m)
    return list(dict.fromkeys(errors))


def _pending_conflicts(company_id: str, ids: list[str]) -> list[str]:
    """People who already have a manager change waiting for approval (in a reporting request or a career event)."""
    busy = set()
    for r in pending_requests(company_id).filter(section=SECTION).values_list('summary', flat=True):
        busy |= {e for e in (r or {}).get('employeeIds', []) if e in ids}
    busy |= {str(e) for e in pending_requests(company_id).filter(section='career', summary__kind='manager_change', employee_id__in=ids)
             .values_list('employee_id', flat=True)}
    return sorted(busy)


def _names(company_id: str, ids) -> dict[str, str]:
    return {str(i): n for i, n in Employee.objects.for_company(company_id).filter(pk__in=list(ids)).values_list('id', 'name_en')}


def _changes(company_id: str, items: list[dict]) -> list[dict]:
    """The from/to lines the approving HR user reads: one per person."""
    today = npt_today()
    now = _managers_on(company_id, today)
    names = _names(company_id, {i['employeeId'] for i in items} | {i['managerId'] for i in items if i.get('managerId')}
                   | {m for m in now.values() if m})
    return [{'field': 'managerId', 'label': f"{names.get(i['employeeId'], 'Employee')} from {i['effectiveDate']}",
             'from': names.get(now.get(i['employeeId'])) if now.get(i['employeeId']) else None,
             'to': names.get(i['managerId']) if i.get('managerId') else None} for i in items]


# ---------------------------------------------------------------- applying

def apply_items(company_id: str, items: list[dict], note: str | None, actor_id: str, request_id: str | None = None,
                requested_by: str | None = None) -> list[dict]:
    """One manager-change career event per person, in the caller's transaction."""
    problems = check_items(company_id, items)
    if problems:
        raise BadRequestError('; '.join(problems))
    events = []
    for i in items:
        ev = career_mod.record_career_event(company_id=company_id, employee_id=i['employeeId'], kind=career_mod.Kind.MANAGER_CHANGE,
                                            effective_date=i['effectiveDate'], details={'managerId': i.get('managerId')},
                                            note=note, actor_id=actor_id)
        audit('create', 'career_event', actor_id=actor_id, row_id=ev['id'],
              after={'employeeId': i['employeeId'], 'kind': 'manager_change', 'effectiveDate': i['effectiveDate'], 'status': ev['status'],
                     'managerId': i.get('managerId'), 'bulk': True,
                     **({'requestedBy': requested_by, 'requestId': request_id} if request_id else {})})
        events.append(ev)
    return events


def apply_reporting_request(*, company_id: str, employee_id: str, value: dict, actor_id: str, requested_by: str,
                            request_id: str) -> None:
    """An approved reporting request (change_requests._apply): the approver is none of the people it moves."""
    del employee_id
    for i in value['items']:
        if str(actor_id) in accounts_of(i['employeeId']):
            raise ForbiddenError('this change includes you, so another HR user must approve it')
    apply_items(company_id, value['items'], value.get('note'), actor_id, request_id=request_id, requested_by=requested_by)


def _submit(user: AuthUser, items: list[dict], note: str | None, what: str) -> tuple[int, dict]:
    """Apply now, or (maker-checker on) file one request for every person: (status, body)."""
    company_id = company_id_of(user)
    if user.employee_id and any(i['employeeId'] == str(user.employee_id) for i in items):
        raise ForbiddenError('another HR user must change your own manager')
    problems = check_items(company_id, items)
    if problems:
        raise BadRequestError('; '.join(problems))
    busy = _pending_conflicts(company_id, [i['employeeId'] for i in items])
    if busy:
        names = _names(company_id, busy)
        raise ConflictError(f"a manager change is already waiting for approval for {', '.join(names.get(b, 'someone') for b in busy)}")
    note = note or None
    if people_policy(company_id)['makerChecker']:
        value = {'kind': 'manager_change', 'items': items, 'note': note}
        with transaction.atomic():
            created = create_change_request(company_id=company_id, employee_id=items[0]['employeeId'], requested_by=user.id,
                                            section=SECTION, value=value, reason=note or what, by_hr=True,
                                            changes=_changes(company_id, items))
            ProfileChangeRequest.objects.for_company(company_id).filter(pk=created['id']).update(
                summary={**(created.get('summary') or {}), 'employeeIds': [i['employeeId'] for i in items], 'count': len(items)})
            audit('create', 'profile_change_request', actor_id=user.id, row_id=created['id'],
                  after={'section': SECTION, 'people': len(items), 'byHr': True})
        return 202, {'pending': True, 'requestId': created['id'], 'people': len(items)}
    with transaction.atomic():
        events = apply_items(company_id, items, note, user.id)
    return 200, {'pending': False, 'applied': len(events)}


def bulk(user: AuthUser, body: dict) -> tuple[int, dict]:
    """POST /people/reporting/bulk {employeeIds, managerId or null, effectiveDate, note}: Add reports, Change manager,
    Remove manager."""
    _hr(user)
    b = plain(validate(BulkIn, body))
    m = str(b['managerId']) if b.get('managerId') else None
    items = [{'employeeId': str(e), 'managerId': m, 'effectiveDate': b['effectiveDate']} for e in dict.fromkeys(b['employeeIds'])]
    return _submit(user, items, b.get('note'), 'Manager change' if m else 'Manager removed')


def replace(user: AuthUser, body: dict) -> tuple[int, dict]:
    """POST /people/reporting/replace {fromManagerId, toManagerId, effectiveDate}: everyone reporting to one manager on
    the date moves to another."""
    _hr(user)
    b = plain(validate(ReplaceIn, body))
    company_id = company_id_of(user)
    frm, to = str(b['fromManagerId']), str(b['toManagerId'])
    if frm == to:
        raise BadRequestError('choose a different manager')
    day = career_mod._d(b['effectiveDate'])
    reports = [e for e, m in _managers_on(company_id, day).items() if m == frm]
    if not reports:
        raise NotFoundError('nobody reports to that manager on that date')
    items = [{'employeeId': e, 'managerId': to, 'effectiveDate': b['effectiveDate']} for e in reports if e != to]
    if not items:
        raise BadRequestError('nobody would change')
    return _submit(user, items, b.get('note'), 'Manager replaced')


UPLOAD_COLUMNS = ('employee_code', 'manager_code', 'effective_from')


def upload(user: AuthUser, body: dict) -> tuple[int, dict]:
    """POST /people/reporting/upload {csv, check}: columns employee_code, manager_code (empty: no manager),
    effective_from (YYYY-MM-DD). Every row is checked; with any problem nothing is written and the rows say why."""
    _hr(user)
    b = plain(validate(UploadIn, body))
    company_id = company_id_of(user)
    text = b['csv'].lstrip('﻿')
    data = [r for r in csv.reader(io.StringIO(text, newline='')) if any(f.strip() for f in r)]
    if len(data) < 2:
        raise BadRequestError('the file needs a header row and at least one row')
    if len(data) > MAX_PEOPLE + 1:
        raise BadRequestError(f'more than {MAX_PEOPLE} rows; split the file')
    header = [h.strip().lower() for h in data[0]]
    for h in UPLOAD_COLUMNS:
        if h not in header:
            raise BadRequestError(f'missing column {h}')
    by_code = {c: (str(i), n) for i, c, n in Employee.objects.for_company(company_id).filter(status=ACTIVE)
               .values_list('id', 'emp_code', 'name_en')}
    rows, items = [], []
    for n, raw in enumerate(data[1:], start=2):
        rec = {h: (raw[j].strip() if j < len(raw) else '') for j, h in enumerate(header)}
        row = {'row': n, 'employeeCode': rec['employee_code'], 'managerCode': rec['manager_code'] or None,
               'effectiveFrom': rec['effective_from'], 'errors': []}
        emp = by_code.get(rec['employee_code'])
        mgr = by_code.get(rec['manager_code']) if rec['manager_code'] else None
        if not emp:
            row['errors'].append('unknown employee code')
        if rec['manager_code'] and not mgr:
            row['errors'].append('unknown manager code')
        try:
            day = date.fromisoformat(rec['effective_from'])
        except ValueError:
            day = None
            row['errors'].append('effective_from must be a date like 2026-12-01')
        row['employeeName'] = emp[1] if emp else None
        row['managerName'] = mgr[1] if mgr else None
        if emp and day and not (rec['manager_code'] and not mgr):
            items.append({'employeeId': emp[0], 'managerId': mgr[0] if mgr else None, 'effectiveDate': day.isoformat(), '_row': row})
        rows.append(row)
    clean = [{k: v for k, v in i.items() if k != '_row'} for i in items]
    problems = check_items(company_id, clean) if clean and not any(r['errors'] for r in rows) else []
    if any(r['errors'] for r in rows) or problems:
        return 400, {'error': 'the file has problems; nothing was changed', 'rows': rows, 'problems': problems}
    if b['check']:
        return 200, {'check': True, 'rows': rows, 'problems': []}
    status, out = _submit(user, clean, b.get('note'), 'Manager changes uploaded')
    return status, {**out, 'rows': rows}
