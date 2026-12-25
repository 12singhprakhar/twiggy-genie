"""Include delivery in payable snapshots and persist cart retry receipts."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def snapshot(with_fee: bool) -> None:
    amount = "o.total_paise - o.delivery_paise" if with_fee else "o.total_paise"
    op.execute(f"""
        CREATE OR REPLACE FUNCTION check_order_snapshot() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE target uuid;
        BEGIN
          IF TG_TABLE_NAME='orders' THEN target:=NEW.id;
          ELSE
            IF TG_OP='UPDATE' AND NEW.order_id <> OLD.order_id THEN
              RAISE EXCEPTION 'Cannot transfer order lines' USING ERRCODE='23514';
            END IF;
            target:=COALESCE(NEW.order_id,OLD.order_id);
          END IF;
          IF EXISTS (
            SELECT FROM orders o JOIN confirmations f ON f.id=o.confirmation_id
            JOIN carts c ON c.id=o.cart_id
            LEFT JOIN order_items i ON i.order_id=o.id
            LEFT JOIN dishes d ON d.id=i.dish_id
            WHERE o.id=target GROUP BY o.id,c.id,f.id
            HAVING sum(i.quantity::numeric*i.unit_price_paise) IS DISTINCT FROM ({amount})
              OR bool_or(d.restaurant_id<>o.restaurant_id)
              OR c.restaurant_id IS DISTINCT FROM o.restaurant_id
              OR f.total_paise<>o.total_paise OR f.consumed_at IS NULL
          ) THEN RAISE EXCEPTION 'Invalid order snapshot' USING ERRCODE='23514'; END IF;
          RETURN NULL;
        END $$
    """)


def upgrade() -> None:
    op.add_column(
        "orders",
        sa.Column(
            "delivery_paise", sa.BigInteger(), server_default="0", nullable=False
        ),
    )
    op.create_check_constraint(
        "delivery", "orders", "delivery_paise>=0 AND delivery_paise<total_paise"
    )
    op.create_table(
        "cart_receipts",
        sa.Column("user_id", sa.UUID(), sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("request_id", sa.UUID(), primary_key=True),
        sa.Column("digest", sa.String(), nullable=False),
        sa.Column("result", JSONB(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    snapshot(True)


def downgrade() -> None:
    op.execute("""DO $$ BEGIN IF EXISTS(SELECT FROM orders WHERE delivery_paise<>0) THEN
      RAISE EXCEPTION 'Cannot discard historical delivery charges'; END IF; END $$""")
    snapshot(False)
    op.drop_table("cart_receipts")
    op.drop_constraint(op.f("ck_orders_delivery"), "orders", type_="check")
    op.drop_column("orders", "delivery_paise")
