"""
Remote-area postings, their tax deduction and Rigo's Remote Area Employees report (docs/rigo-parity/09-payroll-reports.md
PR-23).

- A posting is one stint in a remote area: from, to (open while it lasts), class A to E, and the place (a branch, whose
  province, district and municipality fill the place when it is not given, or the place typed in). One employee's
  stints never overlap (a database constraint).
- The deduction for a fiscal year (ITA Sch. 1 s.1(5); the amounts by class are tax.deductions.remoteArea of the rule
  version in force at the year's end): each stint inside the year is worth its class amount x its days in the year /
  the year's days, to the paisa, as Rigo shows each stint's days and amount; with remoteAreaProrate false in the rule,
  each stint is worth the whole class amount and the year takes the largest. A class the rule gives no amount (class E
  until the rule has it) is worth nothing.
- An employee with no stint in the year keeps the class on their profile: the whole class amount, as before.
- The payslip's tax working takes the year's total (`annual_by_employee`), so the report's total for a person equals the
  remote-area deduction in their tax working.
"""
from __future__ import annotations

from datetime import date
from decimal import localcontext

from django.db import IntegrityError, transaction
from django.db.models import F, Q
from django.db.models.functions import Now
from rest_framework import serializers

from engines.bs_calendar import FiscalYear, fiscal_year
from engines.payroll.numeric import ENGINE_CONTEXT, D, to_dp, to_fixed

from empora.core.audit import audit
from empora.core.bsdate import bs_iso
from empora.core.collation import collate_key
from empora.core.errors import BadRequestError, ConflictError, NotFoundError
from empora.core.scoping import exists_in_company
from empora.core.validation import parse_uuid, plain, validate
from empora.db.models import Branch, Employee, RemoteAreaPosting

from .pay_lines import _require, with_csv
from .rules import approved_value

CLASSES = ('A', 'B', 'C', 'D', 'E')
FIELDS = ('id', 'employee_id', 'from_date', 'to_date', 'area_class', 'branch_id', 'province', 'district', 'local_body', 'note')


# ---------------------------------------------------------------- the deduction

def _rule(fy: FiscalYear) -> dict:
    return approved_value('tax.deductions', fy.end_ad) or {}


def _days(a: date, b: date) -> int:
    return (b - a).days + 1


def stints(postings: list[dict], fy: FiscalYear, rule: dict) -> list[dict]:
    """Each posting's part inside the year: {'from', 'to', 'days', 'class', 'amount' (Decimal), 'posting'}."""
    start, end = date.fromisoformat(fy.start_ad), date.fromisoformat(fy.end_ad)
    year_days = _days(start, end)
    amounts = rule.get('remoteArea') or {}
    prorate = rule.get('remoteAreaProrate', True)
    out = []
    with localcontext(ENGINE_CONTEXT):
        for p in sorted(postings, key=lambda p: p['from_date']):
            lo, hi = max(p['from_date'], start), min(p['to_date'] or end, end)
            if hi < lo:
                continue
            full = D(str(amounts.get(p['area_class'], 0)))
            days = _days(lo, hi)
            amount = to_dp(full * D(days) / D(year_days), 2) if prorate else full
            out.append({'from': lo, 'to': hi, 'days': days, 'class': p['area_class'], 'amount': amount, 'posting': p,
                        'priced': p['area_class'] in amounts})
    return out


def year_total(parts: list[dict], rule: dict) -> D:
    """The year's deduction from its stints: their sum by days, or the largest whole class amount."""
    if not parts:
        return D(0)
    if rule.get('remoteAreaProrate', True):
        return sum((s['amount'] for s in parts), D(0))
    return max(s['amount'] for s in parts)


def _postings(company_id: str, fy: FiscalYear, employee_ids=None) -> dict[str, list[dict]]:
    qs = RemoteAreaPosting.objects.for_company(company_id).filter(
        Q(to_date__isnull=True) | Q(to_date__gte=fy.start_ad), from_date__lte=fy.end_ad)
    if employee_ids is not None:
        qs = qs.filter(employee_id__in=list(employee_ids))
    out: dict[str, list[dict]] = {}
    for p in qs.values(*FIELDS, branch_name=F('branch__name_en')):
        out.setdefault(str(p['employee_id']), []).append(p)
    return out


def annual_by_employee(company_id: str, employee_ids, fy: FiscalYear) -> dict[str, str]:
    """{employee id: the year's remote-area deduction} for the employees with a posting in the year (the engine's
    remoteAreaAnnual; the others keep their profile class)."""
    rule = _rule(fy)
    out = {}
    for eid, ps in _postings(company_id, fy, employee_ids).items():
        parts = stints(ps, fy, rule)
        if parts:
            out[eid] = to_fixed(year_total(parts, rule), 2)
    return out


# ---------------------------------------------------------------- postings

