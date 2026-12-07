"""Claim payment references per workspace and provider and seed from saved results."""

import sqlalchemy as sa
from alembic import op

revision = "0004_payment_reference_claims"
down_revision = "0003_reviewer_decisions"

# Pre-M2.2 intake only had the synthetic training preset.
LEGACY_PROVIDER_NAMESPACE = "training-demo"


def upgrade() -> None:
    claims = op.create_table(
        "payment_reference_claims",
        sa.Column("workspace_id", sa.String(64), sa.ForeignKey("workspaces.id"), primary_key=True),
        sa.Column("provider_namespace", sa.String(64, collation="C"), primary_key=True),
        sa.Column("reference", sa.String(64, collation="C"), primary_key=True),
        sa.Column("external_registration_id", sa.String(64, collation="C"), nullable=False),
    )
    submissions = sa.table(
        "submissions",
        sa.column("id"),
        sa.column("workspace_id"),
        sa.column("external_registration_id"),
        sa.column("created_at"),
    )
    extractions = sa.table("extraction_results", sa.column("submission_id"), sa.column("reference"))
    reference = extractions.c.reference.collate("C")
    # Pick a single owner for any existing collisions, without changing saved results.
    earliest = (
        sa.select(
            submissions.c.workspace_id,
            op.inline_literal(LEGACY_PROVIDER_NAMESPACE),
            reference,
            submissions.c.external_registration_id,
        )
        .join(extractions, extractions.c.submission_id == submissions.c.id)
        .where(extractions.c.reference.is_not(None))
        .distinct(submissions.c.workspace_id, reference)
        .order_by(submissions.c.workspace_id, reference, submissions.c.created_at, submissions.c.id)
    )
    op.execute(
        claims.insert().from_select(
            ["workspace_id", "provider_namespace", "reference", "external_registration_id"],
            earliest,
        )
    )


def downgrade() -> None:
    op.drop_table("payment_reference_claims")
