"""
Salary sheet for one pay run (port of payroll/salary-sheet.ts): one row per employee with every earning, deduction and
employer contribution in its own column, plus totals, as data, CSV for Excel and a printable A4 page. It is the HR
record of what each person is owed; nothing here talks to a bank or an accounting system. Also the SSF sheet
(exports.ts).
"""
from __future__ import annotations

import csv
import io
from datetime import datetime, timedelta, timezone
from decimal import localcontext

from django.db.models import Exists, F, OuterRef
from django.utils.html import escape

from engines.payroll import amount_in_words_en, format_npr
from engines.bs_calendar import bs_month_bounds
from engines.payroll.numeric import ENGINE_CONTEXT, D, js_str, to_fixed

from empora.core.bsdate import bs_label, bs_month_name
from empora.core.collation import collate_key
from empora.core.crypto import field_cipher
from empora.db.models import Employee, PayrollHold, PayrollRun, Payslip, PayslipLine
from empora.web.csv import cell_text

from .numbers import iso, iso_ms
from .report_scope import slip_placements


def esc(s) -> str:
    """HTML-escaped text ('' for None)."""
    return escape('' if s is None else str(s))


def csv_text(rows, *, bom: bool = False) -> str:
    """RFC 4180 rows with CRLF line ends (the csv module), formula-protected cells; a BOM so Excel reads UTF-8."""
    buf = io.StringIO()
    if bom:
        buf.write('\ufeff')
    w = csv.writer(buf, lineterminator='\r\n')
    for row in rows:
        w.writerow([cell_text(v) for v in row])
    return buf.getvalue()

RUN_TYPE = {'regular': 'Regular', 'supplementary': 'Supplementary', 'arrears': 'Arrears', 'off_cycle': 'Off-cycle',
            'final_settlement': 'Final settlement', 'bonus': 'Bonus'}
TYPES = ('earning', 'deduction', 'employer_contribution')


DEFAULT_FOOTER = ['Prepared by', 'Checked by', 'Approved by']


def sheet_footer(company_id: str) -> dict:
    """The lines printed under the salary sheet (Rigo's Config Report): Settings › Payroll, sheetFooter and
    sheetFooterLayout ('row', left to right, or 'column', top to bottom). Prepared by, Checked by, Approved by until
    the company sets its own."""
    from empora.core.settings_store import get_setting
    v = get_setting(company_id, 'payroll.policy', {}) or {}
    lines = [str(x).strip() for x in (v.get('sheetFooter') or []) if str(x).strip()] if isinstance(v.get('sheetFooter'), list) else []
    return {'lines': lines or list(DEFAULT_FOOTER), 'layout': 'column' if v.get('sheetFooterLayout') == 'column' else 'row'}


