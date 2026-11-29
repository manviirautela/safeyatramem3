"""SQLAlchemy models and short-lived connection/session helpers for user data."""

from __future__ import annotations

import logging
import os
from contextlib import contextmanager
from typing import Iterator

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    JSON,
    String,
    Uuid,
    create_engine,
    func,
    text,
    text,
)
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

log = logging.getLogger(__name__)


class DatabaseUnavailable(RuntimeError):
    """Raised for a missing/unreachable user database without affecting map APIs."""


class DatabaseIntegrityError(RuntimeError):
    """Raised when a database uniqueness/constraint check rejects a write."""


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    __table_args__ = (Index("uq_users_email_lower", text("lower(email)"), unique=True),)

    id: Mapped[object] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[str] = mapped_column(String(254), nullable=False, unique=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[object] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[object] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())


class SavedPlace(Base):
    __tablename__ = "saved_places"
    __table_args__ = (
        CheckConstraint("latitude >= -90 AND latitude <= 90", name="ck_saved_places_latitude"),
        CheckConstraint("longitude >= -180 AND longitude <= 180", name="ck_saved_places_longitude"),
        Index("ix_saved_places_user_created", "user_id", "created_at"),
    )

    id: Mapped[object] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    user_id: Mapped[object] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    created_at: Mapped[object] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class SavedRoute(Base):
    __tablename__ = "saved_routes"
    __table_args__ = (
        CheckConstraint("distance_km >= 0", name="ck_saved_routes_distance"),
        CheckConstraint("exposure_index IS NULL OR (exposure_index >= 0 AND exposure_index <= 100)", name="ck_saved_routes_exposure"),
        CheckConstraint("exposure_coverage IS NULL OR (exposure_coverage >= 0 AND exposure_coverage <= 100)", name="ck_saved_routes_coverage"),
        CheckConstraint("route_type IN ('shortest', 'alternative')", name="ck_saved_routes_type"),
        Index("ix_saved_routes_user_created", "user_id", "created_at"),
    )

    id: Mapped[object] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    user_id: Mapped[object] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    start_name: Mapped[str] = mapped_column(String(160), nullable=False)
    destination_name: Mapped[str] = mapped_column(String(160), nullable=False)
    source_latitude: Mapped[float] = mapped_column(Float, nullable=False)
    source_longitude: Mapped[float] = mapped_column(Float, nullable=False)
    destination_latitude: Mapped[float] = mapped_column(Float, nullable=False)
    destination_longitude: Mapped[float] = mapped_column(Float, nullable=False)
    distance_km: Mapped[float] = mapped_column(Float, nullable=False)
    exposure_index: Mapped[float | None] = mapped_column(Float, nullable=True)
    exposure_coverage: Mapped[float | None] = mapped_column(Float, nullable=True)
    route_type: Mapped[str] = mapped_column(String(24), nullable=False)
    route_geometry: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_at: Mapped[object] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class SearchHistory(Base):
    __tablename__ = "search_history"
    __table_args__ = (Index("ix_search_history_user_created", "user_id", "created_at"),)

    id: Mapped[object] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    user_id: Mapped[object] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    query: Mapped[str] = mapped_column(String(240), nullable=False)
    selected_location: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[object] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


_engines: dict[str, Engine] = {}


def normalize_database_url(url: str) -> str:
    parsed = make_url(url)
    if parsed.drivername == "postgres":
        parsed = parsed.set(drivername="postgresql+psycopg")
    elif parsed.drivername == "postgresql":
        parsed = parsed.set(drivername="postgresql+psycopg")
    if parsed.drivername.startswith("postgresql") and "sslmode" not in parsed.query:
        parsed = parsed.update_query_dict({"sslmode": "require"})
    return parsed.render_as_string(hide_password=False)


def get_engine(url: str | None = None) -> Engine:
    raw_url = url or os.environ.get("DATABASE_URL")
    if not raw_url:
        raise DatabaseUnavailable("User database is not configured.")
    final_url = normalize_database_url(raw_url) if raw_url.startswith(("postgres://", "postgresql://", "postgresql+")) else raw_url
    if final_url in _engines:
        return _engines[final_url]
    kwargs = {"pool_pre_ping": True}
    if final_url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
        if final_url in {"sqlite://", "sqlite:///:memory:"}:
            from sqlalchemy.pool import StaticPool
            kwargs["poolclass"] = StaticPool
    else:
        kwargs.update({"pool_size": 2, "max_overflow": 0, "pool_timeout": 5, "pool_recycle": 300})
    try:
        engine = create_engine(final_url, **kwargs)
    except SQLAlchemyError as exc:
        log.warning("Unable to initialize user database (%s)", type(exc).__name__)
        raise DatabaseUnavailable("User database is temporarily unavailable.") from exc
    _engines[final_url] = engine
    return engine


def dispose_engines() -> None:
    for engine in _engines.values():
        engine.dispose()
    _engines.clear()


@contextmanager
def session_scope(url: str | None = None, user_id=None) -> Iterator[Session]:
    try:
        engine = get_engine(url)
        factory = sessionmaker(bind=engine, expire_on_commit=False)
        with factory() as session:
            try:
                if user_id is not None and engine.dialect.name == "postgresql":
                    session.execute(text("SELECT set_config('app.user_id', :user_id, true)"), {"user_id": str(user_id)})
                yield session
                session.commit()
            except IntegrityError as exc:
                session.rollback()
                raise DatabaseIntegrityError("User data conflicts with an existing database record.") from exc
            except SQLAlchemyError as exc:
                session.rollback()
                log.warning("User database operation failed (%s)", type(exc).__name__)
                raise DatabaseUnavailable("User database is temporarily unavailable.") from exc
            except Exception:
                session.rollback()
                raise
    except DatabaseUnavailable:
        raise
    except SQLAlchemyError as exc:
        log.warning("User database connection failed (%s)", type(exc).__name__)
        raise DatabaseUnavailable("User database is temporarily unavailable.") from exc


def check_database(url: str | None = None) -> bool:
    with session_scope(url) as session:
        session.execute(text("SELECT 1"))
    return True


def create_schema_for_tests(url: str) -> None:
    Base.metadata.create_all(get_engine(url))
