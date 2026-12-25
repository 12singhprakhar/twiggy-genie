import { useState, useEffect } from "react";
import { Link } from "react-router";
import { api, stream, explain } from "./session";
import { date, money, pretty, type Order, type Page } from "./types";
import { Totals } from "./Cart";
const stages = [
  "PLACED",
  "ACCEPTED",
  "PREPARING",
  "OUT_FOR_DELIVERY",
  "DELIVERED",
];
function final(order: Order) {
  return ["DELIVERED", "CANCELLED"].includes(order.status);
}
export function OrderLink({ order }: { order: Order }) {
  return (
    <Link className="card orderLink" to={"/orders/" + order.order_id}>
      <div className="row">
        <b>{pretty(order.status)}</b>
        {money(order.total_paise)}
      </div>
      {order.items.map((i) => i.quantity + " × " + i.name).join(", ")}
      <small>{date(order.events[0].occurred_at)} · View order →</small>
    </Link>
  );
}
export function Orders() {
  const [page, set] = useState<Page<Order>>(),
    [cursor, go] = useState(0),
    [error, fail] = useState(""),
    [retry, tick] = useState(0);
  useEffect(() => {
    const c = new AbortController();
    api<Page<Order>>("/orders?cursor=" + cursor, undefined, undefined, c.signal)
      .then((x) => {
        if (!c.signal.aborted) {
          set(x);
          fail("");
        }
      })
      .catch((e) => {
        if (!c.signal.aborted) fail(explain(e));
      });
    return () => c.abort();
  }, [cursor, retry]);
  return (
    <section className="page">
      <h1>Your orders</h1>
      {error ? (
        <p role="alert">
          {error} <button onClick={() => tick((n) => n + 1)}>Retry</button>
        </p>
      ) : !page ? (
        "Loading…"
      ) : page.items.length ? (
        page.items.map((o) => <OrderLink key={o.order_id} order={o} />)
      ) : (
        <p>
          No orders yet. <Link to="/browse">Find a meal</Link>
        </p>
      )}
      <div className="row">
        {cursor > 0 && <button onClick={() => go(0)}>First page</button>}
        {page?.next_cursor != null && (
          <button onClick={() => go(page.next_cursor!)}>Older orders</button>
        )}
      </div>
    </section>
  );
}
export function Track({ id }: { id: string }) {
  const [order, set] = useState<Order>(),
    [error, fail] = useState(""),
    [waiting, wait] = useState(false),
    [attempt, tick] = useState(0);
  useEffect(() => {
    const c = new AbortController();
    async function track() {
      let current: Order;
      const update = (o: Order) => {
        if (!c.signal.aborted) {
          current = o;
          set((old) =>
            !old || (o.events.length >= old.events.length && !final(old))
              ? o
              : old,
          );
          fail("");
        }
      };
      try {
        update(
          await api<Order>("/orders/" + id, undefined, undefined, c.signal),
        );
        if (c.signal.aborted || final(current!)) return;
        try {
          await stream(
            "/orders/" + id + "/stream",
            undefined,
            c.signal,
            (e) => {
              if (e.type === "order_status_updated") update(e.order);
            },
          );
        } catch {
          /* Fall back to authenticated snapshots. */
        }
        while (!c.signal.aborted && !final(current!)) {
          await new Promise((resolve) => setTimeout(resolve, 5000));
          if (!c.signal.aborted)
            update(
              await api<Order>("/orders/" + id, undefined, undefined, c.signal),
            );
        }
      } catch (e) {
        if (!c.signal.aborted) fail(explain(e));
      }
    }
    void track();
    return () => c.abort();
  }, [id, attempt]);
  async function cancel() {
    if (!confirm("Cancel this order?")) return;
    wait(true);
    try {
      set(await api<Order>("/orders/" + id + "/cancel", {}, "POST"));
      fail("");
    } catch (e) {
      fail(explain(e));
    } finally {
      wait(false);
    }
  }
  return (
    <div className="page">
      <Link to="/orders">← All orders</Link>
      <h1>Order tracking</h1>
      {error && (
        <p role="alert">
          {error} <button onClick={() => tick((n) => n + 1)}>Retry</button>
        </p>
      )}
      {order ? (
        <section className="card">
          <small>Order {id}</small>
          <h2 aria-live="polite">{pretty(order.status)}</h2>
          <ol className="tracking">
            {(order.status === "CANCELLED"
              ? order.events.map((e) => e.status)
              : stages
            ).map((s) => {
              const at = order.events.find((e) => e.status === s);
              return (
                <li key={s} className={at ? "reached" : ""}>
                  {pretty(s)} {at && <small>{date(at.occurred_at)}</small>}
                </li>
              );
            })}
          </ol>
          {order.items.map((i) => (
            <div className="row" key={i.dish_id}>
              {i.quantity} × {i.name}
              <b>{money(i.line_total_paise)}</b>
            </div>
          ))}
          <Totals cart={order} />
          {["PLACED", "ACCEPTED"].includes(order.status) && (
            <button disabled={waiting} className="secondary" onClick={cancel}>
              Cancel order
            </button>
          )}
        </section>
      ) : (
        !error && "Loading order…"
      )}
    </div>
  );
}