def _sheet_body(company_id: str, slips_qs, *, reveal: bool = False) -> tuple[dict, list[dict], dict]:
    """(columns, rows, totals) of a salary sheet over some payslips: one row per employee (a month's runs add up), each
    person where the payslip was paid (the placement saved with it, PR-12), with the identifiers Rigo's sheet carries
    (EIN, PAN, SSF and CIT numbers, bank and account). PAN and the account show their last 4 digits unless `reveal`
    (the downloaded file)."""
    from .compliance import _decrypt_pan
    held = PayrollHold.objects.filter(run_id=OuterRef('run_id'), employee_id=OuterRef('employee_id')).exclude(
        status=PayrollHold.Status.CANCELLED)
    slips = list(slips_qs.order_by('employee__emp_code', 'run__locked_at', 'run__created_at')
                 .annotate(held=Exists(held))
                 .values('id', 'employee_id', 'paid_days', 'lop_days', 'ot_hours', 'gross', 'total_deductions', 'net', 'employer_statutory',
                         'flags', 'held', emp_code=F('employee__emp_code'), name_en=F('employee__name_en'),
                         designation=F('employee__designation'), job_level=F('employee__job_level'), bank_code=F('employee__bank_code'),
                         bank_branch=F('employee__bank_branch'), bank_account_last4=F('employee__bank_account_last4'),
                         alt_code=F('employee__alt_code'), pan_enc=F('employee__pan_enc'), ssf_id=F('employee__ssf_id'),
                         cit_id=F('employee__cit_id'), account_enc=F('employee__bank_account_enc'),
                         placement=F('inputs_snapshot__placement'), end_ad=F('run__period__end_ad')))
    # Each person sits where the payslip was paid (the placement saved with it), not where they are today, so a
    # reprinted sheet agrees with the cost-centre totals and the journal (PR-12).
    places = slip_placements(company_id, slips)
    owner = {str(sl['id']): str(sl['employee_id']) for sl in slips}
    lines = (PayslipLine.objects.filter(payslip_id__in=list(owner)).exclude(type=PayslipLine.Type.STATISTICAL)
             .order_by('sort_order', 'component_code').values('payslip_id', 'component_code', 'type', 'name_en', 'amount', 'sort_order'))
    cols: dict[str, dict[str, dict]] = {t: {} for t in TYPES}
    byemp: dict[str, dict[str, dict[str, str]]] = {}
    rounding: dict[str, str] = {}
    with localcontext(ENGINE_CONTEXT):
        for ln in lines:
            eid = owner[str(ln['payslip_id'])]
            if ln['component_code'] == 'ROUNDING':
                v = -D(ln['amount']) if ln['type'] == 'deduction' else D(ln['amount'])
                rounding[eid] = to_fixed(D(rounding.get(eid, 0)) + v, 2)
                continue
            seen = cols[ln['type']].get(ln['component_code'])
            if not seen or ln['sort_order'] < seen['order']:
                cols[ln['type']][ln['component_code']] = {'name': ln['name_en'], 'order': ln['sort_order']}
            b = byemp.setdefault(eid, {t: {} for t in TYPES})
            b[ln['type']][ln['component_code']] = to_fixed(D(b[ln['type']].get(ln['component_code'], 0)) + D(ln['amount']), 2)

        def lst(t):
            items = list(cols[t].items())
            items.sort(key=lambda kv: (kv[1]['order'], collate_key(kv[0])))
            return [{'code': c, 'name': v['name']} for c, v in items]
        columns = {'earnings': lst('earning'), 'deductions': lst('deduction'), 'employer': lst('employer_contribution'), 'rounding': bool(rounding)}

        def sum_of(rec):
            t = D(0)
            for v in rec.values():
                t = t + D(v)
            return t
        mine: dict[str, list[dict]] = {}
        for sl in slips:
            mine.setdefault(str(sl['employee_id']), []).append(sl)
        out_rows = []
        for i, (eid, group) in enumerate(mine.items()):
            sl = group[0]
            b = byemp.get(eid) or {t: {} for t in TYPES}
            add = lambda k, g=group: sum((D(x[k]) for x in g), D(0))  # noqa: E731
            employer_total = sum_of(b['employer_contribution']) if b['employer_contribution'] else add('employer_statutory')
            place = places[str(sl['id'])]
            pan = _decrypt_pan(sl['pan_enc'], eid) if sl['pan_enc'] is not None else None
            account = None
            if reveal and sl['account_enc'] is not None:
                account = field_cipher().decrypt(bytes(sl['account_enc']), f'employee:{eid}:bank')
            elif sl['bank_account_last4']:
                account = f"****{sl['bank_account_last4']}"
            out_rows.append({
                'sn': i + 1, 'employeeId': eid, 'empCode': sl['emp_code'], 'name': sl['name_en'], 'designation': place['designation'],
                'department': place['department'], 'branch': place['branch'],
                'paidDays': js_str(max(D(x['paid_days']) for x in group)), 'lopDays': js_str(max(D(x['lop_days']) for x in group)),
                'otHours': js_str(add('ot_hours')), 'earnings': b['earning'], 'gross': to_fixed(add('gross'), 2),
                'deductions': b['deduction'], 'totalDeductions': to_fixed(add('total_deductions'), 2), 'rounding': rounding.get(eid, '0.00'),
                'net': to_fixed(add('net'), 2), 'employer': b['employer_contribution'], 'employerTotal': to_fixed(employer_total, 2),
                'costToCompany': to_fixed(add('gross') + employer_total, 2),
                'ein': sl['alt_code'] or None, 'pan': (pan if reveal else f'*****{pan[-4:]}') if pan else None,
                'ssfId': sl['ssf_id'] or None, 'citId': sl['cit_id'] or None, 'bankName': sl['bank_code'] or None,
                'bank': ', '.join(x for x in (sl['bank_code'], sl['bank_branch']) if x) or None,
                'bankAccount': account,
                'flags': list(dict.fromkeys(f for x in group for f in [*(x['flags'] if isinstance(x['flags'], list) else []),
                                                                       *(['PayHeld'] if x['held'] else [])])),
            })

        def total(pick):
            t = D(0)
            for r in out_rows:
                v = pick(r)
                t = t + D(v if v is not None else 0)
            return t

        def totals_by(cs, k):
            return {c['code']: to_fixed(total(lambda r, c=c: r[k].get(c['code'])), 2) for c in cs}
        totals = {
            'paidDays': js_str(total(lambda r: r['paidDays'])), 'lopDays': js_str(total(lambda r: r['lopDays'])),
            'otHours': js_str(total(lambda r: r['otHours'])),
            'earnings': totals_by(columns['earnings'], 'earnings'), 'gross': to_fixed(total(lambda r: r['gross']), 2),
            'deductions': totals_by(columns['deductions'], 'deductions'), 'totalDeductions': to_fixed(total(lambda r: r['totalDeductions']), 2),
            'rounding': to_fixed(total(lambda r: r['rounding']), 2), 'net': to_fixed(total(lambda r: r['net']), 2),
            'employer': totals_by(columns['employer'], 'employer'), 'employerTotal': to_fixed(total(lambda r: r['employerTotal']), 2),
            'costToCompany': to_fixed(total(lambda r: r['costToCompany']), 2),
        }
    return columns, out_rows, totals


