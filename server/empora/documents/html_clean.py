"""
Formatted letter text (EV-18, RigoHR's template editor): the HTML a letter template may keep.

An allowlist over the standard library's HTML parser: the tags letters use (paragraphs, headings, bold and italic,
lists, tables, a line, an embedded PNG or JPEG), a few attributes, and inline styles limited to layout and colour
properties with plain values. Everything else is dropped: scripts and styles with their content, event handlers, links,
URLs in styles, comments. Text is escaped again on the way out, so whatever a word processor pastes, the stored
template is plain markup. Placeholders are filled in text only (never in attributes), through `text`.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from html import escape
from html.parser import HTMLParser

TAGS = frozenset({'p', 'br', 'b', 'strong', 'i', 'em', 'u', 's', 'strike', 'sub', 'sup', 'ul', 'ol', 'li', 'h1', 'h2', 'h3',
                  'h4', 'blockquote', 'table', 'thead', 'tbody', 'tfoot', 'tr', 'th', 'td', 'span', 'div', 'hr', 'img'})
VOID = frozenset({'br', 'hr', 'img'})
# Elements dropped with everything inside them.
DROP = frozenset({'script', 'style', 'head', 'title', 'iframe', 'object', 'embed', 'template', 'noscript', 'svg', 'math',
                  'textarea', 'select', 'button', 'form', 'frame', 'frameset', 'applet', 'audio', 'video', 'canvas'})
STYLE_PROPS = frozenset({
    'text-align', 'font-weight', 'font-style', 'font-size', 'text-decoration', 'text-decoration-line', 'color',
    'background-color', 'width', 'height', 'border', 'border-top', 'border-right', 'border-bottom', 'border-left',
    'border-collapse', 'border-color', 'border-style', 'border-width', 'padding', 'padding-top', 'padding-right',
    'padding-bottom', 'padding-left', 'margin', 'margin-top', 'margin-bottom', 'margin-left', 'margin-right',
    'text-indent', 'vertical-align', 'line-height', 'list-style-type', 'white-space',
})
_STYLE_VALUE = re.compile(r'^[#a-zA-Z0-9 .,%()-]{1,120}$')
_FUNCTION = re.compile(r'([a-zA-Z-]+)\s*\(')
_COLOUR_FUNCTIONS = frozenset({'rgb', 'rgba', 'hsl', 'hsla'})
_DIGITS = re.compile(r'^\d{1,4}$')
_ALIGN = frozenset({'left', 'center', 'right', 'justify'})
_IMAGE = re.compile(r'^data:image/(png|jpeg|gif);base64,[A-Za-z0-9+/=\s]+$')
ATTRS: dict[str, frozenset[str]] = {
    'td': frozenset({'colspan', 'rowspan', 'align', 'valign'}), 'th': frozenset({'colspan', 'rowspan', 'align', 'valign'}),
    'img': frozenset({'src', 'alt', 'width', 'height'}), 'ol': frozenset({'start'}),
    'p': frozenset({'align'}), 'div': frozenset({'align'}), 'h1': frozenset({'align'}), 'h2': frozenset({'align'}),
    'h3': frozenset({'align'}), 'h4': frozenset({'align'}), 'table': frozenset({'width'}),
}


def clean_style(style: str) -> str:
    """Only the allowed properties with plain values (no URLs, expressions or variables)."""
    out = []
    for part in style.split(';'):
        if ':' not in part:
            continue
        prop, value = (x.strip() for x in part.split(':', 1))
        prop = prop.lower()
        if prop not in STYLE_PROPS or not _STYLE_VALUE.match(value):
            continue
        if any(f.lower() not in _COLOUR_FUNCTIONS for f in _FUNCTION.findall(value)):
            continue
        out.append(f'{prop}:{value}')
    return ';'.join(out)


def _attr_ok(tag: str, name: str, value: str) -> str | None:
    if name == 'style':
        v = clean_style(value)
        return v or None
    if name not in ATTRS.get(tag, ()):
        return None
    if name in ('colspan', 'rowspan', 'width', 'height', 'start'):
        return value if _DIGITS.match(value.strip()) else None
    if name in ('align', 'valign'):
        v = value.strip().lower()
        return v if v in _ALIGN or (name == 'valign' and v in ('top', 'middle', 'bottom')) else None
    if name == 'src':
        return value.strip() if _IMAGE.match(value.strip()) else None
    if name == 'alt':
        return value[:200]
    return None


class _Cleaner(HTMLParser):
    def __init__(self, text: Callable[[str], str] | None):
        super().__init__(convert_charrefs=True)
        self.text = text
        self.out: list[str] = []
        self.open: list[str] = []
        self.dropping = 0

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag in DROP:
            if tag not in VOID:
                self.dropping += 1
            return
        if self.dropping or tag not in TAGS:
            return
        if tag == 'img' and not any(n == 'src' and v and _IMAGE.match(v.strip()) for n, v in attrs):
            return
        kept = []
        for name, value in attrs:
            name = (name or '').lower()
            v = _attr_ok(tag, name, value or '')
            if v is not None:
                kept.append(f' {name}="{escape(v, quote=True)}"')
        self.out.append(f"<{tag}{''.join(kept)}>")
        if tag not in VOID:
            self.open.append(tag)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag.lower() not in VOID and tag.lower() in TAGS and not self.dropping and self.open and self.open[-1] == tag.lower():
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in DROP:
            self.dropping = max(0, self.dropping - 1)
            return
        if self.dropping or tag not in self.open:
            return
        while self.open:
            t = self.open.pop()
            self.out.append(f'</{t}>')
            if t == tag:
                break

    def handle_data(self, data):
        if self.dropping or not data:
            return
        self.out.append(self.text(data) if self.text else escape(data, quote=False))

    def result(self) -> str:
        self.close()
        while self.open:
            self.out.append(f'</{self.open.pop()}>')
        return ''.join(self.out)


def clean_html(html: str, text: Callable[[str], str] | None = None) -> str:
    """The allowed markup of `html`; `text(raw)` renders each run of text (default: escaped as is)."""
    c = _Cleaner(text)
    c.feed((html or '').replace('\u0000', ''))
    return c.result()


def text_of(html: str) -> str:
    """The text of the markup, a line per run of text (for checking placeholders)."""
    parts: list[str] = []
    clean_html(html, lambda t: parts.append(t) or '')
    return '\n'.join(parts)
