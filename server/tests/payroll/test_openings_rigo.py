"""PS-5: opening incomes and taxes paid in Rigo's shape: its columns import without editing, the employer's
contributions inside the gross are taxed once, the SST paid counts as tax paid, and Download gives back what Upload takes."""
from __future__ import annotations

import csv
import io
from decimal import Decimal

from django.test import Client

from .helpers import P, _h, attendance_for, get, post, put
from .test_payroll_exceptions import P5, computed, period, slip, w  # noqa: F401  (w is the fixture)

# The columns of Rigo's Employee Opening Incomes and Taxes Paid screen, as its Download writes them.
RIGO = ('EIN,Name,"Gross incl. SSF, PF, RF",SSF,PF,CIT,Other RF,Remote Area,SST Paid,TDS Paid\n'
        'E001,Sita,"2,48,000.00",37200,0,0,0,0,1200,8400\n'
        'E002,Ram,"1,86,000.00",27900,0,5000,0,0,0,3100\n')


def _import(w, text, **query):
    qs = '&'.join(f'{k}={v}' for k, v in query.items())
    res = Client().post(f'{P}/opening-balances/import' + (f'?{qs}' if qs else ''), text, content_type='text/csv', **_h(w['hr']))
    return res.status_code, res.json()


def _rows(w):
    return {r['emp_code']: r for r in get(w['hr'], '/opening-balances', {'fiscalYearStart': 2083}).body['balances']}


def test_rigos_file_imports_without_editing_and_the_totals_match(w):
    status, body = _import(w, RIGO, fiscalYearStart=2083)
    assert status == 200, body
    assert body == {'imported': 2}
    rows = _rows(w)
    sita, ram = rows['E001'], rows['E002']
    assert (sita['gross'], sita['ssf_deduction'], sita['sst_paid'], sita['tds_paid']) == ('248000.00', '37200.00', '1200.00', '8400.00')
    # Rigo's gross includes the employer's contributions: taxable once, as given.
    assert sita['gross_includes_employer'] is True and sita['taxable'] == '248000.00'
    # The retirement deduction is the sum of the funds.
    assert ram['retirement_employee'] == '32900.00'
    total = lambda k: sum(Decimal(r[k]) for r in rows.values())  # noqa: E731
    assert (total('gross'), total('ssf_deduction'), total('cit_deduction'), total('sst_paid'), total('tds_paid')) == (
        Decimal('434000'), Decimal('65100'), Decimal('5000'), Decimal('1200'), Decimal('11500'))


def test_a_gross_without_the_employer_share_adds_it_to_taxable_pay(w):
    demo = w['demo']
    r = put(w['hr'], '/opening-balances', {'employeeId': demo['sita'], 'fiscalYearStart': 2083, 'gross': '200000',
                                           'retirementEmployer': '16000', 'ssfDeduction': '24800', 'tdsPaid': '5000'})
    assert r.status == 200, r
    sita = _rows(w)['E001']
    assert (sita['taxable'], sita['retirement_employee'], sita['gross_includes_employer']) == ('216000.00', '24800.00', False)
    # With the employer share inside the gross it is not added again.
    put(w['hr'], '/opening-balances', {'employeeId': demo['sita'], 'fiscalYearStart': 2083, 'gross': '216000',
                                       'retirementEmployer': '16000', 'grossIncludesEmployer': True})
    assert _rows(w)['E001']['taxable'] == '216000.00'
    # A taxable figure that counts the employer share twice is refused.
    bad = put(w['hr'], '/opening-balances', {'employeeId': demo['sita'], 'fiscalYearStart': 2083, 'gross': '216000',
                                             'retirementEmployer': '16000', 'grossIncludesEmployer': True, 'taxable': '232000'})
    assert bad.status == 400


def test_the_sst_paid_counts_as_tax_paid_in_the_first_empora_month(w):
    demo = w['demo']
    assert put(w['hr'], '/opening-balances', {'employeeId': demo['sita'], 'fiscalYearStart': 2083, 'gross': '68000',
                                              'tdsPaid': '700', 'sstPaid': '300'}).status == 200
    attendance_for(demo['sita'], P5[2], P5[3])
    attendance_for(demo['ram'], P5[2], P5[3])
    run = computed(w, {'periodId': period(w, P5)})
    assert slip(w, run, demo['sita'])['tax']['ytdTdsPaid'] == '1000.00'


def test_download_gives_back_what_upload_takes(w):
    assert _import(w, RIGO, fiscalYearStart=2083)[0] == 200
    res = Client().get(f'{P}/opening-balances', {'fiscalYearStart': 2083, 'format': 'csv'}, **_h(w['hr']))
    assert res.status_code == 200
    text = res.content.decode('utf-8-sig')
    header = next(csv.reader(io.StringIO(text)))
    assert header[:12] == ['emp_code', 'name', 'fiscal_year_start', 'gross', 'gross_includes_employer', 'ssf', 'pf', 'cit', 'other_rf',
                           'remote_area', 'sst_paid', 'tds_paid']
    before = _rows(w)
    assert post(w['hr'], '/opening-balances/import', {'csv': text}).status == 200
    after = _rows(w)
    keep = ('gross', 'taxable', 'ssf_deduction', 'cit_deduction', 'sst_paid', 'tds_paid', 'retirement_employee', 'gross_includes_employer')
    assert {k: {f: v[f] for f in keep} for k, v in after.items()} == {k: {f: v[f] for f in keep} for k, v in before.items()}


def test_the_list_filters_by_name_or_code(w):
    assert _import(w, RIGO, fiscalYearStart=2083)[0] == 200
    r = get(w['hr'], '/opening-balances', {'fiscalYearStart': 2083, 'search': 'E002'}).body['balances']
    assert [x['emp_code'] for x in r] == ['E002']


def test_a_dry_run_shows_the_rows_and_errors_and_saves_nothing(w):
    """AD-3: Rigo's file previewed before cut-over: each row as it would be saved, and the rows that are wrong."""
    before = _rows(w)
    status, body = _import(w, RIGO + 'E999,Nobody,100,0,0,0,0,0,0,0\n', fiscalYearStart=2083, dryRun=1)
    assert status == 200, body
    assert body['dryRun'] is True and [e['row'] for e in body['errors']] == [4]
    assert {r['empCode']: r['taxable'] for r in body['rows']} == {'E001': '248000.00', 'E002': '186000.00'}
    assert _rows(w) == before
