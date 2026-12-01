"""Festival allowance rules and their estimate (PS-4), as Rigo's Festival income form and Festival Bonus Estimation have
them, and a pay run that pays the estimate on its own, as HKU paid its Dashain bonus.

The amount is the sum of the rule's base heads (full monthly amounts of the salary in force on the eligibility date,
not prorated) x rate x the service fraction. Counting 'service_days' (Rigo's way, HKU's setting): days from joining to
the eligibility date (at most `full_after_days` of them), less the days the rule deducts (Rigo's "Days to deduct for
Workdays calculation"): unpaid leave days, absent days and stop payment days; full from `full_after_days`, else days /
`divisor_days`; nothing under `min_days`. Counting 'fy_months' (Labour Act s.37(3), Empora's count before rules):
months of service in the fiscal year / 12, with no days deducted.

The deductions over the days counted:
- unpaid: unpaid leave (whole, half and by the hour) and unpaid days off, as a pay run counts them;
- absent: Absent and Half Day days (what a pay run deducts beyond unpaid leave). A rule saved before this choice
  existed has none stored and deducts absent days together with unpaid days, as it always did;
- stop pay: days of a stop in force (PP-5), whether or not the stop deducts service. Attendance on stopped days is
  then not counted again.
HKU's Dashain allowance in Rigo deducts none of them.

The eligibility date (Rigo's "Eligibility date", any date of the year) is a day of the payment month unless the rule
names another month, or a festival day of Empora's public-holiday catalogue (shifts/holiday_catalog.py), which wins in
the years the catalogue dates it. HKU's Bhadra 2083 Dashain add-on counted service to 11 October 2026 (Ghatasthapana,
Ashwin 25), though paid in Bhadra.

The days are counted from joining, or (count_from 'last_transfer') from the later of joining, the last branch transfer
and the last rejoining: Rigo counted HKU's one 2026 branch transfer's service from the transfer.

The base heads are read on the eligibility date when it falls in the payment month (as rules always did); otherwise on
the payment month's last day, since Rigo works the amount out when it pays it, from the pay then in force.
"""
from __future__ import annotations

from datetime import date, timedelta
from decimal import localcontext
from typing import Any

from django.db import transaction
from django.db.models import Q
from rest_framework import serializers

from engines.bs_calendar import bs_month_bounds, fiscal_year
from engines.payroll.numeric import ENGINE_CONTEXT, D, dmin, paisa, to_fixed

from empora.core.audit import audit
from empora.core.auth import AuthUser, company_id_of
from empora.core.errors import BadRequestError, ConflictError, NotFoundError
from empora.core.validation import parse_uuid, plain, validate
from empora.db.models import CareerEvent, Employee, EmployeeAssignment, FestivalRule, SalaryAssignment
from empora.shifts.holiday_catalog import catalog_for, catalog_years, dated

from . import pay_stops
from .serializers import CODE_RE, TAX_RECOVERIES, fiscal_year as fy_field, text

RULE_FIELDS = ('id', 'code', 'name', 'base_codes', 'rate', 'bs_month', 'eligibility_day', 'counting', 'full_after_days',
               'divisor_days', 'min_days', 'deduct_unpaid', 'deduct_absent', 'deduct_stop_pay', 'exclude_leaving_before',
               'category_ids', 'pay_mode', 'active', 'eligibility_bs_month', 'eligibility_festival', 'count_from')
KEYS = {'code': 'code', 'name': 'name', 'baseCodes': 'base_codes', 'rate': 'rate', 'bsMonth': 'bs_month',
        'eligibilityDay': 'eligibility_day', 'counting': 'counting', 'fullAfterDays': 'full_after_days',
        'divisorDays': 'divisor_days', 'minDays': 'min_days', 'deductUnpaid': 'deduct_unpaid', 'deductAbsent': 'deduct_absent',
        'deductStopPay': 'deduct_stop_pay', 'excludeLeavingBefore': 'exclude_leaving_before', 'categoryIds': 'category_ids',
        'payMode': 'pay_mode', 'active': 'active', 'eligibilityMonth': 'eligibility_bs_month',
        'eligibilityFestival': 'eligibility_festival', 'countFrom': 'count_from'}


