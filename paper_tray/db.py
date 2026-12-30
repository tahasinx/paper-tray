import os
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

from sqlalchemy import JSON, DateTime, Dialect, ForeignKey, Index, LargeBinary, Numeric, String, UniqueConstraint, create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker
from sqlalchemy.types import TypeDecorator


class Utc(TypeDecorator[datetime]):
    """SQLite forgets time zones. Everything is stored in UTC and comes back saying so."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        return value.astimezone(UTC) if value else None

    def process_result_value(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        return value if value is None or value.tzinfo else value.replace(tzinfo=UTC)


class Base(DeclarativeBase):
    type_annotation_map = {datetime: Utc, dict: JSON, list: JSON, str: String(200), Decimal: Numeric(16, 2)}  # noqa: RUF012


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(unique=True)
    name: Mapped[str]
    role: Mapped[str]  # clerk or viewer
    password: Mapped[str]
    active: Mapped[bool] = mapped_column(default=True)


class Login(Base):
    """Only a hash of the cookie is kept. Deleting the row signs the browser out."""

    __tablename__ = "logins"
    token: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    ends_at: Mapped[datetime]


class ApiKey(Base):
    __tablename__ = "api_keys"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]
    start: Mapped[str]
    hash: Mapped[str] = mapped_column(unique=True)
    made_at: Mapped[datetime]
    used_at: Mapped[datetime | None]
    revoked: Mapped[bool] = mapped_column(default=False)


class Supplier(Base):
    __tablename__ = "suppliers"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(unique=True)
    # By field: the label that people found the right value beside. This is what corrections teach.
    hints: Mapped[dict]


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (Index("ix_documents_number", "supplier_id", "kind", "number"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]
    mark: Mapped[str] = mapped_column(unique=True)  # SHA-256 of the file
    state: Mapped[str] = mapped_column(index=True)  # waiting, reading, check, done, failed
    problem: Mapped[str | None]
    added_at: Mapped[datetime]
    added_by: Mapped[str]
    kind: Mapped[str] = mapped_column(default="other")  # invoice, note, other
    supplier_id: Mapped[int | None] = mapped_column(ForeignKey("suppliers.id"))
    number: Mapped[str | None]
    po: Mapped[str | None]
    day: Mapped[date | None] = mapped_column(index=True)
    due: Mapped[date | None]
    currency: Mapped[str | None]
    net: Mapped[Decimal | None]
    tax: Mapped[Decimal | None]
    total: Mapped[Decimal | None]
    supplier_name: Mapped[str | None]
    rows: Mapped[list]
    # What the reader said, kept as it was, so that its record can be held against what people approved.
    said: Mapped[dict]
    changed: Mapped[list | None]
    approved_at: Mapped[datetime | None]
    approved_by: Mapped[str | None]
    file: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)


class PageRow(Base):
    __tablename__ = "pages"
    __table_args__ = (UniqueConstraint("document_id", "number"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    number: Mapped[int]
    width: Mapped[int]
    height: Mapped[int]
    words: Mapped[list]
    picture: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)


class Database:
    def __init__(self, url: str) -> None:
        self.url = url
        lite = url.startswith("sqlite")
        if lite and ":///" in url and (path := url.split(":///", 1)[1]):
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.engine: Engine = create_engine(url, connect_args={"timeout": 20} if lite else {}, pool_pre_ping=not lite)
        if lite:
            event.listen(self.engine, "connect", _prepare_sqlite)
        self._sessions = sessionmaker(self.engine, expire_on_commit=False)

    def migrate(self) -> None:
        from alembic import command
        from alembic.config import Config

        config = Config()
        config.set_main_option("script_location", str(Path(__file__).parent / "migrations"))
        with self.engine.begin() as connection:
            config.attributes["connection"] = connection
            command.upgrade(config, "head")

    @contextmanager
    def session(self) -> Iterator[Session]:
        """Saved together at the end, or not at all."""
        with self._sessions() as session, session.begin():
            yield session


def _prepare_sqlite(connection, _record) -> None:  # type: ignore[no-untyped-def]
    connection.execute("PRAGMA foreign_keys=ON")
    connection.execute("PRAGMA journal_mode=WAL")


def default_url() -> str:
    return os.environ.get("DATABASE_URL") or "sqlite:///data/paper-tray.db"
