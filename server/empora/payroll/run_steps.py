"""
Per-step sign-off in the pay run (docs/rigo-parity/07-payroll-processing.md PP-22; Rigo: Mark as Done, "Reviewed by
<user>, <time>" and Need Further Review on each step of Salary Processing).

- The run's params hold `steps: {preflight, inputs, review: {by, at}}`.
- Signing a step records the user and the time; "Needs another look" removes that step's sign-off and the later ones.
- Changing an input clears the Inputs and Review sign-offs; calculating again clears the Review sign-off.
- With the payroll policy `stepSignOff` on, Mark reviewed is refused until every step is signed off.
"""
from __future__ import annotations

from datetime import datetime, timezone

from django.db import transaction

from empora.core.audit import audit
from empora.core.errors import BadRequestError, ConflictError
from empora.db.models import AppUser, PayrollRun

from .numbers import iso_ms

STEPS = ('preflight', 'inputs', 'review')
NAMES = {'preflight': 'Pre-flight', 'inputs': 'Inputs', 'review': 'Calculate & review'}
OPEN = ('draft', 'preflight_failed', 'computed', 'reviewed')


def _later(step: str) -> tuple[str, ...]:
    return STEPS[STEPS.index(step):]


def _write(company_id: str, run_id: str, change) -> tuple[dict, dict]:
    """Apply `change(steps) -> steps` to the run's params under a row lock; returns (run fields, new steps)."""
    with transaction.atomic():
        row = (PayrollRun.objects.for_company(company_id).select_for_update().filter(pk=run_id)
               .values('id', 'status', 'computed_at', 'params').get())
        params = row['params'] or {}
        before = dict(params.get('steps') or {})
        after = change(dict(before))
        if after != before:
            PayrollRun.objects.for_company(company_id).filter(pk=run_id).update(params={**params, 'steps': after})
    return row, after


def clear(company_id: str, run_id: str, from_step: str) -> None:
    """Remove the sign-offs of `from_step` and the steps after it (an input changed, or the run was calculated again)."""
    _write(company_id, run_id, lambda s: {k: v for k, v in s.items() if k not in _later(from_step)})


def view(company_id: str, steps: dict) -> dict:
    """Each step's sign-off with the user's name."""
    ids = {v.get('by') for v in steps.values() if isinstance(v, dict) and v.get('by')}
    names = dict(AppUser.objects.for_company(company_id).filter(pk__in=ids).values_list('id', 'name')) if ids else {}
    names = {str(k): v for k, v in names.items()}
    return {k: ({**steps[k], 'byName': names.get(str(steps[k].get('by')))} if isinstance(steps.get(k), dict) else None)
            for k in STEPS}


def steps_of(company_id: str, run: dict) -> dict:
    return view(company_id, (run.get('params') or {}).get('steps') or {})


def sign(company_id: str, run_id: str, step: str, actor_id: str) -> dict:
    """POST /payroll/runs/:id/steps/:step/done."""
    if step not in STEPS:
        raise BadRequestError(f"step must be one of {', '.join(STEPS)}")
    stamp = {'by': str(actor_id), 'at': iso_ms(datetime.now(timezone.utc))}

    def change(s):
        return {**s, step: stamp}
    row = (PayrollRun.objects.for_company(company_id).filter(pk=run_id).values('status', 'computed_at').get())
    if row['status'] not in OPEN:
        raise ConflictError(f"run is {row['status']}; its steps can no longer be signed off")
    if step == 'review' and not row['computed_at']:
        raise ConflictError('calculate the run before signing off its review')
    _, after = _write(company_id, run_id, change)
    audit('step_done', 'payroll_run', actor_id=actor_id, row_id=str(run_id), after={'step': step})
    return view(company_id, after)


def unsign(company_id: str, run_id: str, step: str, actor_id: str) -> dict:
    """DELETE /payroll/runs/:id/steps/:step/done: "Needs another look" (this step and the later ones)."""
    if step not in STEPS:
        raise BadRequestError(f"step must be one of {', '.join(STEPS)}")
    row = (PayrollRun.objects.for_company(company_id).filter(pk=run_id).values('status').get())
    if row['status'] not in OPEN:
        raise ConflictError(f"run is {row['status']}; its steps can no longer change")
    _, after = _write(company_id, run_id, lambda s: {k: v for k, v in s.items() if k not in _later(step)})
    audit('step_reopened', 'payroll_run', actor_id=actor_id, row_id=str(run_id), after={'step': step})
    return view(company_id, after)


def assert_signed_off(run: dict) -> None:
    """Mark reviewed with the policy on: every step signed off."""
    steps = (run.get('params') or {}).get('steps') or {}
    missing = [NAMES[k] for k in STEPS if not isinstance(steps.get(k), dict)]
    if missing:
        raise ConflictError(f"sign off every step before marking the run reviewed (not yet: {', '.join(missing)})",
                            {'code': 'steps_not_signed_off', 'steps': missing})
