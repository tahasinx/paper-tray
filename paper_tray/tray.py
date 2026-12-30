"""What happens to a sheet between the letterbox and the books."""

import base64
import binascii
import hashlib
import io
import logging
from collections import defaultdict
from collections.abc import Iterable
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from threading import Event, Thread

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import pages
from .db import Database, Document, PageRow, Supplier
from .errors import RuleError, missing
from .reader import FIELDS, Reader, Reading, plain, same
from .words import Word

log = logging.getLogger("paper_tray")
SURE = 0.85
LARGEST = 12 * 1024 * 1024
VALUES = ("number", "date", "due", "po", "currency", "net", "tax", "total")


def take_in(s: Session, name: str, data: str, by: str) -> Document:
    try:
        content = base64.b64decode(data, validate=True)
    except binascii.Error as e:
        raise RuleError("file.broken") from e
    if not content:
        raise RuleError("file.broken")
    if len(content) > LARGEST:
        raise RuleError("file.large", LARGEST // 1024 // 1024)
    if not (
        content[:5] == b"%PDF-"
        or content[:3] == b"\xff\xd8\xff"
        or content[:8] == b"\x89PNG\r\n\x1a\n"
        or content[:4] in (b"RIFF", b"II*\0", b"MM\0*")
    ):
        raise RuleError("file.type")
    mark = hashlib.sha256(content).hexdigest()
    if s.scalar(select(Document.id).where(Document.mark == mark)):
        raise RuleError("file.again", name[:80])
    row = Document(
        name=name.strip()[:200] or "?", mark=mark, state="waiting", added_at=datetime.now(UTC), added_by=by, rows=[], said={}, file=content
    )
    s.add(row)
    s.flush()
    return row


def known(s: Session) -> tuple[list[str], dict[str, dict]]:
    rows = s.scalars(select(Supplier)).all()
    return [r.name for r in rows], {r.name: r.hints for r in rows}


def _money(value: object) -> Decimal | None:
    return None if value is None else Decimal(str(value)).quantize(Decimal("0.01"))


def fill(s: Session, row: Document, read: Reading) -> None:
    f = {k: v.value for k, v in read.fields.items()}
    row.kind, row.rows, row.state, row.problem = read.kind, read.rows, "check", None
    row.supplier_name = str(f["supplier"]) if f["supplier"] else None
    row.supplier_id = s.scalar(select(Supplier.id).where(Supplier.name == row.supplier_name)) if row.supplier_name else None
    row.number, row.po, row.currency = (str(f[k]) if f.get(k) else None for k in ("number", "po", "currency"))
    row.day, row.due = (date.fromisoformat(str(f[k])) if f[k] else None for k in ("date", "due"))
    row.net, row.tax, row.total = (_money(f[k]) for k in ("net", "tax", "total"))
    row.said = {
        "kind": read.kind,
        "rows": len(read.rows),
        "fields": {k: {"value": v.value, "sure": v.sure, "box": v.box, "page": v.page, "label": v.label} for k, v in read.fields.items()},
    }


def words_of(s: Session, document: int) -> list[Word]:
    return [
        Word(text, x, y, w, h, page.number, sure)
        for page in s.scalars(select(PageRow).where(PageRow.document_id == document).order_by(PageRow.number))
        for text, x, y, w, h, sure in page.words
    ]


def packed(words: Iterable[Word]) -> list[list]:
    return [[w.text, *(round(v, 4) for v in (w.x, w.y, w.w, w.h)), round(w.sure, 2)] for w in words]


class Desk:
    """Reads one sheet after the other in the background. What was being read when the power failed is read again."""

    def __init__(self, db: Database, reader: Reader) -> None:
        self._db, self._reader, self._bell, self._stop = db, reader, Event(), False

    def start(self) -> None:
        with self._db.session() as s:
            for row in s.scalars(select(Document).where(Document.state == "reading")):
                row.state = "waiting"
        Thread(target=self._run, name="reading-desk", daemon=True).start()

    def stop(self) -> None:
        self._stop = True
        self._bell.set()

    def ring(self) -> None:
        self._bell.set()

    def _run(self) -> None:
        while not self._stop:
            self._bell.clear()
            try:
                if self.round():
                    continue
            except Exception:
                log.exception("The reading desk stumbled. It goes on.")
            self._bell.wait(5)

    def round(self) -> bool:
        with self._db.session() as s:
            row = s.scalar(
                select(Document).where(Document.state == "waiting").order_by(Document.id).limit(1).with_for_update(skip_locked=True)
            )
            if row is None:
                return False
            row.state = "reading"
            number, content = row.id, row.file
        problem, sheets = None, []
        try:
            sheets = pages.open_file(content)
        except RuleError as e:
            problem = e.code
        except Exception:
            log.exception("Reading document %s failed", number)
            problem = "file.broken"
        with self._db.session() as s:
            row = s.get(Document, number)
            if row is None:
                return True  # Deleted while it was being read.
            if problem:
                row.state, row.problem = "failed", problem
                return True
            for i, sheet in enumerate(sheets):
                s.add(page_row(number, i, sheet))
            fill(s, row, self._reader.read([w for sheet in sheets for w in sheet.words], *known(s)))
        return True


def page_row(document: int, number: int, sheet: pages.Page) -> PageRow:
    shown = sheet.picture.copy()
    shown.thumbnail((1500, 2200))
    packed_picture = io.BytesIO()
    shown.save(packed_picture, "WEBP", quality=72, method=4)
    return PageRow(
        document_id=document,
        number=number,
        width=shown.width,
        height=shown.height,
        words=packed(sheet.words),
        picture=packed_picture.getvalue(),
    )


def worries(s: Session, d: Document) -> list[dict]:
    """What a careful bookkeeper would notice. None of it stops anybody, except a sheet that is there twice."""
    found: list[dict] = []

    def say(code: str, *values: object) -> None:
        found.append({"code": code, "values": [str(v) for v in values]})

    if d.kind == "invoice":
        if d.net is not None and d.tax is not None and d.total is not None and abs(d.net + d.tax - d.total) > Decimal("0.02"):
            say("sums", d.net + d.tax, d.total)
        amounts = [r.get("amount") for r in d.rows]
        target = d.net if d.net is not None else d.total
        if amounts and target is not None:
            together = _money(sum(a or 0 for a in amounts))
            assert together is not None
            if abs(together - target) > Decimal("0.02"):
                say("rows", together, target)
        for r in d.rows:
            if None not in (r.get("quantity"), r.get("price"), r.get("amount")) and abs(r["quantity"] * r["price"] - r["amount"]) > max(
                0.011, 0.006 * r["quantity"]
            ):
                say("row", r["text"])
        found += _price_jumps(s, d)
    if d.day and d.day > date.today() + timedelta(days=1):
        say("future", d.day)
    if d.day and d.due and d.due < d.day:
        say("due", d.due)
    if (other := twin(s, d)) is not None:
        found.append({"code": "twin", "values": [d.number], "document": other.id})
    if d.po:
        state = compare(s, d.po, d)
        if state and state["state"] == "different":
            say("order", d.po)
    return found


def twin(s: Session, d: Document) -> Document | None:
    if not d.number or not d.supplier_name:
        return None
    rule = Document.supplier_id == d.supplier_id if d.supplier_id else Document.supplier_name == d.supplier_name
    return s.scalar(
        select(Document)
        .where(rule, Document.kind == d.kind, Document.number == d.number, Document.id != d.id, Document.state.in_(("check", "done")))
        .limit(1)
    )


def _price_jumps(s: Session, d: Document) -> list[dict]:
    if not d.supplier_id:
        return []
    before = s.scalar(
        select(Document)
        .where(
            Document.supplier_id == d.supplier_id,
            Document.kind == "invoice",
            Document.state == "done",
            Document.id != d.id,
            Document.currency == d.currency,
        )
        .where(Document.day <= (d.day or date.today()))
        .order_by(Document.day.desc(), Document.id.desc())
        .limit(1)
    )
    result = []
    for r in d.rows:
        old = next((o for o in (before.rows if before else []) if alike(o["text"], r["text"])), None)
        if old and old.get("price") and r.get("price") and r["price"] > old["price"] * 1.05:
            result.append({"code": "price", "values": [r["text"], str(old["price"]), str(r["price"])]})
    return result


def alike(a: str, b: str) -> bool:
    """The words have to fit, and the numbers too: an M8 bolt is not an M10 bolt."""
    digits = [[c for c in t if c.isdigit()] for t in (a, b)]
    return digits[0] == digits[1] and (same(a, b) > 0.85 or plain(a) == plain(b))


def compare(s: Session, po: str, extra: Document | None = None) -> dict | None:
    """What was delivered for an order against what was billed for it, article by article."""
    papers = list(s.scalars(select(Document).where(Document.po == po, Document.state == "done")))
    if extra is not None and all(p.id != extra.id for p in papers):
        papers.append(extra)
    papers = [p for p in papers if p.kind in ("invoice", "note")]
    if extra is not None and extra.supplier_name:
        papers = [p for p in papers if p.supplier_name == extra.supplier_name]
    if not papers:
        return None
    lines: list[dict] = []
    for p in papers:
        for r in p.rows:
            line = next((x for x in lines if alike(x["text"], r["text"])), None)
            if line is None:
                lines.append(line := {"text": r["text"], "billed": 0.0, "delivered": 0.0})
            line["billed" if p.kind == "invoice" else "delivered"] += r.get("quantity") or 0
    kinds = {p.kind for p in papers}
    if kinds == {"invoice"}:
        state = "noNote"
    elif kinds == {"note"}:
        state = "noInvoice"
    else:
        state = "same" if all(abs(x["billed"] - x["delivered"]) < 0.001 for x in lines) else "different"
    return {
        "po": po,
        "supplier": papers[0].supplier_name,
        "state": state,
        "lines": lines,
        "papers": [{"id": p.id, "kind": p.kind, "number": p.number, "day": p.day} for p in papers],
        "day": max((p.day for p in papers if p.day), default=None),
    }


def orders(s: Session) -> list[dict]:
    pairs = s.execute(
        select(Document.po, Document.supplier_name).where(Document.state == "done", Document.po.is_not(None)).distinct()
    ).all()
    result = []
    for po, name in pairs:
        first = s.scalar(select(Document).where(Document.po == po, Document.supplier_name == name, Document.state == "done").limit(1))
        assert first is not None and po is not None
        if (state := compare(s, po, first)) is not None:
            result.append(state)
    rank = {"different": 0, "noNote": 1, "noInvoice": 2, "same": 3}
    return sorted(result, key=lambda o: (rank[o["state"]], -(o["day"] or date.min).toordinal()))


def value_of(d: Document, name: str) -> object:
    if name == "supplier":
        return d.supplier_name
    value = getattr(d, "day" if name == "date" else name)
    return value.isoformat() if isinstance(value, date) else float(value) if isinstance(value, Decimal) else value


def approve(s: Session, d: Document, by: str) -> None:
    if d.state == "done":
        raise RuleError("document.done")
    if d.state != "check":
        raise RuleError("document.notYet")
    if d.kind == "other":
        raise RuleError("document.kind")
    for name in ("supplier", "number", "date") + (("total", "currency") if d.kind == "invoice" else ()):
        if value_of(d, name) is None:
            raise RuleError(f"need.{name}")
    if not d.rows and d.kind == "note":
        raise RuleError("need.rows")
    supplier = s.scalar(select(Supplier).where(func.lower(Supplier.name) == str(d.supplier_name).lower()))
    if supplier is None:
        supplier = Supplier(name=str(d.supplier_name), hints={})
        s.add(supplier)
        s.flush()
    d.supplier_id, d.supplier_name = supplier.id, supplier.name
    if (other := twin(s, d)) is not None and other.state == "done":
        raise RuleError("document.twin", d.number)
    fields = d.said.get("fields", {})
    d.changed = [n for n in (*FIELDS, "currency") if n in fields and fields[n]["value"] != value_of(d, n)]
    learn(s, d, supplier)
    d.state, d.approved_at, d.approved_by = "done", datetime.now(UTC), by


def learn(s: Session, d: Document, supplier: Supplier) -> None:
    """Remembers beside which label the right value stood, wherever the reader was wrong or in doubt."""
    from .reader import candidates

    fields = d.said.get("fields", {})
    doubtful = [
        n
        for n in FIELDS
        if n != "supplier" and n in fields and value_of(d, n) is not None and (n in (d.changed or []) or fields[n]["sure"] < SURE)
    ]
    if not doubtful:
        return
    hints = dict(supplier.hints)
    found = candidates(words_of(s, d.id))
    for name in doubtful:
        for c in found:
            label = " ".join((c.left if c.left and c.gap < 0.45 else c.above).split()[-3:])
            if c.value == value_of(d, name) and len(plain(label)) >= 2:
                hints[name] = label
                break
    supplier.hints = hints


def track_record(s: Session) -> dict:
    """How the reader did on the sheets that people have approved here."""
    rows = s.execute(
        select(Document.said, Document.changed, Document.approved_at).where(Document.state == "done").order_by(Document.approved_at)
    ).all()
    fields: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    sure = wrong = untouched = 0
    for said, changed, _ in rows:
        untouched += not changed
        for name, found in said.get("fields", {}).items():
            if name not in FIELDS or (found["value"] is None and name not in (changed or [])):
                continue
            ok = name not in (changed or [])
            fields[name][0] += ok
            fields[name][1] += 1
            if found["value"] is not None and found["sure"] >= SURE:
                sure += 1
                wrong += not ok
    return {
        "documents": len(rows),
        "untouched": untouched,
        "sure": sure,
        "sureWrong": wrong,
        "fields": {n: {"right": a, "all": b} for n, (a, b) in fields.items()},
        "learned": sum(len(h) for h in s.scalars(select(Supplier.hints))),
    }


def find(s: Session, number: int) -> Document:
    if (row := s.get(Document, number)) is None:
        raise missing("document")
    return row
