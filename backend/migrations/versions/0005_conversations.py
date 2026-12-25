"""Owner scoped Genie threads with short-lived turn leases."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0005"
down_revision = "0004"


def upgrade():
    op.create_table(
        "conversations",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("history", JSONB, nullable=False),
        sa.Column("context", JSONB, nullable=False),
        sa.Column("pending", sa.String()),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("busy_until", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_conversations_user_id", "conversations", ["user_id"])


def downgrade():
    op.drop_table("conversations")
