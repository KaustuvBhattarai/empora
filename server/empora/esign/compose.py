"""
Write a document to sign in Empora instead of uploading a PDF: HR starts from a sample (empora.esign.samples) or a
blank page, edits it in the document editor (formatted text, pictures such as a logo or a stamp, the company's details
as placeholders, blanks to fill in), sees the PDF as it will be signed, and turns it into the PDF the send wizard
continues with.

The PDF is made here, on the server, with ReportLab, so what HR previews is exactly what is hashed and signed:

1. The body is cleaned by the letters' HTML allowlist (empora.documents.html_clean: no scripts, links or remote
   images; pictures only as PNG, JPEG or GIF data URLs) and parsed again into a small tree.
2. Placeholders ({{employee.name}}, {{company.name}}, {{input.monthly_salary}} …) are filled in the text only, every
   value escaped for ReportLab's markup. A detail with no value shows highlighted in the preview and is refused when
   the document is made.
3. Places to sign ({{sign.company}}, {{date.recipient}}, {{initials.recipient}} …) become empty boxes; where each lands
   on the page is recorded, so the wizard places the signing fields exactly there.
4. The letterhead (logo, the company's name and details, an accent rule) is drawn on the first page, a smaller one on
   the others, and every page has a footer with its number.

Text uses the PDF standard fonts (Helvetica), which cover Latin script only: other characters print as "?".
"""
from __future__ import annotations

import base64
import binascii
import io
import re
from dataclasses import dataclass, field
from html import escape as _esc
from html.parser import HTMLParser

from drf_spectacular.utils import extend_schema_serializer
from PIL import Image as PILImage
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT, TA_RIGHT
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.platypus import (BaseDocTemplate, Flowable, Frame, HRFlowable, Image, ListFlowable, ListItem,
                                PageTemplate, Paragraph, Spacer, Table)
from django.db import transaction
from rest_framework import serializers

from empora.core.auth import AuthUser, company_id_of
from empora.core.errors import BadRequestError, NotFoundError
from empora.core.validation import parse_uuid, validate
from empora.documents.letters import (
    CUSTOM_PREFIX, GROUPS, INPUT_PREFIX, KEYS, LABEL, PLACEHOLDERS, TOKEN, company_head, custom_placeholders,
    employee_letter_values, extra_letter_values, input_values, letter_settings, next_ref_no, npt_today,
    unknown_placeholders,
)
from empora.files.store import ParsedFile, save_file
from empora.people.serializers import StrictSerializer, nullish_text, text

from . import pdf
from .samples import CATEGORIES, SAMPLE_BY_ID, SAMPLES
from .services import _require_hr

#: Places to sign: {{<kind>.<who>}}. `who` is the company's signatory or the person the document is for.
PLACE_KINDS = {'sign': 'signature', 'initials': 'initials', 'name': 'name', 'date': 'date'}
PLACE_WHO = ('company', 'recipient')
PLACES = {f'{k}.{w}' for k in PLACE_KINDS for w in PLACE_WHO} - {'initials.company'}
#: Details that are dates, and the calendar each prints in. A value typed for one of them is picked as an AD date
#: (YYYY-MM-DD) and printed in that calendar.
DATE_DETAILS = {
    **{k: 'bs' for k in ('join_date', 'exit_date', 'probation_end', 'today', 'employee.dob', 'separation_date',
                         'event.date', 'event.end_date', 'event.letter_date')},
    **{k: 'ad' for k in ('join_date_ad', 'exit_date_ad', 'probation_end_ad', 'today_ad', 'employee.dob_ad',
                         'separation_date_ad', 'event.date_ad')},
}
_ISO_DATE = re.compile(r'^\d{4}-\d{2}-\d{2}$')


def _typed_value(key: str, v: str) -> str:
    """A value HR typed for a detail: a picked date prints in the detail's calendar; anything else as typed."""
    from empora.documents.letters import _ad_long, bs_label
    cal = DATE_DETAILS.get(key)
    if cal and _ISO_DATE.match(v):
        try:
            return bs_label(v) if cal == 'bs' else _ad_long(v)
        except (ValueError, KeyError):
            raise BadRequestError(f'{LABEL.get(key, key)}: that date is outside the calendar Empora knows.') from None
    return v


#: The company's logo as a picture in the text (the letterhead's logo); printed nothing when the company has none.
LOGO_KEY = 'company.logo'
PLACE_LABEL = {'signature': 'Signature', 'initials': 'Initials', 'name': 'Name', 'date': 'Date'}
#: Size of each kind of box, in points.
BOX = {'signature': (190, 50), 'initials': (70, 34), 'name': (180, 18), 'date': (130, 18)}

INK = colors.HexColor('#1b1f27')
MUTED = colors.HexColor('#5b6271')
FAINT = colors.HexColor('#8b919c')


def _shade(hex_colour: str, amount: float) -> str:
    """The colour mixed with black (amount > 0 darkens towards ink) or white (amount < 0 lightens)."""
    h = hex_colour.lstrip('#')
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    t = (0, 0, 0) if amount > 0 else (255, 255, 255)
    a = abs(amount)
    return '#%02x%02x%02x' % tuple(round(c + (tc - c) * a) for c, tc in zip((r, g, b), t))


