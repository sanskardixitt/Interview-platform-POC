"""signal-driven follow-up sessions

Revision ID: 20261120_0002
Revises: 20261118_0001
Create Date: 2026-11-20
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261120_0002"
down_revision = "20261118_0001"
branch_labels = None
depends_on = None

JSONB = postgresql.JSONB
TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "followup_sessions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("job_id", sa.String(64), nullable=False),
        sa.Column("candidate_id", sa.String(128), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("blueprint", JSONB, nullable=False),
        sa.Column("versions", JSONB, nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("completed_at", TS, nullable=True),
    )
    op.create_index("ix_followup_sessions_candidate_id", "followup_sessions", ["candidate_id"])
    op.create_table(
        "followup_items",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("session_id", sa.String(36), sa.ForeignKey("followup_sessions.id"), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("competency", sa.String(64), nullable=False),
        sa.Column("source", sa.String(32), nullable=False),
        sa.Column("ref", sa.String(128), nullable=False),
        sa.Column("family_id", sa.String(64), nullable=True),
        sa.Column("variant_id", sa.String(16), nullable=True),
        sa.Column("question_text", sa.Text(), nullable=False),
        sa.Column("claim_quote", sa.Text(), nullable=True),
        sa.Column("signals", JSONB, nullable=False),
        sa.Column("extend_prompt", sa.Text(), nullable=False),
        sa.Column("max_followups", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.UniqueConstraint("session_id", "position", name="uq_followup_item_pos"),
    )
    op.create_index("ix_followup_items_session_id", "followup_items", ["session_id"])
    op.create_index("ix_followup_items_family_id", "followup_items", ["family_id"])
    op.create_table(
        "followup_turns",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("item_id", sa.String(36), sa.ForeignKey("followup_items.id"), nullable=False),
        sa.Column("turn_index", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("target_signal_id", sa.String(64), nullable=True),
        sa.Column("prompt_text", sa.Text(), nullable=False),
        sa.Column("template_text", sa.Text(), nullable=True),
        sa.Column("phrasing_source", sa.String(16), nullable=False),
        sa.Column("phrasing_rejected_reason", sa.Text(), nullable=True),
        sa.Column("decision_reason", sa.Text(), nullable=True),
        sa.Column("answer_text", sa.Text(), nullable=True),
        sa.Column("observations", JSONB, nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("answered_at", TS, nullable=True),
        sa.UniqueConstraint("item_id", "turn_index", name="uq_followup_turn_idx"),
    )
    op.create_index("ix_followup_turns_item_id", "followup_turns", ["item_id"])
    op.create_table(
        "followup_signal_states",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("item_id", sa.String(36), sa.ForeignKey("followup_items.id"), nullable=False),
        sa.Column("signal_id", sa.String(64), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("quote", sa.Text(), nullable=True),
        sa.Column("elicited", sa.String(16), nullable=True),
        sa.Column("updated_turn_index", sa.Integer(), nullable=True),
        sa.UniqueConstraint("item_id", "signal_id", name="uq_followup_signal"),
    )
    op.create_index("ix_followup_signal_states_item_id", "followup_signal_states", ["item_id"])


def downgrade() -> None:
    op.drop_table("followup_signal_states")
    op.drop_table("followup_turns")
    op.drop_table("followup_items")
    op.drop_table("followup_sessions")