class PostingIn(serializers.Serializer):
    employeeId = serializers.UUIDField()
    # `from` is a Python keyword: declared in get_fields.
    to = serializers.DateField(required=False, allow_null=True)
    areaClass = serializers.ChoiceField(CLASSES)
    branchId = serializers.UUIDField(required=False, allow_null=True)
    province = serializers.CharField(max_length=80, required=False, allow_null=True, allow_blank=True)
    district = serializers.CharField(max_length=80, required=False, allow_null=True, allow_blank=True)
    localBody = serializers.CharField(max_length=120, required=False, allow_null=True, allow_blank=True)
    note = serializers.CharField(max_length=500, required=False, allow_null=True, allow_blank=True)

    def get_fields(self):
        fields = super().get_fields()
        fields['from'] = serializers.DateField()
        return fields

    def validate(self, attrs):
        if attrs.get('to') and attrs['to'] < attrs['from']:
            raise serializers.ValidationError({'to': 'the posting ends before it starts'}, code='custom')
        return attrs


class PostingsQueryIn(serializers.Serializer):
    employeeId = serializers.UUIDField(required=False)


def _out(p: dict) -> dict:
    return {'id': str(p['id']), 'employeeId': str(p['employee_id']), 'from': p['from_date'].isoformat(),
            'to': p['to_date'].isoformat() if p['to_date'] else None, 'areaClass': p['area_class'],
            'branchId': str(p['branch_id']) if p['branch_id'] else None, 'branch': p.get('branch_name'),
            'province': p['province'], 'district': p['district'], 'localBody': p['local_body'], 'note': p['note']}


def list_postings(user, query: dict) -> dict:
    company_id = _require(user)
    q = plain(validate(PostingsQueryIn, query))
    qs = RemoteAreaPosting.objects.for_company(company_id)
    if q.get('employeeId'):
        qs = qs.filter(employee_id=q['employeeId'])
    return {'postings': [_out(p) for p in qs.order_by('-from_date').values(*FIELDS, branch_name=F('branch__name_en'))],
            'classes': list(CLASSES)}


def _values(company_id: str, b: dict) -> dict:
    if not exists_in_company(Employee, company_id, pk=b['employeeId']):
        raise BadRequestError('unknown employee')
    place = {'province': (b.get('province') or '').strip() or None, 'district': (b.get('district') or '').strip() or None,
             'local_body': (b.get('localBody') or '').strip() or None}
    if b.get('branchId'):
        br = Branch.objects.for_company(company_id).filter(pk=b['branchId']).values('province', 'district', 'municipality').first()
        if not br:
            raise BadRequestError('unknown branch')
        place = {'province': place['province'] or br['province'], 'district': place['district'] or br['district'],
                 'local_body': place['local_body'] or br['municipality']}
    return {'employee_id': b['employeeId'], 'from_date': b['from'], 'to_date': b.get('to'), 'area_class': b['areaClass'],
            'branch_id': b.get('branchId'), 'note': (b.get('note') or '').strip() or None, **place}


def _saved(company_id: str, pk) -> dict:
    return _out(RemoteAreaPosting.objects.for_company(company_id).filter(pk=pk)
                .values(*FIELDS, branch_name=F('branch__name_en')).get())


OVERLAP = "this posting overlaps another of the employee's postings; end that one first"


def create_posting(user, body: dict) -> dict:
    company_id = _require(user)
    v = _values(company_id, plain(validate(PostingIn, body)))
    try:
        with transaction.atomic():
            p = RemoteAreaPosting.objects.create(company_id=company_id, created_by_id=user.id, **v)
    except IntegrityError as e:
        raise ConflictError(OVERLAP) from e
    audit('create', 'remote_area_posting', actor_id=user.id, row_id=str(p.pk), after={k: str(x) for k, x in v.items() if x is not None})
    return {'posting': _saved(company_id, p.pk)}


def update_posting(user, posting_id: str, body: dict) -> dict:
    company_id = _require(user)
    row = RemoteAreaPosting.objects.for_company(company_id).filter(pk=parse_uuid(posting_id))
    if not row.exists():
        raise NotFoundError('posting not found')
    v = _values(company_id, plain(validate(PostingIn, body)))
    before = _saved(company_id, posting_id)
    try:
        with transaction.atomic():
            row.update(**v, updated_at=Now())
    except IntegrityError as e:
        raise ConflictError(OVERLAP) from e
    after = _saved(company_id, posting_id)
    audit('update', 'remote_area_posting', actor_id=user.id, row_id=posting_id, before=before, after=after)
    return {'posting': after}


def delete_posting(user, posting_id: str) -> dict:
    company_id = _require(user)
    row = RemoteAreaPosting.objects.for_company(company_id).filter(pk=parse_uuid(posting_id))
    if not row.exists():
        raise NotFoundError('posting not found')
    before = _saved(company_id, posting_id)
    row.delete()
    audit('delete', 'remote_area_posting', actor_id=user.id, row_id=posting_id, before=before)
    return {'ok': True}


