"""JD-driven question sets, suggestions and resume matches

Revision ID: 20261125_0005
Revises: 20261125_0004
Create Date: 2026-11-25
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261125_0005"
down_revision = "20261125_0004"
branch_labels = None
depends_on = None

JSONB = postgresql.JSONB


def upgrade() -> None:
    op.create_table(
        "question_sets",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("level", sa.String(16), nullable=False),
        sa.Column("jd_text", sa.Text(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("sections", JSONB, nullable=False),
        sa.Column("progress", JSONB, nullable=False),
        sa.Column("llm_log", JSONB, nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("versions", JSONB, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_table(
        "question_suggestions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("set_id", sa.String(36), sa.ForeignKey("question_sets.id"), nullable=False),
        sa.Column("section_id", sa.String(64), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("original_text", sa.Text(), nullable=False),
        sa.Column("kind", sa.String(24), nullable=False),
        sa.Column("difficulty", sa.Integer(), nullable=False),
        sa.Column("minutes", sa.Integer(), nullable=False),
        sa.Column("jd_quote", sa.Text(), nullable=True),
        sa.Column("jd_quote_verified", sa.Boolean(), nullable=False),
        sa.Column("answer_points", JSONB, nullable=False),
        sa.Column("tags", JSONB, nullable=False),
        sa.Column("warnings", JSONB, nullable=False),
        sa.Column("selected", sa.Boolean(), nullable=False),
        sa.Column("signals", JSONB, nullable=True),
        sa.Column("extend", sa.Text(), nullable=True),
        sa.Column("signal_status", sa.String(16), nullable=False),
        sa.Column("signal_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_question_suggestions_set_id", "question_suggestions", ["set_id"])
    op.create_table(
        "resume_matches",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("set_id", sa.String(36), sa.ForeignKey("question_sets.id"), nullable=False),
        sa.Column("resume_text", sa.Text(), nullable=False),
        sa.Column("method", sa.String(16), nullable=False),
        sa.Column("results", JSONB, nullable=False),
        sa.Column("llm_log", JSONB, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_resume_matches_set_id", "resume_matches", ["set_id"])


def downgrade() -> None:
    op.drop_table("resume_matches")
    op.drop_table("question_suggestions")
    op.drop_table("question_sets")