PAGE_SIZES = {'A4': (595.2756, 841.8898), 'Letter': (612.0, 792.0), 'Legal': (612.0, 1008.0)}
BODY_MAX = 3_000_000                   # characters, pictures included
IMAGE_MAX = 1_500_000                  # bytes per picture
IMAGES_MAX = 12
PIXELS_MAX = 25_000_000
_HEX = re.compile(r'^#[0-9a-fA-F]{6}$')
_IMAGE = re.compile(r'^data:image/(png|jpeg|gif);base64,([A-Za-z0-9+/=\s]+)$')
_INPUT_KEY = r'^[a-z0-9_]{1,40}$'


# ---------------------------------------------------------------- request bodies

@extend_schema_serializer(component_name='ComposeInputIn')
class InputIn(StrictSerializer):
    """A blank HR fills in beside the editor, used in the text as {{input.<key>}}."""
    key = serializers.RegexField(_INPUT_KEY)
    label = text(80)
    #: date: printed in AD ('1 December 2026'); bs_date: printed in BS. Both are sent as an AD date (YYYY-MM-DD).
    type = serializers.ChoiceField(('short_text', 'long_text', 'number', 'date', 'bs_date'), default='short_text')
    required = serializers.BooleanField(default=True)
    default = nullish_text(400)


@extend_schema_serializer(component_name='ComposeLetterheadIn')
class LetterheadIn(StrictSerializer):
    show = serializers.BooleanField(default=True)
    logo = serializers.CharField(max_length=2_100_000, required=False, allow_null=True, allow_blank=True,
                                 trim_whitespace=False)
    name = nullish_text(160)
    lines = serializers.ListField(child=serializers.CharField(max_length=160, allow_blank=True), required=False,
                                  max_length=4)
    accent = serializers.RegexField(_HEX.pattern, required=False, allow_null=True)


@extend_schema_serializer(component_name='ComposeIn')
class ComposeIn(StrictSerializer):
    title = text(200)
    body = serializers.CharField(max_length=BODY_MAX, trim_whitespace=False)
    sampleId = nullish_text(60)
    employeeId = serializers.UUIDField(required=False, allow_null=True)
    inputs = InputIn(many=True, required=False, max_length=40)
    values = serializers.DictField(child=serializers.CharField(max_length=2000, allow_blank=True), required=False)
    letterhead = LetterheadIn(required=False)
    pageSize = serializers.ChoiceField(tuple(PAGE_SIZES), default='A4')


# ---------------------------------------------------------------- the HTML tree

BLOCK = {'p', 'div', 'h1', 'h2', 'h3', 'h4', 'blockquote', 'ul', 'ol', 'li', 'table', 'thead', 'tbody', 'tfoot', 'tr',
         'td', 'th', 'hr', 'img'}
INLINE = {'strong', 'b', 'em', 'i', 'u', 's', 'strike', 'sub', 'sup', 'span', 'br'}
ALIGN = {'left', 'center', 'right', 'justify'}


@dataclass
class El:
    tag: str
    style: dict = field(default_factory=dict)
    attrs: dict = field(default_factory=dict)
    children: list = field(default_factory=list)


def _style(s: str) -> dict:
    out = {}
    for part in (s or '').split(';'):
        if ':' in part:
            k, v = part.split(':', 1)
            out[k.strip().lower()] = v.strip()
    return out


class _Parser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = El('root')
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        tag = {'b': 'strong', 'i': 'em', 'strike': 's'}.get(tag, tag)
        if tag not in BLOCK | INLINE:
            return
        a = {k: v or '' for k, v in attrs}
        el = El(tag, _style(a.get('style', '')), {k: a[k] for k in ('src', 'width', 'height', 'colspan') if k in a})
        self.stack[-1].children.append(el)
        if tag not in ('br', 'hr', 'img'):
            self.stack.append(el)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        tag = {'b': 'strong', 'i': 'em', 'strike': 's'}.get(tag, tag)
        if tag not in ('br', 'hr', 'img') and self.stack[-1].tag == tag:
            self.stack.pop()

    def handle_endtag(self, tag):
        tag = {'b': 'strong', 'i': 'em', 'strike': 's'}.get(tag, tag)
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                return

    def handle_data(self, data):
        self.stack[-1].children.append(data)


def _parse(clean: str) -> El:
    p = _Parser()
    p.feed(clean)
    p.close()
    return p.root


# ---------------------------------------------------------------- building the PDF

@dataclass
class Place:
    who: str            # 'company' or 'recipient'
    kind: str           # 'signature', 'initials', 'name' or 'date'
    page: int = 0
    x: float = 0.0
    y: float = 0.0
    w: float = 0.0
    h: float = 0.0

    def out(self) -> dict:
        return {'who': self.who, 'kind': self.kind, 'page': self.page, 'x': round(self.x, 5), 'y': round(self.y, 5),
                'w': round(self.w, 5), 'h': round(self.h, 5)}


def _latin(s: str) -> str:
    """The standard PDF fonts print Latin-1 (WinAnsi) only: typographic punctuation is kept, anything else is '?'."""
    s = s.replace(' ', ' ')
    return s.encode('cp1252', 'replace').decode('cp1252')


def _x(s: str) -> str:
    """Text for ReportLab's paragraph markup."""
    return _esc(_latin(s), quote=False)


