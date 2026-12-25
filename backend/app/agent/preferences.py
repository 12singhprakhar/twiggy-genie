"""On-demand preference memory from the authenticated MCP session."""

import re
from collections import Counter
from typing import TYPE_CHECKING

from app.agent.events import Suggestions

if TYPE_CHECKING:
    from app.agent.runtime import Turn


def request(text: str) -> str | None:
    plain = text.casefold().strip(" .!?")
    if re.fullmatch(
        r"(?:please )?(?:order|get me|reorder) my usual(?: meal)?(?: under (?:₹|rs\.? ?)?\d+)?",
        plain,
    ):
        return "usual"
    if plain in {
        "what do i normally order",
        "what do i usually order",
        "my favorites",
        "my favourites",
        "my usual",
    }:
        return "summary"
    if plain in {
        "suggest something similar to my last order",
        "something like my last order",
        "similar to my last order",
    }:
        return "similar"
    return None


def summarize(rows: list[dict]) -> tuple[str, str | None]:
    dishes = Counter()
    venues = Counter()
    cuisines = Counter()
    portions = Counter()
    names = {}
    totals = []
    for order in rows:
        venues[order["restaurant_id"]] += 1
        cuisines[order["cuisine"]] += 1
        totals.append(order["total_paise"])
        portions[sum(item["quantity"] for item in order["items"])] += 1
        for item in order["items"]:
            key = item["dish_id"]
            dishes[key] += 1
            names.setdefault(key, item["name"])
    key, count = dishes.most_common(1)[0]
    usual = key if count >= 2 and list(dishes.values()).count(count) == 1 else None
    venue = venues.most_common(1)[0][0]
    name = next(r["restaurant_name"] for r in rows if r["restaurant_id"] == venue)
    favourites = ", ".join(f"{names[k]} ({n})" for k, n in dishes.most_common(3))
    summary = (
        f"Across {len(rows)} recent non-cancelled orders, your top dishes by order count were {favourites}. "
        f"Top restaurant: {name} ({venues[venue]}). Top cuisine: {cuisines.most_common(1)[0][0]}. "
        f"Spend range: ₹{min(totals) / 100:.2f}–₹{max(totals) / 100:.2f}. "
        f"Most common portion count: {portions.most_common(1)[0][0]}."
    )
    return summary, usual


async def respond(turn: "Turn", goal: str) -> str:
    page = await turn.call("list_orders", limit=30)
    if "error" in page:
        return turn.failure(page)
    rows = [r for r in page["items"] if r["status"] != "CANCELLED" and r["items"]]
    if not rows:
        return "No recent non-cancelled orders yet. Try browsing a cuisine first."
    summary, usual = summarize(rows)
    if goal == "summary":
        return summary if len(rows) > 1 else "Just one recent order so far. " + summary
    cap = turn.cart["default_budget_paise"]
    filters = {"max_total_paise": cap} if cap is not None else {}
    if goal == "similar":
        last = rows[0]
        previous = {x["dish_id"] for x in last["items"]}
        result = await turn.call(
            "search_restaurants", cuisine=last["cuisine"], limit=10, **filters
        )
        if "error" in result:
            return turn.failure(result)
        choices = [
            d
            for v in result["items"]
            for d in v["matching_dishes"]
            if d["eligible"] and d["id"] not in previous
        ][:4]
        if not choices:
            return turn.clarify(
                "No other compatible dish in that cuisine right now. Try another cuisine?"
            )
        turn.emit(Suggestions(restaurants=[], dishes=choices))
        return f"More {last['cuisine']} options like your last order: " + ", ".join(
            d["name"] for d in choices
        )
    if not usual:
        return turn.clarify(
            "No single repeat favourite yet. Which dish should I look for?"
        )
    if turn.cart["items"]:
        return turn.clarify(
            "Your cart already has food. Would you like to review it first?"
        )
    venue = next(
        r["restaurant_id"]
        for r in rows
        if any(i["dish_id"] == usual for i in r["items"])
    )
    menu = await turn.call("get_menu", restaurant_id=venue, limit=100, **filters)
    if "error" in menu:
        return turn.failure(menu)
    if not any(d["id"] == usual and d["eligible"] for d in menu["items"]):
        return turn.clarify(
            "Your usual isn't available within your current restrictions. Try something similar?"
        )
    result = await turn.call(
        "add_to_cart", dish_id=usual, quantity=1, expected_version=turn.cart["version"]
    )
    return turn.failure(result) if "error" in result else await turn.preview()
