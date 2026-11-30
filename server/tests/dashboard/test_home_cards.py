"""Self-service Home cards (docs/rigo-parity CH-25; Rigo's Employee Dashboard): the next three holidays that apply to
the person, the requests waiting for a manager's decision (the Approvals count) and the team's birthdays and work
anniversaries. Read only."""
from dataclasses import replace
from datetime import date, timedelta

from django.test import Client

from empora.core.clock import npt_today
from empora.dashboard import home_cards as H
from empora.regularisation.services import create_request
from empora.db.models import Branch, Employee, EmployeeAssignment, EngagePref, Holiday
from empora.workflow.service import inbox_for
from tests.support.sql import execute
from tests.web.factories import sign_in

TODAY = '2026-11-30'


def ad(days: int) -> str:
    return (date.fromisoformat(TODAY) + timedelta(days=days)).isoformat()


def test_the_next_three_holidays_are_the_ones_that_apply_to_the_person(demo, login_as):
    c = demo['company_id']
    other = Branch.objects.create(company_id=c, code='PKR', name_en='Pokhara')
    for days, name, branch in ((-1, 'Yesterday', None), (3, 'Elsewhere', other.id), (5, 'Tihar', None),
                               (9, 'Chhath', demo['branch_id']), (20, 'Christmas', None), (40, 'Fourth', None)):
        Holiday.objects.create(company_id=c, local_date=ad(days), name_en=name, branch_id=branch)
    sita = login_as(['employee'], demo['sita'])
    out = H.home_cards(sita.user, TODAY)
    assert [(h['name'], h['date']) for h in out['holidays']] == [('Tihar', ad(5)), ('Chhath', ad(9)),
                                                                ('Christmas', ad(20))]
    assert out['isManager'] is False and out['teamRequests'] == 0 and out['teamEvents'] == []


def test_a_manager_sees_the_requests_waiting_and_the_team_events(demo, login_as):
    execute("UPDATE employee_assignment SET manager_id = %s WHERE employee_id = %s", [demo['ram'], demo['sita']])
    Employee.objects.filter(pk=demo['sita']).update(dob=date(1995, 12, 3))
    Employee.objects.filter(pk=demo['ram']).update(join_date=date(2021, 12, 10))
    EngagePref.objects.create(employee_id=demo['sita'], show_birthday=True)
    sita = login_as(['employee'], demo['sita'])
    ram = login_as(['employee', 'manager'], demo['ram'])
    # Someone reporting to the person makes them a manager here, with or without the role.
    assert H.is_manager(replace(ram.user, roles=('employee',)), TODAY) is True
    assert create_request(sita.user, {'localDate': npt_today().isoformat(), 'kind': 'on_duty',
                                      'reason': 'site visit'})['status'] == 'pending'
    out = H.home_cards(ram.user, TODAY)
    assert out['isManager'] is True
    assert out['teamRequests'] == len(inbox_for(ram.user)) == 1
    kinds = {(e['name'], e['kind']) for e in out['teamEvents']}
    assert ('Sita Sharma', 'birthday') in kinds
    # A birthday the person hides is not shown.
    EngagePref.objects.filter(employee_id=demo['sita']).update(show_birthday=False)
    assert ('Sita Sharma', 'birthday') not in {(e['name'], e['kind']) for e in H.home_cards(ram.user, TODAY)['teamEvents']}
    # Over HTTP, for the signed-in person only; an account without an employee record is refused.
    c = Client()
    sign_in(c, ram.email)
    r = c.get('/api/v1/dashboard/me/cards')
    assert r.status_code == 200 and set(r.json()) == {'holidays', 'teamRequests', 'isManager', 'teamEvents'}
    c = Client()
    sign_in(c, login_as(['hr']).email)
    assert c.get('/api/v1/dashboard/me/cards').status_code == 400
    assert EmployeeAssignment.objects.filter(manager_id=demo['ram']).count() == 1
