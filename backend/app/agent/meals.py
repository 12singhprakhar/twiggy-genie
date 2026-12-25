"""Soft ranking over options already checked by commerce."""

import re
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

from app.agent.events import Suggestions

if TYPE_CHECKING:
    from app.agent.runtime import Turn

PREFERENCES = {
    "breakfast": ("South Indian", "Healthy"),
    "lunch": ("North Indian", "Biryani", "Healthy"),
    "evening snacks": ("Street Food", "Desserts"),
    "dinner": ("North Indian", "Chinese", "Biryani", "Seafood"),
}


def period(at: datetime, offset_minutes: int) -> str:
    hour = (at.astimezone(UTC) + timedelta(minutes=offset_minutes)).hour
    if 5 <= hour < 11:
        return "breakfast"
    if 11 <= hour < 16:
        return "lunch"
    if 16 <= hour < 19:
        return "evening snacks"
    return "dinner"


def request(message: str, offset_minutes: int) -> str | None:
    plain = message.casefold().strip(" .!?")
    if plain in {
        "what should i eat now",
        "suggest something for now",
        "suggest a meal",
        "suggest a meal now",
        "what should i eat",
    }:
        return period(datetime.now(UTC), offset_minutes)
    match = re.fullmatch(
        r"(?:suggest|recommend|show)(?: me)? (breakfast|lunch|evening snacks|dinner|snacks)(?: options| ideas)?",
        plain,
    )
    if match:
        return "evening snacks" if match[1] == "snacks" else match[1]
    return None


async def suggest(turn: "Turn", meal: str) -> str:
    cap = turn.cart["default_budget_paise"]
    filters = {"max_total_paise": cap} if cap is not None else {}
    result = await turn.call("search_restaurants", limit=50, **filters)
    if "error" in result:
        return turn.failure(result)
    venues = sorted(
        result["items"], key=lambda v: v["cuisine"] not in PREFERENCES[meal]
    )
    choices = []
    for venue in venues:
        eligible = next((d for d in venue["matching_dishes"] if d["eligible"]), None)
        if venue["available_now"] and eligible:
            choices.append(eligible)
        if len(choices) == 4:
            break
    if not choices:
        return turn.clarify(
            "No compatible meals are available right now. Try a different time?"
        )
    turn.emit(Suggestions(restaurants=[], dishes=choices))
    return f"Suggestions for {meal}: " + ", ".join(d["name"] for d in choices)


async def order_any(turn: "Turn", *, spicy: bool) -> str:
    matches = await turn.call(
        "search_restaurants", min_spice=3 if spicy else 0, limit=6
    )
    if "error" in matches:
        return turn.failure(matches)
    for venue in matches["items"]:
        for dish in venue["matching_dishes"]:
            if venue["available_now"] and dish["eligible"]:
                result = await turn.call(
                    "add_to_cart",
                    dish_id=dish["id"],
                    quantity=1,
                    expected_version=turn.cart["version"],
                )
                return (
                    turn.failure(result) if "error" in result else await turn.preview()
                )
    return turn.clarify(
        "Abhi koi safe dish nahi mili. Kya aap koi aur preference try karenge?"
    )
