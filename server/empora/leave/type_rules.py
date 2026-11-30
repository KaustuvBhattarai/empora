"""
Leave type setup and the request rules each type carries, as Rigo's Leave Types and Rules form has them (LV-4, LV-8).

- `statutory_changes(cur, b)`: a statutory type is no longer locked; a change is allowed when it can never give an
  employee less than the Labour Act does (home leave 1 day per 20 days worked, sick leave 12 days a year, event leave
  never fewer days, a cap never lower, never unpaid). A key sent with its current value is not a change.
- `set_active(...)`: disabling and enabling a type (history stays).
- `blocked_reason(t, emp, on, self_service)`: why a type is not available to a person on a day (gender, applies-to,
  worker category, disabled, employees cannot request it), or None. The eligible-types list and `create_request` both
  use it.
- `check_window(...)`, `check_reason(...)`, `check_min_days(...)`: the days ahead and back, the reason and the
  minimum days of a request. HR assigning leave to someone else is outside the window and the minimum, as in Rigo.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from django.utils import timezone

from empora.core.audit import audit
from empora.core.errors import BadRequestError
from empora.db.models import EmployeeAssignment, LeaveType

# Home leave: 1 day per 20 days worked. A month has at most 26 working days at Hulas, so the monthly floor is 1.3.
HOME_PER_WORKED = Decimal(1) / Decimal(20)
HOME_MONTHLY_FLOOR = Decimal('1.3')
SICK_MONTHLY_FLOOR = Decimal(1)

_ACCRUAL_KEYS = ('accrualBasis', 'accrualDays', 'accrualPerWorkedDays')


def _dec(v) -> Decimal | None:
    return None if v is None else Decimal(str(v))


def _yearly_floor_ok(code: str, basis: str, days: Decimal, per_worked: int | None) -> bool:
    if code == 'HOME':
        if basis == 'worked_days':
            return bool(per_worked) and days / Decimal(per_worked) >= HOME_PER_WORKED
        if basis == 'monthly':
            return days >= HOME_MONTHLY_FLOOR
        if basis == 'annual':
            return days >= HOME_MONTHLY_FLOOR * 12
        return False
    if code == 'SICK':
        if basis == 'monthly':
            return days >= SICK_MONTHLY_FLOOR
        if basis == 'annual':
            return days >= SICK_MONTHLY_FLOOR * 12
        return False
    return False


def statutory_changes(cur: dict, b: dict) -> None:
    """Refuse a change to a statutory type that could give less than the statute. `cur` is the stored row."""
    refused = []
    # Entitlement
    new_accrual = {'accrualBasis': b.get('accrualBasis', cur['accrual_basis']),
                   'accrualDays': _dec(b.get('accrualDays', cur['accrual_days'])),
                   'accrualPerWorkedDays': b.get('accrualPerWorkedDays', cur['accrual_per_worked_days'])}
    changed = (new_accrual['accrualBasis'] != cur['accrual_basis'] or new_accrual['accrualDays'] != _dec(cur['accrual_days'])
               or new_accrual['accrualPerWorkedDays'] != cur['accrual_per_worked_days'])
    if changed and any(k in b for k in _ACCRUAL_KEYS):
        if cur['code'] in ('HOME', 'SICK'):
            if not _yearly_floor_ok(cur['code'], new_accrual['accrualBasis'], new_accrual['accrualDays'],
                                    new_accrual['accrualPerWorkedDays']):
                floor = ('1 day for every 20 days worked (1.3 a month)' if cur['code'] == 'HOME' else '1 day a month')
                raise BadRequestError(f"{cur['name_en']} cannot give less than the Labour Act: at least {floor}")
        else:
            refused.append('accrual')
    if 'paid' in b and b['paid'] != cur['paid'] and not b['paid']:
        refused.append('paid')
    if 'genderScope' in b and b['genderScope'] != cur['gender_scope']:
        refused.append('genderScope')
    if 'maxBalance' in b and _dec(b['maxBalance']) != _dec(cur['max_balance']):
        if cur['max_balance'] is not None and (b['maxBalance'] is None or _dec(b['maxBalance']) >= _dec(cur['max_balance'])):
            pass                                              # a higher cap, or none, never gives less
        else:
            refused.append('maxBalance')
    if 'expiryDays' in b and b['expiryDays'] != cur['expiry_days']:
        if cur['expiry_days'] is not None and (b['expiryDays'] is None or b['expiryDays'] >= cur['expiry_days']):
            pass
        else:
            refused.append('expiryDays')
    if 'eventDays' in b and _dec(b['eventDays']) != _dec(cur['event_days']):
        if cur['event_days'] is not None and b['eventDays'] is not None and _dec(b['eventDays']) >= _dec(cur['event_days']):
            pass
        else:
            refused.append('eventDays')
    if refused:
        raise BadRequestError(f"{cur['name_en']} would give less than the Labour Act 2074 Ch. 9 (or cannot be changed): "
                              f"{', '.join(refused)}")


def set_active(user, cur: dict, active: bool) -> dict:
    """The columns that disable or enable a type, audited by the caller's update."""
    if active:
        return {'active': True, 'disabled_at': None, 'disabled_by_id': None}
    if cur['code'] == 'LWP':
        raise BadRequestError('this leave type is needed by the system and cannot be disabled')
    return {'active': False, 'disabled_at': timezone.now(), 'disabled_by_id': user.id}


