"""
Configuration summary (AD-9; Rigo's Security and Audit > HR Configuration Check): one read-only page of what the company
has set, in sections, so HR can check a setup without opening every settings page. Each row is a label and the value in
words; a section can be downloaded as part of one CSV.

Sections: date system, leave, time and attendance, pay, retirement, overtime, portal, directory, and controls. Values come
from the company's settings with the defaults filled in (a setting never saved shows what the app uses), from the leave
types and shifts, and from head counts.
"""
from __future__ import annotations

from django.db.models import Count

from empora.core.auth import AuthUser, company_id_of
from empora.core.errors import ForbiddenError
from empora.core.settings_store import get_setting
from empora.db.models import Branch, Employee, LeaveType, Shift, WorkerCategory



def _setting(company_id: str, key: str) -> dict:
    from .service import parse_setting
    try:
        return parse_setting(key, get_setting(company_id, key) or {})
    except Exception:  # a stored value that no longer validates: show the defaults
        return parse_setting(key, {})


def yes(v) -> str:
    return 'Yes' if v else 'No'


def mins(v) -> str:
    return f'{v} min'


def words(key) -> str:
    """A stored key in sentence words: "mobile_clock_in" or "mobileClockIn" becomes "Mobile clock in"."""
    import re
    t = re.sub(r'(?<=[a-z])(?=[A-Z])', ' ', str(key).replace('_', ' ').replace('-', ' ')).strip().lower()
    return t[:1].upper() + t[1:]


def onoff(v) -> str:
    return 'On' if v else 'Off'


def _row(label: str, value) -> dict:
    return {'label': label, 'value': '—' if value is None or value == '' else str(value)}


def _date_system(cid: str) -> list[dict]:
    return [_row('Payroll months', 'Bikram Sambat months'), _row('Fiscal year starts', 'Shrawan (mid-July)')]


def _leave(cid: str) -> list[dict]:
    p = _setting(cid, 'leave.policy')
    rows = [_row('Leave year', {'fiscal': 'Fiscal year', 'anniversary': 'Work anniversary'}.get(p['leaveYear'], p['leaveYear'])),
            _row('Sandwich rule', yes(p['sandwichRule'])), _row('Probation restriction', yes(p['probationRestriction'])),
            _row('Longest continuous leave', f"{p['maxContinuousDays']} days"), _row('Hourly leave', yes(p['hourlyEnabled']))]
    for t in LeaveType.objects.for_company(cid).order_by('sort_order', 'name_en').values('name_en', 'encashable', 'carry_forward',
                                                                                         'max_balance', 'paid'):
        bits = ['paid' if t['paid'] else 'unpaid', 'carries forward' if t['carry_forward'] else 'does not carry forward',
                'encashable' if t['encashable'] else 'not encashable']
        if t['max_balance'] is not None:
            bits.append(f"cap {t['max_balance'].normalize():f} days")
        rows.append(_row(t['name_en'], ', '.join(bits).capitalize()))
    return rows


def _attendance(cid: str) -> list[dict]:
    from empora.field.services import field_policy
    a = _setting(cid, 'attendance.policy')
    f = field_policy(cid)
    rows = [_row('Web check-in', 'On' if a['webClockIn'] else 'Off'), _row('Mobile check-in', 'On' if a['mobileClockIn'] else 'Off')]
    branches = list(Branch.objects.for_company(cid).filter(web_clock_in__isnull=False) | Branch.objects.for_company(cid)
                    .filter(mobile_clock_in__isnull=False))
    for b in sorted(set(branches), key=lambda b: b.name_en):
        rows.append(_row(f'Check-in at {b.name_en}', ', '.join(
            f'{n} {"on" if v else "off"}' for n, v in (('Web', b.web_clock_in), ('Mobile', b.mobile_clock_in)) if v is not None)))
    for s in Shift.objects.for_company(cid).order_by('code'):
        rows.append(_row(f'Shift {s.code}', f'{s.start_time:%H:%M} to {s.end_time:%H:%M}, grace in {mins(s.grace_in_min)}, '
                                            f'grace out {mins(s.grace_out_min)}'))
    lp = a['latePenalty']
    rows += [_row('Correction window', f"{a['regularisationBackdateDays']} days"),
             _row('Corrections a month', a['regularisationMonthlyCap']),
             _row('Geofence', {'off': 'Off', 'flag': 'Flag outside the area', 'block': 'Block outside the area'}.get(
                 f.get('geofenceMode'), words(f.get('geofenceMode') or 'off'))), _row('Auto clock-out', mins(a['autoClockOutAfterMin']) if a['autoClockOutAfterMin'] else 'Off'),
             _row('Late penalty', onoff(lp.get('enabled')))]
    return rows


