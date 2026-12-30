"""Renders a DraftedLetter into a .docx file.

If a letterhead template is configured, the generated document is built on
top of it (so header/footer/branding carry through) by clearing the body
while keeping the final sectPr (section properties -- this is what holds the
header/footer references and page setup). Otherwise a plain default is used.

Any `[[PLACEHOLDER: ...]]` marker in the drafted text is rendered as a
yellow-highlighted run with the marker syntax stripped, so the user can spot
and replace it in Word.
"""

import re
from datetime import date
from pathlib import Path

import docx
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.text import WD_COLOR_INDEX
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt

from core.drafter import DraftedLetter

GENERATED_DIR = Path(__file__).resolve().parent.parent / "data" / "generated"

_PLACEHOLDER_RE = re.compile(r"\[\[PLACEHOLDER:\s*(.*?)\]\]", re.DOTALL)

# Preferred built-in table styles, in order. Custom/minimal letterhead
# templates often don't define these even though they're common Word
# built-ins -- python-docx only recognizes styles actually present in the
# file, so we fall back to manually-drawn borders if none of these exist.
_PREFERRED_TABLE_STYLES = ["Light Grid Accent 1", "Table Grid", "Light List Accent 1"]


def _apply_table_style(document: docx.Document, table) -> None:
    available = {s.name for s in document.styles if s.type == WD_STYLE_TYPE.TABLE}
    for name in _PREFERRED_TABLE_STYLES:
        if name in available:
            table.style = name
            return
    _set_manual_table_borders(table)


def _set_manual_table_borders(table) -> None:
    """Draws a simple grid directly via OXML, for documents whose styles
    part doesn't define any of the preferred named table styles."""
    tbl_pr = table._tbl.tblPr
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        el = OxmlElement(f"w:{edge}")
        el.set(qn("w:val"), "single")
        el.set(qn("w:sz"), "4")
        el.set(qn("w:space"), "0")
        el.set(qn("w:color"), "999999")
        borders.append(el)
    tbl_pr.append(borders)


def _add_text_with_placeholders(paragraph, text: str, bold: bool = False) -> None:
    if not text:
        return
    pos = 0
    for m in _PLACEHOLDER_RE.finditer(text):
        if m.start() > pos:
            run = paragraph.add_run(text[pos : m.start()])
            run.bold = bold
        ph_run = paragraph.add_run(m.group(1).strip())
        ph_run.bold = bold
        ph_run.font.highlight_color = WD_COLOR_INDEX.YELLOW
        pos = m.end()
    if pos < len(text):
        run = paragraph.add_run(text[pos:])
        run.bold = bold


def _clear_body_keep_section(document: docx.Document) -> None:
    body = document.element.body
    for child in list(body):
        if child.tag.endswith("}sectPr"):
            continue
        body.remove(child)


def _new_document(letterhead_template_path: str) -> docx.Document:
    if letterhead_template_path and Path(letterhead_template_path).exists():
        document = docx.Document(letterhead_template_path)
        _clear_body_keep_section(document)
        return document
    return docx.Document()


def build_letter_docx(
    draft: DraftedLetter,
    letter_type_label: str,
    signer_name: str,
    signer_title: str,
    signer_department: str,
    company_name: str,
    letterhead_template_path: str,
    output_path: Path,
) -> Path:
    document = _new_document(letterhead_template_path)

    if not letterhead_template_path or not Path(letterhead_template_path).exists():
        header = document.add_paragraph()
        _add_text_with_placeholders(
            header, company_name or "[[PLACEHOLDER: Company Name]]", bold=True
        )
        for run in header.runs:
            run.font.size = Pt(14)

    date_p = document.add_paragraph()
    date_p.add_run(date.today().strftime("%B %d, %Y"))
    document.add_paragraph()

    subject_p = document.add_paragraph()
    _add_text_with_placeholders(subject_p, f"Regarding: {draft.subject_line}", bold=True)
    document.add_paragraph()

    for para_text in draft.body_paragraphs:
        p = document.add_paragraph()
        _add_text_with_placeholders(p, para_text)
        document.add_paragraph()

    if draft.has_product_table and draft.product_table_headers:
        n_cols = len(draft.product_table_headers)
        table = document.add_table(rows=1, cols=n_cols)
        _apply_table_style(document, table)
        hdr_cells = table.rows[0].cells
        for i, header_text in enumerate(draft.product_table_headers):
            hdr_cells[i].paragraphs[0].add_run(header_text).bold = True
        for row_values in draft.product_table_rows:
            row_cells = table.add_row().cells
            for i, val in enumerate(row_values[:n_cols]):
                _add_text_with_placeholders(row_cells[i].paragraphs[0], val)
        document.add_paragraph()

    closing_p = document.add_paragraph()
    _add_text_with_placeholders(closing_p, draft.closing_paragraph)
    document.add_paragraph()
    document.add_paragraph()

    document.add_paragraph("Sincerely,")
    document.add_paragraph()
    sig_name_p = document.add_paragraph()
    _add_text_with_placeholders(
        sig_name_p, signer_name or "[[PLACEHOLDER: Signer Name]]", bold=True
    )
    sig_title_p = document.add_paragraph()
    _add_text_with_placeholders(sig_title_p, signer_title or "[[PLACEHOLDER: Signer Title]]")
    if signer_department:
        document.add_paragraph(signer_department)
    sig_company_p = document.add_paragraph()
    _add_text_with_placeholders(sig_company_p, company_name or "[[PLACEHOLDER: Company Name]]")

    GENERATED_DIR.mkdir(parents=True, exist_ok=True)
    document.save(str(output_path))
    return output_path


def embed_signature_image(source_docx_path: Path, image_path: str, output_docx_path: Path) -> Path:
    """Copies source_docx_path to output_docx_path with a signature image
    inserted into the blank paragraph between "Sincerely," and the signer's
    name -- build_letter_docx() always leaves one there for exactly this.
    Positioning it in the docx itself (rather than guessing coordinates on
    the rendered PDF) means it lands correctly regardless of letter length."""
    document = docx.Document(str(source_docx_path))
    paragraphs = document.paragraphs

    inserted = False
    for i, p in enumerate(paragraphs):
        if p.text.strip().rstrip(",").lower() == "sincerely" and i + 1 < len(paragraphs):
            paragraphs[i + 1].add_run().add_picture(image_path, width=Inches(1.75))
            inserted = True
            break

    if not inserted:
        # "Sincerely," wasn't found as its own paragraph (e.g. the user
        # heavily edited the letter) -- append the image rather than lose it.
        document.add_paragraph().add_run().add_picture(image_path, width=Inches(1.75))

    output_docx_path.parent.mkdir(parents=True, exist_ok=True)
    document.save(str(output_docx_path))
    return output_docx_path


def slugify(text: str, max_len: int = 60) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "_", text).strip("_")
    return slug[:max_len] or "letter"