def _size(v: str | None) -> float | None:
    m = re.match(r'^\s*(\d+(?:\.\d+)?)\s*(px|pt)?\s*$', v or '')
    if not m:
        return None
    n = float(m[1]) * (0.75 if (m[2] or 'px') == 'px' else 1)
    return max(6.0, min(n, 40.0))


def _width(el: El, avail: float) -> float | None:
    """A picture's width in points from its width attribute (pixels) or style (px, pt or % of the line)."""
    for v in (el.style.get('width'), el.attrs.get('width')):
        m = re.match(r'^\s*(\d+(?:\.\d+)?)\s*(px|pt|%)?\s*$', v or '')
        if m and float(m[1]) > 0:
            n, unit = float(m[1]), m[2] or 'px'
            return avail * min(n, 100) / 100 if unit == '%' else n * (0.75 if unit == 'px' else 1)
    return None


def _colour(v: str | None) -> str | None:
    v = (v or '').strip()
    if _HEX.match(v):
        return v
    m = re.match(r'^rgba?\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})', v)
    if m:
        return '#%02x%02x%02x' % tuple(min(255, int(n)) for n in m.groups())
    return None


class _Build:
    """One document: the flowables, the places to sign and the placeholders without a value."""

    def __init__(self, values: dict, *, preview: bool, page: tuple[float, float], accent: str = '#12773a'):
        self.values, self.preview, self.page, self.accent = values, preview, page, accent
        self.missing: dict[str, None] = {}
        self.places: list[Place] = []
        self.images = 0
        body = ParagraphStyle('body', fontName='Helvetica', fontSize=10.5, leading=16, textColor=INK, alignment=TA_JUSTIFY,
                              spaceAfter=8)
        head = colors.HexColor(_shade(accent, 0.55))
        self.styles = {
            'p': body, 'div': body, 'li': ParagraphStyle('li', parent=body, spaceAfter=4),
            'blockquote': ParagraphStyle('bq', parent=body, leftIndent=14, borderPadding=(2, 0, 2, 10),
                                         textColor=MUTED, fontName='Helvetica-Oblique'),
            'td': ParagraphStyle('td', parent=body, alignment=0, spaceAfter=3, leading=14.5),
            'th': ParagraphStyle('th', parent=body, alignment=0, spaceAfter=0, fontName='Helvetica-Bold', fontSize=9.5,
                                 leading=13, textColor=head),
            'h1': ParagraphStyle('h1', parent=body, fontName='Helvetica-Bold', fontSize=21, leading=26, alignment=0,
                                 spaceBefore=6, spaceAfter=14, textColor=INK),
            'h2': ParagraphStyle('h2', parent=body, fontName='Helvetica-Bold', fontSize=14, leading=19, alignment=0,
                                 spaceBefore=14, spaceAfter=6, textColor=head),
            'h3': ParagraphStyle('h3', parent=body, fontName='Helvetica-Bold', fontSize=11.5, leading=16, alignment=0,
                                 spaceBefore=12, spaceAfter=4, textColor=head),
            'h4': ParagraphStyle('h4', parent=body, fontName='Helvetica-Bold', fontSize=10.5, leading=15, alignment=0,
                                 spaceBefore=8, spaceAfter=3, textColor=INK),
        }

    # ---- inline text

    def _value(self, key: str) -> str:
        v = self.values.get(key)
        if v in (None, ''):
            self.missing[key] = None
            if not self.preview:
                return ''
            label = LABEL.get(key) or key.removeprefix(INPUT_PREFIX).removeprefix(CUSTOM_PREFIX).replace('_', ' ')
            return f'<font backColor="#ffe8a3">[{_x(label)}]</font>'
        return _x(str(v)).replace('\n', '<br/>')

    def _text(self, s: str) -> str:
        out, last = [], 0
        for m in TOKEN.finditer(s):
            out.append(_x(s[last:m.start()]))
            out.append('' if m[1] in PLACES or m[1] == LOGO_KEY else self._value(m[1]))
            last = m.end()
            v = self.values.get(m[1])
            if isinstance(v, str) and v.endswith('.') and s[last:last + 1] == '.':
                last += 1                    # "… Pvt. Ltd." at the end of a sentence: one full stop, not two
        out.append(_x(s[last:]))
        return ''.join(out)

    def inline(self, el: El) -> str:
        out = []
        for c in el.children:
            if isinstance(c, str):
                out.append(self._text(c))
                continue
            if c.tag == 'br':
                out.append('<br/>')
                continue
            if c.tag in BLOCK:              # a block inside inline content: its words, on a new line
                inner = self.inline(c)
                if inner.strip():
                    out.append(f'<br/>{inner}')
                continue
            inner = self.inline(c)
            if not inner.strip() and c.tag != 'span':
                continue
            tag = {'strong': 'b', 'em': 'i', 'u': 'u', 's': 'strike', 'sub': 'sub', 'sup': 'super'}.get(c.tag)
            if tag:
                inner = f'<{tag}>{inner}</{tag}>'
            font = []
            if (col := _colour(c.style.get('color'))):
                font.append(f'color="{col}"')
            if (sz := _size(c.style.get('font-size'))):
                font.append(f'size="{sz:.1f}"')
            if c.style.get('font-weight') in ('bold', '600', '700', '800', '900') and c.tag != 'strong':
                inner = f'<b>{inner}</b>'
            if c.style.get('font-style') == 'italic' and c.tag != 'em':
                inner = f'<i>{inner}</i>'
            if 'underline' in (c.style.get('text-decoration') or '') and c.tag != 'u':
                inner = f'<u>{inner}</u>'
            out.append(f'<font {" ".join(font)}>{inner}</font>' if font else inner)
        return ''.join(out)

    # ---- blocks

    def _para_style(self, el: El, tag: str):
        base = self.styles.get(tag, self.styles['p'])
        align = el.style.get('text-align')
        size = _size(el.style.get('font-size'))
        col = _colour(el.style.get('color'))
        indent = _size(el.style.get('margin-left') or el.style.get('padding-left'))
        if not (align in ALIGN or size or col or indent):
            return base
        kw = {}
        if align in ALIGN:
            kw['alignment'] = {'left': TA_LEFT, 'center': TA_CENTER, 'right': TA_RIGHT, 'justify': TA_JUSTIFY}[align]
        if size:
            kw.update(fontSize=size, leading=size * 1.4)
        if col:
            kw['textColor'] = col
        if indent:
            kw['leftIndent'] = indent
        return ParagraphStyle(f'{base.name}-x', parent=base, **kw)

    def _places_in(self, el: El) -> list[str]:
        found = []

        def walk(e):
            for c in e.children:
                if isinstance(c, str):
                    found.extend(m[1] for m in TOKEN.finditer(c) if m[1] in PLACES)
                elif c.tag not in BLOCK:
                    walk(c)
        walk(el)
        return found

    def _box(self, key: str, align: str | None) -> PlaceBox:
        kind_key, who = key.split('.')
        place = Place(who=who, kind=PLACE_KINDS[kind_key])
        self.places.append(place)
        caption = f"{'Company signatory' if who == 'company' else 'Recipient'}'s {PLACE_LABEL[place.kind].lower()}"
        box = PlaceBox(place, caption, self.page, self.accent)
        box.hAlign = {'center': 'CENTER', 'right': 'RIGHT'}.get(align or '', 'LEFT')
        return box

    def _logo_in(self, el: El) -> bool:
        return any(LOGO_KEY == m[1] for c in el.children if isinstance(c, str) for m in TOKEN.finditer(c)) or any(
            isinstance(c, El) and c.tag not in BLOCK and self._logo_in(c) for c in el.children)

    def para(self, el: El, tag: str) -> list:
        style = self._para_style(el, tag)
        if self._logo_in(el):
            logo = _logo_flowable(self.values.get(LOGO_KEY), height=44)
            out = []
            if logo is not None:
                logo.hAlign = {'center': 'CENTER', 'right': 'RIGHT'}.get(el.style.get('text-align') or '', 'LEFT')
                out.append(logo)
            elif self.preview:
                out.append(Paragraph('<font backColor="#ffe8a3">[Company logo]</font>', style))
            rest = self.inline(el)
            if re.sub(r'<[^>]+>', '', rest).strip():
                out.append(Paragraph(rest, style))
            return out + [self._box(k, el.style.get('text-align')) for k in self._places_in(el)]
        places = self._places_in(el)
        text = self.inline(el)
        out = []
        if text.strip() and re.sub(r'<[^>]+>', '', text).strip():
            out.append(Paragraph(text, style))
        out += [self._box(k, el.style.get('text-align')) for k in places]
        if not out:
            out.append(Spacer(1, style.leading * 0.7))
        return out

    def image(self, el: El, avail: float, align: str | None = None) -> list:
        m = _IMAGE.match(el.attrs.get('src', ''))
        if not m:
            return []
        self.images += 1
        if self.images > IMAGES_MAX:
            raise BadRequestError(f'Add at most {IMAGES_MAX} pictures to one document.')
        try:
            data = base64.b64decode(re.sub(r'\s+', '', m[2]), validate=True)
        except (binascii.Error, ValueError):
            raise BadRequestError('One of the pictures could not be read. Add it again.') from None
        if len(data) > IMAGE_MAX:
            raise BadRequestError('One of the pictures is larger than 1.5 MB. Use a smaller one.')
        try:
            with PILImage.open(io.BytesIO(data)) as im:
                w_px, h_px = im.size
                if w_px * h_px > PIXELS_MAX:
                    raise BadRequestError('One of the pictures has too many pixels. Use a smaller one.')
                im.verify()
        except BadRequestError:
            raise
        except Exception:  # noqa: BLE001 - anything PIL cannot read is a broken picture to the person
            raise BadRequestError('One of the pictures could not be read. Add it again.') from None
        width = min(_width(el, avail) or w_px * 0.75, avail)
        height = width * h_px / max(1, w_px)
        img = Image(io.BytesIO(data), width=width, height=height)
        img.hAlign = {'center': 'CENTER', 'right': 'RIGHT'}.get(align or el.style.get('text-align') or '', 'LEFT')
        return [img]

    def table(self, el: El, avail: float) -> list:
        rows, heads, borders, widths = [], [], False, None

        def collect(e):
            nonlocal borders, widths
            for c in e.children:
                if not isinstance(c, El):
                    continue
                if c.tag == 'tr':
                    cells = [td for td in c.children if isinstance(td, El) and td.tag in ('td', 'th')]
                    if not cells:
                        continue
                    if widths is None:
                        pct = [re.match(r'^\s*(\d+(?:\.\d+)?)\s*%', td.style.get('width', '')) for td in cells]
                        if all(pct):
                            total = sum(float(p[1]) for p in pct) or 100
                            widths = [avail * float(p[1]) / total for p in pct]
                    heads.extend((i, len(rows)) for i, td in enumerate(cells) if td.tag == 'th')
                    borders = borders or any('border' in k and 'none' not in v and v not in ('0', '0px')
                                             for td in cells for k, v in td.style.items())
                    n = max(1, len(cells))
                    rows.append([self.blocks(td, (widths[i] if widths and i < len(widths) else avail / n) - 8,
                                             cell=td.tag) for i, td in enumerate(cells)])
                elif c.tag in ('thead', 'tbody', 'tfoot'):
                    collect(c)
        collect(el)
        if not rows:
            return []
        n = max(len(r) for r in rows)
        rows = [r + [''] * (n - len(r)) for r in rows]
        if widths is None or len(widths) != n:
            widths = [avail / n] * n
        t = Table(rows, colWidths=widths, hAlign='LEFT')
        look = [('VALIGN', (0, 0), (-1, -1), 'TOP'), ('TOPPADDING', (0, 0), (-1, -1), 3),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 3), ('LEFTPADDING', (0, 0), (-1, -1), 4),
                ('RIGHTPADDING', (0, 0), (-1, -1), 4)]
        if borders or heads:
            look += [('LINEBELOW', (0, 0), (-1, -1), 0.5, '#d5dae1'), ('BOX', (0, 0), (-1, -1), 0.6, '#c6ccd5'),
                     ('TOPPADDING', (0, 0), (-1, -1), 5), ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
                     ('LEFTPADDING', (0, 0), (-1, -1), 7), ('RIGHTPADDING', (0, 0), (-1, -1), 7)]
            look += [('BACKGROUND', h, h, _shade(self.accent, -0.9)) for h in heads]
            if heads and all(col == 0 for col, _ in heads):
                look.append(('LINEAFTER', (0, 0), (0, -1), 0.5, '#d5dae1'))
        else:
            look += [('LEFTPADDING', (0, 0), (-1, -1), 0), ('RIGHTPADDING', (0, 0), (-1, -1), 14)]
        t.setStyle(look)
        return [t, Spacer(1, 6)]

    def blocks(self, el: El, avail: float, *, cell: str | None = None) -> list:
        """The block content of an element (the body, a table cell, a list item)."""
        out, loose = [], []

        def flush():
            if loose:
                out.extend(self.para(El('p', children=list(loose)), cell or 'p'))
                loose.clear()

        for c in el.children:
            if isinstance(c, str) or c.tag not in BLOCK:
                if not (isinstance(c, str) and not c.strip() and not loose):
                    loose.append(c)
                continue
            flush()
            if c.tag in ('p', 'div', 'h1', 'h2', 'h3', 'h4', 'blockquote'):
                kids = [k for k in c.children if isinstance(k, El)]
                if kids and all(k.tag == 'img' for k in kids) and not ''.join(
                        k for k in c.children if isinstance(k, str)).strip():
                    for k in kids:
                        out += self.image(k, avail, c.style.get('text-align'))
                elif any(isinstance(k, El) and k.tag in BLOCK for k in c.children):
                    out += self.blocks(c, avail, cell=cell)
                else:
                    out += self.para(c, c.tag if c.tag != 'div' else (cell or 'p'))
            elif c.tag == 'img':
                out += self.image(c, avail)
            elif c.tag == 'hr':
                out.append(HRFlowable(width='100%', thickness=0.7, color=_shade(self.accent, -0.7), spaceBefore=6,
                                      spaceAfter=10))
            elif c.tag in ('ul', 'ol'):
                items = [ListItem(self.blocks(li, avail - 20, cell='li') or self.para(li, 'li'), leftIndent=20)
                         for li in c.children if isinstance(li, El) and li.tag == 'li']
                if items:
                    kw = ({'bulletType': '1', 'bulletFormat': '%s.', 'bulletFontName': 'Helvetica-Bold',
                           'bulletFontSize': 10, 'bulletColor': colors.HexColor(_shade(self.accent, 0.55))}
                          if c.tag == 'ol' else
                          {'bulletType': 'bullet', 'start': '\u2022', 'bulletFontSize': 11,
                           'bulletColor': colors.HexColor(self.accent)})
                    out.append(ListFlowable(items, leftIndent=20, bulletDedent=14, spaceAfter=6, **kw))
            elif c.tag in ('table', 'thead', 'tbody', 'tfoot'):
                out += self.table(c, avail)
            elif c.tag in ('td', 'th', 'tr', 'li'):
                out += self.blocks(c, avail, cell=cell)
        flush()
        # Trailing empty paragraphs at the end of a cell add nothing.
        return out


