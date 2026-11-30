"""
Per-employee attendance rules, as Rigo's Attendance Permission and Rules (AT-10; docs/rigo-parity/04-attendance-time.md).

One row per employee (employee_attendance_rule): ATT Mode (Auto or Manual), the check-in channels (Web Check In,
Mobile Check In, Field Check In), Geofencing (forced: a phone or browser punch outside the location is refused), Save
Location (a phone or browser punch must carry its location), No Late E-Mail, Skip in Att Report, No Absent Deduction,
Skip Penalty, and the day and month grace minutes for check-in and check-out. A channel or a grace left empty follows
the company default: the channel is allowed, the grace is the late penalty policy's. No row at all is the same as an
empty row. The Device ID shown with them is the person's terminal user number at their branch (branch_device_user,
workforce/shopfloor.py), edited through that module.

Where the rules apply:
- POST /punch (punch/services.py) refuses a web or mobile punch when that channel is off, and applies forced
  geofencing and Save Location; a field visit's clock-in (field/services.py) is refused when Field Check In is off.
  Terminal, kiosk and manual punches are never refused here.
- The pay run (payroll/runs.py) counts no loss of pay for Absent and HalfDay days when No Absent Deduction is set.
- The late penalty calculation (late_penalty.py) leaves out people with Skip Penalty and uses their own grace.
- The attendance reports (reports/service.py: daily, late and early, exceptions) leave out Skip in Att Report people.
- The late check-in reminder (AT-14) leaves out No Late E-Mail people: no_late_reminder_ids().

A CSV with Rigo's column names imports the rules for many people at once; past the second-approval limits
(second_approval.py) it waits for a second HR user, as an attendance upload does.

Public interface:
- RULE_FIELDS, empty_rule(), effective(company_id, employee_id), rules_by_employee(company_id, ids)
- assert_channel_allowed(company_id, employee_id, channel), ids_with(company_id, field), no_late_reminder_ids(company_id)
- list_rules(user, query), get_rule(user, employee_id), put_rule(user, employee_id, body)
- RULES_TEMPLATE, check_rules(company_id, csv, self_employee_id), rules_check(user, body), rules_import(user, body),
  apply_rules_import(...)
"""
from __future__ import annotations

import re
from decimal import Decimal

from django.db import transaction
from django.db.models import F, OuterRef, Q, Subquery
from django.db.models.functions import Now
from rest_framework import serializers

from empora.core.audit import audit
from empora.core.auth import AuthUser, assert_not_self, company_id_of, has_module
from empora.core.clock import npt_today
from empora.core.collation import collate_key
from empora.core.errors import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from empora.core.validation import parse_uuid, plain, validate
from empora.db.models import Branch, BranchDeviceUser, Employee, EmployeeAssignment, EmployeeAttendanceRule

# ---------------------------------------------------------------- the rule

# (API key, column, Rigo's name)
RULE_FIELDS = (
    ('attendanceMode', 'attendance_mode', 'ATT Mode'),
    ('webClockIn', 'web_clock_in', 'Web Check In'),
    ('mobileClockIn', 'mobile_clock_in', 'Mobile Check In'),
    ('fieldClockIn', 'field_clock_in', 'Field Check In'),
    ('forceGeofence', 'force_geofence', 'Geofencing'),
    ('saveLocation', 'save_location', 'Save Location'),
    ('noLateReminder', 'no_late_reminder', 'No Late E-Mail'),
    ('skipInReports', 'skip_in_reports', 'Skip in Att Report'),
    ('noAbsentDeduction', 'no_absent_deduction', 'No Absent Deduction'),
    ('skipLatePenalty', 'skip_late_penalty', 'Skip Penalty'),
    ('dayGraceInMin', 'day_grace_in_min', 'Day Grace In'),
    ('dayGraceOutMin', 'day_grace_out_min', 'Day Grace Out'),
    ('monthGraceInMin', 'month_grace_in_min', 'Month Grace In'),
    ('monthGraceOutMin', 'month_grace_out_min', 'Month Grace Out'),
    ('otPolicy', 'ot_policy', 'Auto OT Rule'),
)
KEY_TO_COLUMN = {k: c for k, c, _ in RULE_FIELDS}
COLUMNS = tuple(c for _, c, _ in RULE_FIELDS)
CHANNELS = {'web': 'webClockIn', 'mobile': 'mobileClockIn', 'field': 'fieldClockIn'}
CHANNEL_OFF_MESSAGE = {'web': 'Clocking in from a browser is off for you. Use the Empora app on your phone, or ask HR.',
                       'mobile': 'Clocking in from the app on a phone is off for you. Ask HR.'}
