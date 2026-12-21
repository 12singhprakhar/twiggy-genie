"""Enforce cart revisions, restaurant consistency and order totals."""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION revise_cart() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF NEW.user_id <> OLD.user_id THEN
            RAISE EXCEPTION 'Cart owner is immutable' USING ERRCODE='23514';
          END IF;
          NEW.version := OLD.version + 1;
          NEW.updated_at := clock_timestamp();
          UPDATE confirmations SET invalidated_at=NEW.updated_at
            WHERE cart_id=OLD.id AND consumed_at IS NULL AND invalidated_at IS NULL;
          RETURN NEW;
        END $$
    """)
    op.execute(
        "CREATE TRIGGER revise_cart BEFORE UPDATE ON carts FOR EACH ROW EXECUTE FUNCTION revise_cart()"
    )
    op.execute("""
        CREATE FUNCTION touch_cart() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF TG_OP='UPDATE' AND OLD IS NOT DISTINCT FROM NEW THEN RETURN NULL; END IF;
          IF TG_OP='UPDATE' AND OLD.cart_id <> NEW.cart_id THEN
            RAISE EXCEPTION 'Cannot transfer a cart line' USING ERRCODE='23514';
          END IF;
          UPDATE carts SET updated_at=clock_timestamp()
            WHERE id=COALESCE(NEW.cart_id, OLD.cart_id);
          RETURN NULL;
        END $$
    """)
    for table in ("cart_items", "cart_allergens"):
        op.execute(f"""CREATE TRIGGER touch_cart AFTER INSERT OR UPDATE OR DELETE ON {table}
            FOR EACH ROW EXECUTE FUNCTION touch_cart()""")
    op.execute("""
        CREATE FUNCTION check_cart_venue() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF EXISTS (
            SELECT FROM carts c JOIN cart_items i ON c.id=i.cart_id
            JOIN dishes d ON d.id=i.dish_id WHERE c.id=NEW.id
            AND c.restaurant_id IS DISTINCT FROM d.restaurant_id
          ) THEN RAISE EXCEPTION 'Cart restaurant mismatch' USING ERRCODE='23514'; END IF;
          RETURN NULL;
        END $$
    """)
    op.execute("""CREATE CONSTRAINT TRIGGER cart_venue AFTER UPDATE ON carts
        DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION check_cart_venue()""")
    op.execute("""
        CREATE FUNCTION keep_source_venue() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF NEW.restaurant_id <> OLD.restaurant_id THEN
            RAISE EXCEPTION 'Cannot reassign source dish' USING ERRCODE='23514';
          END IF;
          RETURN NEW;
        END $$
    """)
    op.execute("""CREATE TRIGGER keep_source_venue BEFORE UPDATE OF restaurant_id ON dishes
        FOR EACH ROW EXECUTE FUNCTION keep_source_venue()""")
    op.execute("""
        CREATE FUNCTION check_order_snapshot() RETURNS trigger LANGUAGE plpgsql AS $$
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
            HAVING sum(i.quantity::numeric*i.unit_price_paise) IS DISTINCT FROM o.total_paise
              OR bool_or(d.restaurant_id<>o.restaurant_id)
              OR c.restaurant_id IS DISTINCT FROM o.restaurant_id
              OR f.total_paise<>o.total_paise OR f.consumed_at IS NULL
          ) THEN RAISE EXCEPTION 'Invalid order snapshot' USING ERRCODE='23514'; END IF;
          RETURN NULL;
        END $$
    """)
    for table, actions in (
        ("orders", "INSERT OR UPDATE"),
        ("order_items", "INSERT OR UPDATE OR DELETE"),
    ):
        op.execute(f"""CREATE CONSTRAINT TRIGGER verify_snapshot AFTER {actions} ON {table}
            DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION check_order_snapshot()""")


def downgrade() -> None:
    for table, trigger in (
        ("order_items", "verify_snapshot"),
        ("orders", "verify_snapshot"),
        ("dishes", "keep_source_venue"),
        ("carts", "cart_venue"),
        ("cart_items", "touch_cart"),
        ("cart_allergens", "touch_cart"),
        ("carts", "revise_cart"),
    ):
        op.execute(f"DROP TRIGGER {trigger} ON {table}")
    for name in (
        "check_order_snapshot",
        "keep_source_venue",
        "check_cart_venue",
        "touch_cart",
        "revise_cart",
    ):
        op.execute(f"DROP FUNCTION {name}()")