class PlaceBox(Flowable):
    """An empty place to sign or fill in, with a caption under it. A signature or initials place is a tinted box with
    a "Sign here" tag; a name or date place is a line to write on. Where it lands is recorded when it is drawn."""

    def __init__(self, place: Place, caption: str, page: tuple[float, float], accent: str = '#12773a'):
        super().__init__()
        self.place, self.caption, self.page_size, self.accent = place, caption, page, accent
        self.bw, self.bh = BOX[place.kind]

    def wrap(self, avail_w, avail_h):
        self.bw = min(self.bw, avail_w)
        return self.bw, self.bh + (16 if self.place.kind in ('signature', 'initials') else 6)

    def draw(self):
        c = self.canv
        accent = colors.HexColor(self.accent)
        c.saveState()
        base = 15 if self.place.kind in ('signature', 'initials') else 5   # the caption sits under the place
        if self.place.kind in ('signature', 'initials'):
            c.setFillColor(colors.HexColor(_shade(self.accent, -0.93)))
            c.setStrokeColor(colors.HexColor(_shade(self.accent, -0.6)))
            c.setLineWidth(0.7)
            c.roundRect(0, base, self.bw, self.bh, 4, stroke=1, fill=1)
            c.setFillColor(accent)
            c.rect(0, base, 2.2, self.bh, stroke=0, fill=1)
            if self.place.kind == 'signature':
                c.setFont('Helvetica-Bold', 7)
                c.setFillColor(colors.HexColor(_shade(self.accent, 0.35)))
                c.drawString(8, base + self.bh - 11, 'Sign here')
        else:
            c.setStrokeColor(colors.HexColor('#9aa1ad'))
            c.setLineWidth(0.7)
            c.line(0, base + 1, self.bw, base + 1)
        if self.place.kind in ('signature', 'initials'):   # a name or date line has its label in the text above it
            c.setFont('Helvetica', 7.5)
            c.setFillColor(FAINT)
            c.drawString(0, base - 10, self.caption)
        c.restoreState()
        ax, ay = c.absolutePosition(0, base)
        pw, ph = self.page_size
        p = self.place
        p.page = c.getPageNumber() - 1
        p.x, p.w = ax / pw, self.bw / pw
        p.y, p.h = 1 - (ay + self.bh) / ph, self.bh / ph


