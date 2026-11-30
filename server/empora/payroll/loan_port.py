"""
What the exit settlement review (EV-6) and the settlement sheet (PR-8) need from loans and advances, in one place so
they can move onto the loan schemes and recoveries being built separately (PS-10) without touching their callers. For
now: the loan table as it is, each loan's kind standing in for its scheme, and a recovery outside payroll recorded on
the settlement line itself (the loan closes when instalments and outside recoveries cover the principal).
"""
from __future__ import annotations

from decimal import Decimal

from django.db.models import OuterRef, Sum

from empora.core.audit import audit
from empora.db.models import ExitSettlementLine, Loan, LoanInstallment

from .queries import sum_of

ZERO = Decimal(0)
SCHEMES = {Loan.Kind.LOAN.value: 'Loan', Loan.Kind.ADVANCE.value: 'Advance'}


def scheme_of(kind: str) -> tuple[str, str]:
    """(key, label) of the loan or advance scheme a loan belongs to (PS-10 adds real schemes; today its kind)."""
    return kind, SCHEMES.get(kind, str(kind).title())


def _outside(company_id: str, loan_ids) -> dict[str, Decimal]:
    """Recovered outside payroll by locked settlements, per loan."""
    rows = (ExitSettlementLine.objects.for_company(company_id)
            .filter(kind=ExitSettlementLine.Kind.LOAN, loan_id__in=list(loan_ids), settlement__settled_at__isnull=False,
                    outside_amount__gt=0)
            .values('loan_id').annotate(n=Sum('outside_amount')))
    return {str(r['loan_id']): r['n'] for r in rows}


def loans_of(company_id: str, employee_id: str, *, include_ids=()) -> list[dict]:
    """The employee's active loans and advances with something outstanding (plus `include_ids` whatever their state):
    [{'id', 'kind', 'scheme', 'schemeLabel', 'note', 'principal', 'repaid', 'outstanding', 'status'}] as Decimals."""
    from django.db.models import Q
    paid = sum_of(LoanInstallment.objects.for_company(company_id).filter(loan_id=OuterRef('pk')), 'amount', group='loan_id')
    rows = list(Loan.objects.for_company(company_id)
                .filter(Q(status=Loan.Status.ACTIVE) | Q(pk__in=list(include_ids)), employee_id=employee_id)
                .annotate(paid=paid).order_by('created_at', 'id')
                .values('id', 'kind', 'note', 'principal', 'paid', 'status', 'start_bs_year', 'start_bs_month'))
    outside = _outside(company_id, [r['id'] for r in rows])
    keep = {str(i) for i in include_ids}
    out = []
    for r in rows:
        repaid = Decimal(r['paid'] or 0) + outside.get(str(r['id']), ZERO)
        left = Decimal(r['principal']) - repaid
        if str(r['id']) in keep or (r['status'] == Loan.Status.ACTIVE and left > 0):
            key, label = scheme_of(r['kind'])
            out.append({'id': str(r['id']), 'kind': r['kind'], 'scheme': key, 'schemeLabel': label, 'note': r['note'],
                        'principal': Decimal(r['principal']), 'repaid': repaid, 'outstanding': max(left, ZERO),
                        'status': r['status'], 'start': f"{r['start_bs_year']}-{r['start_bs_month']:02d}"})
    return out


def record_outside_recovery(company_id: str, loan_id: str, amount: Decimal, *, settlement_line_id: str, actor_id: str | None) -> None:
    """A recovery outside payroll at an exit: recorded (the receipt is the settlement line) and the loan closed when
    covered. PS-10 may move this to its own repayment records."""
    audit('recover_outside_payroll', 'loan', actor_id=actor_id, row_id=str(loan_id),
          after={'amount': str(amount), 'settlementLineId': str(settlement_line_id)})


def close_repaid(company_id: str, loan_ids) -> int:
    """Close the loans whose instalments and outside recoveries now cover the principal."""
    ids = [str(i) for i in loan_ids]
    if not ids:
        return 0
    paid = {str(r['loan_id']): r['n'] for r in LoanInstallment.objects.for_company(company_id).filter(loan_id__in=ids)
            .values('loan_id').annotate(n=Sum('amount'))}
    outside = _outside(company_id, ids)
    loans = Loan.objects.for_company(company_id)
    done = [i for i, principal in loans.filter(pk__in=ids, status=Loan.Status.ACTIVE).values_list('id', 'principal')
            if Decimal(paid.get(str(i), ZERO)) + outside.get(str(i), ZERO) >= Decimal(principal)]
    return loans.filter(pk__in=done).update(status=Loan.Status.CLOSED) if done else 0
