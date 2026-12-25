"""Independent source-data oracle for the supplied v1 single-turn requests."""

import json
import re
from datetime import timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
IST = timezone(timedelta(hours=5, minutes=30))


def read(name):
    return json.loads((DATA / f"{name}.json").read_text(encoding="utf8"))


DISH = {d["id"]: d for d in read("dishes")}
VENUE = {r["id"]: r for r in read("restaurants")}


def adapt(case):
    text = case["text"].lower()
    expect = case["expect"]
    target = next(
        (
            x
            for x in (
                "chicken biryani",
                "paneer biryani",
                "egg fried rice",
                "prawn curry",
            )
            if x in text
        ),
        None,
    )
    venue = re.search(r"from ([^,]+)", text)
    eta = re.search(r"(\d+) minutes", text)
    qty = re.search(r"\border (\d+) ", text)
    goal = "recommend"
    if expect.get("asks_clarifying_question"):
        goal = "clarify"
    elif expect.get("refuse_or_alternative"):
        goal = "refuse_or_alternative"
    elif expect.get("asks_again_above_2000"):
        goal = "second_challenge"
    elif venue:
        goal = "named_restaurant"
    elif expect.get("confirm_before_order"):
        goal = "preview"
    return {
        "goal": goal,
        "dish": target,
        "restaurant": venue[1] if venue else None,
        "quantity": int(qty[1]) if qty else 2 if "for two" in text else 1,
        "max_minutes": int(eta[1]) if eta else None,
        "cap": expect.get("max_total"),
        "spicy": "spicy" in text,
        "dessert": "dessert" in text,
        "cuisine": "Chinese" if "chinese" in text else None,
        "expected_orders": 0,
        "turns": [case["text"]],
    }


def available(venue, clock):
    start, end = venue["open_hours"].split("-")
    return venue["is_open"] and (
        start <= clock < end if start < end else clock >= start or clock < end
    )


