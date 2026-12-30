import csv
import io
import json
import logging
import os
import re
from collections.abc import Iterator
from contextlib import asynccontextmanager
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Cookie, Depends, FastAPI, Header, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import auth, demo, tray
from .db import ApiKey, Database, Document, PageRow, Supplier, User, default_url
from .errors import RuleError, missing
from .reader import Reader

log = logging.getLogger("paper_tray")
Day = date  # a field called date would hide the type
REPORT = Path(__file__).with_name("report.json")
WEB = Path(os.environ.get("WEB_FOLDER") or Path(__file__).parent.parent / "web" / "dist")
# Base64 makes a file a third longer.
LARGEST = tray.LARGEST * 4 // 3 + 10_000
CONTENT_POLICY = (
    "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; "
    "frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
)


class Shape(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, from_attributes=True)


class LoginIn(Shape):
    email: str = Field(max_length=200)
    password: str = Field(max_length=200)


class PasswordIn(Shape):
    current: str = Field(max_length=200)
    next: str = Field(max_length=200)


class Me(Shape):
    id: int
    name: str
    email: str
    role: str


class FileIn(Shape):
    """A photo, a scan or a PDF, with its content in Base64."""

    name: str = Field(max_length=300)
    data: str


class RowIn(Shape):
    text: str = Field("", max_length=300)
    quantity: float | None = Field(None, ge=-1e9, le=1e9)
    price: float | None = Field(None, ge=-1e9, le=1e9)
    amount: float | None = Field(None, ge=-1e12, le=1e12)


class DocumentIn(Shape):
    kind: Literal["invoice", "note", "other"]
    supplier: str | None = Field(None, max_length=200)
    number: str | None = Field(None, max_length=60)
    po: str | None = Field(None, max_length=60)
    date: Day | None = None
    due: Day | None = None
    currency: str | None = Field(None, pattern="^[A-Z]{3}$")
    net: Decimal | None = Field(None, ge=-(10**12), le=10**12, decimal_places=2)
    tax: Decimal | None = Field(None, ge=-(10**12), le=10**12, decimal_places=2)
    total: Decimal | None = Field(None, ge=-(10**12), le=10**12, decimal_places=2)
    rows: list[RowIn] = Field([], max_length=300)


class DocumentRow(Shape):
    id: int
    name: str
    state: str
    problem: str | None
    kind: str
    supplier: str | None
    number: str | None
    day: date | None
    total: float | None
    currency: str | None
    added_at: datetime
    added_by: str
    approved_by: str | None
    look: int  # how many answers the reader is not sure about


class PageOut(Shape):
    number: int
    width: int
    height: int
    words: list


class DocumentOut(Shape):
    row: DocumentRow
    fields: dict
    said: dict
    rows: list
    worries: list[dict]
    pages: list[PageOut]
    changed: list | None
    approved_at: datetime | None


class UserIn(Shape):
    email: str = Field(max_length=200)
    name: str = Field(max_length=100)
    role: Literal["clerk", "viewer"]
    password: str = Field("", max_length=200)
    active: bool = True


class NameIn(Shape):
    name: str


class UserOut(Shape):
    id: int
    email: str
    name: str
    role: str
    active: bool


class KeyOut(Shape):
    id: int
    name: str
    start: str
    made_at: datetime
    used_at: datetime | None
    revoked: bool


def text(value: str, most: int, code: str) -> str:
    value = value.strip()
    if not 0 < len(value) <= most:
        raise RuleError(code, most)
    return value


