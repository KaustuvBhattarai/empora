"""Download and print responses shared by the pages and the JSON API: CSV files, printable HTML (never cached) and the
salary sheet in its three formats."""
from __future__ import annotations

from django.http import HttpResponse

from empora.web.csv import to_csv

from .salary_sheet import month_sheet_csv, month_sheet_filename, salary_sheet_csv, salary_sheet_html, sheet_filename


def html_response(html: str) -> HttpResponse:
    res = HttpResponse(html, content_type='text/html; charset=utf-8')
    res['Cache-Control'] = 'private, no-store'
    return res


def csv_download(filename: str, text: str) -> HttpResponse:
    res = HttpResponse(text, content_type='text/csv; charset=utf-8')
    res['Content-Disposition'] = f'attachment; filename="{filename}"'
    return res


def report_csv(r: dict) -> HttpResponse:
    """A compliance report ({filename, columns, rows}) as a CSV download."""
    return csv_download(f"{r['filename']}.csv", to_csv(r['columns'], r.get('csvRows') or r['rows']))


def month_sheet_response(fmt: str, sheet: dict):
    """Rigo's Monthly Salary Sheet: its download (Rigo's columns), the printable page, or the data (JSON)."""
    if fmt == 'csv':
        return csv_download(month_sheet_filename(sheet), month_sheet_csv(sheet))
    if fmt == 'html':
        return html_response(salary_sheet_html(sheet))
    return sheet


def sheet_response(fmt: str, sheet: dict):
    """The salary sheet: a CSV download, the printable page, or the data itself (JSON)."""
    if fmt == 'csv':
        return csv_download(sheet_filename(sheet), salary_sheet_csv(sheet))
    if fmt == 'html':
        return html_response(salary_sheet_html(sheet))
    return sheet
