"""Seed synthetic training fees for the local demo workspace."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import insert

revision = "0002_seed_training_fees"
down_revision = "0001_create_intake"

WORKSPACE = "demo"
WORKFLOW = "training_registration_v1"
FEES = (
    ("training-demo", "standard", 49900),
    ("training-demo", "student", 29900),
    ("training-advanced", "standard", 79900),
)

workspaces = sa.table("workspaces", sa.column("id", sa.String()))
configs = sa.table(
    "workflow_configs",
    sa.column("workspace_id", sa.String()),
    sa.column("workflow", sa.String()),
    sa.column("event_id", sa.String()),
    sa.column("ticket_category", sa.String()),
    sa.column("version", sa.Integer()),
    sa.column("amount_minor", sa.BigInteger()),
    sa.column("currency", sa.String()),
)


def upgrade() -> None:
    op.execute(insert(workspaces).values(id=WORKSPACE).on_conflict_do_nothing())
    op.bulk_insert(
        configs,
        [
            {
                "workspace_id": WORKSPACE,
                "workflow": WORKFLOW,
                "event_id": event_id,
                "ticket_category": category,
                "version": 1,
                "amount_minor": amount,
                "currency": "INR",
            }
            for event_id, category, amount in FEES
        ],
    )


def downgrade() -> None:
    op.execute(
        configs.delete().where(
            configs.c.workspace_id == WORKSPACE,
            configs.c.workflow == WORKFLOW,
            configs.c.version == 1,
            sa.tuple_(configs.c.event_id, configs.c.ticket_category).in_(
                [(event_id, category) for event_id, category, _ in FEES]
            ),
        )
    )
    # The workspace can have retained results. Full schema removal drops it in 0001.
    op.execute(
        workspaces.delete().where(
            workspaces.c.id == WORKSPACE,
            ~sa.exists(
                sa.select(1).select_from(configs).where(configs.c.workspace_id == WORKSPACE)
            ),
            ~sa.exists(
                sa.select(1)
                .select_from(sa.table("submissions"))
                .where(sa.column("workspace_id") == WORKSPACE)
            ),
        )
    )
