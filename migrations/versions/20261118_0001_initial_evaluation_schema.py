"""initial evaluation schema

Revision ID: 20261118_0001
Revises:
Create Date: 2026-11-18
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261118_0001"
down_revision = None
branch_labels = None
depends_on = None

JSONB = postgresql.JSONB


def upgrade() -> None:
    op.create_table(
        "interviews",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("candidate_id", sa.String(128), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "questions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("interview_id", sa.String(36), sa.ForeignKey("interviews.id"), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("category", sa.String(32), nullable=False),
        sa.Column("difficulty", sa.String(16), nullable=False),
        sa.Column("relevant_skill", sa.Text(), nullable=False),
        sa.Column("reasoning", sa.Text(), nullable=False),
        sa.Column("expected_answer_topics", JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("position >= 1 AND position <= 10"),
    )
    op.create_index("ix_questions_interview_id", "questions", ["interview_id"])
    op.create_table(
        "answers",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("interview_id", sa.String(36), sa.ForeignKey("interviews.id"), nullable=False),
        sa.Column("question_id", sa.String(36), sa.ForeignKey("questions.id"), nullable=False),
        sa.Column("candidate_id", sa.String(128), nullable=False),
        sa.Column("answer_text", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_answers_interview_id", "answers", ["interview_id"])
    op.create_index("ix_answers_question_id", "answers", ["question_id"])

    op.create_table(
        "evaluation_rubrics",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("version", sa.String(64), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("name", "version", name="uq_rubric_name_version"),
    )
    op.create_table(
        "rubric_dimensions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("rubric_id", sa.String(36), sa.ForeignKey("evaluation_rubrics.id"), nullable=False),
        sa.Column("key", sa.String(64), nullable=False),
        sa.Column("label", sa.String(128), nullable=False),
        sa.Column("weight", sa.Integer(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.UniqueConstraint("rubric_id", "key", name="uq_dimension_key"),
    )
    op.create_index("ix_rubric_dimensions_rubric_id", "rubric_dimensions", ["rubric_id"])
    op.create_table(
        "evaluations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("answer_id", sa.String(36), sa.ForeignKey("answers.id"), nullable=False),
        sa.Column("rubric_id", sa.String(36), sa.ForeignKey("evaluation_rubrics.id"), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("final_score", sa.Numeric(5, 1), nullable=True),
        sa.Column("score_calculated_by", sa.String(32), nullable=False),
        sa.Column("requires_human_review", sa.Boolean(), nullable=False),
        sa.Column("review_reasons", JSONB(), nullable=False),
        sa.Column("model_name", sa.String(128), nullable=True),
        sa.Column("prompt_version", sa.String(64), nullable=True),
        sa.Column("scoring_version", sa.String(64), nullable=True),
        sa.Column("rubric_version", sa.String(64), nullable=True),
        sa.Column("ollama_options", JSONB(), nullable=False),
        sa.Column("answer_completeness", sa.String(16), nullable=True),
        sa.Column("strengths", JSONB(), nullable=False),
        sa.Column("weaknesses", JSONB(), nullable=False),
        sa.Column("incorrect_claims", JSONB(), nullable=False),
        sa.Column("raw_model_output", JSONB(), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_evaluations_answer_id", "evaluations", ["answer_id"])
    op.create_index("ix_evaluations_rubric_id", "evaluations", ["rubric_id"])
    op.create_table(
        "evaluation_dimensions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("evaluation_id", sa.String(36), sa.ForeignKey("evaluations.id"), nullable=False),
        sa.Column("dimension_key", sa.String(64), nullable=False),
        sa.Column("suggested_score", sa.SmallInteger(), nullable=False),
        sa.Column("weight_applied", sa.Integer(), nullable=False),
        sa.Column("weighted_points", sa.Numeric(5, 2), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("missing_points", JSONB(), nullable=False),
        sa.Column("confidence", sa.String(16), nullable=False),
        sa.Column("evidence_verified", sa.Boolean(), nullable=False),
        sa.CheckConstraint("suggested_score >= 1 AND suggested_score <= 5"),
    )
    op.create_index("ix_evaluation_dimensions_evaluation_id", "evaluation_dimensions", ["evaluation_id"])
    op.create_table(
        "evaluation_evidence",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("evaluation_dimension_id", sa.String(36), sa.ForeignKey("evaluation_dimensions.id"), nullable=False),
        sa.Column("quote", sa.Text(), nullable=False),
        sa.Column("supports", sa.Text(), nullable=False),
        sa.Column("verified", sa.Boolean(), nullable=False),
        sa.Column("match_type", sa.String(16), nullable=False),
        sa.Column("start_offset", sa.Integer(), nullable=True),
        sa.Column("end_offset", sa.Integer(), nullable=True),
    )
    op.create_index("ix_evaluation_evidence_evaluation_dimension_id", "evaluation_evidence", ["evaluation_dimension_id"])