CHANNEL_NAME = {'web': 'Web check-in', 'mobile': 'Mobile check-in', 'field': 'Field check-in'}
NULLABLE = {'webClockIn', 'mobileClockIn', 'fieldClockIn', 'dayGraceInMin', 'dayGraceOutMin', 'monthGraceInMin',
            'monthGraceOutMin', 'otPolicy'}
# Columns a rules file may carry (the Auto OT Rule is set on the page, one person at a time).
CSV_FIELDS = tuple(f for f in RULE_FIELDS if f[0] != 'otPolicy')
DAY_GRACE_MAX, MONTH_GRACE_MAX = 240, 3000


def _grace(maximum: int) -> serializers.IntegerField:
    return serializers.IntegerField(min_value=0, max_value=maximum, allow_null=True, required=False, default=None)


def _channel() -> serializers.BooleanField:
    return serializers.BooleanField(allow_null=True, required=False, default=None)


class OtRuleIn(serializers.Serializer):
    """Auto OT Rule: the values that replace the company's attendance policy for this person (a value left out follows
    the company). The statutory caps (Labour Act 2074 Sec 30(1): 4 hours a day, 24 a week) are never raised, and the
    multiplier is never below Sec 31(1)'s 1.5."""
    otMinThresholdMin = serializers.IntegerField(min_value=0, max_value=240, required=False, allow_null=True)
    otRoundingMin = serializers.IntegerField(min_value=0, max_value=60, required=False, allow_null=True)
    otCapDayMin = serializers.IntegerField(min_value=0, max_value=240, required=False, allow_null=True)
    otCapWeekMin = serializers.IntegerField(min_value=0, max_value=1440, required=False, allow_null=True)
    multiplier = serializers.DecimalField(max_digits=4, decimal_places=2, min_value=Decimal('1.5'),
                                          max_value=Decimal('5'), required=False, allow_null=True,
                                          coerce_to_string=False)

    def to_representation(self, instance):
        return instance

    def to_internal_value(self, data):
        v = super().to_internal_value(data)
        return {k: (float(x) if isinstance(x, Decimal) else x) for k, x in v.items() if x is not None}


class RuleIn(serializers.Serializer):
    attendanceMode = serializers.ChoiceField(EmployeeAttendanceRule.Mode.values, default='auto')
    webClockIn = _channel()
    mobileClockIn = _channel()
    fieldClockIn = _channel()
    forceGeofence = serializers.BooleanField(default=False)
    saveLocation = serializers.BooleanField(default=False)
    noLateReminder = serializers.BooleanField(default=False)
    skipInReports = serializers.BooleanField(default=False)
    noAbsentDeduction = serializers.BooleanField(default=False)
    skipLatePenalty = serializers.BooleanField(default=False)
    dayGraceInMin = _grace(DAY_GRACE_MAX)
    dayGraceOutMin = _grace(DAY_GRACE_MAX)
    monthGraceInMin = _grace(MONTH_GRACE_MAX)
    monthGraceOutMin = _grace(MONTH_GRACE_MAX)
    otPolicy = OtRuleIn(required=False, allow_null=True, default=None)

    def validate_otPolicy(self, v):
        return v or None                   # a rule that sets nothing is the company's


class RulesQuery(serializers.Serializer):
    branchId = serializers.UUIDField(required=False)
    orgUnitId = serializers.UUIDField(required=False)
    employeeId = serializers.UUIDField(required=False)
    tab = serializers.ChoiceField(('all', 'web', 'mobile', 'field', 'noLateEmail', 'skipInReport', 'geofence',
                                   'noAbsentDeduction', 'skipPenalty'), default='all')
    q = serializers.CharField(max_length=100, required=False, allow_blank=True)


class RulesCsvIn(serializers.Serializer):
    csv = serializers.CharField(min_length=1, max_length=1_000_000, trim_whitespace=False)
    filename = serializers.CharField(max_length=200, required=False, allow_blank=True, trim_whitespace=False)


