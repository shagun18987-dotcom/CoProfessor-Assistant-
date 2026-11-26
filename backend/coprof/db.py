"""SQLAlchemy engine/session. SQLite for demo, PostgreSQL in production."""
from __future__ import annotations

from collections.abc import Iterator

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import StaticPool

from coprof.config import get_settings


class Base(DeclarativeBase):
    pass


def make_engine(url: str | None = None):
    url = url or get_settings().db_url
    if url.startswith("sqlite"):
        kw = {"connect_args": {"check_same_thread": False, "timeout": 30}}
        if ":memory:" in url or url == "sqlite://":
            kw["poolclass"] = StaticPool
        eng = create_engine(url, future=True, **kw)

        @event.listens_for(eng, "connect")
        def _pragmas(conn, _):  # WAL = concurrent readers while the worker writes
            cur = conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA foreign_keys=ON")
            cur.close()

        return eng
    return create_engine(url, future=True, pool_size=10, max_overflow=20, pool_pre_ping=True, pool_recycle=1800)


engine = make_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, future=True)


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    from coprof import models  # noqa: F401

    if engine.dialect.name == "postgresql":  # several replicas may start at once: serialise schema creation
        with engine.begin() as conn:
            conn.exec_driver_sql("SELECT pg_advisory_xact_lock(727001)")
            Base.metadata.create_all(bind=conn)
        return
    Base.metadata.create_all(bind=engine)
