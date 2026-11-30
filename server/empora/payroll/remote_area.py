"""
Remote-area postings, their tax deduction and Rigo's Remote Area Employees report (docs/rigo-parity/09-payroll-reports.md
PR-23).

- A posting is one stint in a remote area: from, to (open while it lasts), class A to E, and the place (a branch, whose
  province, district and municipality fill the place when it is not given, or the place typed in). One employee's
  stints never overlap (a database constraint).
- A work site may carry a class too (AT-19, empora/field/remote_area.py): the days a person is placed at its branch.
  On each day of the fiscal year a person's class is the better of their posting's class and their work site's class
  (A is best); a posting wins a tie, as it names the place.
- The deduction for a fiscal year (ITA Sch. 1 s.1(5); the amounts by class are tax.deductions.remoteArea of the rule
  version in force at the year's end): each class's amount x its days in the year / the year's days, added up and
  rounded once to the paisa (engines/payroll/tax.py remote_area_deduction); Rigo's report shows each stretch's days
  and amount. With remoteAreaProrate false in the rule, each stretch is worth the whole class amount and the year
  takes the largest. A class the rule gives no amount is worth nothing.
- An employee with no classed day in the year keeps the class on their profile: the whole class amount, as before.
- The payslip's tax working gets the same days by class (`for_tax`, the engine's remoteAreaDays), so the report's total
  for a person equals the remote-area deduction in their tax working.
"""
from __future__ import annotations

from datetime import date, timedelta
from decimal import localcontext

from django.db import IntegrityError, transaction
from django.db.models import F, Q
from django.db.models.functions import Now
from rest_framework import serializers

from engines.bs_calendar import FiscalYear, fiscal_year
from engines.payroll.numeric import ENGINE_CONTEXT, D, to_dp, to_fixed
from engines.payroll.tax import remote_area_deduction

from empora.core.audit import audit
from empora.core.bsdate import bs_iso
from empora.core.collation import collate_key
from empora.core.errors import BadRequestError, ConflictError, NotFoundError
from empora.core.scoping import exists_in_company
from empora.core.validation import parse_uuid, plain, validate
from empora.db.models import Branch, Employee, RemoteAreaPosting
from empora.field.remote_area import ORDER
from empora.field.remote_area import spans as site_spans

from .pay_lines import _require, with_csv
from .rules import approved_value

CLASSES = ('A', 'B', 'C', 'D', 'E')
FIELDS = ('id', 'employee_id', 'from_date', 'to_date', 'area_class', 'branch_id', 'province', 'district', 'local_body', 'note')


# ---------------------------------------------------------------- the deduction

def _rule(fy: FiscalYear) -> dict:
    return approved_value('tax.deductions', fy.end_ad) or {}


def _days(a: date, b: date) -> int:
    return (b - a).days + 1


def stretches(postings: list[dict], sites: list[tuple], fy: FiscalYear, rule: dict) -> list[dict]:
    """The days of the year with a class, in order: [{'from', 'to', 'days', 'class', 'source' ('posting' or 'site'),
    'posting', 'branch_id', 'amount' (Decimal), 'priced'}]. On each day the better class of the posting and the work
    site wins (a posting on a tie). `sites` are field.remote_area.spans: (from, to, class, branch_id)."""
    start, end = date.fromisoformat(fy.start_ad), date.fromisoformat(fy.end_ad)
    pieces = []
    for p in postings:
        lo, hi = max(p['from_date'], start), min(p['to_date'] or end, end)
        if lo <= hi:
            pieces.append((lo, hi, p['area_class'], 0, p, p.get('branch_id')))
    for lo, hi, cls, branch in sites:
        lo, hi = max(lo, start), min(hi, end)
        if lo <= hi:
            pieces.append((lo, hi, cls, 1, None, branch))
    cuts = sorted({x[0] for x in pieces} | {x[1] + timedelta(days=1) for x in pieces})
    out: list[dict] = []
    for a, nxt in zip(cuts, cuts[1:]):
        b = nxt - timedelta(days=1)
        cover = [x for x in pieces if x[0] <= a and x[1] >= b]
        if not cover:
            continue
        best = min(cover, key=lambda x: (ORDER.index(x[2]), x[3]))
        key = (best[2], best[3], best[4]['id'] if best[4] else None, best[5])
        if out and out[-1]['key'] == key and out[-1]['to'] + timedelta(days=1) == a:
            out[-1]['to'] = b
        else:
            out.append({'key': key, 'from': a, 'to': b, 'class': best[2], 'source': 'posting' if best[3] == 0 else 'site',
                        'posting': best[4], 'branch_id': best[5]})
    year_days = _days(start, end)
    amounts = rule.get('remoteArea') or {}
    prorate = rule.get('remoteAreaProrate', True)
    with localcontext(ENGINE_CONTEXT):
        for x in out:
            del x['key']
            x['days'] = _days(x['from'], x['to'])
            full = D(str(amounts.get(x['class'], 0)))
            x['amount'] = to_dp(full * D(x['days']) / D(year_days), 2) if prorate else full
            x['priced'] = x['class'] in amounts
    return out


