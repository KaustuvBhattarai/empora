"""
The sheet side of an import: read an uploaded CSV or .xlsx into a header and rows, match its headers to a kind's
columns (Empora's own names and Rigo's, with or without Rigo's * for required), and turn cells into values.

A cell is kept as the text it holds (`raw`), with a note of which cells were typed numbers (`num`): parsing is a pure
function of (raw, num, options), so a job can be checked again when it is applied and gives the same reading.
"""
from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation

from engines.bs_calendar import BsDate, BsRangeError, bs_to_ad, is_valid_bs_date

from .xlsx import SheetError, read_xlsx, serial_to_date

MAX_DATA_ROWS = 5000


@dataclass(frozen=True)
class Col:
    """One column of an import. `aliases` are other headers that mean it (Rigo's own names, the old CSV import's
    snake_case names); `info` columns are written in templates for reading and ignored on upload."""
    key: str
    label: str
    aliases: tuple[str, ...] = ()
    type: str = 'text'          # text | date | money | percent | bool | code
    required: bool = False
    secret: bool = False
    info: bool = False
    note: str = ''
    width: int = 18


def norm(s) -> str:
    """A header as compared: lower case, Rigo's required mark (*) and punctuation dropped, spaces collapsed."""
    return re.sub(r'[\W_]+', ' ', str(s or '').lower()).strip()


@dataclass
class Table:
    header: list[str]
    rows: list[tuple[int, list]]
    date1904: bool = False


def _decode(data: bytes) -> str:
    for enc in ('utf-8-sig', 'cp1252'):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode('latin-1')


def _csv_rows(text: str) -> list[tuple[int, list]]:
    first = text.split('\n', 1)[0]
    delim = max((',', ';', '\t'), key=first.count)
    out = []
    for i, r in enumerate(csv.reader(io.StringIO(text, newline=''), delimiter=delim), start=1):
        out.append((i, r))
    return out


def read_table(filename: str, data: bytes, prefer: str | None = None) -> Table:
    """The first non-blank row is the header; rows with nothing in them are dropped."""
    if data[:4] == b'PK\x03\x04':
        sheet = read_xlsx(data, prefer)
        rows, date1904 = sheet.rows, sheet.date1904
    elif data[:8] == b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1':
        raise SheetError('Old Excel files (.xls) cannot be read. Save the sheet as .xlsx or CSV and upload that.')
    else:
        text = _decode(data)
        if '\x00' in text:
            raise SheetError('The file is not a CSV or Excel sheet.')
        rows, date1904 = _csv_rows(text), False
    rows = [(n, cells) for n, cells in rows if any(cell_text(c) for c in cells)]
    if not rows:
        raise SheetError('The sheet is empty.')
    head_no, header = rows[0]
    return Table([cell_text(h) for h in header], rows[1:], date1904)


def cell_text(v) -> str:
    if v is None:
        return ''
    if isinstance(v, bool):
        return 'yes' if v else 'no'
    if isinstance(v, Decimal):
        if v == v.to_integral_value():
            return str(int(v))
        return format(v.normalize(), 'f')
    return str(v).strip()


@dataclass
class Mapping:
    columns: dict[int, Col]
    unknown: list[str] = field(default_factory=list)


def match_headers(header: list[str], cols: list[Col], extra=None) -> Mapping:
    """Which column each header is. `extra(text)` may name a column for a header the list does not know (a pay head).
    A header named twice is refused: the file would be read two ways."""
    lookup: dict[str, Col] = {}
    for c in cols:
        for name in (c.label, c.key, *c.aliases):
            lookup.setdefault(norm(name), c)
    out: dict[int, Col] = {}
    unknown: list[str] = []
    seen: dict[str, str] = {}
    for i, h in enumerate(header):
        if not h:
            continue
        c = lookup.get(norm(h)) or (extra(h) if extra else None)
        if c is None:
            unknown.append(h)
            continue
        if c.key in seen:
            raise SheetError(f'The columns "{seen[c.key]}" and "{h}" are the same column. Keep one of them.')
        seen[c.key] = h
        if not c.info:
            out[i] = c
    return Mapping(out, unknown)


