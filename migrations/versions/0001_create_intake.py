"""Create workspace-scoped fee and intake tables."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001_create_intake"
down_revision = None


def upgrade() -> None:
    op.create_table("workspaces", sa.Column("id", sa.String(64), primary_key=True))
    op.create_table(
        "workflow_configs",
        sa.Column("workspace_id", sa.String(64), sa.ForeignKey("workspaces.id"), primary_key=True),
        sa.Column("workflow", sa.String(64), primary_key=True),
        sa.Column("event_id", sa.String(64), primary_key=True),
        sa.Column("ticket_category", sa.String(64), primary_key=True),
        sa.Column("version", sa.Integer(), primary_key=True),
        sa.Column("amount_minor", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.CheckConstraint("version > 0"),
        sa.CheckConstraint("amount_minor >= 0"),
    )
    op.create_table(
        "submissions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("workspace_id", sa.String(64), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("external_registration_id", sa.String(64), nullable=False),
        sa.Column("event_id", sa.String(64), nullable=False),
        sa.Column("ticket_category", sa.String(64), nullable=False),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("workspace_id", "idempotency_key", name="uq_submission_workspace_key"),
    )
    op.create_table(
        "extraction_results",
        sa.Column("submission_id", sa.Uuid(), sa.ForeignKey("submissions.id"), primary_key=True),
        sa.Column("extractor_version", sa.Integer(), nullable=False),
        sa.Column("workflow", sa.String(64), nullable=False),
        sa.Column("config_version", sa.Integer(), nullable=False),
        sa.Column("expected_minor", sa.BigInteger(), nullable=False),
        sa.Column("expected_currency", sa.String(3), nullable=False),
        sa.Column("amount_minor", sa.BigInteger()),
        sa.Column("currency", sa.String(3)),
        sa.Column("reference", sa.String(64)),
        sa.Column("evidence", postgresql.JSONB(), nullable=False),
        sa.Column("readable", sa.Boolean(), nullable=False),
        sa.Column("result", sa.String(16), nullable=False),
    )
    op.create_table(
        "check_results",
        sa.Column(
            "submission_id",
            sa.Uuid(),
            sa.ForeignKey("extraction_results.submission_id"),
            primary_key=True,
        ),
        sa.Column("position", sa.Integer(), primary_key=True),
        sa.Column("finding", postgresql.JSONB(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("check_results")
    op.drop_table("extraction_results")
    op.drop_table("submissions")
    op.drop_table("workflow_configs")
    op.drop_table("workspaces")
