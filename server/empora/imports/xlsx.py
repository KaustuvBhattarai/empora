"""
.xlsx without a third-party library: read the cells of one sheet, write a workbook of plain text sheets.

Reading is defensive: an .xlsx is a zip of XML parts, so the total unzipped size is capped (a zip bomb is refused), a
part that declares a DTD or entities is refused, and only the parts needed for cell values are opened (workbook,
relationships, shared strings, the sheet). Numbers come back as Decimal, so the caller can tell a typed number (or a
spreadsheet date, which is a number of days) from text; everything else comes back as str or bool.

Writing makes every cell text (number format "@"), so codes keep their leading zeros and BS dates stay as typed, with
a bold, frozen header row, column widths and drop-down lists that point at lookup sheets.
"""
from __future__ import annotations

import io
import re
import zipfile
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape, quoteattr

MAIN = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
REL = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
PKG = 'http://schemas.openxmlformats.org/package/2006/relationships'
_M = '{%s}' % MAIN

MAX_UNZIPPED = 64 * 1024 * 1024
MAX_ROWS = 20_000
MAX_COLUMNS = 300


class SheetError(ValueError):
    """The file is not a readable spreadsheet (the message says why, for the person who uploaded it)."""


# ---------------------------------------------------------------- reading

def _col_index(ref: str) -> int:
    n = 0
    for ch in ref:
        if 'A' <= ch <= 'Z':
            n = n * 26 + (ord(ch) - 64)
        else:
            break
    return n - 1


class _Parts:
    def __init__(self, data: bytes):
        try:
            self.zf = zipfile.ZipFile(io.BytesIO(data))
        except zipfile.BadZipFile:
            raise SheetError('The file is not an Excel workbook (.xlsx). Save it as .xlsx or CSV and try again.')
        self.budget = MAX_UNZIPPED
        self.names = {i.filename.lstrip('/'): i for i in self.zf.infolist()}

    def xml(self, name: str, required: bool = True):
        info = self.names.get(name.lstrip('/'))
        if info is None:
            if required:
                raise SheetError('The workbook is incomplete. Save it again in Excel and upload that file.')
            return None
        if info.file_size > self.budget:
            raise SheetError('The workbook is too large once unpacked.')
        with self.zf.open(info) as f:
            raw = f.read(info.file_size + 1)
        if len(raw) > info.file_size:
            raise SheetError('The workbook is damaged.')
        self.budget -= len(raw)
        head = raw[:4096].upper()
        if b'<!DOCTYPE' in head or b'<!ENTITY' in raw.upper():
            raise SheetError('The workbook contains content that is not allowed.')
        try:
            return ET.fromstring(raw)
        except ET.ParseError:
            raise SheetError('The workbook is damaged.')


def _text(el) -> str:
    """The text of a shared or inline string (<si>/<is>): its <t>, or its runs' <t>, without phonetic hints."""
    t = el.find(_M + 't')
    if t is not None:
        return t.text or ''
    return ''.join((r.find(_M + 't').text or '') for r in el.findall(_M + 'r') if r.find(_M + 't') is not None)


@dataclass
class ReadSheet:
    name: str
    rows: list[tuple[int, list]]      # (spreadsheet row number, cell values)
    date1904: bool = False


def read_xlsx(data: bytes, prefer: str | None = None) -> ReadSheet:
    """The cells of the sheet named `prefer` if the workbook has one, else of its first sheet."""
    p = _Parts(data)
    wb = p.xml('xl/workbook.xml')
    pr = wb.find(_M + 'workbookPr')
    date1904 = pr is not None and pr.get('date1904') in ('1', 'true')
    sheets = [(s.get('name') or '', s.get('{%s}id' % REL)) for s in wb.iter(_M + 'sheet')]
    if not sheets:
        raise SheetError('The workbook has no sheets.')
    name, rid = next(((n, r) for n, r in sheets if prefer and n.strip().lower() == prefer.lower()), sheets[0])
    rels = p.xml('xl/_rels/workbook.xml.rels')
    target = next((r.get('Target') for r in rels.iter('{%s}Relationship' % PKG) if r.get('Id') == rid), None)
    if not target:
        raise SheetError('The workbook is damaged.')
    path = target.lstrip('/') if target.startswith('/') else 'xl/' + target
    shared_el = p.xml('xl/sharedStrings.xml', required=False)
    shared = [_text(si) for si in shared_el.findall(_M + 'si')] if shared_el is not None else []
    ws = p.xml(path)
    data_el = ws.find(_M + 'sheetData')
    rows: list[tuple[int, list]] = []
    if data_el is None:
        return ReadSheet(name, rows, date1904)
    next_row = 1
    for r in data_el.findall(_M + 'row'):
        num = int(r.get('r') or next_row)
        next_row = num + 1
        if len(rows) >= MAX_ROWS:
            raise SheetError(f'The sheet has more than {MAX_ROWS:,} rows.')
        cells: list = []
        nxt = 0
        for c in r.findall(_M + 'c'):
            ref = c.get('r')
            idx = _col_index(ref) if ref else nxt
            nxt = idx + 1
            if idx >= MAX_COLUMNS:
                continue
            t = c.get('t')
            v = c.find(_M + 'v')
            if t == 'inlineStr':
                isel = c.find(_M + 'is')
                val = _text(isel) if isel is not None else ''
            elif v is None or v.text is None:
                continue
            elif t == 's':
                try:
                    val = shared[int(v.text)]
                except (ValueError, IndexError):
                    raise SheetError('The workbook is damaged.')
            elif t == 'b':
                val = v.text.strip() in ('1', 'true')
            elif t in ('str', 'e'):
                val = v.text
            else:
                try:
                    val = Decimal(v.text.strip())
                except InvalidOperation:
                    val = v.text
            while len(cells) < idx:
                cells.append(None)
            cells.append(val)
        rows.append((num, cells))
    return ReadSheet(name, rows, date1904)


