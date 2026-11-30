"""
Assets with employees, as Rigo keeps them (docs/rigo-parity/02-core-hr-events.md EV-24): the holder's branch,
department and level on the register and as filters, the register as CSV, and an asset import that creates each asset
and hands it to the employee named on its row.

The import reads a CSV (Rigo's column names or ours, matched ignoring case, spaces and underscores). Rows with an issue
are listed and skipped; the others are imported (Rigo's "Import Valid Records"). `check_rows` and `apply_rows` work on
plain dicts so the data-import jobs (EV-1) can offer the same rows as an `assets` kind.
"""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.db.models import BooleanField, DateField, ExpressionWrapper, F, Func, OuterRef, Q, Subquery

from empora.core.audit import audit
from empora.core.auth import AuthUser, company_id_of
from empora.core.clock import npt_today
from empora.core.errors import BadRequestError
from empora.db.models import Asset, AssetAssignment, AssetType, Employee, EmployeeAssignment
from empora.reports.csv import cols, csv_response

MAX_ROWS = 5000


def with_holder(qs, company_id: str):
    """Asset rows (lifecycle.api.asset_rows) with the holder's branch and department today, else their latest placement
    (someone who has left keeps the last one), and their level."""
    today = npt_today()
    placed = (EmployeeAssignment.objects.for_company(company_id).filter(employee_id=OuterRef('employee_id'))
              .order_by(ExpressionWrapper(Q(valid__contains=today), output_field=BooleanField()).desc(),
                        Func(F('valid'), function='lower', output_field=DateField()).desc()))
    return qs.annotate(holder_branch_id=Subquery(placed.values('branch_id')[:1]),
                       holder_unit_id=Subquery(placed.values('org_unit_id')[:1]),
                       branch_name=Subquery(placed.values('branch__name_en')[:1]),
                       department_name=Subquery(placed.values('org_unit__name_en')[:1]),
                       job_level=F('g__employee__job_level'))


def holder_filter(qs, company_id: str, q: dict):
    """?branchId= ?orgUnitId= (with the units below it) ?jobLevel=: assets held by someone placed there."""
    if q.get('branchId'):
        qs = qs.filter(holder_branch_id=q['branchId'])
    if q.get('orgUnitId'):
        from empora.employees.service import units_under
        qs = qs.filter(holder_unit_id__in=units_under(company_id, str(q['orgUnitId'])))
    if q.get('jobLevel'):
        qs = qs.filter(job_level__iexact=q['jobLevel'].strip())
    return qs


def levels(company_id: str) -> list[str]:
    """The levels people hold, for the filter."""
    return sorted({v.strip() for v in Employee.objects.for_company(company_id).exclude(job_level__isnull=True)
                   .values_list('job_level', flat=True) if v and v.strip()}, key=str.lower)


STATUS_TEXT = {'available': 'Available', 'assigned': 'With employee', 'retired': 'Retired', 'given_away': 'Given away'}
CSV_COLUMNS = cols(('tag', 'Asset tag'), ('name', 'Asset'), ('type_name', 'Type'), ('serial', 'Serial number'),
                   ('condition', 'Condition'), ('status_text', 'Status'), ('emp_code', 'Employee code'),
                   ('employee_name', 'Employee'), ('branch_name', 'Branch'), ('department_name', 'Department'),
                   ('job_level', 'Level'), ('assigned_on', 'Assigned on'), ('purchase_date', 'Purchase date'),
                   ('cost', 'Cost'), ('notes', 'Notes'))


def register_csv(rows: list[dict]):
    out = [{**r, 'status_text': STATUS_TEXT.get(r['status'], r['status']),
            'condition': Asset.Condition(r['condition']).label if r.get('condition') in Asset.Condition.values else r.get('condition')}
           for r in rows]
    return csv_response(f'assets-{npt_today().isoformat()}', CSV_COLUMNS, out)


# ---------------------------------------------------------------- import

def _key(s: str) -> str:
    return re.sub(r'[\s_]+', ' ', str(s or '')).strip().lower()


