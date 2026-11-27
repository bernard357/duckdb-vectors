"""Write the small PDF of ``fixtures/tagged-pdf/``: three pages with a text layer."""

from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject


def add(w, lines):
    page = w.add_blank_page(width=612, height=792)
    font = DictionaryObject()
    font[NameObject("/Type")] = NameObject("/Font")
    font[NameObject("/Subtype")] = NameObject("/Type1")
    font[NameObject("/BaseFont")] = NameObject("/Helvetica")
    res = DictionaryObject()
    fonts = DictionaryObject()
    fonts[NameObject("/F1")] = w._add_object(font)
    res[NameObject("/Font")] = fonts
    page[NameObject("/Resources")] = res
    body = (
        "BT /F1 12 Tf 72 700 Td 16 TL "
        + " ".join(f"({line}) Tj T*" for line in lines)
        + " ET"
    )
    st = DecodedStreamObject()
    st.set_data(body.encode("latin-1"))
    page[NameObject("/Contents")] = w._add_object(st)


w = PdfWriter()
add(
    w,
    [
        "Beacon Annual Report 2024",
        "Beacon Systems reports its results for the fiscal year 2024.",
        "This report covers revenue, support plans and the retention of customer data.",
    ],
)
add(
    w,
    [
        "Revenue grew twelve percent in 2024 to a record level.",
        "Most of the growth came from the Cedar deployment product and its renewals.",
    ],
)
add(
    w,
    [
        "Support plans: the premium plan includes a four hour response time.",
        "Customer data is kept for thirty days after a contract ends.",
    ],
)
w.add_metadata({"/Title": "Beacon Annual Report 2024", "/Author": "Beacon Systems"})
with open("fixtures/tagged-pdf/annual-report.pdf", "wb") as h:
    w.write(h)
