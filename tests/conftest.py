import os
from collections.abc import Callable, Iterator

import pytest
from fastapi.testclient import TestClient

from paper_tray import demo
from paper_tray.app import create_app
from paper_tray.reader import Reader


@pytest.fixture(scope="session")
def reader() -> Reader:
    return Reader()


def database(tmp_path) -> str:
    """SQLite, or the PostgreSQL server named in TEST_DATABASE_URL, emptied before each test."""
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        return f"sqlite:///{tmp_path}/test.db"
    from sqlalchemy import create_engine, text

    engine = create_engine(url)
    with engine.begin() as c:
        c.execute(text("DROP SCHEMA public CASCADE"))
        c.execute(text("CREATE SCHEMA public"))
    engine.dispose()
    return url


@pytest.fixture
def web(tmp_path) -> Iterator[Callable[[str], TestClient]]:
    """The demo, with a reading desk that only works when a test tells it to."""
    app = create_app(database(tmp_path), with_demo=True, strict=1000, work=False)
    with TestClient(app) as first:

        def enter(name: str = "") -> TestClient:
            client = TestClient(app)
            if name:
                assert client.post("/api/auth/login", json={"email": f"{name}@demo.test", "password": demo.PASSWORD}).status_code == 200
            return client

        yield enter
        first.close()
