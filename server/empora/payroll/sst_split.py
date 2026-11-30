"""
SST on its own payslip line, by choice (PR-2). The engine withholds the same tax either way: without the statutory SST
deduction head a payslip carries one TDS line (income tax and SST together), with it two lines, SST and income tax.
A new company gets the head when it is created (payroll/seeds.py); a company that existed before keeps its one TDS line
until a payroll admin opts in (Settings > Payroll, "Show SST as its own deduction").

GET /payroll/sst-split says whether the head is on; POST adds it (or switches it back on) and is audited. It is
idempotent: a second POST changes nothing. Locked payslips keep what they recorded; the next run splits the two.
"""
from __future__ import annotations

from django.db import connection, transaction

from engines.payroll.defaults import SST_COMPONENT

from empora.core.audit import audit
from empora.core.auth import AuthUser, company_id_of
from empora.db.models import SalaryComponent

from .seeds import component_row
from .services import require_payroll


def _state(company_id: str) -> dict:
    row = SalaryComponent.objects.for_company(company_id).filter(code='SST').values('active').first()
    return {'separate': bool(row and row['active'])}


def sst_split(user: AuthUser) -> dict:
    """GET /payroll/sst-split."""
    require_payroll(user)
    return _state(company_id_of(user))


@transaction.atomic
def enable_sst_split(user: AuthUser) -> dict:
    """POST /payroll/sst-split: the statutory SST deduction head for this company, placed just before TDS."""
    require_payroll(user)
    cid = company_id_of(user)
    with connection.cursor() as cur:
        cur.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))', [f'sst-split:{cid}'])
    row = SalaryComponent.objects.for_company(cid).filter(code='SST').values('active').first()
    if row and row['active']:
        return {**_state(cid), 'changed': False}
    if row:
        SalaryComponent.objects.for_company(cid).filter(code='SST').update(active=True)
        audit('update', 'salary_component', actor_id=user.id, row_id='SST', before={'active': False},
              after={'active': True, 'why': 'SST shown as its own deduction'})
        return {**_state(cid), 'changed': True}
    tds = SalaryComponent.objects.for_company(cid).filter(code='TDS').values_list('sort_order', flat=True).first()
    head = {**SST_COMPONENT, 'sortOrder': tds - 1 if tds is not None else SST_COMPONENT['sortOrder']}
    SalaryComponent.objects.bulk_create([component_row(cid, head)])
    audit('create', 'salary_component', actor_id=user.id, row_id='SST',
          after={'code': 'SST', 'nameEn': head['nameEn'], 'type': head['type'], 'statutory': True, 'sortOrder': head['sortOrder'],
                 'why': 'SST shown as its own deduction'})
    return {**_state(cid), 'changed': True}
