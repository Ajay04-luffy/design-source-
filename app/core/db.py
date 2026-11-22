import os
from contextlib import contextmanager

from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker

DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql+psycopg://pcb:pcb@db:5432/pcb")
DATA_DIR = os.environ.get("DATA_DIR", "/data")
DESIGN_SOURCE = os.environ.get("DESIGN_SOURCE", "/design-source")

engine = create_engine(DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


@contextmanager
def session():
    s = SessionLocal()
    try:
        yield s
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()


def init_db():
    from app.core import models  # noqa: F401  (registers tables)
    with engine.begin() as c:
        c.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    # shortcut: create_all + idempotent ALTERs instead of migrations; move to Alembic before the first server release
    Base.metadata.create_all(engine)
    with engine.begin() as c:
        for stmt in UPGRADES:
            c.execute(text(stmt))


UPGRADES = [
    "ALTER TABLE pin ADD COLUMN IF NOT EXISTS x double precision",
    "ALTER TABLE pin ADD COLUMN IF NOT EXISTS y double precision",
    "DROP TABLE IF EXISTS review_action",
    "ALTER TABLE finding ADD COLUMN IF NOT EXISTS scope varchar(8) DEFAULT 'parts'",
    "ALTER TABLE finding ADD COLUMN IF NOT EXISTS locations json DEFAULT '[]'",
    "ALTER TABLE job ALTER COLUMN kind TYPE varchar(24)",
    "ALTER TABLE web_user ADD COLUMN IF NOT EXISTS role varchar(16) DEFAULT 'reviewer'",
    "ALTER TABLE finding ADD COLUMN IF NOT EXISTS rule_id varchar(40)",
    "ALTER TABLE finding ADD COLUMN IF NOT EXISTS change varchar(64)",
]
