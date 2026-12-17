"""Regenerate the office fixtures under ``fixtures/office/``.

Run once after changing the sample content, with the office readers installed
(they are core dependencies)::

    $ UV_NO_SYNC=1 uv run python -m scripts.make_office_fixtures

The generated files are committed, so the test suite reads them without
needing to write binary documents. They hold only generic sample text.
"""

from pathlib import Path

TARGET = Path(__file__).resolve().parent.parent / "fixtures" / "office"

BUDGET = [
    ["Region", "Q1", "Q2"],
    ["North", "10", "20"],
    ["South", "5", "7"],
]
GLOSSARY = [
    ["Term", "Definition"],
    ["gross margin", "revenue minus cost of goods sold"],
]


def _docx() -> None:
    from docx import Document

    document = Document()
    document.add_heading("Office sample", level=1)
    document.add_paragraph("Native ingestion keeps the structure of a document.")
    document.add_heading("Scope", level=2)
    document.add_paragraph("This sample carries headings, a list and a table.")
    document.add_paragraph("first bullet", style="List Bullet")
    document.add_paragraph("second bullet", style="List Bullet")
    table = document.add_table(rows=len(BUDGET), cols=3)
    for row_index, row in enumerate(BUDGET):
        for column_index, value in enumerate(row):
            table.cell(row_index, column_index).text = value
    document.core_properties.title = "Office sample"
    document.core_properties.author = "Example Author"
    document.save(TARGET / "sample.docx")


def _xlsx() -> None:
    from openpyxl import Workbook

    workbook = Workbook()
    budget = workbook.active
    budget.title = "Budget"
    for row in BUDGET:
        budget.append(row)
    glossary = workbook.create_sheet("Glossary")
    for row in GLOSSARY:
        glossary.append(row)
    workbook.properties.title = "Office sample"
    workbook.properties.creator = "Example Author"
    workbook.save(TARGET / "sample.xlsx")


def _pptx() -> None:
    from pptx import Presentation
    from pptx.util import Inches

    presentation = Presentation()
    first = presentation.slides.add_slide(presentation.slide_layouts[0])
    first.shapes.title.text = "Office sample"
    first.placeholders[1].text = "Native ingestion keeps structure."
    second = presentation.slides.add_slide(presentation.slide_layouts[1])
    second.shapes.title.text = "Results"
    body = second.placeholders[1].text_frame
    body.text = "Gross margin improved."
    body.add_paragraph().text = "Second point"
    table = second.shapes.add_table(
        len(BUDGET), 3, Inches(1), Inches(3), Inches(6), Inches(1)
    ).table
    for row_index, row in enumerate(BUDGET):
        for column_index, value in enumerate(row):
            table.cell(row_index, column_index).text = value
    notes = second.notes_slide.notes_text_frame
    notes.text = "Speaker note: mention the glossary."
    presentation.core_properties.title = "Office sample"
    presentation.core_properties.author = "Example Author"
    presentation.save(TARGET / "sample.pptx")


def _odt() -> None:
    from odfdo import Cell, Document, Header, Paragraph, Row, Table

    document = Document("text")
    document.body.append(Header(level=1, text="Office sample"))
    document.body.append(
        Paragraph("Native ingestion keeps the structure of a document.")
    )
    document.body.append(Header(level=2, text="Scope"))
    document.body.append(Paragraph("This sample carries headings and a table."))
    table = Table("Budget")
    for values in BUDGET:
        row = Row()
        for value in values:
            row.append_cell(Cell(value))
        table.append_row(row)
    document.body.append(table)
    _set_title(document, "Office sample")
    document.save(TARGET / "sample.odt")


def _ods() -> None:
    from odfdo import Cell, Document, Row, Table

    document = Document("spreadsheet")
    for name, rows in (("Budget", BUDGET), ("Glossary", GLOSSARY)):
        table = Table(name)
        for values in rows:
            row = Row()
            for value in values:
                row.append_cell(Cell(value))
            table.append_row(row)
        document.body.append(table)
    _set_title(document, "Office sample")
    document.save(TARGET / "sample.ods")


def _odp() -> None:
    from odfdo import Document, DrawPage, DrawTextBox, Frame, Header, Paragraph

    document = Document("presentation")
    pages = document.body.get_draw_pages()
    first = pages[0]
    frame = Frame("title", size=("20cm", "2cm"), position=("2cm", "2cm"))
    first.append(frame)
    box = DrawTextBox()
    frame.append(box)
    box.append(Header(level=1, text="Office sample"))
    box.append(Paragraph("Native ingestion keeps structure."))
    second = DrawPage(name="results")
    document.body.append(second)
    frame = Frame("results", size=("20cm", "4cm"), position=("2cm", "2cm"))
    second.append(frame)
    box = DrawTextBox()
    frame.append(box)
    box.append(Header(level=1, text="Results"))
    box.append(Paragraph("Gross margin improved."))
    _set_title(document, "Office sample")
    document.save(TARGET / "sample.odp")


def _set_title(document, title: str) -> None:
    """Set the document title through whichever accessor odfdo provides."""
    meta = document.meta
    if hasattr(meta, "set_title"):
        meta.set_title(title)
    else:  # pragma: no cover - odfdo keeps one accessor across versions
        meta.title = title


def main() -> None:
    TARGET.mkdir(parents=True, exist_ok=True)
    for builder in (_docx, _xlsx, _pptx, _odt, _ods, _odp):
        builder()
        print(f"wrote {builder.__name__.strip('_')}")


if __name__ == "__main__":
    main()