def by_days(parts: list[dict], fy: FiscalYear) -> dict | None:
    """The engine's remoteAreaDays: {'days': {class: n}, 'fyDays': n}, or None without a classed day."""
    if not parts:
        return None
    days: dict[str, int] = {}
    for x in parts:
        days[x['class']] = days.get(x['class'], 0) + x['days']
    return {'days': days, 'fyDays': _days(date.fromisoformat(fy.start_ad), date.fromisoformat(fy.end_ad))}


def year_total(parts: list[dict], fy: FiscalYear, rule: dict) -> D:
    """The year's deduction from its stretches, exactly as the tax working works it out (rounded once)."""
    with localcontext(ENGINE_CONTEXT):
        return remote_area_deduction(rule.get('remoteArea') or {}, None, by_days(parts, fy), rule.get('remoteAreaProrate', True))


def _postings(company_id: str, fy: FiscalYear, employee_ids=None) -> dict[str, list[dict]]:
    qs = RemoteAreaPosting.objects.for_company(company_id).filter(
        Q(to_date__isnull=True) | Q(to_date__gte=fy.start_ad), from_date__lte=fy.end_ad)
    if employee_ids is not None:
        qs = qs.filter(employee_id__in=list(employee_ids))
    out: dict[str, list[dict]] = {}
    for p in qs.values(*FIELDS, branch_name=F('branch__name_en')):
        out.setdefault(str(p['employee_id']), []).append(p)
    return out


def classed(company_id: str, fy: FiscalYear, rule: dict, employee_ids=None) -> dict[str, list[dict]]:
    """{employee id: stretches} for everyone (or the given people) with a classed day in the year."""
    posted = _postings(company_id, fy, employee_ids)
    ids = (list(employee_ids) if employee_ids is not None
           else list(Employee.objects.for_company(company_id).values_list('id', flat=True)))
    sites = site_spans(company_id, ids, date.fromisoformat(fy.start_ad), date.fromisoformat(fy.end_ad))
    out = {}
    for eid in set(posted) | set(sites):
        parts = stretches(posted.get(eid, []), sites.get(eid, []), fy, rule)
        if parts:
            out[eid] = parts
    return out


def for_tax(company_id: str, employee_ids, fy: FiscalYear) -> dict[str, dict]:
    """{employee id: remoteAreaDays} for the engine, for the people with a classed day in the year (postings and work
    sites); the others keep their profile class."""
    return {eid: by_days(parts, fy) for eid, parts in classed(company_id, fy, _rule(fy), employee_ids).items()}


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
    by_emp = classed(company_id, fy, rule, [qy['employeeId']] if qy.get('employeeId') else None)
    branches = {b['id']: b for b in Branch.objects.for_company(company_id).values('id', 'province', 'district', 'municipality')}
    rows, unpriced, grand = [], set(), D(0)
    with localcontext(ENGINE_CONTEXT):
        for eid, parts in by_emp.items():
            e = people.get(eid)
            if not e:
                continue
            total = year_total(parts, fy, rule)
            grand += total
            for s in parts:
                p = s['posting']
                if p:
                    place = (p['province'], p['district'], p['local_body'])
                else:
                    br = branches.get(s['branch_id']) or {}
                    place = (br.get('province'), br.get('district'), br.get('municipality'))
                if not s['priced']:
                    unpriced.add(s['class'])
                rows.append({'employeeId': eid, 'empCode': e['emp_code'], 'name': e['name_en'], 'from': bs_iso(s['from']),
                             'to': bs_iso(s['to']), 'days': s['days'], 'province': place[0] or '', 'district': place[1] or '',
                             'localBody': place[2] or '', 'areaClass': s['class'], 'amount': to_fixed(s['amount'], 2),
                             'total': to_fixed(total, 2), 'source': 'Posting' if p else 'Work site'})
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
    if any(r['source'] != 'Profile class' for r in rows):
        notes.append("On each day the better class of a person's posting and work site counts; the total is rounded once, "
                     'as the tax working deducts it.')
    return with_csv(qy, {'filename': f"remote-area-employees-{fy.label.replace('/', '-')}", 'title': 'Remote Area Employees',
                         'subtitle': f'Fiscal year {fy.label}', 'fiscalYear': fy.label, 'notes': notes, 'columns': columns,
                         'rows': rows, 'footer': footer})


__all__ = ['by_days', 'classed', 'create_posting', 'delete_posting', 'for_tax', 'list_postings', 'remote_area_report',
           'stretches', 'update_posting', 'year_total']
