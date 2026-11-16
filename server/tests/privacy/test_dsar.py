"""
The data-subject export covers every table that refers to the employee, or says why not (hajiri.privacy.dsar), and
never carries a secret column. Synthetic data only.
"""
import json
from datetime import date, timedelta

import pytest
from django.apps import apps

from django.utils import timezone

from hajiri.db.models import (AppUser, Employee, EmployeeBadge, KioskCredential, PasswordResetToken, PayrollPeriod,
                              PayrollRun, Payslip, PayslipLine, PerfFeedback, SignInPin)
from hajiri.privacy import dsar
from tests.devices.jsonapi import Api

B = '/api/v1/biometrics'


def references_to_employee() -> set[str]:
    return {f'{m._meta.db_table}.{f.name}' for m in apps.get_models() for f in m._meta.concrete_fields
            if f.is_relation and f.related_model is Employee}


def test_every_reference_to_the_employee_is_exported_or_excluded_with_a_reason():
    refs = references_to_employee()
    missing = sorted(refs - dsar.covered() - set(dsar.EXCLUDED))
    assert not missing, (
        'The data-subject export does not cover these references to the employee: ' + ', '.join(missing) + '. Add a '
        'Section for each in hajiri/privacy/dsar.py, or list it in EXCLUDED there with the reason.')
    # Nothing listed twice, nothing listed that no longer exists.
    assert not (dsar.covered() & set(dsar.EXCLUDED))
    stale = sorted((set(dsar.EXCLUDED) | dsar.covered()) - refs - {'employee'})
    assert not stale, f'Listed in hajiri/privacy/dsar.py but no longer a reference to the employee: {stale}'
    assert all(len(why) > 20 for why in dsar.EXCLUDED.values())


def account_tables() -> set[str]:
    return {f'{m._meta.db_table}.user' for m in apps.get_models() for f in m._meta.concrete_fields
            if f.is_relation and f.related_model is AppUser and f.name == 'user'}


def test_every_table_of_the_sign_in_account_is_exported_or_excluded_with_a_reason():
    through_employee = {ref.split('.')[0] for ref in dsar.covered()}
    refs = {r for r in account_tables() if r.split('.')[0] not in through_employee}
    missing = sorted(refs - dsar.covered_accounts() - set(dsar.ACCOUNT_EXCLUDED))
    assert not missing, (
        "The data-subject export does not cover these tables of the person's sign-in account: " + ', '.join(missing) +
        '. Add a Section through user__employee in hajiri/privacy/dsar.py, or list it in ACCOUNT_EXCLUDED with the '
        'reason.')
    assert not (dsar.covered_accounts() & set(dsar.ACCOUNT_EXCLUDED))
    stale = sorted((set(dsar.ACCOUNT_EXCLUDED) | dsar.covered_accounts()) - refs)
    assert not stale, f'Listed in hajiri/privacy/dsar.py but not a table of the sign-in account: {stale}'
    assert all(len(why) > 20 for why in dsar.ACCOUNT_EXCLUDED.values())


def test_no_section_exports_a_secret_column():
    for s in dsar.SECTIONS:
        for c in s.columns():
            assert not dsar._SECRET.search(c.split('__')[-1]), (s.key, c)
    cols = {s.key: s.columns() for s in dsar.SECTIONS}
    assert cols['kioskPin'] == ['updated_at', 'locked_until'] and 'token_hash' not in cols['registeredDevices']
    assert cols['kioskBadges'] == ['id', 'issued_at', 'revoked_at'] and cols['signInPin'] == ['issued_at', 'retired_at']
    assert 'contractor__name' in cols['jobAssignments'] and not any('pan' in c or 'licence' in c for c in cols['jobAssignments'])
    assert {'wage_basis', 'wage_rate'} <= set(cols['salaryAssignments']) & set(cols['salaryHistory'])
    assert not {'password_hash', 'totp_secret_enc', 'totp_pending_enc'} & set(cols['account'])
    assert {'password_expires_at', 'must_change_password'} <= set(cols['account'])
    assert cols['passwordResets'] == ['purpose', 'created_at', 'expires_at', 'used_at', 'revoked_at']
    assert 'token_hash' not in cols['signInSessions']
    assert 'holiday__name_en' in cols['optionalHolidays'] and {'reason', 'effect', 'status'} <= set(cols['holidayAdjustments'])
    assert 'image_enc' not in cols['punchPhotos'] and 'payload_enc' not in cols['profileChangeRequests']
    assert 'manager_private_notes' not in cols['oneOnOnes'] and 'giver_employee_id' not in cols['feedbackReceived']
    assert not any(c.endswith('_enc') for c in cols['grievances'] + cols['disciplinaryCases'])


