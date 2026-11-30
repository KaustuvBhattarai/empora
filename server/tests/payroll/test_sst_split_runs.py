"""PR-2 through a pay run: SST and income tax on their own payslip lines, the year-to-date SST, and the tax deposit
reading the stored split; an SSF contributor pays no SST."""
from __future__ import annotations

from decimal import Decimal

from .helpers import execute, get
from .test_payroll_exceptions import P5, P6, regular, slip, w  # noqa: F401  (w is the fixture)


def _amount(s, code) -> Decimal:
    return Decimal(next((ln['amount'] for ln in s['lines'] if ln['code'] == code), '0'))


def test_sst_is_withheld_on_its_own_line_and_the_deposit_and_the_next_month_read_it(w):
    sita, ram = w['demo']['sita'], w['demo']['ram']
    execute("UPDATE employee SET regime = 'none' WHERE id = %s", [ram])   # Ram pays SST; Sita contributes to the SSF
    p5 = regular(w, P5)
    s = slip(w, p5, ram)
    sst = _amount(s, 'SST')
    assert sst > 0 and Decimal(s['payslip']['tds']) == sst + _amount(s, 'TDS')
    assert Decimal(s['tax']['sstWithheld']) == sst
    # All of Ram's tax is in the 1% band: the payslip's TDS is all SST.
    assert _amount(s, 'TDS') == 0
    sita_slip = slip(w, p5, sita)
    assert _amount(sita_slip, 'SST') == 0 and not any(ln['code'] == 'SST' for ln in sita_slip['lines'])
    # The tax deposit's SST sheet (e-TDS type 33) has Ram's SST; his income tax is nil, so the TDS sheet leaves him out.
    def sheet(name):
        res = get(w['hr'], '/reports/tax-deposit', {'bsYear': 2083, 'bsMonth': 5, 'sheet': name})
        return {r['empCode']: r for r in res.body['rows']}
    sst_sheet, tds_sheet = sheet('sst'), sheet('tds')
    assert Decimal(sst_sheet['E002']['tdsAmount']) == sst and 'E002' not in tds_sheet
    assert Decimal(sst_sheet['E001']['tdsAmount']) == 0
    # The next month counts the SST withheld so far.
    assert Decimal(slip(w, regular(w, P6), ram)['tax']['ytdSstPaid']) == sst
