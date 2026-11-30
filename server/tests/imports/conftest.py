"""
The data import tests' world: the DEMO company (Sita E001 and Ram E002 at Head Office, the STD salary structure) with
a Production department and its Maida Mill unit, two job statuses, two HR users, a payroll admin and an employee.
"""
from dataclasses import dataclass

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from empora.core.auth import AuthUser
from empora.db.models import OrgUnit, WorkerCategory
from tests.core.fixtures import *  # noqa: F401,F403
from tests.web.fixtures import *  # noqa: F401,F403


@dataclass
class W:
    company_id: str
    branch_id: str
    sita: str
    ram: str
    prod: str
    mill: str
    contract: str
    permanent: str
    hr: AuthUser
    hr2: AuthUser
    payroll: AuthUser
    employee: AuthUser
    hr_token: str
    payroll_token: str
    employee_token: str


@pytest.fixture
def w(demo, login_as):
    cid = demo['company_id']
    prod = OrgUnit.objects.create(company_id=cid, kind='department', code='PROD', name_en='Production')
    mill = OrgUnit.objects.create(company_id=cid, kind='section', code='MILL', name_en='Maida Mill', parent=prod)
    contract = WorkerCategory.objects.create(company_id=cid, code='T-CON', name_en='Contract')
    permanent = WorkerCategory.objects.create(company_id=cid, code='T-PER', name_en='Permanent')
    hr, hr2, pay, emp = login_as(['hr']), login_as(['hr']), login_as(['payroll_admin']), login_as(['employee'])
    return W(company_id=cid, branch_id=demo['branch_id'], sita=demo['sita'], ram=demo['ram'], prod=str(prod.id),
             mill=str(mill.id), contract=str(contract.id), permanent=str(permanent.id), hr=hr.user, hr2=hr2.user,
             payroll=pay.user, employee=emp.user, hr_token=hr.token, payroll_token=pay.token, employee_token=emp.token)


def upload(user: AuthUser, kind: str, data, options: dict | None = None, name: str = 'sheet.csv') -> dict:
    from empora.imports import service
    data = data.encode('utf-8') if isinstance(data, str) else data
    return service.upload(user, kind, options or {}, SimpleUploadedFile(name, data))


def csv_of(rows: list[list]) -> str:
    import csv
    import io
    buf = io.StringIO()
    csv.writer(buf, lineterminator='\n').writerows(rows)
    return buf.getvalue()
