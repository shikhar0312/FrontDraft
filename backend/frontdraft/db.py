import os
from datetime import datetime
from pathlib import Path
from uuid import UUID

from dotenv import load_dotenv
from sqlalchemy import DateTime, ForeignKey, ForeignKeyConstraint, Integer, String, create_engine, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")
STORAGE = Path(os.getenv("FRONTDRAFT_STORAGE", ".frontdraft"))
if not STORAGE.is_absolute():
    STORAGE = ROOT / STORAGE


def database_url() -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError("Set DATABASE_URL in .env before starting FrontDraft")
    if url.startswith(("postgresql://", "postgres://")):
        return "postgresql+psycopg://" + url.split("://", 1)[1]
    return url


def session_factory():
    return sessionmaker(create_engine(database_url(), pool_pre_ping=True), expire_on_commit=False)


class Base(DeclarativeBase):
    pass


class Project(Base):
    __tablename__ = "projects"
    __table_args__ = (
        ForeignKeyConstraint(
            ["id", "active_revision"], ["project_revisions.project_id", "project_revisions.number"],
            name="fk_project_active_revision", use_alter=True,
        ),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    active_revision: Mapped[int | None]
    latest_revision: Mapped[int]
    reference_asset: Mapped[str | None] = mapped_column(String(32))
    source: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Revision(Base):
    __tablename__ = "project_revisions"
    __table_args__ = (
        ForeignKeyConstraint(["project_id", "parent"], ["project_revisions.project_id", "project_revisions.number"]),
    )
    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    number: Mapped[int] = mapped_column(Integer, primary_key=True)
    parent: Mapped[int | None]
    spec: Mapped[dict] = mapped_column(JSONB)


class Asset(Base):
    __tablename__ = "assets"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    path: Mapped[str] = mapped_column(String(128))
    media_type: Mapped[str] = mapped_column(String(32))
    width: Mapped[int]
    height: Mapped[int]
    byte_size: Mapped[int]
