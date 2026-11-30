"""Add-on pay (PP-15), as Rigo's Add-on Pay has it: an off-cycle run with a name ("Dashain Bonus"), a related month, a
note and "Show this add-on in payslip"; its heads are entered or imported (PP-8), or the festival allowance is
calculated from a festival rule (PS-4); and its income tax is recovered one of three ways:

- 'distribute': now and over the remaining months of the year (Rigo's "Distribute now and remaining months",
  recommended, HKU's setting; PS-1);
- 'full': all of the tax the payment causes, now (PS-1);
- 'defer': none now; the pay enters the year-to-date and the following regular runs recover its tax.

A run whose payslips are not shown is never published to employees, but its pay counts in their tax and in their tax
certificate like any locked payslip.
"""
from __future__ import annotations

from django.db import transaction
from rest_framework import serializers

from engines.payroll.numeric import D, to_fixed

from empora.core.audit import audit
from empora.core.auth import AuthUser
from empora.core.bsdate import bs_month_name
from empora.core.errors import BadRequestError, ConflictError
from empora.core.validation import parse_uuid, plain, validate
from empora.db.models import Payslip, PayrollRun

from . import runs as svc
from .serializers import TAX_RECOVERIES, text

RunType, RunStatus = PayrollRun.RunType, PayrollRun.Status

TIMING_LABEL = {'before_payroll_save': 'Before payroll save', 'after_payroll_save': 'After payroll save'}
TAX_RECOVERY_LABEL = {'distribute': 'Distribute now and remaining months', 'full': 'Recover in full now',
                      'defer': 'Recover in later months'}
RUN_TYPE_NAME = {'regular': 'Regular', 'supplementary': 'Supplementary', 'arrears': 'Arrears', 'off_cycle': 'Off-cycle',
                 'final_settlement': 'Final settlement', 'bonus': 'Bonus'}


def run_label(run: dict, bs_year: int | None = None, bs_month: int | None = None) -> str:
    """How lists, payslips and reports name a run: its own name ("Dashain Bonus"), else its type and month."""
    if run.get('name'):
        return run['name']
    kind = RUN_TYPE_NAME.get(run.get('run_type') or '', run.get('run_type') or 'Run')
    return f'{kind} ({bs_month_name(bs_year, bs_month)})' if bs_year and bs_month else kind


def timing(company_id: str, period_id: str) -> str:
    """Rigo's Timing: whether the month's regular payroll was already saved (calculated) when the add-on was made."""
    saved = (Payslip.objects.for_company(company_id)
             .filter(run__period_id=period_id, run__run_type=RunType.REGULAR).exclude(run__status=RunStatus.CANCELLED).exists())
    return 'after_payroll_save' if saved else 'before_payroll_save'


def fiscal_year_of(bs_year: int, bs_month: int) -> int:
    """The fiscal year (its starting BS year) a month falls in: Shrawan (4) to Chaitra in the first year."""
    return bs_year if bs_month >= 4 else bs_year - 1


def festival_payees(company_id: str, rule_id: str, period: dict) -> dict:
    """The festival rule's estimate for the period's fiscal year: who it pays and how much (PS-4)."""
    from . import festival
    rule = festival._get_rule(company_id, str(rule_id))
    fy = fiscal_year_of(period['bs_year'], period['bs_month'])
    rows = [r for r in festival.estimate_rows(company_id, rule, fy) if D(r['amount']) > 0]
    if not rows:
        raise BadRequestError(f"the festival rule {rule['name']} pays no one in this fiscal year")
    return {'rule': rule, 'fiscalYearStart': fy, 'rows': rows}


def festival_inputs(fest: dict, employee_ids: list[str] | None = None) -> list[dict]:
    """The estimate as FESTIVAL input lines (entered amounts the run pays and the review shows)."""
    rule, keep = fest['rule'], None if employee_ids is None else {str(e) for e in employee_ids}
    return [{'employeeId': r['employeeId'], 'componentCode': 'FESTIVAL', 'amount': r['amount'],
             'note': f"{rule['code']}: {r['remark'].lower()}, {r['eligibleDays']} days"}
            for r in fest['rows'] if keep is None or r['employeeId'] in keep]


