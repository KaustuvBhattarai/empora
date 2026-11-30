"""
Per-employee calculation errors (docs/rigo-parity/07-payroll-processing.md PP-11), as Rigo's Save Calculation result:
each employee whose pay cannot be worked out is listed with the field, the issue, how to resolve it and where. The run
stays all or nothing: with any error nothing is written.
"""
from __future__ import annotations

import re

from engines.payroll.formula import FormulaError

from empora.core.errors import UnprocessableError

_CODE = re.compile(r'^([A-Z][A-Z0-9_]*): (.+)$', re.S)


class CalculationErrors(Exception):
    """Raised at the end of a calculation that found errors (rolls the calculation back)."""

    def __init__(self, errors: list[dict]):
        super().__init__(f'{len(errors)} calculation errors')
        self.errors = errors


def entry(emp: dict, exc: Exception, *, field: str | None = None, fix: str | None = None, link: str | None = None) -> dict:
    """One row: employee, field, issue, how to resolve it and the page where it is resolved."""
    eid = str(emp['id'])
    text = str(getattr(exc, 'message', None) or exc)
    m = _CODE.match(text)
    code = field or getattr(exc, 'component', None) or (m.group(1) if m else None)
    issue = m.group(2) if m and not field and not getattr(exc, 'component', None) else text
    if text.startswith(f"{emp.get('emp_code')}: "):
        issue = text[len(emp['emp_code']) + 2:]
    formula = isinstance(exc, FormulaError) or any(w in issue for w in ('formula', 'identifier', 'condition', 'rule '))
    if fix is None:
        fix = (f'Correct the formula of {code} in Salary structures, then calculate again' if formula and code else
               'Correct the formula in Salary structures, then calculate again' if formula else
               f"Check {code} on the employee's pay, then calculate again" if code else
               "Check the employee's salary and inputs for this month, then calculate again")
    if link is None:
        link = '/payroll/structures' if formula else f'/employees/{eid}?tab=pay'
    return {'employeeId': eid, 'empCode': emp.get('emp_code'), 'name': emp.get('name_en'), 'field': code or 'Salary',
            'issue': issue, 'fix': fix, 'link': link}


def wage_change(emp: dict, exc: Exception) -> dict:
    return entry(emp, exc, field='Salary', link=f"/payroll/assignments?employeeId={emp['id']}",
                 fix='Start the new salary on the first day of a period, or pay the difference as a one-time input')


def refuse(errors: list[dict]) -> UnprocessableError:
    """The 422 of POST /runs/<id>/compute: {error, errors: [...]}."""
    n = len({e['employeeId'] for e in errors})
    return UnprocessableError(f"Calculation stopped: {n} {'employee needs' if n == 1 else 'employees need'} fixing",
                              {'constraint': 'calculation_errors', 'errors': errors})
