"""Create projects, revision history, and assets."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "projects",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("active_revision", sa.Integer()),
        sa.Column("latest_revision", sa.Integer(), nullable=False),
        sa.Column("reference_asset", sa.String(32)),
        sa.Column("source", sa.String(16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_table(
        "project_revisions",
        sa.Column("project_id", sa.Uuid(), sa.ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("number", sa.Integer(), primary_key=True),
        sa.Column("parent", sa.Integer()),
        sa.Column("spec", postgresql.JSONB(), nullable=False),
        sa.ForeignKeyConstraint(["project_id", "parent"], ["project_revisions.project_id", "project_revisions.number"]),
    )
    op.create_foreign_key(
        "fk_project_active_revision", "projects", "project_revisions",
        ["id", "active_revision"], ["project_id", "number"],
    )
    op.create_table(
        "assets",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("project_id", sa.Uuid(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("path", sa.String(128), nullable=False),
        sa.Column("media_type", sa.String(32), nullable=False),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("byte_size", sa.Integer(), nullable=False),
    )
    op.create_index("ix_assets_project_id", "assets", ["project_id"])


def downgrade():
    op.drop_table("assets")
    op.drop_constraint("fk_project_active_revision", "projects", type_="foreignkey")
    op.drop_table("project_revisions")
    op.drop_table("projects")
