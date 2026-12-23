from pathlib import Path

import pymupdf
import pytesseract
import pytest
from pdfplumber.page import Page as PlumberPage

from app.ingest import parser
from app.ingest.parser import (
    ParsedPage,
    PdfError,
    Table,
    TextBlock,
    count_pages,
    covers_its_text,
    parse_pdf,
    scanned_pages,
    table_to_markdown,
    tesseract_available,
)
from tests.helpers import SCANNED_SENTENCE


class RecordingOcr:
    def __init__(self) -> None:
        self.pages: list[int] = []

    def __call__(self, page: pymupdf.Page) -> str:
        self.pages.append(page.number + 1)
        return "Recognised text from the scanned page image."


@pytest.fixture
def parsed(fixture_pdf: Path) -> tuple[list[ParsedPage], RecordingOcr]:
    ocr = RecordingOcr()
    return parse_pdf(fixture_pdf, ocr=ocr), ocr


def test_returns_one_numbered_page_per_pdf_page(
    parsed: tuple[list[ParsedPage], RecordingOcr],
) -> None:
    pages, _ = parsed

    assert [page.number for page in pages] == [1, 2, 3]


def test_extracts_text_layer(parsed: tuple[list[ParsedPage], RecordingOcr]) -> None:
    pages, _ = parsed

    assert "Digital identity guidelines describe how verifiers" in pages[0].text
    assert not pages[0].ocr


def test_renders_table_as_markdown_once(parsed: tuple[list[ParsedPage], RecordingOcr]) -> None:
    text = parsed[0][1].text

    assert "| Requirement | Value |\n| --- | --- |" in text
    assert "| Minimum length | 8 characters |" in text
    assert text.count("Minimum length") == 1


def test_keeps_table_in_reading_order(parsed: tuple[list[ParsedPage], RecordingOcr]) -> None:
    text = parsed[0][1].text

    assert text.index("Table 1 lists") < text.index("| Requirement") < text.index("Text after")


def test_ocrs_only_pages_without_enough_text(parsed: tuple[list[ParsedPage], RecordingOcr]) -> None:
    pages, ocr = parsed

    assert ocr.pages == [3]
    assert pages[2].ocr
    assert pages[2].text == "Recognised text from the scanned page image."


@pytest.mark.skipif(not tesseract_available(), reason="Tesseract is not installed")
def test_real_ocr_reads_scanned_page(fixture_pdf: Path) -> None:
    scanned = parse_pdf(fixture_pdf)[2]

    assert scanned.ocr
    assert SCANNED_SENTENCE.lower() in scanned.text.lower()


def test_flags_the_pages_without_a_text_layer(fixture_pdf: Path) -> None:
    assert scanned_pages(fixture_pdf) == [False, False, True]


def test_reports_each_page_as_soon_as_it_is_parsed(fixture_pdf: Path) -> None:
    seen: list[int] = []

    pages = parse_pdf(fixture_pdf, RecordingOcr(), lambda page: seen.append(page.number))

    assert seen == [page.number for page in pages] == [1, 2, 3]


def test_ocr_hands_tesseract_the_page_as_a_file_and_removes_it(
    fixture_pdf: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The process keeps no copy of the 300-dpi page image while Tesseract runs."""
    images: list[tuple[str, bool]] = []

    def fake_image_to_string(image: object) -> str:
        assert isinstance(image, str)
        images.append((image, Path(image).is_file()))
        return "Recognised text"

    monkeypatch.setattr(parser, "tesseract_available", lambda: True)
    monkeypatch.setattr(pytesseract, "image_to_string", fake_image_to_string)
    with pymupdf.open(fixture_pdf) as pdf:
        text = parser.ocr_page(pdf[2])

    [(image, existed)] = images
    assert text == "Recognised text"
    assert existed
    assert image.endswith(".png")
    assert not Path(image).exists()


def test_rejects_a_file_that_is_not_a_pdf(tmp_path: Path) -> None:
    path = tmp_path / "fake.pdf"
    path.write_bytes(b"%PDF-1.7 but actually garbage")

    with pytest.raises(PdfError, match="could not be read"):
        parse_pdf(path)


def test_each_page_layout_is_freed_once_parsed(
    fixture_pdf: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """pdfplumber keeps a page's layout until it is closed: 150 MB for a 32-page PDF."""
    events: list[str] = []
    parse_page, close = parser.parse_page, PlumberPage.close

    def parsing(page: pymupdf.Page, plumber_page: PlumberPage, ocr: object) -> ParsedPage:
        events.append(f"parse {page.number + 1}")
        return parse_page(page, plumber_page, lambda _: "")

    def closing(self: PlumberPage) -> None:
        events.append(f"close {self.page_number}")
        close(self)

    monkeypatch.setattr(parser, "parse_page", parsing)
    monkeypatch.setattr(PlumberPage, "close", closing)

    parse_pdf(fixture_pdf)

    assert events[:6] == ["parse 1", "close 1", "parse 2", "close 2", "parse 3", "close 3"]


def test_counts_pages_without_parsing(fixture_pdf: Path) -> None:
    assert count_pages(fixture_pdf.read_bytes()) == 3

    with pytest.raises(PdfError, match="could not be read"):
        count_pages(b"%PDF-1.7 but actually garbage")


def test_rejects_password_protected_pdf(tmp_path: Path) -> None:
    pdf = pymupdf.open()
    pdf.new_page().insert_text((72, 72), "secret")
    path = tmp_path / "locked.pdf"
    pdf.save(path, encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="user", owner_pw="owner")

    with pytest.raises(PdfError, match="password"):
        parse_pdf(path)


def test_table_to_markdown_escapes_pipes_and_pads_rows() -> None:
    markdown = table_to_markdown([["Name", "Rule"], ["a|b", None], ["only one"]])

    assert markdown.splitlines() == [
        "| Name | Rule |",
        "| --- | --- |",
        "| a\\|b |  |",
        "| only one |  |",
    ]


def test_table_to_markdown_drops_single_row_tables() -> None:
    assert table_to_markdown([["just", "a header"], [None, ""]]) == ""


def test_table_to_markdown_drops_empty_columns() -> None:
    markdown = table_to_markdown([["Action ID", "", "Suggested action"], ["MP-1", None, "Log it"]])

    assert markdown.splitlines() == [
        "| Action ID | Suggested action |",
        "| --- | --- |",
        "| MP-1 | Log it |",
    ]


def test_misdetected_table_does_not_swallow_the_text_inside_it() -> None:
    box = Table((0, 0, 500, 200), "| MAY |  |\n| --- | --- |\n|  | MAY |")
    blocks = [TextBlock((10, 10, 490, 60), "Personal information MAY be made available online.")]

    assert not covers_its_text(box, blocks)


def test_real_table_covers_its_text() -> None:
    table = Table(
        (0, 0, 500, 200), "| Requirement | Value |\n| --- | --- |\n| Minimum length | 8 |"
    )
    blocks = [TextBlock((10, 10, 490, 60), "Requirement Value Minimum length 8")]

    assert covers_its_text(table, blocks)