def _logo_flowable(data_url: str | None, height: float = 40):
    m = _IMAGE.match(data_url or '')
    if not m:
        return None
    try:
        data = base64.b64decode(re.sub(r'\s+', '', m[2]), validate=True)
        if len(data) > IMAGE_MAX:
            return None
        img = Image(io.BytesIO(data))
        ratio = img.imageWidth / max(1, img.imageHeight)
        img.drawHeight, img.drawWidth = height, min(height * ratio, 200)
        return img
    except Exception:  # noqa: BLE001 - a broken logo only drops the logo
        return None


def build_pdf(*, title: str, body: str, values: dict, letterhead: dict, page_size: str = 'A4',
              preview: bool = False, org: str = '') -> tuple[bytes, list[Place], list[str]]:
    """The document as PDF bytes, its places to sign (with positions) and the placeholders that had no value."""

    from empora.documents.html_clean import clean_html

    page = PAGE_SIZES[page_size]
    left = right = 22 * mm
    avail = page[0] - left - right
    accent_hex = letterhead.get('accent') if _HEX.match(letterhead.get('accent') or '') else '#12773a'
    accent = colors.HexColor(accent_hex)
    b = _Build(values, preview=preview, page=page, accent=accent_hex)
    flow = b.blocks(_parse(clean_html(body)), avail)

    name = _latin(letterhead.get('name') or org or '')
    head = None
    if letterhead.get('show', True):
        name_style = ParagraphStyle('lh-name', fontName='Helvetica-Bold', fontSize=16, leading=19, textColor=INK)
        line_style = ParagraphStyle('lh-line', fontName='Helvetica', fontSize=8.5, leading=11.5, textColor=MUTED)
        text = [Paragraph(_x(name), name_style)]
        text += [Paragraph(_x(ln), line_style) for ln in letterhead.get('lines') or [] if ln.strip()]
        logo = _logo_flowable(letterhead.get('logo'), height=46)
        if logo is not None:
            logo_w = logo.drawWidth + 14
            head = Table([[logo, text]], colWidths=[logo_w, avail - logo_w])
        else:
            head = Table([[text]], colWidths=[avail])
        head.setStyle([('VALIGN', (0, 0), (-1, -1), 'MIDDLE'), ('LEFTPADDING', (0, 0), (-1, -1), 0),
                       ('RIGHTPADDING', (0, 0), (-1, -1), 0), ('TOPPADDING', (0, 0), (-1, -1), 0),
                       ('BOTTOMPADDING', (0, 0), (-1, -1), 0)])
    head_h = head.wrap(avail, page[1])[1] + 14 if head else 0
    top = 16 * mm                                    # from the page's top edge to the letterhead

    class Numbered(rl_canvas.Canvas):
        """Two passes: every page knows how many there are (Page n of N)."""

        def __init__(self, *a, **kw):
            super().__init__(*a, **kw)
            self._pages = []

        def showPage(self):
            self._pages.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            n = len(self._pages)
            for state in self._pages:
                self.__dict__.update(state)
                self.saveState()
                # The accent band along the top edge.
                self.setFillColor(accent)
                self.rect(0, page[1] - 5, page[0], 5, stroke=0, fill=1)
                # Footer: a hairline, the document and the page number.
                self.setStrokeColor(colors.HexColor('#dde1e7'))
                self.setLineWidth(0.5)
                self.line(left, 15 * mm, page[0] - right, 15 * mm)
                self.setFont('Helvetica', 7.5)
                self.setFillColor(FAINT)
                self.drawString(left, 10.5 * mm, _latin(title + (f'  \u00b7  {name}' if name else '')))
                self.drawRightString(page[0] - right, 10.5 * mm, f'Page {self._pageNumber} of {n}')
                if preview:
                    self.setFillColor(colors.HexColor('#e2e5ea'))
                    if hasattr(self, 'setFillAlpha'):
                        self.setFillAlpha(0.45)
                    self.setFont('Helvetica-Bold', 86)
                    self.translate(page[0] / 2, page[1] / 2)
                    self.rotate(35)
                    self.drawCentredString(0, -30, 'PREVIEW')
                self.restoreState()
                super().showPage()
            super().save()

    def first(c, doc):
        if head:
            _w, h = head.wrap(avail, page[1])
            head.drawOn(c, left, page[1] - top - h)
            c.saveState()
            c.setStrokeColor(accent)
            c.setLineWidth(1.2)
            c.line(left, page[1] - top - h - 8, page[0] - right, page[1] - top - h - 8)
            c.restoreState()

    def later(c, doc):
        if head and name:
            c.saveState()
            c.setFont('Helvetica-Bold', 8.5)
            c.setFillColor(MUTED)
            c.drawString(left, page[1] - 13 * mm, name)
            c.setFont('Helvetica', 8)
            c.drawRightString(page[0] - right, page[1] - 13 * mm, _latin(title))
            c.setStrokeColor(colors.HexColor('#dde1e7'))
            c.setLineWidth(0.5)
            c.line(left, page[1] - 15 * mm, page[0] - right, page[1] - 15 * mm)
            c.restoreState()

    out = io.BytesIO()
    doc = BaseDocTemplate(out, pagesize=page, leftMargin=left, rightMargin=right, topMargin=top,
                          bottomMargin=20 * mm, title=_latin(title), author=_latin(name), creator='Empora')
    frame_first = Frame(left, 20 * mm, avail, page[1] - top - 20 * mm - head_h - (4 * mm if head else 0), id='first',
                        leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
    frame_later = Frame(left, 20 * mm, avail, page[1] - 22 * mm - 20 * mm, id='later', leftPadding=0, rightPadding=0,
                        topPadding=0, bottomPadding=0)
    doc.addPageTemplates([PageTemplate('first', [frame_first], onPage=first, autoNextPageTemplate='later'),
                          PageTemplate('later', [frame_later], onPage=later)])
    doc.build(flow or [Spacer(1, 1)], canvasmaker=Numbered)
    return out.getvalue(), b.places, list(b.missing)


# ---------------------------------------------------------------- services

def _sample_out(s: dict, *, full: bool) -> dict:
    out = {'id': s['id'], 'category': s['category'], 'title': s['title'], 'description': s['description'],
           'recipient': s['recipient']}
    if full:
        out.update({'inputs': [dict(i) for i in s['inputs']], 'body': s['body']})
    return out


def samples(user: AuthUser) -> dict:
    _require_hr(user)
    return {'categories': [{'id': c, 'label': lbl} for c, lbl in CATEGORIES],
            'samples': [_sample_out(s, full=False) for s in SAMPLES]}


def sample(user: AuthUser, sample_id: str) -> dict:
    _require_hr(user)
    s = SAMPLE_BY_ID.get(sample_id)
    if s is None:
        raise NotFoundError('sample not found')
    return {'sample': _sample_out(s, full=True)}


def _letterhead_defaults(company_id: str) -> dict:
    head = company_head(company_id)
    s = letter_settings(company_id)
    contact = ' · '.join(v for v in (s.get('companyEmail'), s.get('companyPhone'), s.get('companyWebsite')) if v)
    lines = [ln for ln in (head.get('address'), f"PAN {head['pan']}" if head.get('pan') else None, contact) if ln]
    return {'show': True, 'logo': head.get('logoDataUrl'), 'name': head.get('name'), 'lines': lines[:4],
            'accent': '#12773a'}


def setup(user: AuthUser) -> dict:
    """What the editor offers: the company's letterhead, the details it can fill in and the places to sign."""
    _require_hr(user)
    company_id = company_id_of(user)
    custom = custom_placeholders(company_id)
    group_of = {p['key']: g for g, items in _groups().items() for p in items}
    return {
        'letterhead': _letterhead_defaults(company_id),
        'groups': [{'id': g, 'label': lbl} for g, lbl in GROUPS] + ([{'id': 'custom', 'label': 'Custom'}] if custom else []),
        'placeholders': [{'key': p['key'], 'label': p['label'], 'group': group_of.get(p['key'], 'letter'),
                          'type': {'bs': 'bs_date', 'ad': 'date'}.get(DATE_DETAILS.get(p['key']), 'text')}
                         for p in PLACEHOLDERS]
                        + [{'key': LOGO_KEY, 'label': 'Company logo', 'group': 'company', 'type': 'image'}]
                        + [{'key': f"{CUSTOM_PREFIX}{c['key']}", 'label': c.get('label') or c['key'], 'group': 'custom',
                            'type': 'text'} for c in custom],
        'places': [{'key': f'{k}.{w}', 'kind': PLACE_KINDS[k], 'who': w,
                    'label': f"{PLACE_LABEL[PLACE_KINDS[k]]} ({'company' if w == 'company' else 'recipient'})"}
                   for w in PLACE_WHO for k in PLACE_KINDS if f'{k}.{w}' in PLACES],
        'pageSizes': list(PAGE_SIZES),
    }


def _groups() -> dict:
    from empora.documents.letters import GROUP_OF
    out: dict[str, list] = {}
    for p in PLACEHOLDERS:
        out.setdefault(GROUP_OF.get(p['key'], 'letter'), []).append(p)
    return out


def _values(company_id: str, b: dict) -> dict:
    """Every placeholder value: the employee's (when one is chosen), else the company's own details; then the
    document's blanks."""
    if b.get('employeeId'):
        emp = str(parse_uuid(b['employeeId']))
        values = employee_letter_values(company_id, emp)
        if values is None:
            raise BadRequestError('That employee is not in this company.')
        values.update(extra_letter_values(company_id, emp))
    else:
        head = company_head(company_id)
        s = letter_settings(company_id)
        from empora.documents.letters import _ad_long, bs_label
        today = npt_today()
        values = {'company.name': head['name'], 'company.address': head['address'], 'company.pan': head['pan'],
                  'company.email': s.get('companyEmail'), 'company.phone': s.get('companyPhone'),
                  'company.website': s.get('companyWebsite'), 'signatory.name': s.get('signatoryName'),
                  'signatory.title': s.get('signatoryTitle'), 'today': bs_label(today), 'today_ad': _ad_long(today)}
    defs = [dict(i) for i in b.get('inputs') or []]
    given = b.get('values') or {}
    keys = {i['key'] for i in defs}
    values.update(input_values(defs, {**{i['key']: i.get('default') for i in defs if i.get('default')},
                                      **{k: v for k, v in given.items() if k in keys}}))
    # A detail the records do not have (a new joiner's department, an address) can be typed for this document.
    for k, v in given.items():
        if k not in keys and (k in KEYS or k.startswith(CUSTOM_PREFIX)) and str(v).strip():
            values[k] = _typed_value(k, str(v).strip())
    return values


def _check(company_id: str, b: dict) -> None:
    defs = b.get('inputs') or []
    keys = [i['key'] for i in defs]
    if len(set(keys)) != len(keys):
        raise BadRequestError('Two blanks have the same name.')
    extra = ({f'{INPUT_PREFIX}{k}' for k in keys} | {f"{CUSTOM_PREFIX}{c['key']}" for c in custom_placeholders(company_id)}
             | PLACES | {LOGO_KEY})
    bad = unknown_placeholders(b['title'], b['body'], extra=extra)
    if bad:
        raise BadRequestError('These details are not known: ' + ', '.join('{{%s}}' % k for k in bad[:8]) + '.')


def _letterhead(company_id: str, given: dict | None) -> dict:
    lh = {**_letterhead_defaults(company_id), **{k: v for k, v in (given or {}).items() if v is not None}}
    if lh.get('logo') and not _IMAGE.match(lh['logo']):
        lh['logo'] = None              # an SVG logo (or anything else) cannot go into the PDF; the page sends a PNG
    return lh


def _build(user: AuthUser, body: dict, *, preview: bool) -> tuple[dict, bytes, list[Place], list[str]]:
    _require_hr(user)
    b = validate(ComposeIn, body)
    company_id = company_id_of(user)
    _check(company_id, b)
    values = _values(company_id, b)
    if not values.get('ref_no') and 'ref_no' in b['body'] + b['title']:
        # The letter's reference number: taken from the company's letter sequence only when the document is made.
        values['ref_no'] = 'DRAFT' if preview else next_ref_no(company_id, letter_settings(company_id).get('refPrefix') or 'HR')
    lh = _letterhead(company_id, b.get('letterhead'))
    values[LOGO_KEY] = lh.get('logo') or None
    data, places, missing = build_pdf(title=b['title'], body=b['body'], values=values, letterhead=lh,
                                      page_size=b['pageSize'], preview=preview, org=lh.get('name') or '')
    return b, data, places, missing


def preview(user: AuthUser, body: dict) -> tuple[bytes, list[dict]]:
    """The document as it will be signed, with any detail still blank highlighted, and those details (key and name)."""
    _b, data, _places, missing = _build(user, body, preview=True)
    return data, [{'key': k, 'label': _label(k)} for k in missing]


def _label(key: str) -> str:
    return LABEL.get(key) or key.removeprefix(INPUT_PREFIX).removeprefix(CUSTOM_PREFIX).replace('_', ' ')


def compose(user: AuthUser, body: dict) -> dict:
    """The finished document as an upload for signing (the send wizard continues with its file id). Every detail must
    have a value."""
    missing = _build(user, body, preview=True)[3]          # first, without taking a reference number
    if missing:
        names = [_label(k) for k in missing]
        raise BadRequestError('Fill in before continuing: ' + ', '.join(names[:8]) + ('…' if len(names) > 8 else '') + '.')
    with transaction.atomic():
        b, data, places, _missing = _build(user, body, preview=False)
        stored = save_file(company_id=company_id_of(user), purpose='signature_document', filename=f"{b['title']}.pdf",
                           file=ParsedFile('application/pdf', data), uploaded_by=user.id)
    return {'file': {'id': stored['id'], 'filename': stored['filename'], 'bytes': stored['bytes']},
            'pages': [{'width': w, 'height': h} for w, h in pdf.page_sizes(data)],
            'places': [p.out() for p in places]}