def category_on(company_id: str, employee_id: str, on) -> str | None:
    """The employee's worker category on the day (None: none recorded)."""
    c = (EmployeeAssignment.objects.for_company(company_id)
         .filter(employee_id=employee_id, valid__contains=date.fromisoformat(str(on)[:10]))
         .values_list('worker_category_id', flat=True).first())
    return str(c) if c else None


def blocked_reason(t: dict, emp: dict, on, *, self_service: bool) -> str | None:
    """Why the type is not available to the person on `on`, or None when it is."""
    name = t['name_en']
    if not t.get('active', True):
        return f'{name} is disabled'
    if t['gender_scope'] != LeaveType.GenderScope.ALL and t['gender_scope'] != emp['gender']:
        return f'{name} is not available for this employee'
    cats = [str(c) for c in (t.get('applies_to_categories') or [])]
    if cats and category_on(emp['company_id'], emp['id'], on) not in cats:
        return f"{name} is not available for this employee's employment status"
    if self_service and not t.get('employees_can_request', True):
        return f'{name} is assigned by HR; employees cannot request it'
    return None


def _days_between(a: date, b: date) -> int:
    return (a - b).days


def check_window(t: dict, from_date: str, today: str) -> None:
    """The start of a request may be at most `max_days_ahead` days after today and `max_days_back` days before it."""
    start, now = date.fromisoformat(from_date), date.fromisoformat(today)
    ahead, back = t.get('max_days_ahead'), t.get('max_days_back')
    if ahead is not None and _days_between(start, now) > ahead:
        raise BadRequestError(f"{t['name_en']} can be requested at most {ahead} day(s) ahead")
    if back is not None and _days_between(now, start) > back:
        raise BadRequestError(f"{t['name_en']} can be requested at most {back} day(s) back")


def check_reason(t: dict, reason: str | None) -> None:
    if t.get('reason_required') and not (reason or '').strip():
        raise BadRequestError(f"a reason is required for {t['name_en']}")


def check_min_days(t: dict, days: float, *, whole_days: bool) -> None:
    """The least days of one request; ignored for half days and hours (Rigo)."""
    least = _dec(t.get('min_days')) or Decimal(0)
    if whole_days and least > 0 and Decimal(str(days)) < least:
        raise BadRequestError(f"{t['name_en']} needs at least {least.normalize()} day(s) per request")


def check_holiday_start(t: dict, emp: dict, from_date: str, to_date: str) -> None:
    """With 'allow leave request on holidays' off, a request cannot start or end on a holiday of the employee."""
    if t.get('allow_on_holidays', True):
        return
    from empora.shifts.holiday_rules import holiday_dates
    hol = holiday_dates(emp['company_id'], {'id': emp['id'], 'gender': emp['gender']}, from_date, to_date)
    hit = sorted(d for d in hol if d in (from_date, to_date))
    if hit:
        raise BadRequestError(f"{t['name_en']} cannot be requested on a holiday ({hit[0]})")


def audit_active(user, type_id: str, active: bool) -> None:
    audit('enable' if active else 'disable', 'leave_type', actor_id=user.id, row_id=str(type_id), after={'active': active})