def salary_sheet(company_id: str, run_id: str, *, reveal: bool = False) -> dict | None:
    h = (PayrollRun.objects.for_company(company_id).filter(pk=run_id)
         .values('id', 'run_type', 'name', 'status', 'locked_at', 'approved_at', 'period__bs_year', 'period__bs_month', 'period__start_ad',
                 'period__end_ad', 'period__days', company_name=F('company__name_en'), maker_name=F('maker__name'),
                 checker_name=F('checker__name'))
         .first())
    if not h:
        return None
    columns, out_rows, totals = _sheet_body(company_id, Payslip.objects.filter(run_id=run_id), reveal=reveal)
    return {
        'company': h['company_name'],
        'period': {'label': bs_month_name(h['period__bs_year'], h['period__bs_month']), 'bsYear': h['period__bs_year'],
                   'bsMonth': h['period__bs_month'], 'from': iso(h['period__start_ad']), 'to': iso(h['period__end_ad']),
                   'days': h['period__days']},
        'run': {'id': str(h['id']), 'type': h['run_type'], 'name': h['name'], 'status': h['status'], 'final': h['locked_at'] is not None,
                'preparedBy': h['maker_name'], 'approvedBy': h['checker_name'], 'approvedAt': iso_ms(h['approved_at']),
                'lockedAt': iso_ms(h['locked_at'])},
        'columns': columns, 'rows': out_rows, 'totals': totals, 'footer': sheet_footer(company_id),
    }