# ---------------------------------------------------------------- Rigo's Remote Area Employees

class RemoteAreaQueryIn(serializers.Serializer):
    fiscalYearStart = serializers.IntegerField(min_value=2070, max_value=2200)
    employeeId = serializers.UUIDField(required=False)
    format = serializers.ChoiceField(('json', 'csv'), default='json')


def remote_area_report(user, query: dict) -> dict:
    """GET /payroll/reports/remote-area?fiscalYearStart=: each stint of the year with its days and amount, per person,
    and their year's total, which their tax working deducts."""
    company_id = _require(user)
    qy = plain(validate(RemoteAreaQueryIn, query))
    fy = fiscal_year(qy['fiscalYearStart'])
    rule = _rule(fy)
    people = {str(e['id']): e for e in Employee.objects.for_company(company_id).values('id', 'emp_code', 'name_en', 'remote_area_class',
                                                                                       'join_date', 'exit_date')}
    by_emp = _postings(company_id, fy, [qy['employeeId']] if qy.get('employeeId') else None)
    rows, unpriced, grand = [], set(), D(0)
    with localcontext(ENGINE_CONTEXT):
        for eid, ps in by_emp.items():
            parts = stints(ps, fy, rule)
            if not parts:
                continue
            e = people[eid]
            total = year_total(parts, rule)
            grand += total
            for s in parts:
                p = s['posting']
                if not s['priced']:
                    unpriced.add(s['class'])
                rows.append({'employeeId': eid, 'empCode': e['emp_code'], 'name': e['name_en'], 'from': bs_iso(s['from']),
                             'to': bs_iso(s['to']), 'days': s['days'], 'province': p['province'] or '', 'district': p['district'] or '',
                             'localBody': p['local_body'] or '', 'areaClass': s['class'], 'amount': to_fixed(s['amount'], 2),
                             'total': to_fixed(total, 2), 'source': 'Posting'})
        # Profile classes: no stint in the year, the whole class amount (as the tax working deducts it).
        start, end = date.fromisoformat(fy.start_ad), date.fromisoformat(fy.end_ad)
        for eid, e in people.items():
            if eid in by_emp or not e['remote_area_class'] or (qy.get('employeeId') and str(qy['employeeId']) != eid):
                continue
            if (e['join_date'] and e['join_date'] > end) or (e['exit_date'] and e['exit_date'] < start):
                continue
            amount = D(str((rule.get('remoteArea') or {}).get(e['remote_area_class'], 0)))
            grand += amount
            rows.append({'employeeId': eid, 'empCode': e['emp_code'], 'name': e['name_en'], 'from': bs_iso(start), 'to': bs_iso(end),
                         'days': _days(start, end), 'province': '', 'district': '', 'localBody': '', 'areaClass': e['remote_area_class'],
                         'amount': to_fixed(amount, 2), 'total': to_fixed(amount, 2), 'source': 'Profile class'})
    rows.sort(key=lambda r: (collate_key(r['empCode'] or ''), r['from']))
    for n, r in enumerate(rows, 1):
        r['sn'] = n
    columns = [{'key': 'sn', 'header': 'SN'}, {'key': 'empCode', 'header': 'EID'}, {'key': 'name', 'header': 'Employee Name'},
               {'key': 'from', 'header': 'From'}, {'key': 'to', 'header': 'To'}, {'key': 'days', 'header': 'Days', 'days': True},
               {'key': 'province', 'header': 'Province'}, {'key': 'district', 'header': 'District'},
               {'key': 'localBody', 'header': 'Local Body'}, {'key': 'areaClass', 'header': 'Class'},
               {'key': 'amount', 'header': 'Amount', 'money': True}, {'key': 'source', 'header': 'Source'}]
    footer = [{'_kind': 'total', 'name': 'Grand Total', 'amount': to_fixed(grand, 2)}] if rows else []
    if qy['format'] == 'csv':
        audit('export', 'payroll_remote_area', actor_id=user.id, after={'fy': fy.label, 'rows': len(rows)})
    notes = [f'Class {c} has no amount in the tax rules in force; it deducts nothing until a platform administrator adds it.'
             for c in sorted(unpriced)]
    if not rule.get('remoteAreaProrate', True):
        notes.append('The tax rules in force give each posting the whole class amount; the year takes the largest.')
    return with_csv(qy, {'filename': f"remote-area-employees-{fy.label.replace('/', '-')}", 'title': 'Remote Area Employees',
                         'subtitle': f'Fiscal year {fy.label}', 'fiscalYear': fy.label, 'notes': notes, 'columns': columns,
                         'rows': rows, 'footer': footer})


__all__ = ['annual_by_employee', 'create_posting', 'delete_posting', 'list_postings', 'remote_area_report', 'stints',
           'update_posting', 'year_total']