class RulesImportIn(RulesCsvIn):
    reason = serializers.CharField(min_length=5, max_length=300)


def empty_rule() -> dict:
    """The rule of someone with no row: every channel and grace follows the company default, every switch is off."""
    return plain(validate(RuleIn, {}))


def _from_row(row: dict | None) -> dict:
    if not row:
        return empty_rule()
    return {k: row[c] for k, c, _ in RULE_FIELDS}


def rules_by_employee(company_id: str, employee_ids) -> dict[str, dict]:
    """Each listed employee's stored rule (the empty rule for someone with no row)."""
    ids = [str(i) for i in employee_ids]
    found = {str(r['employee_id']): _from_row(r) for r in EmployeeAttendanceRule.objects.for_company(company_id)
             .filter(employee_id__in=ids).values('employee_id', *COLUMNS)}
    return {i: found.get(i) or empty_rule() for i in ids}


def _channel_defaults(company_id: str, branch_id: str | None) -> dict:
    """The channels a person without their own switch gets: the branch's switch, else the company's attendance policy
    (AD-6; a company that never saved the policy allows both)."""
    from empora.attendance.repo import attendance_policy
    policy = attendance_policy(company_id)
    out = {'webClockIn': policy.get('webClockIn') is not False, 'mobileClockIn': policy.get('mobileClockIn') is not False,
           'fieldClockIn': True}
    if branch_id:
        row = Branch.objects.for_company(company_id).filter(pk=branch_id).values('web_clock_in', 'mobile_clock_in').first()
        if row:
            for key, col in (('webClockIn', 'web_clock_in'), ('mobileClockIn', 'mobile_clock_in')):
                if row[col] is not None:
                    out[key] = row[col]
    return out


def _fill(rule: dict, defaults: dict) -> dict:
    return {**rule, **{k: defaults[k] for k in CHANNELS.values() if rule[k] is None}}


def effective(company_id: str, employee_id: str, branch_id: str | None = None) -> dict:
    """One employee's rule with the defaults filled in: the person's own switch, else their branch's, else the company's."""
    r = rules_by_employee(company_id, [employee_id])[str(employee_id)]
    return _fill(r, _channel_defaults(company_id, branch_id))


def ids_with(company_id: str, field: str) -> set[str]:
    """Employees of the company whose rule has this switch on (a column name: 'skip_in_reports', ...)."""
    if field not in COLUMNS:
        raise ValueError(field)
    return {str(i) for i in EmployeeAttendanceRule.objects.for_company(company_id).filter(**{field: True})
            .values_list('employee_id', flat=True)}


def no_late_reminder_ids(company_id: str) -> set[str]:
    """People the late check-in reminder skips (Rigo "No Late E-Mail")."""
    return ids_with(company_id, 'no_late_reminder')


def assert_channel_allowed(company_id: str, employee_id: str, channel: str, branch_id: str | None = None) -> dict:
    """Refuse a punch through a channel switched off for the person, their branch or the company ('web', 'mobile' or
    'field'); returns their rule."""
    r = effective(company_id, employee_id, branch_id)
    if not r[CHANNELS[channel]]:
        if channel in ('web', 'mobile'):
            raise ForbiddenError(CHANNEL_OFF_MESSAGE[channel], {'code': 'channel_off', 'channel': channel})
        raise ForbiddenError(f'{CHANNEL_NAME[channel]} is not allowed for you. Use the attendance terminal, or ask HR.',
                             {'code': 'channel_off', 'channel': channel})
    return r


# ---------------------------------------------------------------- the page

def _require(user: AuthUser) -> str:
    if not has_module(user, 'attendance'):
        raise ForbiddenError('requires role hr or attendance_admin')
    return company_id_of(user)


def _placement(company_id: str, field: str):
    today = npt_today()
    return Subquery(EmployeeAssignment.objects.for_company(company_id)
                    .filter(employee_id=OuterRef('pk'), valid__contains=today).values(field)[:1])


def _device_pins(company_id: str, employee_ids) -> dict[tuple[str, str], str]:
    """(employee, branch) -> the terminal user number that holds today."""
    today = npt_today()
    return {(str(r['employee_id']), str(r['branch_id'])): r['device_user_pin'] for r in
            BranchDeviceUser.objects.for_company(company_id).filter(employee_id__in=list(employee_ids), valid__contains=today)
            .values('employee_id', 'branch_id', 'device_user_pin')}


