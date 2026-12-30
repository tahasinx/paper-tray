"""The reader on bare words, and once the whole way from a picture. The big test is `python -m paper_tray.evaluate`."""

import io
from collections import Counter

import numpy as np
import pytest

from paper_tray import pages
from paper_tray.drawing import draw, scan, snap
from paper_tray.errors import RuleError
from paper_tray.evaluate import SURE, right
from paper_tray.reader import FIELDS, Reader
from paper_tray.samples import as_pdf
from paper_tray.sheets import make
from paper_tray.training import as_words
from paper_tray.words import Word


def test_labels_and_names_it_has_never_seen(reader: Reader):
    rng = np.random.default_rng(321)
    hits, sure, wrong = Counter[str](), 0, 0
    for _ in range(150):
        sheet = make(rng, test=True)
        read = reader.read(as_words(rng, sheet))
        for name in FIELDS:
            found = read.fields[name]
            ok = right(name, found.value, sheet.truth[name])
            hits[name] += ok
            if found.value is not None and found.sure >= SURE:
                sure, wrong = sure + 1, wrong + (not ok)
    assert min(hits.values()) >= 140, hits
    assert wrong / sure < 0.01


def test_the_sums_decide_what_the_total_is(reader: Reader):
    def line(y: float, label: str, value: str) -> list[Word]:
        return [Word(t, 0.6 + 0.05 * i, y, 0.045, 0.012) for i, t in enumerate(label.split())] + [Word(value, 0.85, y, 0.08, 0.012)]

    words = [
        Word("INVOICE", 0.1, 0.05, 0.2, 0.025),
        *line(0.7, "Subtotal", "200.00"),
        *line(0.72, "VAT 15%", "30.00"),
        *line(0.74, "Kindly remit", "230.00"),
    ]
    fields = reader.read(words).fields
    assert (fields["net"].value, fields["tax"].value, fields["total"].value) == (200, 30, 230)
    words[-1].text = "290.00"
    assert reader.read(words).fields["total"].sure < SURE


def test_people_teach_it_a_label(reader: Reader):
    words = [
        Word("INVOICE", 0.1, 0.05, 0.2, 0.025),
        *(Word(t, 0.1 + 0.08 * i, 0.2, 0.07, 0.012) for i, t in enumerate(["Voucher", "mark:", "Q77120"])),
    ]
    words += [Word(t, 0.1 + 0.08 * i, 0.1, 0.07, 0.02) for i, t in enumerate(["Padma", "Paper", "Ltd."])]
    before = reader.read(words, ["Padma Paper Ltd."]).fields["number"]
    after = reader.read(words, ["Padma Paper Ltd."], {"Padma Paper Ltd.": {"number": "Voucher mark"}}).fields["number"]
    assert after.value == "Q77120"
    assert after.sure > max(before.sure, SURE)


def test_nothing_in_nothing_out(reader: Reader):
    assert all(f.value is None for f in reader.read([]).fields.values())
    assert reader.read([Word("Dear", 0.1, 0.1, 0.05, 0.01), Word("friend", 0.2, 0.1, 0.05, 0.01)]).kind == "other"


@pytest.mark.parametrize("spoil", [None, scan, snap])
def test_from_a_picture_to_fields(reader: Reader, spoil):
    rng = np.random.default_rng(8)
    rows = [
        {"text": "Hex bolt M8x40 zinc", "quantity": 120.0, "price": 3.5},
        {"text": "Safety gloves size 10", "quantity": 15.0, "price": 22.0},
    ]
    sheet = make(rng, kind="invoice", company="Teesta Tools Ltd.", number="INV-3307", po="PO-552", style="comma", currency="BDT", rows=rows)
    picture = draw(sheet, 180)
    file = io.BytesIO()
    (spoil(rng, picture) if spoil else picture).save(file, "PNG")
    page = pages.open_file(file.getvalue())
    read = reader.read(page[0].words)
    assert read.kind == "invoice"
    assert {n: f.value for n, f in read.fields.items()} == sheet.truth
    assert [(r["text"], r["quantity"], r["amount"]) for r in read.rows] == [(r["text"], r["quantity"], r["amount"]) for r in sheet.rows]


def test_a_photo_on_its_side(reader: Reader):
    rng = np.random.default_rng(12)
    sheet = make(rng, kind="invoice")
    page = pages.photo(draw(sheet, 180).rotate(90, expand=True))
    assert reader.read(page.words).fields["total"].value == sheet.truth["total"]


def test_a_pdf_is_read_without_guessing(reader: Reader):
    sheet = make(np.random.default_rng(13), kind="invoice", number="INV-1/26", po="PO-9", currency="EUR", style="dot")
    page = pages.open_file(as_pdf(sheet))[0]
    assert {w.sure for w in page.words} == {1.0}
    assert reader.read(page.words).fields["number"].value == "INV-1/26"


@pytest.mark.parametrize(
    ("content", "code"),
    [(b"%PDF-1.4 nonsense", "file.broken"), (b"GIF89a", "file.broken"), (b"\xff\xd8\xff\xe0 no picture", "file.broken")],
)
def test_broken_files(content, code):
    with pytest.raises(RuleError) as e:
        pages.open_file(content)
    assert e.value.code == code
