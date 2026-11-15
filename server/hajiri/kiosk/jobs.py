"""Kiosk housekeeping: used identification tickets are forgotten an hour after they expired (SEC-A-16)."""
from hajiri.worker.registry import periodic_job

from .tokens import purge_used_tickets


@periodic_job('kioskTicketPurge', every_seconds=3600)
def kiosk_ticket_purge(now):
    return purge_used_tickets()