# Our column names first, then the names Rigo's asset sheet and common spreadsheets use.
HEADERS = {
    'tag': ('tag', 'asset tag', 'asset code', 'asset id', 'asset no', 'code'),
    'name': ('name', 'asset', 'asset name'),
    'type': ('type', 'asset type', 'category', 'asset category'),
    'serial': ('serial', 'serial number', 'serial no', 'serial no.'),
    'condition': ('condition',),
    'purchaseDate': ('purchase date', 'purchased', 'purchased on'),
    'cost': ('cost', 'purchase cost', 'value', 'amount'),
    'notes': ('notes', 'note', 'remarks', 'description'),
    'empCode': ('emp code', 'employee code', 'employee id', 'ein', 'employee no', 'employee number', 'id card no'),
    'assignedOn': ('assigned on', 'assigned date', 'issued on', 'issue date', 'handed over on', 'given date'),
}
CONDITIONS = {_key(c.label): c.value for c in Asset.Condition} | {c: c for c in Asset.Condition.values}


def header_map(header: list[str]) -> dict[int, str]:
    alias = {_key(a): k for k, names in HEADERS.items() for a in names}
    out: dict[int, str] = {}
    for i, h in enumerate(header):
        k = alias.get(_key(h))
        if k and k not in out.values():
            out[i] = k
    missing = [k for k in ('tag', 'name') if k not in out.values()]
    if missing:
        raise BadRequestError(f"the sheet needs the column{'s' if len(missing) > 1 else ''} {' and '.join(missing)}")
    return out


def _day(text: str, dates: str) -> date:
    if dates == 'bs':
        from engines.bs_calendar import BsRangeError, bs_to_ad, is_valid_bs_date, parse_bs
        try:
            bs = parse_bs(text)
            if not is_valid_bs_date(bs):
                raise ValueError
            return date.fromisoformat(bs_to_ad(bs))
        except (BsRangeError, ValueError) as e:
            raise ValueError('is not a BS date like 2083-08-14') from e
    try:
        return date.fromisoformat(text)
    except ValueError as e:
        raise ValueError('is not a date like 2026-11-30') from e


def check_rows(company_id: str, rows: list[dict], *, dates: str = 'ad') -> list[dict]:
    """Each row ({'row': n, field: text}) checked: {'row', 'issues', 'value'}. `value` is what apply_rows writes."""
    tags = set(Asset.objects.for_company(company_id).values_list('tag', flat=True))
    staff = {e['emp_code'].strip().lower(): e for e in Employee.objects.for_company(company_id)
             .values('id', 'emp_code', 'status', 'join_date') if e['emp_code']}
    seen: set[str] = set()
    out = []
    for r in rows:
        issues: list[str] = []
        v: dict = {}
        tag, name = (r.get('tag') or '').strip(), (r.get('name') or '').strip()
        if not tag:
            issues.append('Asset tag is empty')
        elif len(tag) > 40:
            issues.append('Asset tag is longer than 40 characters')
        elif tag in tags:
            issues.append(f'an asset with tag {tag} already exists')
        elif tag in seen:
            issues.append(f'tag {tag} is on an earlier row too')
        seen.add(tag)
        if not name:
            issues.append('Asset name is empty')
        v.update(tag=tag, name=name[:120], type=(r.get('type') or '').strip()[:80] or None,
                 serial=(r.get('serial') or '').strip()[:80] or None, notes=(r.get('notes') or '').strip()[:1000] or None)
        cond = (r.get('condition') or '').strip()
        v['condition'] = CONDITIONS.get(_key(cond)) if cond else Asset.Condition.GOOD
        if not v['condition']:
            issues.append(f'Condition "{cond}" is not one of New, Good, Fair, Poor, Damaged or Lost')
        for k, label in (('purchaseDate', 'Purchase date'), ('assignedOn', 'Assigned on')):
            text = (r.get(k) or '').strip()
            if text:
                try:
                    v[k] = _day(text, dates)
                except ValueError as e:
                    issues.append(f'{label} "{text}" {e}')
        cost = (r.get('cost') or '').replace(',', '').strip()
        if cost:
            try:
                v['cost'] = Decimal(cost).quantize(Decimal('0.01'))
                if v['cost'] < 0 or v['cost'] >= Decimal('1e12'):
                    raise InvalidOperation
            except InvalidOperation:
                issues.append(f'Cost "{r.get("cost")}" is not an amount')
        code = (r.get('empCode') or '').strip()
        if code:
            e = staff.get(code.lower())
            if not e:
                issues.append(f'no employee has code {code}')
            elif e['status'] != Employee.Status.ACTIVE:
                issues.append(f'employee {code} has left, so the asset cannot be handed to them')
            else:
                v['employeeId'] = str(e['id'])
                on = v.get('assignedOn') or npt_today()
                if e['join_date'] and on < e['join_date']:
                    issues.append(f'Assigned on is before employee {code} joined')
                v['assignedOn'] = on
        elif v.get('assignedOn'):
            issues.append('Assigned on is given without an employee code')
        if v.get('condition') == Asset.Condition.LOST and code:
            issues.append('a lost asset cannot be handed to anyone')
        out.append({'row': r['row'], 'issues': issues, 'value': v})
    return out