TAB_TEST = {
    'all': lambda r: True,
    'web': lambda r: r['effective']['webClockIn'],
    'mobile': lambda r: r['effective']['mobileClockIn'],
    'field': lambda r: r['effective']['fieldClockIn'],
    'noLateEmail': lambda r: r['rule']['noLateReminder'],
    'skipInReport': lambda r: r['rule']['skipInReports'],
    'geofence': lambda r: r['rule']['forceGeofence'],
    'noAbsentDeduction': lambda r: r['rule']['noAbsentDeduction'],
    'skipPenalty': lambda r: r['rule']['skipLatePenalty'],
}


def _rows(company_id: str, people: list[dict]) -> list[dict]:
    rules = rules_by_employee(company_id, [e['id'] for e in people])
    pins = _device_pins(company_id, [e['id'] for e in people])
    defaults: dict = {}
    out = []
    for e in people:
        eid = str(e['id'])
        r = rules[eid]
        branch = str(e['branch_id']) if e['branch_id'] else None
        if branch not in defaults:
            defaults[branch] = _channel_defaults(company_id, branch)
        out.append({'employeeId': eid, 'empCode': e['emp_code'], 'name': e['name_en'], 'branchId': branch,
                    'branch': e['branch_name'], 'department': e['unit_name'],
                    'deviceId': pins.get((eid, branch)) if branch else None,
                    'rule': r, 'effective': _fill(r, defaults[branch])})
    return out


def _people(company_id: str):
    return (Employee.objects.for_company(company_id).filter(status=Employee.Status.ACTIVE)
            .annotate(branch_id=_placement(company_id, 'branch_id'), branch_name=_placement(company_id, 'branch__name_en'),
                      org_unit_id=_placement(company_id, 'org_unit_id'),
                      unit_name=_placement(company_id, 'org_unit__name_en')))


def list_rules(user: AuthUser, query: dict) -> dict:
    """GET /attendance-tools/rules: active employees with their rules and Device ID, Rigo's tabs with their counts."""
    company_id = _require(user)
    q = plain(validate(RulesQuery, query))
    people = _people(company_id)
    if q.get('branchId'):
        people = people.filter(branch_id=q['branchId'])
    if q.get('orgUnitId'):
        from empora.reports.people import _subtree
        people = people.filter(org_unit_id__in=_subtree(company_id, q['orgUnitId']))
    if q.get('employeeId'):
        people = people.filter(pk=q['employeeId'])
    if (q.get('q') or '').strip():
        s = q['q'].strip()
        people = people.filter(Q(name_en__icontains=s) | Q(emp_code__icontains=s))
    rows = _rows(company_id, list(people.values('id', 'emp_code', 'name_en', 'branch_id', 'branch_name', 'unit_name')))
    rows.sort(key=lambda r: collate_key(r['empCode']))
    counts = {tab: sum(1 for r in rows if test(r)) for tab, test in TAB_TEST.items()}
    return {'rows': [r for r in rows if TAB_TEST[q['tab']](r)], 'counts': counts, 'today': npt_today().isoformat()}


def _employee(company_id: str, employee_id: str) -> dict:
    e = (_people(company_id).filter(pk=parse_uuid(employee_id))
         .values('id', 'emp_code', 'name_en', 'branch_id', 'branch_name', 'unit_name').first())
    if not e:
        raise NotFoundError('employee not found')
    return e


def get_rule(user: AuthUser, employee_id: str) -> dict:
    """GET /attendance-tools/rules/<employeeId>: one person's rules (the Workforce card on their record)."""
    company_id = _require(user)
    return {'row': _rows(company_id, [_employee(company_id, employee_id)])[0]}


def _save(company_id: str, employee_id: str, after: dict, actor_id: str) -> tuple[dict, dict]:
    before = rules_by_employee(company_id, [employee_id])[str(employee_id)]
    values = {KEY_TO_COLUMN[k]: v for k, v in after.items()}
    EmployeeAttendanceRule.objects.for_company(company_id).update_or_create(employee_id=employee_id,
                                                    defaults={**values, 'updated_at': Now(), 'updated_by_id': actor_id})
    return before, after