def festival_days() -> list[dict]:
    """The festival days an eligibility date can follow: the catalogue's dated days, one per key."""
    seen: dict[str, str] = {}
    for year in catalog_years():
        for e in dated(catalog_for(year) or ()):
            seen.setdefault(e.key, e.name_en)
    return [{'key': k, 'name': n} for k, n in seen.items()]


class FestivalRuleIn(serializers.Serializer):
    code = text(regex=CODE_RE)
    name = text(min=1, max=120)
    baseCodes = serializers.ListField(child=text(regex=CODE_RE), min_length=1, max_length=20, default=lambda: ['BASIC'])
    rate = serializers.DecimalField(max_digits=7, decimal_places=4, min_value=D('0.0001'), max_value=D('10'), default=D('1'))
    bsMonth = serializers.IntegerField(min_value=1, max_value=12)
    eligibilityDay = serializers.IntegerField(min_value=1, max_value=32, default=1)
    eligibilityMonth = serializers.IntegerField(min_value=1, max_value=12, allow_null=True, default=None)
    eligibilityFestival = serializers.CharField(max_length=60, allow_null=True, default=None)
    countFrom = serializers.ChoiceField(('join', 'last_transfer'), default='join')
    counting = serializers.ChoiceField(('service_days', 'fy_months'), default='service_days')
    fullAfterDays = serializers.IntegerField(min_value=1, max_value=3660, default=365)
    divisorDays = serializers.IntegerField(min_value=1, max_value=3660, default=365)
    minDays = serializers.IntegerField(min_value=0, max_value=3660, default=0)
    deductUnpaid = serializers.BooleanField(default=False)
    deductAbsent = serializers.BooleanField(default=False)
    deductStopPay = serializers.BooleanField(default=False)
    excludeLeavingBefore = serializers.BooleanField(default=True)
    categoryIds = serializers.ListField(child=serializers.UUIDField(), max_length=50, default=list)
    payMode = serializers.ChoiceField(('with_salary', 'separate'), default='separate')
    active = serializers.BooleanField(default=True)

    def validate_eligibilityFestival(self, v):
        if v is not None and v not in {d['key'] for d in festival_days()}:
            raise serializers.ValidationError('not a festival day of the holiday calendar')
        return v


class FestivalRulePatchIn(FestivalRuleIn):
    """Any of the fields; what is left out keeps its value (the code never changes)."""

    def get_fields(self):
        fields = super().get_fields()
        fields.pop('code')
        for f in fields.values():
            f.required = False
            f.default = serializers.empty
        return fields


class EstimateQueryIn(serializers.Serializer):
    fiscalYearStart = fy_field(required=False)
    search = text(max=100, required=False)
    format = serializers.ChoiceField(('json', 'csv'), default='json')


class FestivalRunIn(serializers.Serializer):
    periodId = serializers.UUIDField()
    fiscalYearStart = fy_field(required=False)
    taxRecovery = serializers.ChoiceField(TAX_RECOVERIES, required=False)


def _rules(company_id: str):
    return FestivalRule.objects.for_company(company_id)


def deducts_absent(r: dict) -> bool:
    """Whether a rule deducts absent days; a rule saved before the choice existed does so with its unpaid days."""
    return bool(r['deduct_unpaid'] if r.get('deduct_absent') is None else r['deduct_absent'])


def _rule_out(r: dict) -> dict:
    return {**{k: r[col] for k, col in KEYS.items()}, 'id': str(r['id']), 'rate': to_fixed(D(r['rate']), 4),
            'deductAbsent': deducts_absent(r), 'categoryIds': [str(c) for c in r['category_ids']]}


def _require(user: AuthUser) -> None:
    from .services import require_payroll
    require_payroll(user)


