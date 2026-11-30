"""
Reads an uploaded grid (.xlsx or .csv) into rows of text, for the pay run's input upload (PP-8). For an .xlsx only the
first worksheet is read, and a cell gives the value Excel saved for it (formulas are not worked out). Row numbers are
kept: a blank row stays as an empty list, so a row's index + 1 is its row number in the file.
"""
from __future__ import annotations

import csv
import io
import re
import zipfile
from xml.etree import ElementTree as ET

MAIN = '{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
MAX_PART = 20 * 1024 * 1024      # an unpacked part larger than this is refused (a zip bomb, or not a simple grid)
MAX_FILE = 5 * 1024 * 1024
MAX_ROWS, MAX_COLUMNS = 20_000, 500


class SheetError(ValueError):
    pass


def _column(ref: str) -> int:
    m = re.match(r'[A-Z]+', ref or '')
    if not m:
        return -1
    n = 0
    for ch in m.group():
        n = n * 26 + ord(ch) - 64
    return n - 1


def _text(node) -> str:
    return ''.join(t.text or '' for t in node.iter(f'{MAIN}t')) if node is not None else ''


def read_xlsx(data: bytes) -> list[list[str]]:
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as e:
        raise SheetError('the file is not an Excel workbook (.xlsx)') from e
    if any(i.file_size > MAX_PART for i in z.infolist()):
        raise SheetError('the workbook is too large; keep it to one simple sheet')
    names = z.namelist()
    shared = []
    if 'xl/sharedStrings.xml' in names:
        shared = [_text(si) for si in ET.fromstring(z.read('xl/sharedStrings.xml')).findall(f'{MAIN}si')]
    sheets = sorted((n for n in names if re.fullmatch(r'xl/worksheets/sheet\d+\.xml', n)),
                    key=lambda n: int(re.search(r'(\d+)\.xml$', n).group(1)))
    if not sheets:
        raise SheetError('the workbook has no worksheet')
    rows: list[list[str]] = []
    for row in ET.fromstring(z.read(sheets[0])).iter(f'{MAIN}row'):
        number = int(row.get('r') or len(rows) + 1)
        if number > MAX_ROWS:
            raise SheetError(f'the sheet goes beyond row {MAX_ROWS:,}; keep it to one simple grid')
        cells: dict[int, str] = {}
        for c in row.findall(f'{MAIN}c'):
            kind, v = c.get('t'), c.find(f'{MAIN}v')
            if kind == 's':
                text = shared[int(v.text)] if v is not None and v.text and v.text.isdigit() and int(v.text) < len(shared) else ''
            elif kind == 'inlineStr':
                text = _text(c.find(f'{MAIN}is'))
            elif kind == 'b':
                text = 'TRUE' if v is not None and v.text == '1' else 'FALSE'
            else:
                text = v.text if v is not None and v.text is not None else ''
            col = _column(c.get('r') or '')
            col = col if col >= 0 else len(cells)
            if col < MAX_COLUMNS:
                cells[col] = text.strip()
        while len(rows) < number - 1:
            rows.append([])
        rows.append([cells.get(i, '') for i in range(max(cells) + 1)] if cells else [])
    return rows


def read_csv(data: bytes) -> list[list[str]]:
    text = data.decode('utf-8-sig', errors='replace')
    return [[c.strip() for c in r] for r in csv.reader(io.StringIO(text))]


def read_grid(filename: str, data: bytes) -> list[list[str]]:
    """Rows of text from an .xlsx or .csv upload."""
    if len(data) > MAX_FILE:
        raise SheetError('the file is larger than 5 MB; split it')
    if (filename or '').lower().endswith('.xlsx') or data[:2] == b'PK':
        return read_xlsx(data)
    return read_csv(data)