def put_rule(user: AuthUser, employee_id: str, body: dict) -> dict:
    """PUT /attendance-tools/rules/<employeeId>: the whole rule (a key left out goes back to its default)."""
    company_id = _require(user)
    e = _employee(company_id, employee_id)
    assert_not_self(user, e['id'])
    b = plain(validate(RuleIn, body))
    with transaction.atomic():
        before, after = _save(company_id, str(e['id']), b, user.id)
        if before != after:
            audit('update', 'employee_attendance_rule', actor_id=user.id, row_id=str(e['id']), before=before, after=after)
        if before.get('otPolicy') != after.get('otPolicy'):
            recompute_month(str(e['id']))
    return get_rule(user, str(e['id']))


def recompute_month(employee_id: str) -> None:
    """Queue the person's days of this BS month up to today, so a changed overtime rule reaches their overtime (days
    whose payroll is locked stay as they are)."""
    from engines.bs_calendar import ad_to_bs, bs_month_bounds

    from empora.attendance.service import date_range, enqueue_recompute
    today = npt_today()
    bs = ad_to_bs(today)
    start = bs_month_bounds(bs.year, bs.month)['startAd']
    enqueue_recompute([(employee_id, d) for d in date_range(start, today.isoformat())], 'ot_rule_changed')


# ---------------------------------------------------------------- CSV import

RULES_TEMPLATE = ('EID,Employee Name,Device ID,ATT Mode,Web Check In,Mobile Check In,Field Check In,Geofencing,'
                  'Save Location,No Late E-Mail,Skip in Att Report,No Absent Deduction,Skip Penalty,Day Grace In,'
                  'Day Grace Out,Month Grace In,Month Grace Out\r\n'
                  'E001,Sita Sharma,501,Auto,Off,On,Off,Off,Off,Off,Off,Off,On,15,,45,\r\n')

_YES = {'on', 'yes', 'y', 'true', '1', 'enabled', 'checked'}
_NO = {'off', 'no', 'n', 'false', '0', 'disabled', 'unchecked'}
_EMPTY = {'', '-', '–', '—'}


def _header_key(h: str) -> str:
    return re.sub(r'[^a-z0-9]', '', h.lower())


HEADER = {_header_key(name): key for key, _, name in CSV_FIELDS}
HEADER.update({_header_key(k): k for k, _, _ in CSV_FIELDS})
HEADER.update({'eid': 'empCode', 'employeeid': 'empCode', 'empcode': 'empCode', 'employeecode': 'empCode',
               'deviceid': 'deviceId', 'skiplatepenalty': 'skipLatePenalty', 'nolatereminder': 'noLateReminder',
               'skipinattendancereport': 'skipInReports', 'forcedgeofencing': 'forceGeofence', 'attendancemode': 'attendanceMode'})
PIN = re.compile(r'^[0-9A-Za-z]{1,24}$')


def _value(key: str, text: str):
    """A cell as the rule's value, or raise ValueError with what is wrong."""
    t = text.strip()
    low = t.lower()
    if key == 'attendanceMode':
        if low in _EMPTY or low == 'auto':
            return 'auto'
        if low == 'manual':
            return 'manual'
        raise ValueError('ATT Mode must be Auto or Manual')
    if key.endswith('Min'):
        if low in _EMPTY:
            return None
        if not re.fullmatch(r'\d{1,4}', t):
            raise ValueError(f'{_name(key)} must be a number of minutes')
        n = int(t)
        if n > (MONTH_GRACE_MAX if key.startswith('month') else DAY_GRACE_MAX):
            raise ValueError(f'{_name(key)} is too large')
        return n
    if low in _YES:
        return True
    if low in _NO:
        return False
    if low in _EMPTY:
        return None if key in NULLABLE else False
    raise ValueError(f'{_name(key)} must be On or Off')


def _name(key: str) -> str:
    return next(n for k, _, n in RULE_FIELDS if k == key)


