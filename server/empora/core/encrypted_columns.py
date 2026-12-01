"""
Every column that holds a field ciphertext, with the row values its AAD is made of (SEC-B-12). The re-encryption
command (manage.py reencrypt_data) and the key-status report walk this list; a new encrypted column must be added here,
or a key rotation would leave it behind (tests/core/test_keyring.py checks every BinaryField is listed).
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass


@dataclass(frozen=True)
class EncryptedColumn:
    table: str
    column: str
    pk: str
    fields: tuple[str, ...]            # the row's columns the AAD is built from
    aad: Callable[[dict], str]
    kind: str = 'field'                # 'field': Keyring ciphertext; 'template': a biometric template (empora.core.sealing)

    @property
    def label(self) -> str:
        return f'{self.table}.{self.column}'


def _employee(field: str) -> Callable[[dict], str]:
    """field: a key of empora.people.profile.SECRET_COLS (the AAD is employee:<id>:pan, :bank, :citizenship, ...)."""
    def aad(r: dict) -> str:
        from empora.people.profile import secret_aad
        return secret_aad(str(r['id']), field)
    return aad


def _cit_account(r: dict) -> str:
    from empora.payroll.cit_plans import account_aad
    return account_aad(str(r['id']))


def _pay_profile_bank2(r: dict) -> str:
    from empora.payroll.pay_profile import bank2_aad
    return bank2_aad(str(r['employee_id']))


def _family(field: str) -> Callable[[dict], str]:
    """field: a key of empora.people.profile.FAMILY_SECRET_COLS (a family member's citizenship or national ID)."""
    def aad(r: dict) -> str:
        from empora.people.profile import family_aad
        return family_aad(str(r['employee_id']), field)
    return aad


def _import_row(r: dict) -> str:
    from empora.imports.service import _aad
    return _aad(str(r['job_id']), int(r['row_no']))


def _totp(r: dict) -> str:
    from empora.core.auth import _secret_aad
    return _secret_aad(str(r['id']))


def _stored_file(r: dict) -> str:
    from empora.files.store import _aad
    return _aad(str(r['company_id']), str(r['id']))


def _punch_photo(r: dict) -> str:
    from empora.punch.services import photo_aad
    return photo_aad(str(r['employee_id']), str(r['punch_id']))


def _profile_change(r: dict) -> str:
    from empora.people.change_requests import _aad
    return _aad(str(r['company_id']), str(r['employee_id']))


def _onboarding_draft(r: dict) -> str:
    from empora.people.onboarding import _aad
    return _aad(str(r['company_id']), str(r['employee_id']))


def _exit_interview(r: dict) -> str:
    from empora.lifecycle.api import _interview_aad
    return _interview_aad(str(r['exit_id']))


def _case(field: str) -> Callable[[dict], str]:
    def aad(r: dict) -> str:
        from empora.relations.services import case_aad
        return case_aad(str(r['company_id']), str(r['id']), field)
    return aad


def _grievance(field: str) -> Callable[[dict], str]:
    def aad(r: dict) -> str:
        from empora.relations.services import grievance_aad
        return grievance_aad(str(r['company_id']), str(r['id']), field)
    return aad


def _step_note(r: dict) -> str:
    from empora.relations.ladder import _aad
    return _aad(str(r['company_id']), str(r['case_id']), str(r['id']))


def _grievance_note(r: dict) -> str:
    from empora.relations.services import grievance_note_aad
    return grievance_note_aad(str(r['grievance_id']), str(r['id']))


def _contractor_bank(r: dict) -> str:
    from empora.contractors.directory import bank_aad
    return bank_aad(str(r['id']))


def _bank_file(r: dict) -> str:
    from empora.payroll.transfer import bank_file_aad_of
    return bank_file_aad_of(r['run_id'], r['company_id'], r['checksum'])


def _saved_signature(r: dict) -> str:
    from empora.esign.services import _saved_aad
    return _saved_aad(str(r['user_id']))


def _template(r: dict) -> str:
    from empora.gateway.punch import template_aad
    return template_aad(str(r['employee_id']), r['modality'])


COLUMNS: tuple[EncryptedColumn, ...] = (
    EncryptedColumn('employee', 'pan_enc', 'id', ('id',), _employee('pan')),
    EncryptedColumn('employee', 'bank_account_enc', 'id', ('id',), _employee('bankAccount')),
    EncryptedColumn('employee', 'citizenship_no_enc', 'id', ('id',), _employee('citizenshipNo')),
    EncryptedColumn('employee', 'passport_no_enc', 'id', ('id',), _employee('passportNo')),
    EncryptedColumn('employee', 'licence_no_enc', 'id', ('id',), _employee('licenceNo')),
    EncryptedColumn('employee', 'national_id_enc', 'id', ('id',), _employee('nationalId')),
    EncryptedColumn('employee_family', 'citizenship_no_enc', 'id', ('id', 'employee_id'), _family('citizenshipNo')),
    EncryptedColumn('employee_family', 'national_id_enc', 'id', ('id', 'employee_id'), _family('nationalId')),
    EncryptedColumn('import_row', 'secret_enc', 'id', ('id', 'job_id', 'row_no'), _import_row),
    EncryptedColumn('contractor', 'bank_account_enc', 'id', ('id',), _contractor_bank),
    EncryptedColumn('bank_file', 'content_enc', 'id', ('id', 'run_id', 'company_id', 'checksum'), _bank_file),
    EncryptedColumn('app_user', 'totp_secret_enc', 'id', ('id',), _totp),
    EncryptedColumn('app_user', 'totp_pending_enc', 'id', ('id',), _totp),
    EncryptedColumn('stored_file', 'data_enc', 'id', ('id', 'company_id'), _stored_file),
    EncryptedColumn('punch_photo', 'image_enc', 'id', ('id', 'employee_id', 'punch_id'), _punch_photo),
    EncryptedColumn('profile_change_request', 'payload_enc', 'id', ('id', 'company_id', 'employee_id'), _profile_change),
    EncryptedColumn('employee_onboarding', 'draft_enc', 'id', ('id', 'company_id', 'employee_id'), _onboarding_draft),
    EncryptedColumn('exit_interview', 'answers_enc', 'exit_id', ('exit_id',), _exit_interview),
    EncryptedColumn('disciplinary_case', 'incident_enc', 'id', ('id', 'company_id'), _case('incident')),
    EncryptedColumn('disciplinary_case', 'show_cause_enc', 'id', ('id', 'company_id'), _case('show_cause')),
    EncryptedColumn('disciplinary_case', 'response_enc', 'id', ('id', 'company_id'), _case('response')),
    EncryptedColumn('disciplinary_case', 'decision_note_enc', 'id', ('id', 'company_id'), _case('decision')),
    EncryptedColumn('disciplinary_step', 'note_enc', 'id', ('id', 'company_id', 'case_id'), _step_note),
    EncryptedColumn('grievance', 'subject_enc', 'id', ('id', 'company_id'), _grievance('subject')),
    EncryptedColumn('grievance', 'description_enc', 'id', ('id', 'company_id'), _grievance('description')),
    EncryptedColumn('grievance', 'concerns_enc', 'id', ('id', 'company_id'), _grievance('concerns')),
    EncryptedColumn('grievance', 'findings_enc', 'id', ('id', 'company_id'), _grievance('findings')),
    EncryptedColumn('grievance', 'appeal_reason_enc', 'id', ('id', 'company_id'), _grievance('appeal_reason')),
    EncryptedColumn('grievance', 'appeal_note_enc', 'id', ('id', 'company_id'), _grievance('appeal_note')),
    EncryptedColumn('grievance_note', 'body_enc', 'id', ('id', 'grievance_id'), _grievance_note),
    EncryptedColumn('biometric_template', 'ciphertext', 'id', ('id', 'employee_id', 'modality'), _template,
                    kind='template'),
    EncryptedColumn('cit_plan', 'account_no_enc', 'id', ('id',), _cit_account),
    EncryptedColumn('employee_pay_profile', 'bank2_account_enc', 'employee_id', ('employee_id',), _pay_profile_bank2),
    EncryptedColumn('saved_signature', 'image_enc', 'user_id', ('user_id',), _saved_signature),
)


def find(names: list[str] | None) -> list[EncryptedColumn]:
    """The columns named `table` or `table.column` (all of them when names is empty)."""
    if not names:
        return list(COLUMNS)
    out = [c for c in COLUMNS if c.table in names or c.label in names]
    unknown = [n for n in names if not any(n in (c.table, c.label) for c in COLUMNS)]
    if unknown:
        raise ValueError(f'unknown encrypted column(s): {", ".join(unknown)}')
    return out
