"""The tray of an invented kitchenware factory: some papers are in the books, some wait on the desk."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import select

from . import tray
from .auth import hash_password
from .db import Database, Document, PageRow, User
from .reader import Reader

PASSWORD = "paper-demo"
SHARED = ("clerk@demo.test", "viewer@demo.test")
FOLDER = Path(__file__).with_name("papers")
TRY = ["try-harju-invoice.jpg", "try-kuusi-delivery-note.pdf", "try-padma-bill.jpg"]
WAITING = ("padma-bill-7731", "kuusi-invoice-88140")
# Somebody added a due date that is not on the paper.
CORRECTED = {"karnaphuli-invoice-5521": ("due", "2027-01-02")}


def fill(db: Database, reader: Reader) -> None:
    """The words were read from the pictures when the demo was made, so that it starts at once."""
    from datetime import date

    with db.session() as s:
        if s.scalar(select(User)):
            return
        s.add_all(
            [
                User(email=SHARED[0], name="Tania Noor", role="clerk", password=hash_password(PASSWORD)),
                User(email=SHARED[1], name="Kamal Uddin", role="viewer", password=hash_password(PASSWORD)),
            ]
        )
        import hashlib

        papers = json.loads((FOLDER / "words.json").read_text())
        now = datetime.now(UTC)
        order = sorted(papers, key=lambda n: n.startswith(WAITING))
        for i, name in enumerate(order):
            stem = name.rsplit(".", 1)[0]
            page, content = papers[name], (FOLDER / name).read_bytes()
            at = (
                now - timedelta(days=2 * (len(order) - i - len(WAITING)), hours=3)
                if stem not in WAITING
                else now - timedelta(minutes=50 - 4 * i)
            )
            row = Document(
                name=name,
                mark=hashlib.sha256(content).hexdigest(),
                state="check",
                added_at=at,
                added_by="Tania Noor",
                rows=[],
                said={},
                file=content,
            )
            s.add(row)
            s.flush()
            picture = (FOLDER / f"{stem}.webp").read_bytes()
            s.add(PageRow(document_id=row.id, number=0, width=page["width"], height=page["height"], words=page["words"], picture=picture))
            s.flush()
            tray.fill(s, row, reader.read(tray.words_of(s, row.id), *tray.known(s)))
            if stem in CORRECTED:
                setattr(row, CORRECTED[stem][0], date.fromisoformat(CORRECTED[stem][1]))
            if stem not in WAITING:
                tray.approve(s, row, "Tania Noor")
                row.approved_at = at + timedelta(hours=1)
            s.flush()
