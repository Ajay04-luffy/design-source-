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
    # shortcut: create_all instead of migrations, upgrade to Alembic once a released schema must change in place
    Base.metadata.create_all(engine)
