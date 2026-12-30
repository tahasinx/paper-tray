"""Draws the papers of the invented kitchenware factory in the demo: `python -m paper_tray.samples`."""

import io
import json
from datetime import date
from pathlib import Path

import numpy as np

from .drawing import draw, scan, snap
from .pages import open_file
from .sheets import H, Sheet, W, make
from .tray import packed

FOLDER = Path(__file__).with_name("papers")
BUYER = "Nodi Kitchenware Ltd."
PADMA, KUUSI, KARNAPHULI, HARJU = "Padma Packaging Ltd.", "Kuusi Metals Oy", "Karnaphuli Polymers Limited", "Harju Fasteners AS"


def _rows(*rows: tuple[str, float, float]) -> list[dict]:
    return [{"text": t, "quantity": float(q), "price": p} for t, q, p in rows]


BOX, TAPE, FILM = "Corrugated box 40x30x20 cm", "Adhesive tape 48 mm", "Stretch film 23 micron"
STEEL, ALU = "Steel sheet 1.2 mm 1250x2500", "Aluminium disc 240 mm"
KNOB, GRIP = "Heatproof knob black 38 mm", "Pan handle grip 165 mm"
SCREW, RIVET = "Pan head screw M4x12", "Blind rivet 4x10"

# file, how it came in, seed of its layout, kind, supplier, number, order, day, currency, style, rows
PAPERS: list[tuple] = [
    (
        "padma-challan-2150",
        "scan",
        3,
        "note",
        PADMA,
        "CH-2150",
        "PO-1021",
        date(2026, 11, 9),
        "BDT",
        "comma",
        _rows((BOX, 400, 0), (TAPE, 36, 0)),
    ),
    (
        "padma-bill-7602",
        "scan",
        21,
        "invoice",
        PADMA,
        "BL-7602",
        "PO-1021",
        date(2026, 11, 12),
        "BDT",
        "comma",
        _rows((BOX, 400, 38.5), (TAPE, 36, 62)),
    ),
    (
        "kuusi-dn-4410",
        "clean",
        8,
        "note",
        KUUSI,
        "DN-4410",
        "PO-1038",
        date(2026, 11, 24),
        "EUR",
        "dot",
        _rows((STEEL, 60, 0), (ALU, 1500, 0)),
    ),
    (
        "kuusi-invoice-88012",
        "pdf",
        13,
        "invoice",
        KUUSI,
        "INV-88012",
        "PO-1038",
        date(2026, 11, 26),
        "EUR",
        "dot",
        _rows((STEEL, 60, 41.9), (ALU, 1500, 1.18)),
    ),
    (
        "karnaphuli-invoice-5521",
        "photo",
        34,
        "invoice",
        KARNAPHULI,
        "2026/5521",
        "PO-1040",
        date(2026, 12, 3),
        "BDT",
        "indian",
        _rows((KNOB, 6000, 9.75), (GRIP, 3000, 31.2)),
    ),
    (
        "harju-packing-9107",
        "scan",
        5,
        "note",
        HARJU,
        "9107",
        "PO-1044",
        date(2026, 12, 14),
        "EUR",
        "comma",
        _rows((SCREW, 20000, 0), (RIVET, 8000, 0)),
    ),
    (
        "padma-challan-2214",
        "photo",
        16,
        "note",
        PADMA,
        "CH-2214",
        "PO-1042",
        date(2026, 12, 17),
        "BDT",
        "comma",
        _rows((BOX, 500, 0), (TAPE, 40, 0), (FILM, 12, 0)),
    ),
    (
        "padma-bill-7731",
        "photo",
        57,
        "invoice",
        PADMA,
        "BL-7731",
        "PO-1042",
        date(2026, 12, 20),
        "BDT",
        "comma",
        _rows((BOX, 500, 42.0), (TAPE, 48, 62), (FILM, 12, 415)),
    ),
    (
        "kuusi-invoice-88140",
        "scan",
        45,
        "invoice",
        KUUSI,
        "INV-88140",
        "PO-1047",
        date(2026, 12, 21),
        "EUR",
        "dot",
        _rows((STEEL, 80, 41.9)),
    ),
    (
        "karnaphuli-challan-318",
        "photo",
        70,
        "note",
        KARNAPHULI,
        "DC-318",
        "PO-1040",
        date(2026, 12, 5),
        "BDT",
        "comma",
        _rows((KNOB, 6000, 0), (GRIP, 2960, 0)),
    ),
    # These are not in the tray. A visitor can drop them in.
    (
        "try-harju-invoice",
        "photo",
        81,
        "invoice",
        HARJU,
        "A40917",
        "PO-1044",
        date(2026, 12, 18),
        "EUR",
        "comma",
        _rows((SCREW, 20000, 0.02), (RIVET, 8000, 0.05)),
    ),
    ("try-kuusi-delivery-note", "pdf", 90, "note", KUUSI, "DN-4533", "PO-1047", date(2026, 12, 22), "EUR", "dot", _rows((STEEL, 80, 0))),
    (
        "try-padma-bill",
        "scan",
        101,
        "invoice",
        PADMA,
        "BL-7790",
        "PO-1051",
        date(2026, 12, 28),
        "BDT",
        "comma",
        _rows((BOX, 300, 42.0), (FILM, 20, 415)),
    ),
]