def _pay(cid: str) -> list[dict]:
    p = _setting(cid, 'payroll.policy')
    return [_row('Proration', {'bs_calendar_days': 'Calendar days of the Nepali month', 'fixed_30': 'Fixed 30 days',
                               '26_day': '26-day month'}.get(p['prorationBasis'], p['prorationBasis'])),
            _row('Rounding', 'Whole rupees' if p['rounding'] == 'half_up_rupee' else 'To the paisa'),
            _row('Hours in a month for overtime', p['hourlyDivisor']), _row('Pay day', p['payDay']),
            _row('Separate approver for payroll', yes(p['separateApprover'])),
            _row('Leave encashment', 'Fixed 30 days' if p['encashmentDivisor'] == 'fixed_30' else "The month's days"),
            _row('Publish payslips when the run is locked', yes(p['publishOnLock'])),
            _row('Employer SSF share', 'Inside gross' if p['ssfPresentation'] == 'in_gross' else 'Outside gross'),
            _row('Income tax on an add-on run', 'Distributed over the remaining months' if p['addOnTaxRecovery'] == 'distribute'
                 else 'All at once')]


def _retirement(cid: str) -> list[dict]:
    counts = {r['regime']: r['n'] for r in Employee.objects.for_company(cid).filter(status=Employee.Status.ACTIVE)
              .values('regime').annotate(n=Count('id'))}
    labels = dict(Employee.Regime.choices)
    return [_row(labels.get(k, k), f'{n} people') for k, n in sorted(counts.items())] or [_row('Retirement schemes', 'No active people')]


def _overtime(cid: str) -> list[dict]:
    a = _setting(cid, 'attendance.policy')
    return [_row('Minimum overtime', mins(a['otMinThresholdMin'])), _row('Rounding', mins(a['otRoundingMin'])),
            _row('Daily cap', mins(a['otCapDayMin'])), _row('Weekly cap', mins(a['otCapWeekMin'])),
            _row('Days back an employee may ask', f"{a['otPastDatedDays']} days"), _row('Pre-approval required', yes(a['requirePreapproval'])),
            _row('Automatic overtime', yes(a['automaticOvertime']))]


def _portal(cid: str) -> list[dict]:
    from empora.features.service import disabled_features
    p = _setting(cid, 'payroll.policy')
    off = sorted(disabled_features(cid))
    return [_row('Payslips published on lock', yes(p['publishOnLock'])), _row('Modules switched off', ', '.join(words(k) for k in off) or 'None')]


def _directory(cid: str) -> list[dict]:
    from empora.people.directory_policy import directory_settings, org_chart_audience
    d = directory_settings(cid)
    chart = {'everyone': 'Everyone', 'managers_hr': 'Managers and HR', 'hr': 'HR and administrators'}[org_chart_audience(cid)]
    return [_row('Directory shown to employees', yes(d['enabled'])), _row('Fields', ', '.join(words(k) for k in d['fields'])),
            _row('Visibility', {'company': 'Everyone', 'branch': 'Branch colleagues', 'department': 'Department colleagues'}[d['visibility']]),
            _row('People left out', len(d['hiddenEmployeeIds'])), _row('People who see everyone', len(d['seeAllEmployeeIds'])),
            _row('Job levels that see everyone', len(d['seeAllLevelIds'])), _row('Who sees the whole org chart', chart)]


def _controls(cid: str) -> list[dict]:
    from empora.people.service import people_policy
    cats = WorkerCategory.objects.for_company(cid).filter(active=True).order_by('name_en').values_list('name_en', flat=True)
    return [_row('Second HR user approves career changes', yes(people_policy(cid)['makerChecker'])),
            _row('Second approver for payroll', yes(_setting(cid, 'payroll.policy')['separateApprover'])),
            _row('Worker categories', ', '.join(cats) or 'None')]


SECTIONS = (
    ('dateSystem', 'Date system', _date_system), ('leave', 'Leave', _leave), ('attendance', 'Time and attendance', _attendance),
    ('pay', 'Pay', _pay), ('retirement', 'Retirement', _retirement), ('overtime', 'Overtime', _overtime), ('portal', 'Portal', _portal),
    ('directory', 'Directory', _directory), ('controls', 'Controls', _controls),
)


def summary(user: AuthUser) -> dict:
    """GET /settings/summary (HR and admin): the sections with their rows."""
    from empora.core.auth import has_role
    if not has_role(user, 'hr'):
        raise ForbiddenError('requires role hr or admin')
    cid = company_id_of(user)
    return {'sections': [{'key': k, 'title': title, 'rows': fn(cid)} for k, title, fn in SECTIONS]}


def summary_csv(user: AuthUser) -> tuple[list[str], list[list[str]]]:
    body = summary(user)
    return ['Section', 'Setting', 'Value'], [[s['title'], r['label'], r['value']] for s in body['sections'] for r in s['rows']]


