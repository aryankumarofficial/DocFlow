"""Add review state, inbox ordering, and append-only decision history."""

import sqlalchemy as sa
from alembic import op

revision = "0003_reviewer_decisions"
down_revision = "0002_seed_training_fees"


def upgrade() -> None:
    op.add_column(
        "submissions",
        sa.Column("review_state", sa.String(24), server_default="pending", nullable=False),
    )
    op.add_column(
        "submissions",
        sa.Column("review_revision", sa.Integer(), server_default="0", nullable=False),
    )
    op.create_check_constraint(
        "ck_submission_review_position",
        "submissions",
        "(review_revision = 0 AND review_state = 'pending') OR "
        "(review_revision > 0 AND "
        "review_state IN ('approved', 'rejected', 'replacement_requested'))",
    )
    op.create_index(
        "ix_submission_review_inbox", "submissions", ["workspace_id", "created_at", "id"]
    )
    op.create_table(
        "review_history",
        sa.Column("submission_id", sa.Uuid(), sa.ForeignKey("submissions.id"), primary_key=True),
        sa.Column("revision", sa.Integer(), primary_key=True),
        sa.Column("actor", sa.String(64), nullable=False),
        sa.Column("prior_state", sa.String(24), nullable=False),
        sa.Column("state", sa.String(24), nullable=False),
        sa.Column("decision", sa.String(24), nullable=False),
        sa.Column("note", sa.String(2000)),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "(revision = 1 AND prior_state = 'pending') OR "
            "(revision > 1 AND prior_state IN ('approved', 'rejected', 'replacement_requested'))",
            name="ck_review_history_prior",
        ),
        sa.CheckConstraint(
            "(decision = 'approve' AND state = 'approved') OR "
            "(note IS NOT NULL AND btrim(note) <> '' AND "
            "((decision = 'reject' AND state = 'rejected') OR "
            "(decision = 'request_replacement' AND state = 'replacement_requested')))",
            name="ck_review_history_decision",
        ),
    )
    op.execute("""
        CREATE FUNCTION prevent_review_history_changes() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'Review history is append-only' USING ERRCODE = '23514';
        END;
        $$;
    """)
    op.execute("""
        CREATE TRIGGER review_history_append_only
        BEFORE UPDATE OR DELETE OR TRUNCATE ON review_history
        FOR EACH STATEMENT EXECUTE FUNCTION prevent_review_history_changes()
    """)


def downgrade() -> None:
    op.drop_table("review_history")
    op.execute("DROP FUNCTION prevent_review_history_changes()")
    op.drop_index("ix_submission_review_inbox", table_name="submissions")
    op.drop_constraint("ck_submission_review_position", "submissions", type_="check")
    op.drop_column("submissions", "review_revision")
    op.drop_column("submissions", "review_state")
