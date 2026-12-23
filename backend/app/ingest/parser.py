"""PDF to per-page text: PyMuPDF for text, pdfplumber for tables, Tesseract for scanned pages."""

import logging
import re
import shutil
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pdfplumber
import pymupdf
import pytesseract
from pdfplumber.page import Page as PlumberPage

from app.config import get_settings

logger = logging.getLogger(__name__)

OCR_MIN_CHARS = 50
OCR_DPI = 300
# A table may stand in for the text blocks it covers only if it contains most of their words.
TABLE_COVERAGE = 0.8

BBox = tuple[float, float, float, float]
OcrFn = Callable[[pymupdf.Page], str]


class PdfError(Exception):
    """The file cannot be parsed; the message is safe to show to users."""


@dataclass(frozen=True)
class ParsedPage:
    number: int
    text: str
    ocr: bool = False


PageDone = Callable[[ParsedPage], None]


@dataclass(frozen=True)
class Table:
    bbox: BBox
    markdown: str


@dataclass(frozen=True)
class TextBlock:
    bbox: BBox
    text: str


def _clean_cell(cell: str | None) -> str:
    return " ".join((cell or "").split()).replace("|", "\\|")


def table_to_markdown(rows: list[list[str | None]]) -> str:
    """Render extracted table rows as a Markdown table; empty if it is not a real table."""
    cleaned = [[_clean_cell(cell) for cell in row] for row in rows]
    cleaned = [row for row in cleaned if any(row)]
    width = max((len(row) for row in cleaned), default=0)
    padded = [row + [""] * (width - len(row)) for row in cleaned]
    used = [col for col in range(width) if any(row[col] for row in padded)]
    if len(padded) < 2 or len(used) < 2:
        return ""
    lines = ["| " + " | ".join(row[col] for col in used) + " |" for row in padded]
    lines.insert(1, "| " + " | ".join(["---"] * len(used)) + " |")
    return "\n".join(lines)


def find_tables(page: PlumberPage) -> list[Table]:
    tables = [Table(t.bbox, table_to_markdown(t.extract())) for t in page.find_tables()]
    return sorted((t for t in tables if t.markdown), key=lambda t: t.bbox[1])


def _center_inside(block: BBox, box: BBox) -> bool:
    cx, cy = (block[0] + block[2]) / 2, (block[1] + block[3]) / 2
    return box[0] <= cx <= box[2] and box[1] <= cy <= box[3]


def _words(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower())


def text_blocks(page: pymupdf.Page) -> list[TextBlock]:
    flags = pymupdf.TEXTFLAGS_BLOCKS | pymupdf.TEXT_DEHYPHENATE
    return [
        TextBlock((x0, y0, x1, y1), " ".join(text.split()))
        for x0, y0, x1, y1, text, _, block_type in page.get_text("blocks", flags=flags)
        if block_type == 0
    ]


def covers_its_text(table: Table, blocks: list[TextBlock]) -> bool:
    """False for boxes misdetected as tables, whose cells miss most of the text inside them."""
    words = _words(" ".join(b.text for b in blocks if _center_inside(b.bbox, table.bbox)))
    table_words = set(_words(table.markdown))
    return not words or sum(w in table_words for w in words) / len(words) >= TABLE_COVERAGE


def page_text(page: pymupdf.Page, tables: list[Table]) -> str:
    """Text blocks in reading order, with the blocks of real tables replaced by Markdown tables."""
    blocks = text_blocks(page)
    tables = [table for table in tables if covers_its_text(table, blocks)]
    pending = list(tables)
    parts: list[str] = []
    for block in blocks:
        if any(_center_inside(block.bbox, t.bbox) for t in tables):
            continue
        while pending and pending[0].bbox[1] <= block.bbox[1]:
            parts.append(pending.pop(0).markdown)
        parts.append(block.text)
    parts.extend(table.markdown for table in pending)
    return "\n\n".join(part for part in parts if part)


def tesseract_available() -> bool:
    cmd = get_settings().tesseract_cmd
    pytesseract.pytesseract.tesseract_cmd = cmd
    return shutil.which(cmd) is not None


def ocr_page(page: pymupdf.Page) -> str:
    if not tesseract_available():
        logger.warning("Page %d needs OCR but Tesseract is not installed", page.number + 1)
        return ""
    with tempfile.TemporaryDirectory() as folder:
        image = Path(folder) / "page.png"
        page.get_pixmap(dpi=OCR_DPI, colorspace=pymupdf.csGRAY).save(image)
        # Tesseract reads the file while this process holds no copy of the page image.
        return str(pytesseract.image_to_string(str(image)))


def parse_page(page: pymupdf.Page, plumber_page: PlumberPage, ocr: OcrFn) -> ParsedPage:
    text = page_text(page, find_tables(plumber_page))
    if len(text) >= OCR_MIN_CHARS:
        return ParsedPage(page.number + 1, text)
    ocr_text = " ".join(ocr(page).split())
    if len(ocr_text) > len(text):
        return ParsedPage(page.number + 1, ocr_text, ocr=True)
    return ParsedPage(page.number + 1, text)


def count_pages(content: bytes) -> int:
    """An uploaded PDF's page count, read without parsing its pages."""
    try:
        pdf = pymupdf.open(stream=content, filetype="pdf")
    except (pymupdf.FileDataError, pymupdf.EmptyFileError) as exc:
        raise PdfError("The file could not be read as a PDF.") from exc
    with pdf:
        return int(pdf.page_count)


def open_pdf(path: Path) -> pymupdf.Document:
    """The PDF, open to read its pages; PdfError, with a reason fit for users, if it can't be."""
    try:
        pdf = pymupdf.open(path, filetype="pdf")
    except (pymupdf.FileDataError, pymupdf.EmptyFileError) as exc:
        raise PdfError("The file could not be read as a PDF.") from exc
    if pdf.needs_pass:
        pdf.close()
        raise PdfError("This PDF is password-protected.")
    return pdf


def scanned_pages(path: Path) -> list[bool]:
    """For each page, whether it has (almost) no text layer: a quick estimate of which need OCR."""
    with open_pdf(path) as pdf:
        return [len(page.get_text().strip()) < OCR_MIN_CHARS for page in pdf.pages()]


def parse_pdf(
    path: Path, ocr: OcrFn = ocr_page, on_page: PageDone | None = None
) -> list[ParsedPage]:
    """Every page's text; `on_page` is called with each page as soon as it is parsed."""
    with open_pdf(path) as pdf, pdfplumber.open(path) as plumber:
        parsed = []
        for page in pdf.pages():
            plumber_page = plumber.pages[page.number]
            parsed.append(parse_page(page, plumber_page, ocr))
            # pdfplumber keeps every page's layout until closed: memory would grow per page.
            plumber_page.close()
            if on_page is not None:
                on_page(parsed[-1])
        return parsed
