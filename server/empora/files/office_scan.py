"""
Word files (docs/rigo-parity CH-24: Rigo takes DOC and DOCX, e.g. an appointment letter). A Word file is accepted only
when it is what it says and carries nothing that runs:

- DOCX is a ZIP package: it must hold [Content_Types].xml and word/document.xml; macros (vbaProject.bin), ActiveX
  controls, embedded files, and links that fetch a template, frame or object from elsewhere are refused; so is a
  package that would unpack to more than MAX_UNPACKED bytes or MAX_ENTRIES files (a zip bomb).
- DOC is an OLE2 compound file: it must hold a WordDocument stream (an installer or a spreadsheet in the same container
  is not a Word document); macros (_VBA_PROJECT, Macros) and embedded objects (ObjectPool) are refused.

Each check returns the reason to show the person, or None when the file is fine.
"""
from __future__ import annotations

import io
import re
import zipfile

DOCX = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
DOC = 'application/msword'
OLE_MAGIC = b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1'
MAX_UNPACKED = 64 * 1024 * 1024
MAX_ENTRIES = 2000

UNREADABLE = 'This Word file could not be read. Save it again in Word and attach that.'
MACROS = 'This Word file contains macros. Save it as a plain Word document (.docx) and attach that.'
EMBEDDED = 'This Word file contains embedded files or controls. Save a copy without them, or attach a PDF.'
EXTERNAL = 'This Word file loads content from elsewhere when opened. Save a copy without linked templates, or attach a PDF.'
_RISKY_EXTERNAL = re.compile(rb'Type="[^"]*/(attachedTemplate|oleObject|frame|subDocument)"[^>]*TargetMode="External"'
                             rb'|TargetMode="External"[^>]*Type="[^"]*/(attachedTemplate|oleObject|frame|subDocument)"')


def docx_problem(data: bytes) -> str | None:
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
        infos = z.infolist()
    except (zipfile.BadZipFile, ValueError, OSError):
        return UNREADABLE
    if len(infos) > MAX_ENTRIES or sum(i.file_size for i in infos) > MAX_UNPACKED:
        return UNREADABLE
    names = {i.filename for i in infos}
    lower = {n.lower() for n in names}
    if '[Content_Types].xml' not in names or 'word/document.xml' not in names:
        return 'This is not a Word document. Attach a .docx file saved from Word, or a PDF.'
    if any(n.endswith('vbaproject.bin') or n.endswith('vbadata.xml') for n in lower):
        return MACROS
    if any(n.startswith(('word/activex/', 'word/embeddings/')) for n in lower):
        return EMBEDDED
    try:
        for n in names:
            if n.lower().endswith('.rels') and _RISKY_EXTERNAL.search(z.read(n)):
                return EXTERNAL
        if b'macroEnabled' in z.read('[Content_Types].xml'):
            return MACROS
    except (zipfile.BadZipFile, KeyError, OSError, RuntimeError):
        return UNREADABLE
    return None


def _utf16(name: str) -> bytes:
    return name.encode('utf-16-le')


def doc_problem(data: bytes) -> str | None:
    if data[:8] != OLE_MAGIC:
        return UNREADABLE
    if _utf16('WordDocument') not in data:
        return 'This is not a Word document. Attach a .doc or .docx file saved from Word, or a PDF.'
    if _utf16('_VBA_PROJECT') in data or _utf16('Macros') in data:
        return MACROS
    if _utf16('ObjectPool') in data:
        return EMBEDDED
    return None
