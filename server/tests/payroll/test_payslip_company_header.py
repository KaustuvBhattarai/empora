"""AD-26: the payslip names the company's address and registration number under its name."""
from empora.payroll.payslip_html import render_payslip_html


def _slip(company):
    return {'company': company, 'payslipId': 'p1', 'numerals': 'latin',
            'employee': {'code': 'E1', 'nameEn': 'Sita', 'nameNe': None, 'designation': None, 'department': None,
                         'panMasked': None, 'ssfMasked': None, 'bankMasked': None},
            'period': {'bsYear': 2083, 'bsMonth': 1, 'startAd': '2026-04-14', 'endAd': '2026-05-14', 'projected': False},
            'paidDays': '30', 'lopDays': '0', 'otHours': '0', 'lines': [], 'gross': '0', 'totalDeductions': '0',
            'employerStatutory': '0', 'net': '0', 'ytd': {'gross': '0', 'tds': '0', 'statutory': '0'}, 'explain': [], 'held': False}


def test_the_header_shows_address_and_registration_number():
    html = render_payslip_html(_slip({'nameEn': 'HKU', 'nameNe': None, 'address': 'Ward 4 & 5, Lalitpur',
                                      'registrationNo': 'REG-123'}))
    assert 'Ward 4 &amp; 5, Lalitpur' in html and 'Registration no. REG-123' in html


def test_a_company_without_them_prints_only_its_name():
    html = render_payslip_html(_slip({'nameEn': 'HKU', 'nameNe': None, 'address': None, 'registrationNo': None}))
    assert 'Registration no.' not in html and '<h1>HKU</h1>' in html