def as_pdf(sheet: Sheet) -> bytes:
    """A PDF as a bookkeeping program makes it: letters, not a picture."""
    lines = []
    for x1, y1, x2, y2 in sheet.rules:
        lines.append(f"0.6 w {x1:.1f} {H - y1:.1f} m {x2:.1f} {H - y2:.1f} l S")
    from PIL import ImageFont

    from .drawing import _font

    for i in sheet.items:
        font = _font(1, i.bold, i.size * 10)
        wide = font.getlength(i.text) / 10 if isinstance(font, ImageFont.FreeTypeFont) else len(i.text) * i.size * 0.5
        x = i.x - wide if i.right else i.x
        text = i.text.encode("cp1252", "replace").replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)").decode("cp1252")
        lines.append(f"BT /F{2 if i.bold else 1} {i.size:.1f} Tf {x:.1f} {H - i.y - i.size * 0.92:.1f} Td ({text}) Tj ET")
    content = "\n".join(lines).encode("cp1252")
    parts = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {W:.0f} {H:.0f}] /Contents 4 0 R /Resources << /Font << /F1 5 0 R /F2 6 0 R >> >> >>".encode(),
        b"<< /Length " + str(len(content)).encode() + b" >>\nstream\n" + content + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>",
    ]
    out, places = io.BytesIO(b"%PDF-1.4\n"), []
    out.seek(0, 2)
    for number, part in enumerate(parts, 1):
        places.append(out.tell())
        out.write(f"{number} 0 obj\n".encode() + part + b"\nendobj\n")
    table = out.tell()
    out.write(f"xref\n0 {len(parts) + 1}\n0000000000 65535 f \n".encode() + b"".join(f"{p:010d} 00000 n \n".encode() for p in places))
    out.write(f"trailer << /Size {len(parts) + 1} /Root 1 0 R >>\nstartxref\n{table}\n%%EOF\n".encode())
    return out.getvalue()


def paper(entry: tuple) -> tuple[Sheet, str, bytes]:
    _, how, seed, kind, company, number, po, day, currency, style, rows = entry
    rng = np.random.default_rng(seed)
    sheet = make(rng, kind=kind, company=company, buyer=BUYER, number=number, po=po, day=day, currency=currency, style=style, rows=rows)
    if how == "pdf":
        return sheet, "pdf", as_pdf(sheet)
    picture = draw(sheet, 170)
    if how != "clean":
        picture = (scan if how == "scan" else snap)(rng, picture)
    out = io.BytesIO()
    picture.save(out, "JPEG", quality=70)
    return sheet, "jpg", out.getvalue()


def build() -> None:
    FOLDER.mkdir(exist_ok=True)
    for old in FOLDER.iterdir():
        old.unlink()
    read = {}
    for entry in PAPERS:
        _, end, content = paper(entry)
        name = f"{entry[0]}.{end}"
        (FOLDER / name).write_bytes(content)
        if entry[0].startswith("try-"):
            continue
        page = open_file(content)[0]
        shown = page.picture.copy()
        shown.thumbnail((1300, 1900))
        shown.save(FOLDER / f"{entry[0]}.webp", quality=68, method=6)
        read[name] = {"width": shown.width, "height": shown.height, "words": packed(page.words)}
    (FOLDER / "words.json").write_text(json.dumps(read, separators=(",", ":"), ensure_ascii=False))


if __name__ == "__main__":
    build()
