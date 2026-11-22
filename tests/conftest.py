"""Tests run inside the api container against a separate database (pcb_test), ingested once per session."""
import os

import pytest
from sqlalchemy import create_engine, text

base = os.environ["DATABASE_URL"]
TEST_URL = base.rsplit("/", 1)[0] + "/pcb_test"
os.environ["DATABASE_URL"] = TEST_URL  # before app.core.db is imported
os.environ.setdefault("DATA_DIR", "/tmp/pcb-test-data")

with create_engine(base, isolation_level="AUTOCOMMIT").connect() as c:
    if not c.execute(text("SELECT 1 FROM pg_database WHERE datname='pcb_test'")).scalar():
        c.execute(text("CREATE DATABASE pcb_test"))


@pytest.fixture(scope="session")
def ingested():
    from app.core.db import Base, engine, init_db
    from app.ingest.run import ingest
    init_db()
    Base.metadata.drop_all(engine)
    init_db()
    return ingest()


@pytest.fixture
def db(ingested):
    from app.core.db import SessionLocal
    s = SessionLocal()
    yield s
    s.rollback()
    s.close()


def pytest_configure(config):
    config.addinivalue_line("markers", "slow: mutation tests (several minutes); run with -m slow")


def pytest_collection_modifyitems(config, items):
    if "slow" not in (config.getoption("-m") or ""):
        skip = pytest.mark.skip(reason="slow: run with -m slow")
        for i in items:
            if "slow" in i.keywords:
                i.add_marker(skip)