def serial_to_date(n: Decimal, date1904: bool = False) -> date | None:
    """A spreadsheet date (days since 1899-12-30, or 1904-01-01) as a date; None if out of range."""
    try:
        days = int(n)
    except (ValueError, ArithmeticError):
        return None
    if not 0 < days < 2958466:
        return None
    base = date(1904, 1, 1) if date1904 else date(1899, 12, 30)
    return base + timedelta(days=days)


# ---------------------------------------------------------------- writing

@dataclass
class Validation:
    """A drop-down for one column of the data rows: the values of another sheet's first column."""
    column: int
    sheet: str
    count: int


@dataclass
class Sheet:
    name: str
    rows: list[list]
    widths: list[int] = field(default_factory=list)
    validations: list[Validation] = field(default_factory=list)
    header: bool = True
    max_rows: int = 5001          # how far the drop-downs reach


_ILLEGAL = re.compile('[\x00-\x08\x0b\x0c\x0e-\x1f￾￿]')


def _col_name(i: int) -> str:
    s = ''
    i += 1
    while i:
        i, rem = divmod(i - 1, 26)
        s = chr(65 + rem) + s
    return s


def _sheet_name(name: str) -> str:
    return re.sub(r'[\[\]:*?/\\]', ' ', name)[:31] or 'Sheet'


def _sheet_xml(sh: Sheet) -> str:
    ncols = max((len(r) for r in sh.rows), default=1) or 1
    out = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
           f'<worksheet xmlns="{MAIN}" xmlns:r="{REL}">']
    if sh.header:
        out.append('<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" '
                   'state="frozen"/></sheetView></sheetViews>')
    widths = sh.widths or [18] * ncols
    out.append('<cols>' + ''.join(f'<col min="{i + 1}" max="{i + 1}" width="{w}" style="2" customWidth="1"/>'
                                  for i, w in enumerate(widths[:ncols] + [18] * (ncols - len(widths)))) + '</cols>')
    out.append('<sheetData>')
    for ri, row in enumerate(sh.rows, start=1):
        style = 1 if (sh.header and ri == 1) else 2
        cells = []
        for ci, v in enumerate(row):
            if v is None or v == '':
                continue
            text = _ILLEGAL.sub('', str(v))
            cells.append(f'<c r="{_col_name(ci)}{ri}" s="{style}" t="inlineStr"><is><t xml:space="preserve">{escape(text)}'
                         '</t></is></c>')
        out.append(f'<row r="{ri}">{"".join(cells)}</row>')
    out.append('</sheetData>')
    if sh.validations:
        out.append(f'<dataValidations count="{len(sh.validations)}">')
        for v in sh.validations:
            col = _col_name(v.column)
            src = _sheet_name(v.sheet).replace("'", "''")
            out.append(f'<dataValidation type="list" allowBlank="1" showErrorMessage="0" sqref="{col}2:{col}{sh.max_rows}">'
                       f"<formula1>'{escape(src)}'!$A$2:$A${max(v.count, 1) + 1}</formula1></dataValidation>")
        out.append('</dataValidations>')
    out.append('</worksheet>')
    return ''.join(out)


_STYLES = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    f'<styleSheet xmlns="{MAIN}">'
    '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts>'
    '<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills>'
    '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
    '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
    '<cellXfs count="3"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
    '<xf numFmtId="49" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1" applyNumberFormat="1"/>'
    '<xf numFmtId="49" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/></cellXfs>'
    '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>'
    '</styleSheet>')


def write_xlsx(sheets: list[Sheet]) -> bytes:
    buf = io.BytesIO()
    names = [_sheet_name(s.name) for s in sheets]
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml',
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="xml" ContentType="application/xml"/>'
                   '<Override PartName="/xl/workbook.xml" '
                   'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                   '<Override PartName="/xl/styles.xml" '
                   'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
                   + ''.join(f'<Override PartName="/xl/worksheets/sheet{i + 1}.xml" '
                             'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                             for i in range(len(sheets)))
                   + '</Types>')
        z.writestr('_rels/.rels',
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   f'<Relationships xmlns="{PKG}"><Relationship Id="rId1" '
                   'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
                   'Target="xl/workbook.xml"/></Relationships>')
        z.writestr('xl/workbook.xml',
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   f'<workbook xmlns="{MAIN}" xmlns:r="{REL}"><sheets>'
                   + ''.join(f'<sheet name={quoteattr(n)} sheetId="{i + 1}" r:id="rId{i + 1}"/>' for i, n in enumerate(names))
                   + '</sheets></workbook>')
        z.writestr('xl/_rels/workbook.xml.rels',
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   f'<Relationships xmlns="{PKG}">'
                   + ''.join(f'<Relationship Id="rId{i + 1}" '
                             'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
                             f'Target="worksheets/sheet{i + 1}.xml"/>' for i in range(len(sheets)))
                   + f'<Relationship Id="rId{len(sheets) + 1}" '
                   'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
                   '</Relationships>')
        z.writestr('xl/styles.xml', _STYLES)
        for i, sh in enumerate(sheets):
            z.writestr(f'xl/worksheets/sheet{i + 1}.xml', _sheet_xml(sh))
    return buf.getvalue()
