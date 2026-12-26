"""Тесты поднимают настоящий PostgreSQL из пакета pixeltable-pgserver: без Docker и без модели."""
import pathlib
import tempfile

import pixeltable_pgserver
import psycopg
import pytest
from psycopg.rows import dict_row

ROOT = pathlib.Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def pg_uri():
    with tempfile.TemporaryDirectory(prefix="pg") as d:
        server = pixeltable_pgserver.get_server(d)
        yield server.get_uri()
        server.cleanup()


@pytest.fixture()
def connect(pg_uri):
    """Чистая схема на каждый тест; возвращает фабрику соединений, чтобы проверять гонки."""
    opened = []

    def _connect():
        c = psycopg.connect(pg_uri, autocommit=True, row_factory=dict_row)
        opened.append(c)
        return c

    admin = _connect()
    admin.execute("DROP SCHEMA IF EXISTS agent CASCADE")
    for f in sorted((ROOT / "db" / "migrations").glob("*.sql")):
        admin.execute(f.read_text())
    admin.execute((ROOT / "db" / "seed.sql").read_text())
    yield _connect
    for c in opened:
        c.close()


@pytest.fixture()
def db(connect):
    return connect()


@pytest.fixture()
def crm_db(pg_uri):
    with psycopg.connect(pg_uri, autocommit=True, row_factory=dict_row) as c:
        c.execute("DROP SCHEMA IF EXISTS crm CASCADE")
        c.execute((ROOT / "db" / "crm" / "001_schema.sql").read_text())
        c.execute((ROOT / "db" / "crm" / "seed.sql").read_text())
        yield c


@pytest.fixture()
def calendar_db(pg_uri):
    with psycopg.connect(pg_uri, autocommit=True, row_factory=dict_row) as c:
        c.execute("DROP SCHEMA IF EXISTS calendar CASCADE")
        for file in sorted((ROOT / "db" / "calendar").glob("*.sql")):
            c.execute(file.read_text())
        yield c
