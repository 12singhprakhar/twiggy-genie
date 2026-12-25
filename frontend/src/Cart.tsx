import { useState, useEffect } from "react";
import {
  AlertTriangle,
  Clock3,
  Minus,
  Plus,
  ShoppingBag,
  ShieldCheck,
  Trash2,
  X,
  ArrowRight,
  RefreshCw,
} from "lucide-react";
import { diets, money, pretty, type Cart, type Preview } from "./types";
import { Bag } from "./Art";

export type Edit = (data: Record<string, unknown>, limits?: boolean) => void;
export function Totals({
  cart,
}: {
  cart: Pick<Cart, "subtotal_paise" | "delivery_paise" | "total_paise" | "eta">;
}) {
  return (
    <div className="totals">
      <div>
        Subtotal<span>{money(cart.subtotal_paise)}</span>
      </div>
      <div>
        Delivery<span>{money(cart.delivery_paise)}</span>
      </div>
      <div className="total">
        Total<strong>{money(cart.total_paise)}</strong>
      </div>
      {cart.eta && (
        <small>
          <Clock3 size={15} /> {cart.eta.minutes} min ·{" "}
          {cart.eta.basis === "pin" ? "Delivery pin" : "City estimate"}
        </small>
      )}
    </div>
  );
}
function Safety({ cart }: { cart: Cart }) {
  const excluded = [
    ...new Set([...cart.profile_allergens, ...cart.limits.exclude_allergens]),
  ];
  return (
    <div className="safety">
      <strong>
        <ShieldCheck />
        {diets[cart.profile_diet]}
        {cart.limits.diet && cart.limits.diet !== cart.profile_diet
          ? " · " + diets[cart.limits.diet]
          : ""}
      </strong>
      <p>
        {excluded.length
          ? "Excludes " + excluded.map(pretty).join(", ")
          : "No allergen exclusions"}
      </p>
      {cart.limits.max_eta_minutes && (
        <p>Within {cart.limits.max_eta_minutes} minutes</p>
      )}
      {cart.items.length > 0 && !cart.violations.length && (
        <p>Menu checks passed</p>
      )}
      {[...cart.violations, ...cart.warnings].map((x) => (
        <p className="warn" key={x}>
          {pretty(x)}
        </p>
      ))}
    </div>
  );
}
export function Basket({
  cart,
  busy,
  edit,
  preview,
  close,
  review,
  browse,
  refresh,
}: {
  cart?: Cart;
  busy: boolean;
  edit: Edit;
  preview?: Preview;
  close: () => void;
  review: () => void;
  browse: () => void;
  refresh: () => void;
}) {
  const cap = cart?.effective_cap_paise;
  const count = cart?.items.reduce((n, i) => n + i.quantity, 0) ?? 0;
  return (
    <>
      <header>
        <h2>
          <ShoppingBag /> Your cart <span className="badge">{count}</span>
        </h2>
        <button aria-label="Refresh cart" disabled={busy} onClick={refresh}>
          <RefreshCw size={17} />
        </button>
        <button className="smallScreen" aria-label="Close cart" onClick={close}>
          <X />
        </button>
      </header>
      {!cart ? (
        <p>Checking your cart…</p>
      ) : (
        <fieldset disabled={busy} className="basket">
          {count ? (
            <>
              <div className="row">
                <strong>{cart.restaurant?.name}</strong>
                <button
                  className="link"
                  onClick={() => {
                    if (confirm("Clear all cart items?"))
                      edit({ action: "clear" });
                  }}
                >
                  Clear
                </button>
              </div>
              {cart.items.map((i) => (
                <div key={i.dish_id} className="line">
                  <div className="row">
                    <b>{i.name}</b>
                    <strong>{money(i.line_total_paise)}</strong>
                  </div>
                  <div className="row">
                    <div className="qty">
                      <button
                        aria-label={"Decrease " + i.name}
                        disabled={i.quantity === 1}
                        onClick={() =>
                          edit({
                            action: "set_quantity",
                            dish_id: i.dish_id,
                            quantity: i.quantity - 1,
                          })
                        }
                      >
                        <Minus />
                      </button>
                      {i.quantity}
                      <button
                        aria-label={"Increase " + i.name}
                        onClick={() =>
                          edit({
                            action: "set_quantity",
                            dish_id: i.dish_id,
                            quantity: i.quantity + 1,
                          })
                        }
                      >
                        <Plus />
                      </button>
                    </div>
                    <small>{money(i.unit_price_paise)} each</small>
                    <button
                      aria-label={"Remove " + i.name}
                      onClick={() =>
                        edit({ action: "remove", dish_id: i.dish_id })
                      }
                    >
                      <Trash2 size={16} />
                    </button>
                  </div>
                </div>
              ))}
              <Totals cart={cart} />
            </>
          ) : (
            <div className="empty">
              <Bag />
              <h3>Your cart is empty</h3>
              <p>Ask Genie for a meal or explore nearby restaurants.</p>
              <button className="link" onClick={browse}>
                Browse restaurants <ArrowRight size={16} />
              </button>
            </div>
          )}
          <details className="limit" key={cart.version}>
            <summary>
              Budget{" "}
              <b>
                {cap != null
                  ? money(cap)
                  : cart.default_budget_paise != null
                    ? money(cart.default_budget_paise) + " preferred"
                    : "Set limit"}
              </b>
            </summary>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                const value = new FormData(e.currentTarget).get("cap");
                edit(
                  {
                    mode: "replace",
                    limits: {
                      max_total_paise: value
                        ? Math.round(Number(value) * 100)
                        : null,
                      max_eta_minutes: cart.limits.max_eta_minutes,
                    },
                  },
                  true,
                );
              }}
            >
              <label>
                Cart maximum (₹)
                <input
                  name="cap"
                  type="number"
                  min="0"
                  max="10000000"
                  step=".01"
                  defaultValue={cap != null ? cap / 100 : ""}
                  placeholder="No hard cap"
                />
              </label>
              <button className="secondary">Save</button>
            </form>
            <small>
              Includes delivery. Leave blank to remove the cart limit. Genie
              keeps stricter chat limits.
            </small>
          </details>
          {cap != null && (
            <small>
              {money(Math.abs(cap - cart.total_paise))}{" "}
              {cart.total_paise > cap ? "over budget" : "remaining"}
            </small>
          )}
          <Safety cart={cart} />
          <button
            className="primary"
            disabled={!count || !!cart.violations.length}
            onClick={review}
          >
            {preview ? "View confirmation" : "Review order"}
            <ArrowRight />
          </button>
        </fieldset>
      )}
    </>
  );
}

