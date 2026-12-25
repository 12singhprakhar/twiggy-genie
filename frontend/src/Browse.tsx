import { useEffect, useState } from "react";
import {
  Star,
  Search,
  Plus,
  Utensils,
  Salad,
  Soup,
  ChefHat,
  Clock3,
} from "lucide-react";
import { api, explain } from "./session";
import { money, pretty, type Page, type Dish, type Match } from "./types";

export type Shop = { add: (id: string) => void; busy: boolean };
export function Meal({ dish, shop }: { dish: Dish; shop: Shop }) {
  const Icon = dish.veg_type === "veg" ? Salad : Soup;
  return (
    <article className="meal">
      <span className="foodIcon">
        <Icon />
      </span>
      <div>
        <b>{dish.name}</b>
        <p>
          {pretty(dish.veg_type)}
          {dish.jain_friendly ? " · Jain friendly" : ""} · Spice{" "}
          {dish.spice_level}/5 · ★ {dish.rating}
        </p>
        <p>
          {dish.allergens.length
            ? "Contains " + dish.allergens.map(pretty).join(", ")
            : "No listed allergens"}{" "}
          · {dish.prep_minutes} min prep
          {dish.eta ? " · " + dish.eta.minutes + " min ETA" : ""}
        </p>
        {!dish.eligible && (
          <small className="warn">{dish.reasons.map(pretty).join(", ")}</small>
        )}
      </div>
      <div className="price">
        {money(dish.price_paise)}
        <button
          className="secondary"
          disabled={shop.busy || !dish.eligible}
          onClick={() => shop.add(dish.id)}
          aria-label={"Add " + dish.name}
        >
          <Plus size={14} /> Add
        </button>
      </div>
    </article>
  );
}
export function Restaurant({ match, shop }: { match: Match; shop: Shop }) {
  const [menu, set] = useState<Page<Dish>>(),
    [loading, load] = useState(false),
    [error, fail] = useState("");
  async function more(cursor = 0) {
    load(true);
    fail("");
    try {
      const page = await api<Page<Dish>>(
        "/restaurants/" + match.id + "/menu?cursor=" + cursor,
      );
      set({
        items: [...(menu?.items ?? []), ...page.items],
        next_cursor: page.next_cursor,
      });
    } catch (e) {
      fail(explain(e));
    } finally {
      load(false);
    }
  }
  return (
    <section className="card restaurant">
      <div className="row">
        <div>
          <h3>
            <ChefHat />
            {match.name}
          </h3>
          <p>
            {match.cuisine} · {match.city} · {match.available_now ? "Open" : "Closed"}{" "}
            · {match.open_hours}
          </p>
        </div>
        <span className="rating">
          <Star size={15} fill="currentColor" />
          {match.rating}
        </span>
      </div>
      <small>
        <Clock3 size={15} />{" "}
        {match.eta ? match.eta.minutes + " min ETA" : "ETA unavailable"} · From{" "}
        {money(match.from_price_paise)}
      </small>
      {(menu?.items ?? match.matching_dishes.slice(0, 3)).map((d) => (
        <Meal key={d.id} dish={d} shop={shop} />
      ))}
      {error && <p role="alert">{error}</p>}
      <div className="row">
        <button
          className="link"
          disabled={loading}
          onClick={() => (menu ? set(undefined) : more())}
        >
          {loading ? "Loading…" : menu ? "Hide full menu" : "View full menu"}
        </button>
        {menu?.next_cursor != null && (
          <button
            className="link"
            disabled={loading}
            onClick={() => more(menu.next_cursor!)}
          >
            More dishes
          </button>
        )}
      </div>
    </section>
  );
}
export function Browse({ shop, version }: { shop: Shop; version?: number }) {
  const [query, search] = useState("open_only=false"),
    [page, set] = useState<Page<Match>>(),
    [error, fail] = useState(""),
    [retry, tick] = useState(0);
  useEffect(() => {
    const c = new AbortController();
    async function fetchPage() {
      try {
        set(undefined);
        fail("");
        const data = await api<Page<Match>>(
          "/restaurants?limit=8&" + query,
          undefined,
          undefined,
          c.signal,
        );
        if (!c.signal.aborted) set(data);
      } catch (e) {
        if (!c.signal.aborted) fail(explain(e));
      }
    }
    void fetchPage();
    return () => c.abort();
  }, [query, version, retry]);
  function go(cursor: number) {
    const params = new URLSearchParams(query);
    params.set("cursor", String(cursor));
    search(params.toString());
    document.querySelector(".scroll")?.scrollTo(0, 0);
  }
  return (
    <div className="page">
      <h1>Explore restaurants</h1>
      <p className="muted">
        Matches respect your profile and active cart limits. Full menus show
        unavailable dishes too.
      </p>
      <form
        className="filters"
        onSubmit={(e) => {
          e.preventDefault();
          const params = new URLSearchParams();
          new FormData(e.currentTarget).forEach((v, k) => {
            if (v)
              params.set(
                k,
                k === "max_total_paise"
                  ? String(Math.round(Number(v) * 100))
                  : String(v),
              );
          });
          search(params.toString());
          tick((n) => n + 1);
        }}
      >
        <input
          aria-label="Restaurant or dish"
          name="query"
          placeholder="Restaurant or dish"
        />
        <input aria-label="Cuisine" name="cuisine" placeholder="Cuisine" />
        <select aria-label="Availability" name="open_only">
          <option value="false">All hours</option>
          <option value="true">Open now</option>
        </select>
        <input
          aria-label="Budget"
          type="number"
          min="0"
          name="max_total_paise"
          placeholder="Max ₹"
        />
        <input
          aria-label="Maximum minutes"
          type="number"
          min="1"
          name="max_eta_minutes"
          placeholder="Max min"
        />
        <select name="min_rating" aria-label="Rating">
          <option value="">Any rating</option>
          <option value="4">4+ stars</option>
          <option value="4.5">4.5+ stars</option>
        </select>
        <button className="primary">
          <Search /> Search
        </button>
      </form>
      {error ? (
        <p role="alert">
          {error} <button onClick={() => tick((n) => n + 1)}>Retry</button>
        </p>
      ) : !page ? (
        <p>Checking menus…</p>
      ) : !page.items.length ? (
        <div className="empty">
          <Utensils /> No matching meals. Try a different cuisine or delivery
          time.
        </div>
      ) : (
        page.items.map((m) => <Restaurant match={m} key={m.id} shop={shop} />)
      )}
      <div className="row">
        {Number(new URLSearchParams(query).get("cursor")) > 0 && (
          <button className="secondary" onClick={() => go(0)}>
            First page
          </button>
        )}
        {page?.next_cursor != null && (
          <button className="secondary" onClick={() => go(page.next_cursor!)}>
            More restaurants
          </button>
        )}
      </div>
    </div>
  );
}