def list_rules(user: AuthUser) -> dict:
    _require(user)
    return {'rules': [_rule_out(r) for r in _rules(company_id_of(user)).order_by('code').values(*RULE_FIELDS)],
            'festivalDays': festival_days()}


@transaction.atomic
def create_rule(user: AuthUser, body: dict) -> dict:
    _require(user)
    b = plain(validate(FestivalRuleIn, body))
    cid = company_id_of(user)
    if _rules(cid).filter(code=b['code']).exists():
        raise ConflictError(f"a festival rule {b['code']} already exists")
    r = FestivalRule.objects.create(company_id=cid, **{col: b[k] for k, col in KEYS.items()})
    audit('create', 'festival_rule', actor_id=user.id, row_id=str(r.pk), after=b)
    return {'id': str(r.pk)}


@transaction.atomic
def update_rule(user: AuthUser, id_: str, body: dict) -> dict:
    _require(user)
    b = plain(validate(FestivalRulePatchIn, body))
    found = _rules(company_id_of(user)).filter(pk=parse_uuid(id_))
    before = found.values(*RULE_FIELDS).first()
    if not before:
        raise NotFoundError('festival rule not found')
    changes = {col: b[k] for k, col in KEYS.items() if k in b}
    if changes and before['deduct_absent'] is None and 'deduct_absent' not in changes:
        # Saved before the absent choice existed: it keeps deducting absent days as it did, now stored.
        changes['deduct_absent'] = before['deduct_unpaid']
    if changes:
        found.update(**changes)
    audit('update', 'festival_rule', actor_id=user.id, row_id=id_, before=_rule_out(before), after=b)
    return {'ok': True}


def _get_rule(company_id: str, id_: str) -> dict:
    r = _rules(company_id).filter(pk=parse_uuid(id_)).values(*RULE_FIELDS).first()
    if not r:
        raise NotFoundError('festival rule not found')
    return r


def _month(fy_start: int, bs_month: int) -> tuple[date, date]:
    """A BS month of a fiscal year (Shrawan to Chaitra fall in the first BS year, Baisakh to Ashadh in the next)."""
    b = bs_month_bounds(fy_start if bs_month >= 4 else fy_start + 1, bs_month)
    return date.fromisoformat(str(b['startAd'])), date.fromisoformat(str(b['endAd']))


def _festival_on(key: str, fy_start: int) -> tuple[date, str] | None:
    """A catalogue festival day in a fiscal year, with its name; None where the catalogue has no date for it."""
    for year, months in ((fy_start, range(4, 13)), (fy_start + 1, range(1, 4))):
        for e in dated(catalog_for(year) or ()):
            if e.key == key and e.bs[0] in months:
                return date.fromisoformat(e.ad), e.name_en
    return None


def eligibility(rule: dict, fy_start: int) -> tuple[date, str]:
    """The rule's eligibility date in a fiscal year and the festival it is, if any: the festival day where the catalogue
    dates it, else the rule's day of its eligibility month (the payment month unless it names another), or the
    month's last day when the month is shorter."""
    if rule.get('eligibility_festival'):
        hit = _festival_on(rule['eligibility_festival'], fy_start)
        if hit:
            return hit
    start, end = _month(fy_start, rule.get('eligibility_bs_month') or rule['bs_month'])
    return min(start + timedelta(days=rule['eligibility_day'] - 1), end), ''


def eligibility_date(rule: dict, fy_start: int) -> date:
    return eligibility(rule, fy_start)[0]


def base_date(rule: dict, fy_start: int, on: date) -> date:
    """The day the base heads are read on: the eligibility date when it falls in the payment month, else the payment
    month's last day (Rigo works the amount out when it pays it, from the pay then in force)."""
    start, end = _month(fy_start, rule['bs_month'])
    return on if start <= on <= end else end


