"""
Salary certificate formats and letter settings (docs/rigo-parity/08-payroll-setup.md PS-15), as Rigo's Salary Certificate
(Income Details, Summary - Gross Pay Only, Summary - Gross Pay & Net Pay) and Letter Configuration (top margin, footer).
"""
from __future__ import annotations

from .test_api_payroll import app  # noqa: F401 - the React-style browser fixture
from .test_api_react_bodies import _locked_run


def cert(who, employee, **q):
    r = who.call('get', f'/certificates/{employee}', query={'fiscalYearStart': 2083, **q})
    assert r.headers['Content-Type'].startswith('text/html')
    return r.content.decode()


def test_each_format_prints_its_lines(app):
    hr, demo = app['hr'], app['demo']
    rid = _locked_run(hr, demo)
    hr.post(f'/runs/{rid}/publish')
    basic = next(c['name_en'] for c in hr.get('/components')['components'] if c['code'] == 'BASIC')
    detail = cert(hr, demo['sita'], kind='salary', format='detail')
    gross = cert(hr, demo['sita'], kind='salary', format='gross')
    both = cert(hr, demo['sita'], kind='salary', format='gross_net')
    # Income Details: every head, gross, the deductions and net.
    for text in (basic, 'Gross monthly salary', 'Less ', 'Net monthly salary', 'Retirement contributions', 'Tax deducted at source'):
        assert text in detail, text
    # Gross pay only: no heads, no deductions, no net.
    assert 'Gross monthly salary' in gross and 'Gross remuneration' in gross
    for text in (basic, 'Less ', 'Net monthly salary', 'Net pay', 'Tax deducted at source'):
        assert text not in gross, text
    # Gross and net: both totals, no heads.
    assert 'Gross monthly salary' in both and 'Net monthly salary' in both and 'Net pay' in both
    assert basic not in both and 'Less ' not in both
    assert hr.call('get', f"/certificates/{demo['sita']}", query={'kind': 'salary', 'format': 'short'}, expect=400)


def test_letter_settings_apply_to_both_certificates_and_set_the_employees_format(app):
    hr, sita, demo = app['hr'], app['sita'], app['demo']
    rid = _locked_run(hr, demo)
    hr.post(f'/runs/{rid}/publish')
    basic = next(c['name_en'] for c in hr.get('/components')['components'] if c['code'] == 'BASIC')
    s = hr.get('/letter-settings')
    assert (s['topMarginMm'], s['footerText'], s['defaultFormat']) == (0, '', 'detail')
    assert [f['label'] for f in s['formats']] == ['Income Details', 'Summary - Gross Pay Only', 'Summary - Gross Pay & Net Pay']
    assert 'class="foot"' not in cert(hr, demo['sita'], kind='tax')
    saved = hr.put('/letter-settings', {'topMarginMm': 45, 'footerText': 'Kathmandu · <b>01-5555555</b>', 'defaultFormat': 'gross'})
    assert (saved['topMarginMm'], saved['defaultFormat']) == (45, 'gross')
    for kind in ('tax', 'salary'):
        page = cert(hr, demo['sita'], kind=kind)
        assert 'margin-top:45mm' in page and 'margin:45mm auto 8mm' in page
        assert '<div class="foot">Kathmandu · &lt;b&gt;01-5555555&lt;/b&gt;</div>' in page
    # The employee's own download uses the company's default format and matches HR's for it.
    own = cert(sita, 'me', kind='salary')
    hrs = cert(hr, demo['sita'], kind='salary', format='gross')
    assert basic not in own and 'Net monthly salary' not in own
    assert own == hrs
    # Only payroll edits the settings; the values are checked.
    sita.call('get', '/letter-settings', expect=403)
    sita.call('put', '/letter-settings', {'topMarginMm': 10}, expect=403)
    hr.call('put', '/letter-settings', {'topMarginMm': 500}, expect=400)
    hr.call('put', '/letter-settings', {'defaultFormat': 'short'}, expect=400)