def month_sheet(company_id: str, qy: dict, *, reveal: bool = False) -> dict:
    """Rigo's Monthly Salary Sheet: every locked run of a BS month (or the one run chosen) added up per employee, with
    the shared report filters on the placement saved with each payslip (PR-11, PR-12)."""
    from empora.db.models import Company

    from .queries import locked_payslips
    from .report_scope import scoped
    b = bs_month_bounds(qy['bsYear'], qy['bsMonth'])
    slips = locked_payslips().filter(run__company_id=company_id, run__period__bs_year=qy['bsYear'], run__period__bs_month=qy['bsMonth'])
    if qy.get('runId'):
        slips = slips.filter(run_id=qy['runId'])
    runs = list(PayrollRun.objects.for_company(company_id).filter(pk__in=slips.values('run_id')).order_by('locked_at')
                .values('id', 'run_type', 'locked_at', maker_name=F('maker__name'), checker_name=F('checker__name')))
    columns, out_rows, totals = _sheet_body(company_id, scoped(company_id, slips, qy, to_ad=b['endAd']), reveal=reveal)
    one = runs[0] if len(runs) == 1 else None
    return {
        'company': Company.objects.filter(pk=company_id).values_list('name_en', flat=True).first(),
        'period': {'label': bs_month_name(qy['bsYear'], qy['bsMonth']), 'bsYear': qy['bsYear'], 'bsMonth': qy['bsMonth'],
                   'from': iso(b['startAd']), 'to': iso(b['endAd']), 'days': b['days']},
        'run': {'id': str(one['id']) if one else None, 'type': one['run_type'] if one else 'month', 'status': 'locked', 'final': True,
                'preparedBy': one['maker_name'] if one else None, 'approvedBy': one['checker_name'] if one else None,
                'approvedAt': None, 'lockedAt': iso_ms(runs[-1]['locked_at']) if runs else None},
        'runs': [{'id': str(r['id']), 'type': r['run_type'], 'label': RUN_TYPE.get(r['run_type'], r['run_type'])} for r in runs],
        'columns': columns, 'rows': out_rows, 'totals': totals, 'footer': sheet_footer(company_id),
    }


def sheet_filename(s: dict, ext: str = 'csv') -> str:
    return f"salary-sheet-{s['period']['bsYear']}-{s['period']['bsMonth']:02d}{'' if s['run']['final'] else '-draft'}.{ext}"


def month_sheet_filename(s: dict, ext: str = 'csv') -> str:
    kind = '' if s['run']['type'] == 'month' else f"-{s['run']['type'].replace('_', '-')}"
    return f"salary-sheet-{s['period']['bsYear']}-{s['period']['bsMonth']:02d}{kind}.{ext}"


def month_sheet_csv(s: dict) -> str:
    """Rigo's Monthly Salary Sheet download: Employee Name | EID | EIN | Pay days | the income heads | Gross Income | the
    deduction heads | Total Deduction | Net Salary | PAN | SSF Number | CIT Number | Bank | A/C, then the Grand Total row.
    PMD waits until its meaning is known (open question 7)."""
    earn, ded = s['columns']['earnings'], s['columns']['deductions']
    header = ['Employee Name', 'EID', 'EIN', 'Pay days', *[x['name'] for x in earn], 'Gross Income', *[x['name'] for x in ded],
              'Total Deduction', 'Net Salary', 'PAN', 'SSF Number', 'CIT Number', 'Bank', 'A/C']
    body = [[r['name'], r['empCode'], r['ein'] or '', r['paidDays'], *[r['earnings'].get(x['code'], '0.00') for x in earn], r['gross'],
             *[r['deductions'].get(x['code'], '0.00') for x in ded], r['totalDeductions'], r['net'], r['pan'] or '', r['ssfId'] or '',
             r['citId'] or '', r['bankName'] or '', r['bankAccount'] or ''] for r in s['rows']]
    t = s['totals']
    foot = ['Grand Total', '', '', t['paidDays'], *[t['earnings'][x['code']] for x in earn], t['gross'],
            *[t['deductions'][x['code']] for x in ded], t['totalDeductions'], t['net'], '', '', '', '', '']
    return csv_text([header, *body, foot], bom=True)