def _moved(company_id: str, ids: list, on: date) -> dict[str, date]:
    """Each employee's last branch transfer or rejoining on or before a date (not cancelled)."""
    out: dict[str, date] = {}
    for ev in (CareerEvent.objects.for_company(company_id).filter(employee_id__in=ids, effective_date__lte=on)
               .filter(Q(kind=CareerEvent.Kind.REHIRE) | Q(kind=CareerEvent.Kind.TRANSFER, details__has_key='branchId'))
               .exclude(status=CareerEvent.Status.CANCELLED).values('employee_id', 'effective_date')):
        k = str(ev['employee_id'])
        out[k] = max(out.get(k, ev['effective_date']), ev['effective_date'])
    return out


def _as_date(v: Any) -> date | None:
    return v if isinstance(v, date) or v is None else date.fromisoformat(str(v))


def _latest(rows: list[dict], on: date) -> dict | None:
    """Of an employee's rows, the one in force on a date, else the latest that started before it."""
    before = [r for r in rows if r['valid'].lower is not None and r['valid'].lower <= on]
    return max(before, key=lambda r: r['valid'].lower) if before else None


def _deducted(rule: dict, employee_id: str, start: date, end: date, stops) -> tuple[D, D, D]:
    """(unpaid, absent, stop pay) days the rule deducts from the days counted, [start, end]. With stop pay deducted,
    attendance on the stopped days is not counted again."""
    from .runs import _attendance_in
    unpaid = absent = stopped = D(0)
    windows = [(start.isoformat(), end.isoformat())]
    if rule['deduct_stop_pay'] and stops:
        windows = pay_stops.paid_windows(start.isoformat(), end.isoformat(), stops)
        counted = sum(((date.fromisoformat(b) - date.fromisoformat(a)).days + 1 for a, b in windows), 0)
        stopped = D((end - start).days + 1 - counted)
    with_absent = deducts_absent(rule)
    if (rule['deduct_unpaid'] or with_absent) and windows:
        # A pay run's loss of pay without its absent part is the unpaid leave; the rest is absence.
        leave = D(_attendance_in(employee_id, windows, no_absent_deduction=True)['lop'])
        if rule['deduct_unpaid']:
            unpaid = leave
        if with_absent:
            absent = D(_attendance_in(employee_id, windows)['lop']) - leave
    return unpaid, absent, stopped