class AddOnPatchIn(serializers.Serializer):
    name = text(min=1, max=120, trim=True, required=False, null=True)
    notes = text(max=1000, required=False, null=True)
    showOnPayslip = serializers.BooleanField(required=False)
    taxRecovery = serializers.ChoiceField(TAX_RECOVERIES, required=False)


def update(user: AuthUser, run_id: str, body: dict) -> dict:
    """PATCH /payroll/runs/:id/add-on: rename the run, change its note, whether its payslips are shown, or (before it
    is approved) how its tax is recovered. A new tax choice needs the run calculated again."""
    from .services import _cid, require_payroll
    require_payroll(user)
    cid = _cid(user)
    b = plain(validate(AddOnPatchIn, body))
    if not b:
        raise BadRequestError('nothing to change: send name, notes, showOnPayslip or taxRecovery')
    with transaction.atomic():
        run = svc.get_run(cid, parse_uuid(run_id))
        if run['locked_at'] or run['status'] in (RunStatus.CANCELLED, RunStatus.LOCKED, RunStatus.DISBURSED, RunStatus.FILED):
            raise ConflictError(f"run is {run['status']}; its add-on settings can no longer change")
        changes: dict = {}
        if 'name' in b:
            changes['name'] = (b['name'] or '').strip() or None
        if 'notes' in b:
            changes['notes'] = b['notes'] or None
        if 'showOnPayslip' in b:
            changes['show_on_payslip'] = b['showOnPayslip']
        before = {'name': run.get('name'), 'notes': run.get('notes'), 'showOnPayslip': run.get('show_on_payslip'),
                  'taxRecovery': (run['params'] or {}).get('taxRecovery')}
        if 'taxRecovery' in b and b['taxRecovery'] != before['taxRecovery']:
            if run['run_type'] in (RunType.REGULAR, RunType.FINAL_SETTLEMENT):
                raise BadRequestError('only an add-on run (off-cycle, supplementary, arrears or bonus) has a tax choice')
            if run['status'] == RunStatus.APPROVED:
                raise ConflictError('run is approved; reopen it to change how its tax is recovered')
            changes['params'] = {**(run['params'] or {}), 'taxRecovery': b['taxRecovery']}
            if run['status'] in (RunStatus.COMPUTED, RunStatus.REVIEWED):
                # The payslips carry the old choice's tax: back to draft, to be calculated again.
                changes.update(status=RunStatus.DRAFT, reviewed_at=None)
        if changes:
            PayrollRun.objects.for_company(cid).filter(pk=run['id']).update(**changes)
        audit('update', 'payroll_run', actor_id=user.id, row_id=run['id'], before=before, after=b)
    return {'ok': True, 'recalculate': 'status' in changes}


def describe(run: dict, bs_year: int, bs_month: int) -> dict:
    """The add-on facts the run page and lists show (Rigo's Details box: related month, timing, payslip, note)."""
    params = run.get('params') or {}
    tr = params.get('taxRecovery')
    if not tr and run.get('run_type') not in (RunType.REGULAR, RunType.FINAL_SETTLEMENT):
        tr = svc.payroll_policy(str(run['company_id']))['addOnTaxRecovery']   # the run follows Payroll settings
    return {'label': run_label(run, bs_year, bs_month), 'name': run.get('name'), 'showOnPayslip': run.get('show_on_payslip', True),
            'payslip': 'Shown' if run.get('show_on_payslip', True) else 'Not shown',
            'timing': params.get('timing'), 'timingLabel': TIMING_LABEL.get(params.get('timing') or ''),
            'taxRecovery': tr, 'taxRecoveryLabel': TAX_RECOVERY_LABEL.get(tr or ''),
            'festivalRule': params.get('festivalRule'), 'relatedMonth': bs_month_name(bs_year, bs_month),
            'total': to_fixed(D((run.get('totals') or {}).get('gross') or 0), 2)}
