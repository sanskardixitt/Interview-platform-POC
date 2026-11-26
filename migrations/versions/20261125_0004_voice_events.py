"""voice events (STT/TTS cost ledger and raw transcripts)

Revision ID: 20261125_0004
Revises: 20261123_0003
Create Date: 2026-11-25
"""
from alembic import op
import sqlalchemy as sa

revision = "20261125_0004"
down_revision = "20261123_0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "voice_events",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("session_id", sa.String(36), sa.ForeignKey("followup_sessions.id"), nullable=False),
        sa.Column("turn_id", sa.String(36), sa.ForeignKey("followup_turns.id"), nullable=True),
        sa.Column("kind", sa.String(8), nullable=False),
        sa.Column("purpose", sa.String(16), nullable=False),
        sa.Column("provider", sa.String(64), nullable=False),
        sa.Column("model", sa.String(64), nullable=False),
        sa.Column("language", sa.String(16), nullable=True),
        sa.Column("voice", sa.String(16), nullable=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("units", sa.Float(), nullable=False),
        sa.Column("cost_usd", sa.Float(), nullable=False),
        sa.Column("cached", sa.Boolean(), nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=False),
        sa.Column("ttfb_ms", sa.Integer(), nullable=True),
        sa.Column("text", sa.Text(), nullable=True),
        sa.Column("audio_file", sa.String(128), nullable=True),
        sa.Column("used_for_answer", sa.Boolean(), nullable=False),
        sa.Column("edit_ratio", sa.Float(), nullable=True),
        sa.Column("request_id", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_voice_events_session_id", "voice_events", ["session_id"])
    op.create_index("ix_voice_events_turn_id", "voice_events", ["turn_id"])


def downgrade() -> None:
    op.drop_table("voice_events")