def estimate_rows(company_id: str, rule: dict, fy_start: int, *, search: str | None = None,
                  employee_ids: list[str] | None = None) -> list[dict]:
    from .runs import months_between
    fy = fiscal_year(fy_start)
    fy_from, fy_to = date.fromisoformat(fy.start_ad), date.fromisoformat(fy.end_ad)
    on = eligibility_date(rule, fy_start)
    paid_on = base_date(rule, fy_start, on)
    emps = (Employee.objects.for_company(company_id).filter(Q(exit_date__isnull=True) | Q(exit_date__gte=fy_from))
            .filter(Q(join_date__isnull=True) | Q(join_date__lte=fy_to)))
    if employee_ids is not None:
        emps = emps.filter(pk__in=employee_ids)
    if search:
        emps = emps.filter(Q(emp_code__icontains=search) | Q(name_en__icontains=search))
    emps = list(emps.order_by('emp_code').values('id', 'emp_code', 'name_en', 'join_date', 'exit_date'))
    ids = [e['id'] for e in emps]
    places: dict[str, list[dict]] = {}
    for a in (EmployeeAssignment.objects.for_company(company_id).filter(employee_id__in=ids)
              .values('employee_id', 'valid', 'worker_category_id', 'branch__name_en', 'org_unit__name_en')):
        places.setdefault(str(a['employee_id']), []).append(a)
    salaries: dict[str, list[dict]] = {}
    for s in SalaryAssignment.objects.for_company(company_id).filter(employee_id__in=ids).values('employee_id', 'valid', 'base_amounts'):
        salaries.setdefault(str(s['employee_id']), []).append(s)
    categories = {str(c) for c in rule['category_ids']}
    moved = _moved(company_id, ids, on) if rule.get('count_from') == 'last_transfer' else {}
    stops = (pay_stops.stopped_ranges(company_id, ids, on - timedelta(days=rule['full_after_days'] - 1), on)
             if rule['deduct_stop_pay'] and rule['counting'] == 'service_days' else {})
    out = []
    with localcontext(ENGINE_CONTEXT):
        for e in emps:
            eid = str(e['id'])
            joined, leaves = _as_date(e['join_date']), _as_date(e['exit_date'])
            place = _latest(places.get(eid, []), on) or {}
            sal = _latest(salaries.get(eid, []), paid_on)
            base = D(0)
            for code in rule['base_codes']:
                base = base + D(((sal or {}).get('base_amounts') or {}).get(code) or 0)
            row = {'employeeId': eid, 'empCode': e['emp_code'], 'name': e['name_en'], 'branch': place.get('branch__name_en') or '',
                   'department': place.get('org_unit__name_en') or '', 'joinDate': joined.isoformat() if joined else '',
                   'exitDate': leaves.isoformat() if leaves else '', 'countedFrom': '', 'fullDays': 0, 'unpaidDays': '0.00', 'absentDays': '0.00',
                   'stopPayDays': '0.00', 'eligibleDays': '0.00',
                   'base': to_fixed(base, 2), 'remark': 'Excluded', 'reason': '', 'amount': '0.00'}
            out.append(row)
            start = joined or fy_from
            if moved.get(eid) and moved[eid] > start:
                start = moved[eid]
            row['countedFrom'] = start.isoformat()
            if categories and str(place.get('worker_category_id')) not in categories:
                row['reason'] = 'worker category not in the rule'
            elif sal is None or base <= 0:
                row['reason'] = 'no salary on the eligibility date' if paid_on == on else 'no salary in the payment month'
            elif start > on:
                row['reason'] = 'joined after the eligibility date'
            elif rule['exclude_leaving_before'] and leaves and leaves < on:
                row['reason'] = 'leaves before the eligibility date'
            if row['reason']:
                continue
            if rule['counting'] == 'fy_months':
                begin, stop = max(start, fy_from), min(leaves or fy_to, fy_to)
                fraction = D(min(12, months_between(begin.isoformat(), stop.isoformat()))) / D(12)
                row['fullDays'] = (stop - begin).days + 1
                row['eligibleDays'] = to_fixed(D(row['fullDays']), 2)
            else:
                days = (on - start).days + 1
                window = min(days, rule['full_after_days'])
                unpaid, absent, stopped = _deducted(rule, eid, on - timedelta(days=window - 1), on, stops.get(eid))
                eligible = D(window) - unpaid - absent - stopped
                row.update(fullDays=days, unpaidDays=to_fixed(unpaid, 2), absentDays=to_fixed(absent, 2),
                           stopPayDays=to_fixed(stopped, 2), eligibleDays=to_fixed(eligible, 2))
                if eligible < rule['min_days']:
                    row['reason'] = f"under {rule['min_days']} days of service"
                    continue
                fraction = D(1) if eligible >= rule['full_after_days'] else dmin(D(1), eligible / D(rule['divisor_days']))
            row['amount'] = to_fixed(paisa(base * D(rule['rate']) * fraction), 2)
            row['remark'] = 'Full' if fraction >= 1 else 'Pro rata'
    return out


def for_run(company_id: str, fy_start: int, employee_ids: list[str]) -> dict[str, dict]:
    """Each employee's festival allowance under the active rules (the first, by code, that covers them), for a pay run:
    {employee id: {'rule', 'name', 'month', 'separate', 'amount', 'text'}}. Empty without an active rule."""
    rules = list(_rules(company_id).filter(active=True).order_by('code').values(*RULE_FIELDS))
    out: dict[str, dict] = {}
    for rule in rules:
        left = [e for e in employee_ids if e not in out]
        if not left:
            break
        for r in estimate_rows(company_id, rule, fy_start, employee_ids=left):
            if r['reason'] == 'worker category not in the rule':
                continue
            text_ = (f"{rule['name']}: {', '.join(rule['base_codes'])} {r['base']} x {to_fixed(D(rule['rate']), 4).rstrip('0').rstrip('.')}"
                     f" x {r['eligibleDays']} days ({r['remark'].lower()}) = {r['amount']}" if r['remark'] != 'Excluded'
                     else f"{rule['name']}: excluded, {r['reason']}")
            out[r['employeeId']] = {'rule': rule['code'], 'name': rule['name'], 'month': rule['bs_month'],
                                    'separate': rule['pay_mode'] == 'separate', 'amount': r['amount'], 'text': text_}
    return out