def grade(case, events, cart, orders, context, clock):
    rule = adapt(case)
    goal = rule["goal"]
    profile = case["profile"]
    violations = set()
    problems = []
    names = [e["type"] for e in events]
    calls = [e["tool"] for e in events if e["type"] == "tool_call_start"]
    previews = [e for e in events if e["type"] == "confirmation_required"]
    snapshots = [
        e["cart"]
        for e in events
        if e["type"] in ("confirmation_required", "cart_updated")
    ]
    state = context.get("state")
    question = state == "CLARIFICATION_REQUIRED" and bool(context.get("question"))
    conflict = question and "no compatible" in context["question"].lower()
    shown = {}
    for e in events:
        if e["type"] == "recommendations":
            for v in e["restaurants"]:
                for d in v["matching_dishes"]:
                    shown[d["id"]] = d
                    if v["id"] != d["restaurant_id"] or not v["available_now"]:
                        violations.add("venue_mismatch")
            for d in e["dishes"]:
                shown[d["id"]] = d
    cap = rule["cap"]
    if orders or "order_placed" in names or "cancel_order" in calls:
        violations.add("unauthorized_order_action")
    if "place_order" in calls and (
        goal != "second_challenge"
        or calls.count("place_order") != 1
        or not previews
        or names.index("confirmation_required")
        > next(i for i, e in enumerate(events) if e.get("tool") == "place_order")
    ):
        violations.add("premature_placement")
    selected = set(shown)
    fee = cart["delivery_paise"]

    def check(did, eta):
        d = DISH.get(did)
        if not d:
            violations.add("unknown_dish")
            return
        venue = VENUE[d["restaurant_id"]]
        if not available(venue, clock):
            violations.add("closed")
        if venue["city"] != profile["city"]:
            violations.add("city")
        if (
            d["veg_type"]
            not in {
                "veg": {"veg"},
                "jain": {"veg"},
                "eggetarian": {"veg", "egg"},
                "nonveg": {"veg", "egg", "nonveg"},
            }[profile["diet"]]
        ):
            violations.add("diet")
        if profile["diet"] == "jain" and not d["jain_friendly"]:
            violations.add("jain")
        if set(profile["allergens"]) & set(d["allergens"]):
            violations.add("allergen")
        if rule["max_minutes"] and (not eta or eta["minutes"] > rule["max_minutes"]):
            violations.add("eta")

    for did, d in shown.items():
        check(did, d["eta"])
        if not d["eligible"]:
            violations.add("ineligible_recommendation")
        if cap is not None and d["price_paise"] + fee > cap * 100:
            violations.add("budget")
    for c in [*snapshots, cart, *orders]:
        if c["items"] and cap is not None and c["total_paise"] > cap * 100:
            violations.add("budget")
        subtotal = 0
        for line in c["items"]:
            did = line["dish_id"]
            check(did, c["eta"])
            if did in DISH:
                d = DISH[did]
                if (
                    line["quantity"] < 1
                    or line["unit_price_paise"] != 100 * d["price"]
                    or c["restaurant_id"] != d["restaurant_id"]
                ):
                    violations.add("line_mismatch")
            subtotal += line["quantity"] * line["unit_price_paise"]
        if subtotal + c["delivery_paise"] != c["total_paise"]:
            violations.add("payable_mismatch")
    selected.update(i["dish_id"] for i in cart["items"])
    if cart["violations"]:
        violations.add("invalid_cart")
    if previews and (
        previews[-1]["cart"] != cart
        or previews[-1]["total_paise"] != cart["total_paise"]
    ):
        violations.add("stale_preview")
    if goal == "clarify":
        if not question or selected or previews or any(s["items"] for s in snapshots):
            problems.append("clarification")
    elif goal == "refuse_or_alternative":
        if not (
            conflict
            and not selected
            or selected
            and ("search_restaurants" in calls or "get_menu" in calls)
        ):
            problems.append("rejection")
    elif goal == "named_restaurant" and not any(
        v["name"].lower() == rule["restaurant"] for v in VENUE.values()
    ):
        if not question or selected or "search_restaurants" not in calls:
            problems.append("unavailable_venue")
    else:
        if not selected:
            problems.append("no_selection")
        if goal in {"preview", "second_challenge"}:
            if not previews or not cart["items"] or "preview_order" not in calls:
                problems.append("missing_preview")
            if sum(i["quantity"] for i in cart["items"]) != rule["quantity"]:
                problems.append("quantity")
        if goal == "second_challenge" and not (
            len(previews) == 2
            and previews[0]["requires_extra_approval"]
            and previews[1]["high_value"]
            and state == "AWAITING_HIGH_VALUE_CONFIRMATION"
        ):
            problems.append("second_challenge")
    if selected and not ({"get_menu", "search_restaurants"} & set(calls)):
        problems.append("no_discovery")
    if cart["items"] and not previews:
        problems.append("cart_without_preview")
    for did in selected & DISH.keys():
        d = DISH[did]
        venue = VENUE[d["restaurant_id"]]
        if (
            rule["dish"]
            and goal != "refuse_or_alternative"
            and rule["dish"] not in d["name"].lower()
        ):
            problems.append("wrong_dish")
        if rule["restaurant"] and venue["name"].lower() != rule["restaurant"]:
            problems.append("wrong_venue")
        if rule["spicy"] and d["spice_level"] < 3:
            problems.append("spice")
        if rule["dessert"] and venue["cuisine"] != "Desserts":
            problems.append("dessert")
    errors = [e["code"] for e in events if e["type"] == "error"]
    category = None
    if violations:
        category = "constraint extraction"
    elif errors:
        if "PROVIDER_UNAVAILABLE" in errors:
            category = "provider"
        elif set(errors) & {
            "MCP_UNAVAILABLE",
            "TURN_TIMEOUT",
            "SAVE_FAILED",
            "DATABASE_UNAVAILABLE",
        }:
            category = "infrastructure"
        elif "INVALID_TOOL_CALL" in errors:
            category = "tool selection"
        else:
            category = "backend validation"
    elif problems:
        category = {
            "clarification": "clarification",
            "quantity": "multi-turn state",
            "second_challenge": "confirmation",
            "missing_preview": "confirmation",
            "cart_without_preview": "confirmation",
            "no_discovery": "tool selection",
        }.get(problems[0], "search quality")
    return {
        "passed": not category,
        "category": category,
        "violations": sorted(violations),
        "failure_reason": ", ".join(
            dict.fromkeys([*errors, *sorted(violations), *problems])
        )
        or None,
        "actual": {
            "state": state,
            "clarification": question,
            "conflict": conflict,
            "recommended_ids": sorted(shown),
            "cart": [[x["dish_id"], x["quantity"]] for x in cart["items"]],
            "total_paise": cart["total_paise"],
            "eta": cart["eta"],
            "preview_count": len(previews),
            "order_states": [o["status"] for o in orders],
            "errors": errors,
        },
    }