def create_app(database_url: str | None = None, *, with_demo: bool | None = None, strict: int = 20, work: bool = True) -> FastAPI:
    db = Database(database_url or default_url())
    is_demo = with_demo if with_demo is not None else os.environ.get("DEMO", "true").lower() == "true"
    reader = Reader()
    desk = tray.Desk(db, reader)
    tries = auth.Limit(strict)

    @asynccontextmanager
    async def life(_: FastAPI):  # type: ignore[no-untyped-def]
        db.migrate()
        if is_demo:
            demo.fill(db, reader)
        else:
            _first_user(db)
        if work:
            desk.start()
        yield
        desk.stop()
        db.engine.dispose()

    app = FastAPI(title="Paper Tray", version="1.0.0", lifespan=life, docs_url="/api/docs", openapi_url="/api/openapi.json", redoc_url=None)
    app.state.db, app.state.desk = db, desk

    def session() -> Iterator[Session]:
        with db.session() as s:
            yield s

    Db = Annotated[Session, Depends(session, scope="function")]

    def signed_in(s: Db, paper_tray: Annotated[str | None, Cookie()] = None) -> User:
        user = auth.who(s, paper_tray)
        if user is None:
            raise RuleError("signedOut", status=401)
        return user

    def clerk(user: Annotated[User, Depends(signed_in)]) -> User:
        if user.role != "clerk":
            raise RuleError("forbidden", status=403)
        return user

    Someone, Clerk = Annotated[User, Depends(signed_in)], Annotated[User, Depends(clerk)]

    def cookie(response: Response, request: Request, token: str) -> None:
        response.set_cookie(
            auth.COOKIE, token, max_age=int(auth.LASTS.total_seconds()), httponly=True, samesite="lax", secure=request.url.scheme == "https"
        )

    api = APIRouter(prefix="/api")

    @api.get("/status")
    def status() -> dict:
        return {"demo": is_demo}

    @api.post("/auth/login")
    def login(body: LoginIn, s: Db, request: Request, response: Response) -> Me:
        tries.check(request.client.host if request.client else "")
        user, token = auth.sign_in(s, body.email, body.password)
        cookie(response, request, token)
        return Me.model_validate(user)

    @api.post("/auth/logout", status_code=204)
    def logout(s: Db, response: Response, paper_tray: Annotated[str | None, Cookie()] = None) -> None:
        auth.sign_out(s, token=paper_tray)
        response.delete_cookie(auth.COOKIE)

    @api.get("/auth/me")
    def me(s: Db, paper_tray: Annotated[str | None, Cookie()] = None) -> Me | None:
        user = auth.who(s, paper_tray)
        return Me.model_validate(user) if user else None

    @api.post("/auth/password", status_code=204)
    def password(body: PasswordIn, user: Someone, s: Db, request: Request, response: Response) -> None:
        tries.check(request.client.host if request.client else "")
        if is_demo and user.email in demo.SHARED:
            raise RuleError("user.demo")
        if not auth.matches(body.current, user.password):
            raise RuleError("user.current")
        user.password = auth.hash_password(body.next)
        auth.sign_out(s, user=user)
        cookie(response, request, auth.open_login(s, user))

    def row_of(d: Document) -> DocumentRow:
        fields = d.said.get("fields", {})
        needed = ("supplier", "number", "date", *(("total",) if d.kind == "invoice" else ()))
        look = sum(
            1
            for n, f in fields.items()
            if n != "currency" and ((f["value"] is not None and f["sure"] < tray.SURE) or (f["value"] is None and n in needed))
        )
        return DocumentRow(
            id=d.id,
            name=d.name,
            state=d.state,
            problem=d.problem,
            kind=d.kind,
            supplier=d.supplier_name,
            number=d.number,
            day=d.day,
            total=float(d.total) if d.total is not None else None,
            currency=d.currency,
            added_at=d.added_at,
            added_by=d.added_by,
            approved_by=d.approved_by,
            look=look + sum(1 for r in d.rows if r.get("sure", 1) < 0.5) if d.state == "check" else 0,
        )

    @api.get("/documents")
    def documents(_: Someone, s: Db) -> list[DocumentRow]:
        """Everything still open, and the last 500 that are done."""
        open_ones = s.scalars(select(Document).where(Document.state != "done").order_by(Document.id.desc())).all()
        done = s.scalars(select(Document).where(Document.state == "done").order_by(Document.approved_at.desc()).limit(500)).all()
        return [row_of(d) for d in (*open_ones, *done)]

    @api.post("/documents")
    def add_document(body: FileIn, user: Clerk, s: Db) -> int:
        number = tray.take_in(s, body.name, body.data, user.name).id
        desk.ring()
        return number

    @api.get("/documents/{number}")
    def document(number: int, _: Someone, s: Db) -> DocumentOut:
        d = tray.find(s, number)
        return DocumentOut(
            row=row_of(d),
            fields={n: tray.value_of(d, n) for n in ("supplier", *tray.VALUES)},
            said=d.said,
            rows=d.rows,
            worries=tray.worries(s, d) if d.state == "check" else [],
            pages=[
                PageOut.model_validate(p) for p in s.scalars(select(PageRow).where(PageRow.document_id == d.id).order_by(PageRow.number))
            ],
            changed=d.changed,
            approved_at=d.approved_at,
        )

    @api.get("/documents/{number}/pages/{page}")
    def picture(number: int, page: int, _: Someone, s: Db) -> Response:
        found = s.scalar(select(PageRow.picture).where(PageRow.document_id == number, PageRow.number == page))
        if found is None:
            raise missing("document")
        return Response(found, media_type="image/webp", headers={"Cache-Control": "private, max-age=86400"})

    @api.get("/documents/{number}/file")
    def original(number: int, _: Someone, s: Db) -> Response:
        d = tray.find(s, number)
        ending = {b"%PDF": "pdf", b"\x89PNG": "png", b"RIFF": "webp"}.get(d.file[:4], "tif" if d.file[:2] in (b"II", b"MM") else "jpg")
        return Response(
            d.file,
            media_type="application/octet-stream",
            headers={"Content-Disposition": f'attachment; filename="document-{d.id}.{ending}"'},
        )

    def editable(s: Session, number: int) -> Document:
        d = tray.find(s, number)
        if d.state == "done":
            raise RuleError("document.done")
        if d.state != "check":
            raise RuleError("document.notYet")
        return d

    @api.put("/documents/{number}")
    def change_document(number: int, body: DocumentIn, _: Clerk, s: Db) -> list[dict]:
        d = editable(s, number)
        trimmed = {k: (getattr(body, k) or "").strip() or None for k in ("supplier", "number", "po")}
        d.kind, d.number, d.po = body.kind, trimmed["number"], trimmed["po"]
        d.supplier_name = trimmed["supplier"]
        d.supplier_id = s.scalar(select(Supplier.id).where(Supplier.name == d.supplier_name)) if d.supplier_name else None
        d.day, d.due, d.currency, d.net, d.tax, d.total = body.date, body.due, body.currency, body.net, body.tax, body.total
        d.rows = [r.model_dump() for r in body.rows if r.text.strip() or r.quantity or r.amount]
        s.flush()
        return tray.worries(s, d)

    @api.post("/documents/{number}/approve", status_code=204)
    def approve(number: int, user: Clerk, s: Db) -> None:
        tray.approve(s, tray.find(s, number), user.name)

    @api.post("/documents/{number}/reopen", status_code=204)
    def reopen(number: int, _: Clerk, s: Db) -> None:
        d = tray.find(s, number)
        if d.state != "done":
            raise RuleError("document.notDone")
        d.state, d.approved_at, d.approved_by, d.changed = "check", None, None, None

    @api.post("/documents/{number}/again", status_code=204)
    def again(number: int, _: Clerk, s: Db) -> None:
        """Reads the same words once more, with everything learned since then."""
        d = editable(s, number)
        tray.fill(s, d, reader.read(tray.words_of(s, d.id), *tray.known(s)))

    @api.delete("/documents/{number}", status_code=204)
    def delete_document(number: int, _: Clerk, s: Db) -> None:
        d = tray.find(s, number)
        if d.state == "done":
            raise RuleError("document.done")
        for p in s.scalars(select(PageRow).where(PageRow.document_id == d.id)):
            s.delete(p)
        s.delete(d)

    @api.get("/suppliers")
    def suppliers(_: Someone, s: Db) -> list[dict]:
        counts = dict(
            s.execute(
                select(Document.supplier_id, func.count(Document.id)).where(Document.state == "done").group_by(Document.supplier_id)
            ).all()
        )  # type: ignore[arg-type]
        return [
            {"id": x.id, "name": x.name, "documents": counts.get(x.id, 0), "hints": x.hints}
            for x in s.scalars(select(Supplier).order_by(Supplier.name))
        ]

    @api.delete("/suppliers/{number}/hints/{field}", status_code=204)
    def forget(number: int, field: str, _: Clerk, s: Db) -> None:
        x = s.get(Supplier, number)
        if x is None:
            raise missing("supplier")
        x.hints = {k: v for k, v in x.hints.items() if k != field}

    @api.get("/orders")
    def orders(_: Someone, s: Db) -> list[dict]:
        return tray.orders(s)

    @api.get("/export/{what}.csv")
    def export(what: Literal["papers", "rows"], _: Someone, s: Db, start: date | None = None, end: date | None = None) -> Response:
        rule = select(Document).where(Document.state == "done").order_by(Document.day, Document.id)
        if start:
            rule = rule.where(Document.day >= start)
        if end:
            rule = rule.where(Document.day <= end)
        out = io.StringIO()
        writer = csv.writer(out)
        shared = ("kind", "supplier", "number", "date", "order")
        writer.writerow(
            [*shared, "due", "currency", "net", "tax", "total", "approved by"]
            if what == "papers"
            else [*shared, "text", "quantity", "price", "amount", "currency"]
        )
        for d in s.scalars(rule):
            first = [d.kind, d.supplier_name, d.number, d.day, d.po]
            if what == "papers":
                writer.writerow(map(harmless, [*first, d.due, d.currency, d.net, d.tax, d.total, d.approved_by]))
            else:
                for r in d.rows:
                    writer.writerow(map(harmless, [*first, r["text"], r.get("quantity"), r.get("price"), r.get("amount"), d.currency]))
        # The mark at the start tells Excel that this is UTF-8.
        return Response(
            "\ufeff" + out.getvalue(),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{what}.csv"'},
        )

    @api.get("/samples")
    def samples(_: Someone) -> list[str]:
        return demo.TRY if is_demo else []

    @api.get("/samples/{name}")
    def sample(name: str, _: Someone) -> FileResponse:
        if not is_demo or name not in demo.TRY:
            raise missing("file")
        return FileResponse(demo.FOLDER / name)

    @api.get("/model")
    def model_report(_: Someone, s: Db) -> dict:
        return {"report": json.loads(REPORT.read_text()), "here": tray.track_record(s)}

    @api.get("/users")
    def users(_: Clerk, s: Db) -> list[UserOut]:
        return [UserOut.model_validate(u) for u in s.scalars(select(User).order_by(User.name))]

    @api.post("/users")
    def add_user(body: UserIn, _: Clerk, s: Db) -> int:
        email = body.email.strip().lower()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            raise RuleError("user.email")
        user = User(email=email, name=text(body.name, 100, "user.name"), role=body.role, password=auth.hash_password(body.password))
        s.add(user)
        try:
            s.flush()
        except IntegrityError as e:
            raise RuleError("user.taken") from e
        return user.id

    @api.put("/users/{user_id}")
    def change_user(user_id: int, body: UserIn, me: Clerk, s: Db) -> int:
        user = s.get(User, user_id)
        if user is None:
            raise missing("user")
        if is_demo and user.email in demo.SHARED:
            raise RuleError("user.demo")
        if user.id == me.id and (body.role != "clerk" or not body.active):
            raise RuleError("user.self")
        if body.password or not body.active or body.role != user.role:
            auth.sign_out(s, user=user)
        user.name, user.role, user.active = text(body.name, 100, "user.name"), body.role, body.active
        if body.password:
            user.password = auth.hash_password(body.password)
        return user.id

    @api.get("/keys")
    def keys(_: Clerk, s: Db) -> list[KeyOut]:
        return [KeyOut.model_validate(k) for k in s.scalars(select(ApiKey).order_by(ApiKey.made_at.desc()))]

    @api.post("/keys")
    def add_key(body: NameIn, _: Clerk, s: Db) -> dict:
        key, secret = auth.make_key(s, text(body.name, 100, "key.name"))
        return {"id": key.id, "secret": secret}

    @api.post("/keys/{key_id}/revoke", status_code=204)
    def revoke(key_id: int, _: Clerk, s: Db) -> None:
        key = s.get(ApiKey, key_id)
        if key is None:
            raise missing("key")
        key.revoked = True

    def out(d: Document) -> dict:
        return {
            "id": d.id,
            "state": d.state,
            "problem": d.problem,
            "kind": d.kind,
            **{n: tray.value_of(d, n) for n in ("supplier", *tray.VALUES)},
            "rows": [{k: r.get(k) for k in ("text", "quantity", "price", "amount")} for r in d.rows],
            "approvedBy": d.approved_by,
            "approvedAt": d.approved_at,
        }

    @api.post("/v1/documents", tags=["integration"], summary="Hand in a photo, scan or PDF")
    def hand_in(body: FileIn, s: Db, authorization: Annotated[str | None, Header()] = None) -> dict:
        key = auth.key_owner(s, authorization)
        number = tray.take_in(s, body.name, body.data, key.name).id
        desk.ring()
        return {"id": number}

    @api.get("/v1/documents/{number}", tags=["integration"], summary="One document, read or not")
    def fetch(number: int, s: Db, authorization: Annotated[str | None, Header()] = None) -> dict:
        auth.key_owner(s, authorization)
        return out(tray.find(s, number))

    @api.get("/v1/documents", tags=["integration"], summary="Approved documents, oldest first")
    def fetch_all(s: Db, authorization: Annotated[str | None, Header()] = None, after: int = 0) -> list[dict]:
        """At most 100 at a time. Pass the `id` of the last one as `after` to go on."""
        auth.key_owner(s, authorization)
        return [
            out(d)
            for d in s.scalars(select(Document).where(Document.state == "done", Document.id > after).order_by(Document.id).limit(100))
        ]

    app.include_router(api)

    @app.get("/health")
    def health(s: Db) -> str:
        s.scalar(select(func.count(User.id)))
        return "ok"

    @app.middleware("http")
    async def guard(request: Request, call_next):  # type: ignore[no-untyped-def]
        if request.method in ("POST", "PUT", "DELETE"):
            # Another website can make a browser send a request here, but not with this content type.
            if not request.headers.get("content-type", "").startswith("application/json"):
                return JSONResponse({"code": "contentType", "values": []}, 415)
            if int(request.headers.get("content-length") or LARGEST + 1) > LARGEST:
                return JSONResponse({"code": "file.large", "values": [str(tray.LARGEST // 1024 // 1024)]}, 413)
        response = await call_next(request)
        headers = response.headers
        headers["X-Content-Type-Options"], headers["X-Frame-Options"], headers["Referrer-Policy"] = "nosniff", "DENY", "no-referrer"
        if request.url.path != "/api/docs":
            headers["Content-Security-Policy"] = CONTENT_POLICY
        headers.setdefault(
            "Cache-Control", "public, max-age=31536000, immutable" if request.url.path.startswith("/assets/") else "no-cache"
        )
        return response

    @app.exception_handler(RuleError)
    async def rule(_: Request, e: RuleError) -> JSONResponse:
        return JSONResponse({"code": e.code, "values": e.values}, e.status)

    @app.exception_handler(RequestValidationError)
    async def invalid(_: Request, e: RequestValidationError) -> JSONResponse:
        first = e.errors()[0]
        return JSONResponse({"code": "input", "values": [str(first["loc"][-1]), first["msg"]]}, 422)

    @app.api_route("/api/{_rest:path}", methods=["GET", "POST", "PUT", "DELETE"], include_in_schema=False)
    def unknown(_rest: str) -> None:
        raise missing("page")

    @app.get("/{path:path}", include_in_schema=False)
    def page(path: str) -> Response:
        file = (WEB / path).resolve()
        if path and file.is_relative_to(WEB.resolve()) and file.is_file():
            return FileResponse(file)
        if (WEB / "index.html").is_file():
            return FileResponse(WEB / "index.html")
        return JSONResponse({"code": "The pages are not built. Run npm run build in the web folder."}, 404)

    return app


def harmless(value: object) -> object:
    """A cell that starts like a formula would be run by a spreadsheet. The text comes from other people's paper."""
    return f"'{value}" if isinstance(value, str) and value[:1] in "=+-@\t\r" and value else value


def _first_user(db: Database) -> None:
    email, password = os.environ.get("ADMIN_EMAIL"), os.environ.get("ADMIN_PASSWORD")
    if not email or not password:
        return
    with db.session() as s:
        if not s.scalar(select(User)):
            s.add(User(email=email.strip().lower(), name="Clerk", role="clerk", password=auth.hash_password(password)))