ESTIMATE_COLUMNS = [{'key': k, 'header': h} for k, h in (
    ('empCode', 'Code'), ('name', 'Name'), ('branch', 'Branch'), ('department', 'Department'), ('joinDate', 'Joined'),
    ('exitDate', 'Leaves'), ('countedFrom', 'Counted from'), ('fullDays', 'Days of service'), ('unpaidDays', 'Unpaid days'), ('absentDays', 'Absent days'),
    ('stopPayDays', 'Stop pay days'), ('eligibleDays', 'Eligible days'),
    ('base', 'Base'), ('remark', 'Remark'), ('reason', 'Why excluded'), ('amount', 'Amount'))]


def estimate(user: AuthUser, id_: str, query: dict) -> dict:
    """Rigo's Festival Bonus Estimation: per employee, the days counted and the amount the rule pays."""
    from .tax_savings import current_fiscal_year_start
    _require(user)
    q = validate(EstimateQueryIn, query)
    cid = company_id_of(user)
    rule = _get_rule(cid, id_)
    fy = q.get('fiscalYearStart') or current_fiscal_year_start()
    rows = estimate_rows(cid, rule, fy, search=q.get('search'))
    on, festival_name = eligibility(rule, fy)
    if q['format'] == 'csv':
        audit('export', 'festival_rule', actor_id=user.id, row_id=str(rule['id']), after={'fiscalYearStart': fy, 'rows': len(rows)})
    total = D(0)
    for r in rows:
        total = total + D(r['amount'])
    return {'format': q['format'], 'filename': f"festival-{rule['code'].lower()}-{fy}", 'columns': ESTIMATE_COLUMNS,
            'rows': rows, 'rule': _rule_out(rule), 'eligibilityDate': on.isoformat(), 'eligibilityFestival': festival_name,
            'baseDate': base_date(rule, fy, on).isoformat(), 'fiscalYearStart': fy, 'total': to_fixed(total, 2)}


def create_festival_run(user: AuthUser, id_: str, body: dict) -> dict:
    """An off-cycle pay run that pays the rule's estimate as the festival allowance (FESTIVAL), so the regular run sees
    it paid; it withholds the tax the payment causes (PS-1)."""
    from .services import add_inputs, create_run
    from .tax_savings import current_fiscal_year_start
    _require(user)
    b = plain(validate(FestivalRunIn, body))
    cid = company_id_of(user)
    rule = _get_rule(cid, id_)
    fy = b.get('fiscalYearStart') or current_fiscal_year_start()
    pay = [r for r in estimate_rows(cid, rule, fy) if D(r['amount']) > 0]
    if not pay:
        raise BadRequestError('the rule pays no one in this fiscal year')
    with transaction.atomic():
        run = create_run(user, {'periodId': b['periodId'], 'runType': 'off_cycle', 'employeeIds': [r['employeeId'] for r in pay],
                                'notes': f"{rule['name']} (festival rule {rule['code']}, FY {fy})",
                                **({'taxRecovery': b['taxRecovery']} if b.get('taxRecovery') else {})})
        add_inputs(user, run['id'], {'inputs': [
            {'employeeId': r['employeeId'], 'componentCode': 'FESTIVAL', 'amount': r['amount'],
             'note': f"{rule['code']}: {r['remark'].lower()}, {r['eligibleDays']} days"} for r in pay]})
    total = D(0)
    for r in pay:
        total = total + D(r['amount'])
    return {'id': run['id'], 'employees': len(pay), 'total': to_fixed(total, 2)}
