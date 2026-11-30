"""
Self-service cards on the employee Home (docs/rigo-parity CH-25; Rigo's Employee Dashboard): the person's next three
holidays, how many requests wait for their decision, and their team's birthdays and work anniversaries. Read only;
a separate call so the Home's main load (`dashboard.me`) stays as it is.
"""
from __future__ import annotations

from datetime import date, timedelta

from empora.core.auth import AuthUser, company_id_of, has_role
from empora.core.clock import npt_today
from empora.core.errors import BadRequestError
from empora.db.models import EmployeeAssignment

HOLIDAYS_SHOWN = 3
HOLIDAYS_AHEAD_DAYS = 366
EVENTS_AHEAD_DAYS = 30
EVENTS_SHOWN = 6


def upcoming_holidays(company_id: str, employee_id: str, today: str) -> list[dict]:
    """The next holidays that apply to the person (their branch, gender and elected optional days), soonest first."""
    from empora.shifts.holiday_rules import holiday_map
    lo = date.fromisoformat(today)
    found = holiday_map(company_id, None, lo, lo + timedelta(days=HOLIDAYS_AHEAD_DAYS), employee_ids=[employee_id])
    rows = sorted((r for rs in found.values() for r in rs if r['applies']), key=lambda r: (r['local_date'], r['name_en']))
    out, seen = [], set()
    for r in rows:
        if r['local_date'] in seen:
            continue
        seen.add(r['local_date'])
        out.append({'date': r['local_date'], 'name': r['name_en'], 'nameNe': r['name_ne'], 'optional': r['optional']})
        if len(out) == HOLIDAYS_SHOWN:
            break
    return out


def is_manager(user: AuthUser, today: str) -> bool:
    """Someone reports to the person today, or they hold the manager role."""
    if has_role(user, 'manager'):
        return True
    if not user.employee_id:
        return False
    return (EmployeeAssignment.objects.for_company(user.company_id)
            .filter(manager_id=user.employee_id, valid__contains=date.fromisoformat(today)).exists())


def team_events(user: AuthUser, today: str) -> list[dict]:
    """Birthdays (of people who show theirs) and work anniversaries in the person's team over the next 30 days."""
    from empora.attendance_tools.services import scope_employee_ids
    from empora.engage.services import celebrations
    team = set(scope_employee_ids(user, 'team') or [])
    rows = [c for c in celebrations(company_id_of(user), today, EVENTS_AHEAD_DAYS)
            if c['employeeId'] in team and c['kind'] in ('birthday', 'anniversary')]
    return [{'kind': c['kind'], 'employeeId': c['employeeId'], 'name': c['name'], 'date': c['date'],
             'daysAway': c['daysAway'], 'years': c['years'], 'isMe': c['employeeId'] == user.employee_id}
            for c in rows[:EVENTS_SHOWN]]


def home_cards(user: AuthUser, today: str | None = None) -> dict:
    if not user.employee_id:
        raise BadRequestError('Your account is not linked to an employee record.')
    from empora.workflow.service import inbox_count
    today = today or npt_today().isoformat()
    return {
        'holidays': upcoming_holidays(company_id_of(user), user.employee_id, today),
        # The Approvals count: what waits for this person's decision now.
        'teamRequests': inbox_count(user),
        'isManager': is_manager(user, today),
        'teamEvents': team_events(user, today),
    }