def salary_sheet_csv(s: dict) -> str:
    """CSV with a byte-order mark so Excel opens it as UTF-8; one header row, one row per employee, a totals row."""
    c = s['columns']
    earn, ded, emp = c['earnings'], c['deductions'], c['employer']
    rnd = c['rounding']
    header = ['S.N.', 'Employee code', 'Name', 'Designation', 'Department', 'Paid days', 'Unpaid days', 'OT hours',
              *[x['name'] for x in earn], 'Gross pay', *[x['name'] for x in ded], 'Total deductions', *(['Rounding'] if rnd else []), 'Net pay',
              *[f"{x['name']} (employer)" for x in emp], 'Employer contributions', 'Cost to company', 'EIN', 'PAN', 'SSF number',
              'CIT number', 'Bank', 'Account']
    body = [[str(r['sn']), r['empCode'], r['name'], r['designation'] or '', r['department'] or '', r['paidDays'], r['lopDays'], r['otHours'],
             *[r['earnings'].get(x['code'], '0.00') for x in earn], r['gross'], *[r['deductions'].get(x['code'], '0.00') for x in ded],
             r['totalDeductions'], *([r['rounding']] if rnd else []), r['net'], *[r['employer'].get(x['code'], '0.00') for x in emp],
             r['employerTotal'], r['costToCompany'], r['ein'] or '', r['pan'] or '', r['ssfId'] or '', r['citId'] or '', r['bank'] or '',
             r['bankAccount'] or ''] for r in s['rows']]
    t = s['totals']
    foot = ['', '', f"Total ({len(s['rows'])})", '', '', t['paidDays'], t['lopDays'], t['otHours'], *[t['earnings'][x['code']] for x in earn], t['gross'],
            *[t['deductions'][x['code']] for x in ded], t['totalDeductions'], *([t['rounding']] if rnd else []), t['net'],
            *[t['employer'][x['code']] for x in emp], t['employerTotal'], t['costToCompany'], '', '', '', '', '', '']
    title = [f"{s['company']} salary sheet, {s['period']['label']} ({bs_label(s['period']['from'])} to {bs_label(s['period']['to'])})"
             f"{'' if s['run']['final'] else ', DRAFT'}"]
    return csv_text([title, header, *body, foot], bom=True)


SHEET_CSS = """@page{size:A4 landscape;margin:10mm}
body{font-family:ui-sans-serif,system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;font-size:11px;color:#161c26;margin:24px;line-height:1.4}
h1{font-size:18px;margin:0;font-weight:600;letter-spacing:-.01em}.muted{color:#6b707b;font-size:10px}
.hdr{display:flex;justify-content:space-between;align-items:flex-end;padding-bottom:12px;border-bottom:2px solid #12773a;margin-bottom:14px}
.right{text-align:right}.right b{font-size:15px}
.draft{display:inline-block;margin-left:8px;padding:1px 8px;border-radius:99px;background:#fff4d6;color:#8a5a00;font-size:10px;font-weight:600;letter-spacing:.04em}
.sum{display:flex;gap:28px;margin:0 0 14px}.sum div span{display:block;color:#6b707b;font-size:10px}.sum div b{font-size:14px;font-variant-numeric:tabular-nums}
table{width:100%;border-collapse:collapse}th{font-weight:600;color:#3b4250;font-size:10px;text-align:left;padding:6px 5px;border-bottom:1px solid #c9ccd2;background:#f4f6f5;vertical-align:bottom}
td{padding:5px;border-bottom:1px solid #eceef0;vertical-align:top}.amt{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}.c{text-align:center}
.strong{font-weight:600}.net{font-weight:700;color:#12773a}.sig{width:90px}tfoot td{border-top:2px solid #161c26;border-bottom:none;font-weight:600;padding-top:7px}
.words{margin-top:10px;font-size:11px}.signs{display:grid;grid-template-columns:repeat(var(--n,3),1fr);gap:48px;margin-top:48px}
.signs.column{grid-template-columns:minmax(0,320px);gap:36px}
.signs div{border-top:1px solid #161c26;padding-top:6px}.signs span{display:block;color:#6b707b;font-size:10px}
.foot{margin-top:18px;font-size:9.5px;color:#6b707b}
@media print{body{margin:0}thead{display:table-header-group}tr{page-break-inside:avoid}}"""


