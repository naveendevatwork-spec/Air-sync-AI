"""SQLAlchemy engine, session factory, Supabase SSL support, and strict cloud failure handling."""

from __future__ import annotations

import logging
import re
from collections.abc import Generator
from urllib.parse import urlparse

from app.core.config import get_settings
from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

logger = logging.getLogger(__name__)

_DB_CREDS_RE = re.compile(r"(postgres(?:ql)?(?:\+\w+)?://)([^:@/\s]+):([^@/\s]+)@")


def _sanitize_db_error(msg: str) -> str:
    return _DB_CREDS_RE.sub(r"\1***:***@", msg)


def normalize_sqlalchemy_postgres_url(raw_url: str) -> str:
    """Ensure Supabase postgres:// or postgresql:// URIs use psycopg2 driver."""
    url = raw_url.strip()
    if url.startswith("postgres://"):
        return "postgresql+psycopg2://" + url[len("postgres://") :]
    if url.startswith("postgresql://"):
        return "postgresql+psycopg2://" + url[len("postgresql://") :]
    return url


def is_cloud_postgres_url(url: str) -> bool:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    return bool(host) and host not in {"localhost", "127.0.0.1", "::1"}


class Base(DeclarativeBase):
    pass


class DatabaseManager:
    def __init__(self) -> None:
        self.settings = get_settings()
        self.engine = None
        self.SessionLocal: sessionmaker[Session] | None = None
        self.mode: str = "uninitialized"
        self.provider: str = "unknown"
        self.ssl_enabled: bool = False
        self.last_error: str | None = None
        self._init_engine()

    def _allow_local_fallback(self, pg_url: str) -> bool:
        if is_cloud_postgres_url(pg_url) or "supabase" in pg_url.lower():
            return False
        return (
            bool(self.settings.ALLOW_LOCAL_DB_FALLBACK)
            and self.settings.APP_ENV.lower() != "production"
        )

    def _build_connect_args(self, pg_url: str) -> tuple[dict[str, object], bool]:
        parsed = urlparse(pg_url)
        query_lower = (parsed.query or "").lower()
        cloud = is_cloud_postgres_url(pg_url)
        args: dict[str, object] = {
            "connect_timeout": self.settings.DB_CONNECT_TIMEOUT_SECONDS,
        }
        ssl_on = "sslmode=require" in query_lower or "sslmode=verify" in query_lower
        if cloud and "sslmode=" not in query_lower:
            args["sslmode"] = self.settings.DB_SSL_MODE or "require"
            ssl_on = True
        return args, ssl_on

    def _init_engine(self) -> None:
        self.settings = get_settings()
        pg_url = normalize_sqlalchemy_postgres_url(self.settings.DATABASE_URL)

        if pg_url.startswith("postgresql"):
            connect_args, ssl_on = self._build_connect_args(pg_url)
            try:
                pg_engine = create_engine(
                    pg_url,
                    pool_pre_ping=True,
                    pool_size=5,
                    max_overflow=10,
                    pool_recycle=300,
                    connect_args=connect_args,
                )
                with pg_engine.connect() as conn:
                    conn.execute(text("SELECT 1"))
                    try:
                        conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
                        conn.commit()
                    except Exception as ext_exc:
                        logger.warning("Could not ensure pgvector extension automatically: %s", ext_exc)
                self.engine = pg_engine
                self.SessionLocal = sessionmaker(
                    autocommit=False, autoflush=False, bind=self.engine
                )
                self.mode = "postgresql"
                self.provider = "supabase" if "supabase" in pg_url.lower() else "postgresql"
                self.ssl_enabled = ssl_on
                self.last_error = None
                logger.info(
                    "Connected to primary PostgreSQL database (provider=%s, ssl=%s).",
                    self.provider,
                    self.ssl_enabled,
                )
                return
            except Exception as exc:
                safe_err = _sanitize_db_error(str(exc))
                self.last_error = safe_err
                if not self._allow_local_fallback(pg_url):
                    logger.error(
                        "PostgreSQL connection failed and fallback is disabled: %s",
                        safe_err,
                    )
                    raise RuntimeError(
                        f"Primary PostgreSQL connection failed (no fallback): {safe_err}"
                    ) from exc
                logger.warning(
                    "Local PostgreSQL unavailable (%s). Explicit ALLOW_LOCAL_DB_FALLBACK=true -> SQLite.",
                    safe_err,
                )

        if self.settings.APP_ENV.lower() == "production" or not self.settings.ALLOW_LOCAL_DB_FALLBACK:
            raise RuntimeError(
                "DATABASE_URL is not configured for PostgreSQL and ALLOW_LOCAL_DB_FALLBACK is disabled."
            )

        sqlite_url = self.settings.FALLBACK_SQLITE_URL
        self.engine = create_engine(
            sqlite_url,
            connect_args={"check_same_thread": False},
        )
        self.SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=self.engine)
        self.mode = "sqlite_fallback"
        self.provider = "sqlite"
        self.ssl_enabled = False
        logger.info("Using SQLite local database at %s", sqlite_url)

    def check_health(self) -> dict[str, str | bool | None]:
        try:
            assert self.engine is not None
            with self.engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            return {
                "connected": True,
                "mode": self.mode,
                "provider": self.provider,
                "ssl_enabled": self.ssl_enabled,
                "fallback_active": self.mode != "postgresql",
                "error": self.last_error if self.mode != "postgresql" else None,
            }
        except Exception as exc:
            return {
                "connected": False,
                "mode": self.mode,
                "provider": self.provider,
                "ssl_enabled": self.ssl_enabled,
                "fallback_active": False,
                "error": _sanitize_db_error(str(exc)),
            }


db_manager = DatabaseManager()


def get_db() -> Generator[Session, None, None]:
    assert db_manager.SessionLocal is not None
    db = db_manager.SessionLocal()
    try:
        yield db
    finally:
        db.close()