export function Approval({
  value,
  busy,
  act,
  renew,
}: {
  value: Preview;
  busy: boolean;
  act: (action: "approve" | "reject") => void;
  renew: () => void;
}) {
  const [now, tick] = useState(Date.now);
  useEffect(() => {
    const timer = setInterval(() => tick(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);
  const seconds = Math.ceil((Date.parse(value.expires_at) - now) / 1000);
  const c = value.cart;
  return (
    <section className="approval" id="approval">
      <small>
        {seconds > 0
          ? "Expires in " +
            Math.floor(seconds / 60) +
            ":" +
            String(seconds % 60).padStart(2, "0")
          : "Preview expired"}
      </small>
      <h2>
        {value.high_value ? "Confirm high-value order" : "Review your order"}
      </h2>
      {(value.requires_extra_approval || value.high_value) && (
        <p className="warn">
          <AlertTriangle /> Above ₹2,000.{" "}
          {value.high_value
            ? "This second approval places the order."
            : "You’ll need to confirm twice."}
        </p>
      )}
      <h3>{c.restaurant?.name}</h3>
      <p>Deliver to {value.destination}</p>
      {c.items.map((i) => (
        <div className="row" key={i.dish_id}>
          <span>
            {i.quantity} × {i.name}
          </span>
          {money(i.line_total_paise)}
        </div>
      ))}
      <Totals cart={c} />
      <Safety cart={c} />
      <div className="actions">
        <button
          disabled={busy}
          className="secondary"
          onClick={() => act("reject")}
        >
          Reject
        </button>
        {seconds > 0 ? (
          <button
            className="primary"
            disabled={busy}
            onClick={() => act("approve")}
          >
            {value.high_value
              ? "Confirm again"
              : value.requires_extra_approval
                ? "Continue"
                : "Place order"}{" "}
            · {money(value.total_paise)}
          </button>
        ) : (
          <button disabled={busy} className="primary" onClick={renew}>
            Refresh preview
          </button>
        )}
      </div>
    </section>
  );
}