def check_rules(company_id: str, csv: str, self_employee_id: str | None = None) -> dict:
    """Read every row: the employee by EID, each rule column present (a column left out keeps what is stored), and the
    Device ID at the person's current branch (from today; a number someone else holds there is refused)."""
    from .services import read_csv
    table = read_csv(csv)
    if not table:
        return {'rows': [], 'errors': ['The file is empty.'], 'columns': []}
    keys = [HEADER.get(_header_key(h)) for h in table[0]]
    if 'empCode' not in keys:
        return {'rows': [], 'errors': ['The file needs an EID column (the employee code).'], 'columns': []}
    columns = [k for k in dict.fromkeys(keys) if k and k != 'empCode']
    if not columns:
        return {'rows': [], 'errors': ['The file has no rule columns. Download the template for their names.'], 'columns': []}
    codes = {r[keys.index('empCode')].strip() for r in table[1:] if len(r) > keys.index('empCode')}
    people = {e['emp_code']: e for e in _people(company_id).filter(emp_code__in=codes)
              .values('id', 'emp_code', 'name_en', 'branch_id', 'branch_name', 'unit_name')}
    stored = rules_by_employee(company_id, [e['id'] for e in people.values()])
    pins = _device_pins(company_id, [e['id'] for e in people.values()])
    holders: dict[tuple[str, str], str] = {}
    if 'deviceId' in columns:
        from django.db.backends.postgresql.psycopg_any import DateRange
        wanted = {r[keys.index('deviceId')].strip() for r in table[1:] if len(r) > keys.index('deviceId')}
        holders = {(str(h['branch_id']), h['device_user_pin']): h['employee__emp_code'] for h in
                   BranchDeviceUser.objects.for_company(company_id)
                   .filter(device_user_pin__in=wanted, valid__overlap=DateRange(npt_today(), None))
                   .values('branch_id', 'device_user_pin', 'employee__emp_code')}
    rows, seen, pins_in_file = [], set(), {}
    for n, cells in enumerate(table[1:], start=2):
        cell = {k: (cells[i] if i < len(cells) else '') for i, k in enumerate(keys) if k}
        code = cell.get('empCode', '').strip()
        errors: list[str] = []
        e = people.get(code)
        if not code:
            errors.append('EID is empty')
        elif not e:
            errors.append(f'no active employee with EID {code}')
        elif code in seen:
            errors.append(f'EID {code} is in the file twice')
        elif self_employee_id and str(e['id']) == str(self_employee_id):
            errors.append('your own rules must be changed by another HR user')
        seen.add(code)
        rule = dict(stored.get(str(e['id'])) or empty_rule()) if e else empty_rule()
        for k in columns:
            if k == 'deviceId':
                continue
            try:
                rule[k] = _value(k, cell.get(k, ''))
            except ValueError as err:
                errors.append(str(err))
        device = None
        if 'deviceId' in columns and e:
            pin = cell.get('deviceId', '').strip()
            branch = str(e['branch_id']) if e['branch_id'] else None
            current = pins.get((str(e['id']), branch)) if branch else None
            if pin and pin not in _EMPTY and pin != current:
                if not PIN.match(pin):
                    errors.append('Device ID must be letters and digits only (at most 24)')
                elif not branch:
                    errors.append('Device ID needs the employee to have a branch today')
                elif holders.get((branch, pin)) and holders[(branch, pin)] != code:
                    errors.append(f"Device ID {pin} is used at this branch by {holders[(branch, pin)]}; end that first")
                elif pins_in_file.get((branch, pin)):
                    errors.append(f'Device ID {pin} is given to {pins_in_file[(branch, pin)]} too')
                else:
                    device = {'branchId': branch, 'pin': pin, 'from': current}
                    pins_in_file[(branch, pin)] = code
        changed = bool(e) and (rule != stored.get(str(e['id'])) or device is not None)
        rows.append({'line': n, 'empCode': code, 'employeeId': str(e['id']) if e else None, 'name': e['name_en'] if e else None,
                     'rule': rule, 'devicePin': device, 'changed': changed, 'errors': errors})
    return {'rows': rows, 'errors': [], 'columns': columns}


def _self_of(user: AuthUser) -> str | None:
    return str(user.employee_id) if user.employee_id else None


def rules_check(user: AuthUser, body: dict) -> dict:
    """POST /attendance-tools/rules/check: the preview of a rules file."""
    company_id = _require(user)
    b = validate(RulesCsvIn, body)
    out = check_rules(company_id, b['csv'], _self_of(user))
    return {**out, 'valid': sum(1 for x in out['rows'] if not x['errors']),
            'invalid': sum(1 for x in out['rows'] if x['errors']),
            'changes': sum(1 for x in out['rows'] if x['changed'] and not x['errors'])}


