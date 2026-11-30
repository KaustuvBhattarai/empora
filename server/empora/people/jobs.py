"""Worker jobs and hooks of the people app (module-jobs.ts careerEventsApplied; integrations.ts hire hook)."""
from empora.worker.registry import daily_job, register_hook

from .career import apply_due_career_events, record_career_event


@daily_job('careerEventsApplied')
def career_events_applied(now):
    return apply_due_career_events(now)


@daily_job('headsSynced')
def heads_synced(now):
    """Branch and department heads follow the appointments in force today (docs/rigo-parity CH-8)."""
    from empora.core.clock import npt_today

    from .heads import sync_all
    return sync_all(npt_today(now))


def _record(*, company_id, employee_id, kind, effective_date, details=None, note=None, actor_id=None):
    return record_career_event(company_id=company_id, employee_id=employee_id, kind=kind, effective_date=effective_date,
                               details=details or {}, note=note, actor_id=actor_id)


register_hook('people.record_career_event', _record)
