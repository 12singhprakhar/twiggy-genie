"""Protect confirmation bindings and historical purchase terms."""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION guard_confirmation() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF TG_OP = 'UPDATE' THEN
            IF (to_jsonb(NEW) - 'consumed_at' - 'invalidated_at')
               IS DISTINCT FROM (to_jsonb(OLD) - 'consumed_at' - 'invalidated_at')
               OR OLD.consumed_at IS NOT NULL OR OLD.invalidated_at IS NOT NULL THEN
              RAISE EXCEPTION 'Confirmation is immutable' USING ERRCODE='23514';
            END IF;
          END IF;
          -- Invalidation comes from the cart trigger and must also work after expiry.
          IF NEW.invalidated_at IS NULL THEN
            PERFORM 1 FROM carts WHERE id=NEW.cart_id AND user_id=NEW.user_id
              AND state='active' AND version=NEW.cart_version FOR UPDATE;
            IF NOT FOUND OR NEW.expires_at <= clock_timestamp() THEN
              RAISE EXCEPTION 'Stale confirmation' USING ERRCODE='23514';
            END IF;
          END IF;
          RETURN NEW;
        END $$
    """)
    op.execute("""CREATE TRIGGER guard_confirmation BEFORE INSERT OR UPDATE ON confirmations
        FOR EACH ROW EXECUTE FUNCTION guard_confirmation()""")
    op.execute("""
        CREATE FUNCTION guard_purchase() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF TG_TABLE_NAME='orders' AND TG_OP='UPDATE' THEN
            IF (to_jsonb(OLD) - 'status' - 'next_transition_at')
               IS NOT DISTINCT FROM (to_jsonb(NEW) - 'status' - 'next_transition_at') THEN
              RETURN NEW;
            END IF;
          END IF;
          RAISE EXCEPTION 'Purchase terms are immutable' USING ERRCODE='23514';
        END $$
    """)
    for table in ("orders", "order_items"):
        op.execute(f"""CREATE TRIGGER guard_purchase BEFORE UPDATE OR DELETE ON {table}
            FOR EACH ROW EXECUTE FUNCTION guard_purchase()""")


def downgrade() -> None:
    for table in ("orders", "order_items"):
        op.execute(f"DROP TRIGGER guard_purchase ON {table}")
    op.execute("DROP FUNCTION guard_purchase()")
    op.execute("DROP TRIGGER guard_confirmation ON confirmations")
    op.execute("DROP FUNCTION guard_confirmation()")
