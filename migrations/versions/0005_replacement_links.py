"""Link each replacement attempt to its workspace and request revision."""

import sqlalchemy as sa
from alembic import op

revision = "0005_replacement_links"
down_revision = "0004_payment_reference_claims"


def upgrade() -> None:
    op.create_unique_constraint("uq_submission_workspace_id", "submissions", ["workspace_id", "id"])
    op.create_table(
        "replacement_links",
        sa.Column("workspace_id", sa.String(64), nullable=False),
        sa.Column("original_id", sa.Uuid(), primary_key=True),
        sa.Column("request_revision", sa.Integer(), primary_key=True),
        sa.Column("replacement_id", sa.Uuid(), nullable=False, unique=True),
        sa.ForeignKeyConstraint(
            ["workspace_id", "original_id"], ["submissions.workspace_id", "submissions.id"]
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id", "replacement_id"], ["submissions.workspace_id", "submissions.id"]
        ),
        sa.ForeignKeyConstraint(
            ["original_id", "request_revision"],
            ["review_history.submission_id", "review_history.revision"],
        ),
        sa.CheckConstraint(
            "original_id <> replacement_id", name="ck_replacement_distinct_attempts"
        ),
    )


def downgrade() -> None:
    op.drop_table("replacement_links")
    op.drop_constraint("uq_submission_workspace_id", "submissions", type_="unique")