def salary_sheet_html(s: dict) -> str:
    """Printable salary sheet (A4 landscape) with sign-off lines for the people who prepare, check and approve it."""
    def n(v):
        return format_npr(v if v is not None else '0', 'latin')
    earn, ded = s['columns']['earnings'], s['columns']['deductions']
    has_rnd = s['columns']['rounding']

    def rnd(v):
        if not has_rnd:
            return ''
        with localcontext(ENGINE_CONTEXT):
            d = D(v)
            txt = '' if d.is_zero() else f"{'+' if d > 0 else '−'}{n(to_fixed(abs(d), 2))}"
        return f'<td class="amt">{txt}</td>'

    def th(label, cls='amt'):
        return f'<th class="{cls}">{esc(label)}</th>'
    head = (f"<tr>{th('S.N.', 'c')}{th('Employee', '')}{th('Paid days')}{th('Unpaid')}{''.join(th(c['name']) for c in earn)}{th('Gross pay', 'amt strong')}"
            f"{''.join(th(c['name']) for c in ded)}{th('Total deductions', 'amt strong')}{th('Rounding') if has_rnd else ''}{th('Net pay', 'amt net')}"
            f"{th('Employer contributions')}{th('Bank', '')}{th('Signature', 'sig')}</tr>")
    body = ''
    for r in s['rows']:
        body += (f"<tr><td class=\"c\">{r['sn']}</td><td><b>{esc(r['name'])}</b><div class=\"muted\">{esc(r['empCode'])}"
                 f"{f' · {esc(r['designation'])}' if r['designation'] else ''}</div></td><td class=\"amt\">{r['paidDays']}</td><td class=\"amt\">{r['lopDays']}</td>"
                 + ''.join(f"<td class=\"amt\">{n(r['earnings'].get(c['code']))}</td>" for c in earn)
                 + f"<td class=\"amt strong\">{n(r['gross'])}</td>"
                 + ''.join(f"<td class=\"amt\">{n(r['deductions'].get(c['code']))}</td>" for c in ded)
                 + f"<td class=\"amt strong\">{n(r['totalDeductions'])}</td>{rnd(r['rounding'])}<td class=\"amt net\">{n(r['net'])}"
                 + ('<div class="muted">On hold</div>' if 'PayHeld' in r['flags'] else '')
                 + f"</td><td class=\"amt\">{n(r['employerTotal'])}</td><td>{esc(r['bank']) or '—'}"
                 + (f"<div class=\"muted\">{esc(r['bankAccount'])}</div>" if r['bankAccount'] else '') + '</td><td class="sig"></td></tr>')
    t = s['totals']
    foot = (f"<tr><td></td><td><b>Total ({len(s['rows'])})</b></td><td class=\"amt\">{t['paidDays']}</td><td class=\"amt\">{t['lopDays']}</td>"
            + ''.join(f"<td class=\"amt\">{n(t['earnings'].get(c['code']))}</td>" for c in earn)
            + f"<td class=\"amt strong\">{n(t['gross'])}</td>" + ''.join(f"<td class=\"amt\">{n(t['deductions'].get(c['code']))}</td>" for c in ded)
            + f"<td class=\"amt strong\">{n(t['totalDeductions'])}</td>{rnd(t['rounding'])}<td class=\"amt net\">{n(t['net'])}</td>"
            f"<td class=\"amt\">{n(t['employerTotal'])}</td><td></td><td></td></tr>")
    # A run's own name (PP-16) where it has one.
    kind = ('All runs of the month' if s['run']['type'] == 'month'
            else s['run'].get('name') or f"{RUN_TYPE.get(s['run']['type'], s['run']['type'])} run")
    p = s['period']
    final = s['run']['final']
    if final:
        locked = datetime.strptime(s['run']['lockedAt'], '%Y-%m-%dT%H:%M:%S.%fZ').replace(tzinfo=timezone.utc) + timedelta(minutes=345)
        foot_note = f'{"Last run" if s["run"]["type"] == "month" else "Run"} locked {esc(bs_label(locked.date().isoformat()))}.'
    else:
        foot_note = 'Draft: figures can still change until the run is locked.'
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Salary sheet {esc(p["label"])}</title>\n<style>\n{SHEET_CSS}\n</style></head><body>\n'
            f"<div class=\"hdr\"><div><h1>{esc(s['company'])}</h1><div class=\"muted\">Salary sheet · {esc(kind)}</div></div>\n"
            f"<div class=\"right\"><div class=\"muted\">Pay period</div><b>{esc(p['label'])}</b>{'' if final else '<span class=\"draft\">DRAFT</span>'}"
            f"<div class=\"muted\">{esc(bs_label(p['from']))} to {esc(bs_label(p['to']))} · {p['days']} days</div></div></div>\n"
            f"<div class=\"sum\"><div><span>Employees</span><b>{len(s['rows'])}</b></div><div><span>Gross pay</span><b>NPR {n(t['gross'])}</b></div>"
            f"<div><span>Deductions</span><b>NPR {n(t['totalDeductions'])}</b></div><div><span>Net pay</span><b>NPR {n(t['net'])}</b></div>"
            f"<div><span>Employer contributions</span><b>NPR {n(t['employerTotal'])}</b></div><div><span>Cost to company</span><b>NPR {n(t['costToCompany'])}</b></div></div>\n"
            f"<table><thead>{head}</thead><tbody>{body or '<tr><td colspan=\"99\" class=\"muted\">No payslips in this run yet. Calculate the run first.</td></tr>'}</tbody><tfoot>{foot}</tfoot></table>\n"
            f"<div class=\"words\">Total net pay in words: <b>{esc(amount_in_words_en(t['net']))}</b></div>\n"
            f"{footer_html(s)}\n"
            f"<div class=\"foot\">Generated by Empora. Amounts in NPR. {foot_note}{f' Run {esc(s["run"]["id"])}.' if s['run']['id'] else ''}</div>\n</body></html>")