@pytest.fixture
def sita_api(login_as, demo):
    return Api(login_as(['employee'], demo['sita']).token)


def test_the_export_holds_the_records_and_the_reasons(demo, sita_api, login_as):
    sita = demo['sita']
    period = PayrollPeriod.objects.create(company_id=demo['company_id'], bs_year=2083, bs_month=1,
                                          start_ad=date(2026, 4, 14), end_ad=date(2026, 5, 14), days=31)
    run = PayrollRun.objects.create(company_id=demo['company_id'], period=period, params={})
    slip = Payslip.objects.create(run=run, employee_id=sita, inputs_snapshot={}, bs_days_in_month=31, paid_days=31,
                                  gross=50000, taxable=50000, tds=500, total_deductions=500, net=49500)
    PayslipLine.objects.create(payslip=slip, component_code='BASIC', type='earning', name_en='Basic', amount=50000,
                               sort_order=1)
    KioskCredential.objects.update_or_create(employee_id=sita, defaults={'pin_hash': 'scrypt$secret-hash',
                                                                         'company_id': demo['company_id']})
    PerfFeedback.objects.create(company_id=demo['company_id'], giver_employee_id=demo['ram'], subject_employee_id=sita,
                                status='given', body='Great handover notes', private_to_manager=False)
    PerfFeedback.objects.create(company_id=demo['company_id'], giver_employee_id=demo['ram'], subject_employee_id=sita,
                                status='given', body='For the manager only', private_to_manager=True)
    EmployeeBadge.objects.create(company_id=demo['company_id'], employee_id=sita, selector='7K3M9QXR',
                                 secret_hash='scrypt$badge-secret-hash')
    account = AppUser.objects.filter(employee_id=sita).first()
    SignInPin.objects.create(user=account, pin_hash='scrypt$pin-secret-hash')
    PasswordResetToken.objects.create(user=account, token_hash='reset-token-hash-value', purpose='self',
                                      password_fingerprint='fingerprint-of-the-password-hash',
                                      expires_at=timezone.now() + timedelta(minutes=30))
    r = sita_api.get(f'{B}/dsar', {'employeeId': sita})
    assert r.status_code == 200
    body = r.json()
    rec = body['records']
    assert [p['net'] for p in rec['payslips']] == ['49500.00'] and rec['payslipLines'][0]['component_code'] == 'BASIC'
    assert [f['body'] for f in rec['feedbackReceived']] == ['Great handover notes']
    assert rec['account'] and 'email' in rec['account'][0]
    assert body['profile']['ids'].keys() >= {'pan', 'citizenshipNo'}
    assert {x['record'] for x in body['notIncluded']} == set(dsar.EXCLUDED) | set(dsar.ACCOUNT_EXCLUDED)
    assert [(x['purpose'], x['used_at']) for x in rec['passwordResets']] == [('self', None)]
    assert rec['signInSessions'] and rec['signInSessions'][0]['created_at']        # the session sita_api signed in with
    text = json.dumps(body)
    assert len(rec['kioskBadges']) == 1 and rec['kioskBadges'][0]['revoked_at'] is None and len(rec['signInPin']) == 1
    for secret in ('secret-hash', 'password_hash', 'pin_hash', 'For the manager only', 'ciphertext', 'totp_secret',
                   '7K3M9QXR', 'reset-token-hash-value', 'fingerprint-of-the-password-hash', 'token_hash'):
        assert secret not in text, secret
    # A colleague's export is not reachable by Sita.
    assert sita_api.get(f'{B}/dsar', {'employeeId': demo['ram']}).status_code == 403
    assert AppUser.objects.filter(employee_id=sita).exists()
