"""Resume markdown to a Word document (headings, bullets, bold and italic)."""

from __future__ import annotations

import io
import re
from typing import Any

INLINE = re.compile(r"(\*\*[^*]+\*\*|\*[^*]+\*)")


def _runs(paragraph: Any, text: str) -> None:
    for part in INLINE.split(text):
        if part.startswith("**") and part.endswith("**") and len(part) > 4:
            paragraph.add_run(part[2:-2]).bold = True
        elif part.startswith("*") and part.endswith("*") and len(part) > 2:
            paragraph.add_run(part[1:-1]).italic = True
        elif part:
            paragraph.add_run(part)


def to_docx(markdown: str) -> bytes:
    """The resume markdown (headings, bullets, bold and italic) as a Word document."""
    import docx
    from docx.shared import Pt

    doc = docx.Document()
    doc.styles["Normal"].font.name = "Calibri"
    doc.styles["Normal"].font.size = Pt(10.5)
    for line in markdown.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        heading = re.match(r"^(#{1,3})\s+(.*)$", stripped)
        bullet = re.match(r"^[-*+]\s+(.*)$", stripped)
        if heading:
            doc.add_heading(heading.group(2).replace("**", ""), level=len(heading.group(1)) - 1 or 0)
        elif bullet:
            _runs(doc.add_paragraph(style="List Bullet"), bullet.group(1))
        elif re.match(r"^(-{3,}|\*{3,})$", stripped):
            continue
        else:
            _runs(doc.add_paragraph(), stripped)
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()