def apply_rows(user: AuthUser, company_id: str, values: list[dict]) -> int:
    """Create each asset (and its type when the company has none of that name) and hand it over when a holder is named."""
    types = {t['name'].strip().lower(): t['id'] for t in AssetType.objects.for_company(company_id).values('id', 'name')}
    with transaction.atomic():
        for v in values:
            tid = None
            if v.get('type'):
                tid = types.get(v['type'].lower())
                if tid is None:
                    tid = types[v['type'].lower()] = AssetType.objects.create(company_id=company_id, name=v['type']).pk
            holder = v.get('employeeId')
            a = Asset.objects.create(company_id=company_id, type_id=tid, tag=v['tag'], name=v['name'], serial=v.get('serial'),
                                     condition=v['condition'], purchase_date=v.get('purchaseDate'), cost=v.get('cost'),
                                     notes=v.get('notes'),
                                     status=Asset.Status.ASSIGNED if holder else
                                     Asset.Status.RETIRED if v['condition'] == Asset.Condition.LOST else Asset.Status.AVAILABLE)
            if holder:
                AssetAssignment.objects.create(asset_id=a.pk, company_id=company_id, employee_id=holder, assigned_on=v['assignedOn'],
                                               condition_out=v['condition'], assigned_by_id=user.id)
        audit('import', 'asset', actor_id=user.id,
              after={'assets': len(values), 'assigned': sum(1 for v in values if v.get('employeeId')),
                     'tags': [v['tag'] for v in values][:200]})
    return len(values)


def import_csv(user: AuthUser, text: str | None, *, dry_run: bool = False, dates: str = 'ad') -> dict:
    from empora.employees.service import parse_csv
    from .api import _require
    _require(user, 'hr')
    company_id = company_id_of(user)
    if not text:
        raise BadRequestError('send CSV as text/csv body or {"csv": "..."}')
    if dates not in ('ad', 'bs'):
        raise BadRequestError('dates must be ad or bs')
    data = parse_csv(text.lstrip('﻿'))
    if len(data) < 2:
        raise BadRequestError('CSV needs a header row and at least one data row')
    if len(data) > MAX_ROWS + 1:
        raise BadRequestError(f'CSV has more than {MAX_ROWS:,} data rows; split the file')
    cols_ = header_map(data[0])
    rows = [{'row': n + 1, **{k: (line[i] if i < len(line) else '') for i, k in cols_.items()}} for n, line in enumerate(data[1:], 1)]
    checked = check_rows(company_id, rows, dates=dates)
    ok = [c['value'] for c in checked if not c['issues']]
    issues = [{'row': c['row'], 'tag': c['value'].get('tag'), 'message': '; '.join(c['issues'])} for c in checked if c['issues']]
    imported = 0 if dry_run or not ok else apply_rows(user, company_id, ok)
    return {'total': len(checked), 'ok': len(ok), 'issues': issues, 'imported': imported, 'dryRun': dry_run,
            'assigned': sum(1 for v in ok if v.get('employeeId'))}