def _apply(company_id: str, rows: list[dict], actor_id: str, reason: str, extra: dict | None = None) -> dict:
    from django.db.backends.postgresql.psycopg_any import DateRange

    from empora.workforce.shopfloor import _end_at
    updated = pins = 0
    today = npt_today()
    for x in rows:
        if not x['changed']:
            continue
        before, after = _save(company_id, x['employeeId'], x['rule'], actor_id)
        if before != after:
            updated += 1
            audit('update', 'employee_attendance_rule', actor_id=actor_id, row_id=x['employeeId'], before=before,
                  after={**after, '_import': {'reason': reason, **(extra or {})}})
        d = x.get('devicePin')
        if d:
            mine = BranchDeviceUser.objects.for_company(company_id).filter(employee_id=x['employeeId'], branch_id=d['branchId'])
            _end_at(mine, today)
            BranchDeviceUser.objects.create(branch_id=d['branchId'], device_user_pin=d['pin'], employee_id=x['employeeId'],
                                            valid=DateRange(today, None), created_by_id=actor_id)
            audit('branch_device_pin_set', 'branch_device_user', actor_id=actor_id, row_id=x['employeeId'],
                  after={'branchId': d['branchId'], 'pin': d['pin'], 'from': today.isoformat(), '_import': reason})
            pins += 1
    return {'updated': updated, 'devicePins': pins}


def rules_import(user: AuthUser, body: dict) -> dict:
    """POST /attendance-tools/rules/import: apply a checked rules file, or hold it for a second HR user past the limits."""
    from . import second_approval as second
    company_id = _require(user)
    b = validate(RulesImportIn, body)
    checked = check_rules(company_id, b['csv'], _self_of(user))
    if checked['errors']:
        raise BadRequestError(' '.join(checked['errors']))
    bad = [x for x in checked['rows'] if x['errors']]
    if bad:
        raise BadRequestError(f'{len(bad)} row(s) have errors; fix them or remove them and import again',
                              {'rows': [{'line': x['line'], 'errors': x['errors']} for x in bad]})
    rows = [x for x in checked['rows'] if x['changed']]
    if not rows:
        raise BadRequestError('nothing in this file changes anyone’s rules')
    people = sorted({x['employeeId'] for x in rows})
    filename = b.get('filename') or None
    with transaction.atomic():
        second.lock_maker(user.id)
        over = second.over_limit(company_id, user.id, len(rows), people, [])
        if over:
            return {**second.request(
                user=user, company_id=company_id, kind=second.Kind.RULES_IMPORT,
                payload={'csv': b['csv'], 'filename': filename, 'reason': b['reason'],
                         'makerEmployeeId': _self_of(user)}, reason=b['reason'],
                rows=len(rows), employee_ids=people, dates=[], over=over,
                body=(f"{user.name or user.email} imported attendance rules for {len(people)} people"
                      f"{f' ({filename})' if filename else ''}: {b['reason']}")),
                'rows': len(rows), 'employees': len(people)}
        out = _apply(company_id, rows, user.id, b['reason'], {'filename': filename})
        second.record_applied(user=user, company_id=company_id, kind=second.Kind.RULES_IMPORT,
                              payload={'filename': filename}, reason=b['reason'], rows=len(rows), employee_ids=people,
                              dates=[], result=out)
    return {'rows': len(rows), **out}


def apply_rules_import(*, company_id: str, payload: dict, maker_id: str, approver_id: str, request_id: str) -> dict:
    """A rules file a second HR user approved (inside the decision's transaction): checked again as its maker sent it,
    then applied, recorded against the approver with the maker named. The maker's own row stays refused (their
    employee id was kept with the request)."""
    checked = check_rules(company_id, payload['csv'], payload.get('makerEmployeeId'))
    bad = [x for x in checked['rows'] if x['errors']]
    rows = [x for x in checked['rows'] if x['changed']]
    if checked['errors'] or bad:
        raise ConflictError(f"{len(bad) or 'some'} row(s) of this rules file can no longer be imported (for example a "
                            'Device ID taken since); reject it so that it can be corrected and imported again')
    return _apply(company_id, rows, approver_id, payload['reason'], {'requestedBy': maker_id, 'requestId': request_id,
                                                                     'filename': payload.get('filename')})
