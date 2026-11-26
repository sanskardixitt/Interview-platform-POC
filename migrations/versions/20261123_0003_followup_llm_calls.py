"""follow-up LLM call log

Revision ID: 20261123_0003
Revises: 20261120_0002
Create Date: 2026-11-23
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261123_0003"
down_revision = "20261120_0002"
branch_labels = None
depends_on = None

JSONB = postgresql.JSONB


def upgrade() -> None:
    op.create_table(
        "followup_llm_calls",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("session_id", sa.String(36), sa.ForeignKey("followup_sessions.id"), nullable=False),
        sa.Column("item_id", sa.String(36), sa.ForeignKey("followup_items.id"), nullable=True),
        sa.Column("turn_id", sa.String(36), sa.ForeignKey("followup_turns.id"), nullable=True),
        sa.Column("purpose", sa.String(32), nullable=False),
        sa.Column("prompt_version", sa.String(64), nullable=True),
        sa.Column("schema_name", sa.String(64), nullable=False),
        sa.Column("provider", sa.String(16), nullable=False),
        sa.Column("model", sa.String(128), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("step_saved", sa.Boolean(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=False),
        sa.Column("rate_limit_wait_ms", sa.Integer(), nullable=False),
        sa.Column("prompt_tokens", sa.Integer(), nullable=True),
        sa.Column("completion_tokens", sa.Integer(), nullable=True),
        sa.Column("finish_reason", sa.String(32), nullable=True),
        sa.Column("request", JSONB, nullable=False),
        sa.Column("prompt", sa.Text(), nullable=False),
        sa.Column("response_text", sa.Text(), nullable=True),
        sa.Column("response_json", JSONB, nullable=True),
        sa.Column("attempt_log", JSONB, nullable=False),
        sa.Column("notes", JSONB, nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_followup_llm_calls_session_id", "followup_llm_calls", ["session_id"])
    op.create_index("ix_followup_llm_calls_turn_id", "followup_llm_calls", ["turn_id"])


def downgrade() -> None:
    op.drop_table("followup_llm_calls")
