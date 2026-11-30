"""
The immutable audit log never holds an employee's personal values (WP6 part 1): creating or editing an employee
records who changed which fields, and the values stay in the record and its (masked) field history. Mail and
notification logs mask the recipient. Synthetic data only.
"""
import json
import logging

import pytest

from empora.core.mail import RedactedConsoleBackend, mask_recipient
from empora.employees import service as emp
from empora.notifications.service import LogSender, OutboxRow
from tests.people.conftest import build_world
from tests.support.sql import rows

VALUES = {'empCode': 'P900', 'nameEn': 'Mira Unique-Name', 'phone': '9841000777', 'email': 'mira.unique@example.com',
          'dob': '1991-02-03', 'gender': 'female', 'pan': '765432198', 'bankAccount': '00998877665544'}


@pytest.fixture
def w(db):
    return build_world()


def _audit_text(row_id: str) -> str:
    return json.dumps(rows('SELECT action, before, after FROM audit_log WHERE row_id = %s ORDER BY id', [row_id]),
                      default=str)


def test_employee_audit_entries_name_fields_never_values(w):
    new_id = emp.create_employee(w.hr, dict(VALUES))
    emp.update_employee(w.hr, new_id, {'phone': '9841000888', 'nameEn': 'Mira Renamed-Person', 'pan': '765432199'})
    text = _audit_text(new_id)
    for v in (*VALUES.values(), '9841000888', 'Mira Renamed-Person', '765432199', '5544', '2198'):
        if v != 'P900':
            assert v not in text, v
    entries = rows("SELECT action, before, after FROM audit_log WHERE table_name = 'employee' AND row_id = %s ORDER BY id", [new_id])
    assert entries[0]['after'] == {'fields': sorted(VALUES)}
    assert entries[-1]['action'] == 'update' and entries[-1]['before'] is None
    assert entries[-1]['after'] == {'fields': ['nameEn', 'pan', 'phone']}
    # The values are where HR reads them: the record's field history (masked where secret).
    history = rows('SELECT field, new_value FROM employee_field_history WHERE employee_id = %s', [new_id])
    assert {'field': 'Phone', 'new_value': '9841000888'} in history


def test_mail_and_notification_logs_mask_the_recipient(caplog, settings):
    assert mask_recipient('sita.sharma@example.com') == 's***@e***.com'
    assert mask_recipient('+9779812345678') == '***5678' and mask_recipient(None) == '-'
    settings.DEBUG = False
    from django.core.mail import EmailMessage
    with caplog.at_level(logging.INFO):
        RedactedConsoleBackend().send_messages([EmailMessage('Reset your password', 'https://x/reset?token=abc123',
                                                             'hr@example.com', ['sita.sharma@example.com'])])
        LogSender('sms').send(OutboxRow(id='n1', company_id=None, user_id=None, employee_id=None, channel='sms',
                                        template='payroll.payslip', title='Payslip: Sita Sharma NPR 50,000', body='x',
                                        payload={}, attempts=0, recipient_email=None, recipient_phone='9812345678'))
    text = caplog.text
    assert 's***@e***.com' in text and '***5678' in text and 'payroll.payslip' in text
    for secret in ('sita.sharma', 'token=abc123', 'Reset your password', '9812345678', 'Sita Sharma', '50,000'):
        assert secret not in text, secret
