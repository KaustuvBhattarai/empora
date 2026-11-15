"""The audit chain's nightly verification and anchor, and security-alert notifications (SEC-B-08,
docs/security/AUDIT_CHAIN.md)."""
from hajiri.core.audit_chain import nightly, notify_alerts
from hajiri.worker.registry import daily_job, periodic_job


@daily_job('auditChain')
def audit_chain(now):
    return nightly(now)


@periodic_job('securityAlerts', every_seconds=120)
def security_alerts(now):
    return notify_alerts(now)
