"""
RigoHR's separation flags in payroll (EV-5; Set Separation in RigoHR).

"Do not process pay": the person is left out of regular pay runs from the BS month of their separation date (the last
working day) until HR clears the flag; pre-flight names them, and a regular run calculated before the flag was set
cannot be locked until it is calculated again. Their pay for that month is not processed by the regular run, so the
final settlement (when the exit has one) pays the month's salary, as it does for any month a locked regular run did not
pay. Clearing the flag puts them back into the next calculation. A cancelled, withdrawn or rejected exit does not count.

"Without settlement" (RigoHR's "Record only") is read by the exit itself (empora.lifecycle.service): no final
settlement is expected and the exit completes without one.
"""
from __future__ import annotations

from engines.bs_calendar import ad_to_bs, bs_month_bounds

from empora.core.errors import ConflictError
from empora.db.models import EmployeeExit, Payslip

COUNTING = (EmployeeExit.Status.PENDING, EmployeeExit.Status.ACCEPTED, EmployeeExit.Status.COMPLETED)


def separation_month_start(lwd) -> str:
    """The first day (ISO) of the BS month that contains the separation date."""
    bs = ad_to_bs(lwd.isoformat() if hasattr(lwd, 'isoformat') else str(lwd))
    return str(bs_month_bounds(bs.year, bs.month)['startAd'])


def not_processed(company_id: str, start_ad: str, end_ad: str) -> dict[str, str]:
    """{employee id: exit id} of the people whose exit says "Do not process pay" and whose separation month has begun
    by the end of the period [start_ad, end_ad] while they are still employed in it: regular pay runs of the period
    leave them out."""
    out: dict[str, str] = {}
    rows = (EmployeeExit.objects.for_company(company_id).filter(do_not_process_pay=True, status__in=COUNTING)
            .values_list('id', 'employee_id', 'accepted_lwd', 'proposed_lwd'))
    for xid, eid, accepted, proposed in rows:
        lwd = accepted or proposed
        if lwd and lwd.isoformat() >= start_ad and separation_month_start(lwd) <= end_ad:
            out[str(eid)] = str(xid)
    return out


def assert_regular_run_lockable(company_id: str, run: dict, period: dict) -> None:
    """A regular run calculated before "Do not process pay" was set still pays the person: calculate it again."""
    held = not_processed(company_id, period['start_ad'], period['end_ad'])
    if not held:
        return
    clash = list(Payslip.objects.for_company(company_id).filter(run_id=run['id'], employee_id__in=list(held))
                 .order_by('employee__emp_code').values_list('employee__emp_code', flat=True))
    if clash:
        raise ConflictError(f"{', '.join(clash)} {'is' if len(clash) == 1 else 'are'} set to \"Do not process pay\" on their "
                            'separation; calculate this run again (they are left out) before locking it')