def footer_html(s: dict) -> str:
    """The sign-off lines under the sheet, as the company set them (Settings › Payroll): side by side or one under the
    other. A line that starts with Prepared or Approved names the person who did it for a single run."""
    f = s.get('footer') or {'lines': ['Prepared by', 'Checked by', 'Approved by'], 'layout': 'row'}
    who = {'prepared': s['run'].get('preparedBy'), 'approved': s['run'].get('approvedBy')}
    cells = ''.join(f"<div>{esc(line)}<span>{esc(next((v for k, v in who.items() if line.lower().startswith(k) and v), '')) or '&nbsp;'}</span></div>"
                    for line in f['lines'])
    layout = 'column' if f['layout'] == 'column' else 'row'
    return f'<div class="signs {layout}" style="--n:{max(1, len(f["lines"]))}">{cells}</div>'


def ssf_sheet_csv(run_id: str, employer_ssf_id: str | None = None) -> str:
    """SSF monthly contribution sheet (plan §11.5, §11.10): per contributor basic, 11%, 20%, scheme allocation, the
    voluntary additional SSF (PP-3), 31% total,
    with the company's SSF employer registration number (Settings > Company) on every row, last so the other columns
    keep their places (audit 05 §6.1 #3)."""
    lines = PayslipLine.objects.filter(payslip_id=OuterRef('pk'))
    basic = lines.filter(component_code='BASIC')
    extra = lines.filter(component_code='SSF_ADD', type=PayslipLine.Type.DEDUCTION)
    from .queries import sum_of
    r = (Payslip.objects.filter(run_id=run_id, employee__regime=Employee.Regime.SSF).order_by('employee__emp_code')
         .annotate(basic=sum_of(basic, 'amount', group='payslip_id'), additional=sum_of(extra, 'amount', group='payslip_id'))
         .values('basic', 'additional', 'employee_statutory', 'employer_statutory', emp_code=F('employee__emp_code'), name_en=F('employee__name_en'),
                 ssf_id=F('employee__ssf_id'), alloc=F('inputs_snapshot__result__ssfAllocation')))
    rows = [['emp_code', 'ssf_id', 'name', 'basic', 'employee_11pct', 'employer_20pct', 'medical_1pct', 'accident_1_40pct', 'dependent_0_27pct',
             'old_age_28_33pct', 'additional_ssf', 'total_31pct', 'employer_ssf_id']]
    with localcontext(ENGINE_CONTEXT):
        for x in r:
            a = x['alloc'] or {}
            ee, er = D(x['employee_statutory']), D(x['employer_statutory'])
            rows.append([x['emp_code'], x['ssf_id'] or '', x['name_en'], to_fixed(D(x['basic']), 2), to_fixed(ee, 2), to_fixed(er, 2),
                         a.get('medical', ''), a.get('accident', ''), a.get('dependent', ''), a.get('old_age', ''),
                         to_fixed(D(x['additional'] or 0), 2), to_fixed(ee + er, 2),
                         employer_ssf_id or ''])
    return csv_text(rows)