def raw_rows(table: Table, mapping: Mapping) -> list[dict]:
    """Each data row as {'row': spreadsheet row number, 'raw': {key: text}, 'num': [keys typed as numbers]}."""
    out = []
    for num, cells in table.rows:
        raw, nums = {}, []
        for i, c in mapping.columns.items():
            v = cells[i] if i < len(cells) else None
            t = cell_text(v)
            if t:
                raw[c.key] = t
                if isinstance(v, Decimal):
                    nums.append(c.key)
        if raw:
            out.append({'row': num, 'raw': raw, 'num': nums, 'date1904': table.date1904})
    if len(out) > MAX_DATA_ROWS:
        raise SheetError(f'The sheet has more than {MAX_DATA_ROWS:,} rows. Split it into smaller files.')
    return out


# ---------------------------------------------------------------- cell values

class CellError(ValueError):
    """What is wrong with one cell, in words for the person who filled the sheet."""


_DATE = re.compile(r'^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?:[ T].*)?$')
_MONTH = re.compile(r'^(\d{4})[-/.](\d{1,2})$')


def parse_date(text: str, *, typed_number: bool, date_system: str, date1904: bool = False) -> date:
    """A date as the sheet gives it: YYYY-MM-DD (or with / or .) in the chosen calendar, or, for AD, a spreadsheet
    date. A spreadsheet date in a BS sheet is refused: Excel only knows AD dates, so it cannot be a BS date."""
    if typed_number:
        if date_system == 'bs':
            raise CellError('is a spreadsheet date (AD) in a sheet of BS dates; type the BS date as text, like 2083-08-14')
        try:
            d = serial_to_date(Decimal(text), date1904)
        except InvalidOperation:
            d = None
        if d is None:
            raise CellError('is not a date')
        return d
    m = _DATE.match(text.strip())
    if not m:
        raise CellError('must be a date like 2083-08-14' if date_system == 'bs' else 'must be a date like 2026-11-30')
    y, mo, d = int(m[1]), int(m[2]), int(m[3])
    if date_system == 'bs':
        bs = BsDate(y, mo, d)
        try:
            if not is_valid_bs_date(bs):
                raise CellError('is not a real BS date')
            return date.fromisoformat(bs_to_ad(bs))
        except BsRangeError:
            raise CellError('is outside the BS calendar Empora knows')
    try:
        return date(y, mo, d)
    except ValueError:
        raise CellError('is not a real date')


def parse_money(text: str, *, allow_negative: bool = False, places: int = 2, limit: Decimal = Decimal('1e12')) -> Decimal:
    s = text.replace(',', '').strip()
    try:
        v = Decimal(s)
    except InvalidOperation:
        raise CellError('must be a number')
    if not v.is_finite():
        raise CellError('must be a number')
    if v < 0 and not allow_negative:
        raise CellError('cannot be negative')
    if abs(v) >= limit:
        raise CellError('is too large')
    if v != v.quantize(Decimal(1).scaleb(-places)):
        raise CellError(f'has more than {places} decimal places')
    return v.quantize(Decimal(1).scaleb(-places))


_TRUE = {'yes', 'y', 'true', '1', 'on'}
_FALSE = {'no', 'n', 'false', '0', 'off'}


def parse_bool(text: str) -> bool:
    t = norm(text)
    if t in _TRUE:
        return True
    if t in _FALSE:
        return False
    raise CellError('must be Yes or No')


def choice(table: dict[str, object], shown: str):
    """A parser for a fixed list: accepts any of the table's keys (compared as headers are); `shown` names the values
    in the message, e.g. 'Male, Female or Other'."""
    keys = {norm(k): v for k, v in table.items()}

    def parse(text: str):
        t = norm(text)
        if t in keys:
            return keys[t]
        raise CellError(f'must be {shown}')
    return parse


def code_text(text: str) -> str:
    """An employee code exactly as given (leading zeros kept), without surrounding spaces."""
    return text.strip()


def bs_month_start(text: str) -> date | None:
    """'2083-08' as the first day of that BS month (an effective pay month), or None when it is not a month."""
    m = _MONTH.match(text.strip())
    if not m:
        return None
    y, mo = int(m[1]), int(m[2])
    if y < 2000 or not 1 <= mo <= 12:
        return None
    try:
        return date.fromisoformat(bs_to_ad(BsDate(y, mo, 1)))
    except BsRangeError:
        return None
