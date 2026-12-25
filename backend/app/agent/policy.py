"""Conservative extraction for explicit constraints before any model decision."""

import re
from decimal import Decimal

from app.agent.language import APPROVALS, REJECTIONS, normalize
from app.guardrails.allergens import ALIASES, CODES, normalize_allergen
from app.guardrails.commerce import tighten
from app.schemas.commerce import Limits


def restrictions(message: str, previous: dict) -> dict:
    text = normalize(message).lower().replace("-", " ")
    extra = Limits()
    if re.search(
        r"\b(?:no|avoid|without|exclude|allergic to) nuts?\b|\bnut free\b", text
    ):
        extra.exclude_allergens.extend(["peanut", "tree_nut"])
    for diet, word in [
        ("jain", "jain"),
        ("eggetarian", "eggetarian"),
        ("veg", "veg(?:etarian)?"),
    ]:
        if re.search(rf"\b{word}\b", text.replace("non veg", "")):
            extra.diet = diet
            break
    for clause in re.split(
        r"\b(?:no|exclude|avoid(?: all)?|without|allergic to|allergy to|allergies to|allergies:|free of|cannot eat|can['\u2019]t eat|sensitive to)\s+",
        text,
    )[1:]:
        for item in re.split(r"\s*(?:,|;|/|&|\band\b|\bor\b)\s*", clause):
            item = item.removeprefix("any ").strip()
            if re.match(r"nuts?\b", item):
                extra.exclude_allergens.extend(["peanut", "tree_nut"])
            for name in CODES | set(ALIASES):
                if re.match(rf"{name.replace('_', ' ')}\b", item):
                    extra.exclude_allergens.append(normalize_allergen(name))
    for name in CODES | set(ALIASES):
        if re.search(rf"\b{name.replace('_', ' ')}\s+(?:free|allergy)\b", text):
            extra.exclude_allergens.append(normalize_allergen(name))
    for match in re.finditer(
        r"(?:under|below|budget(?: of)?|at most|up to|max(?:imum)?|within)\s*(?:₹|rs\.?|inr)?\s*(\d+(?:\.\d{1,2})?)\b(?!\s*(?:min|hour))",
        text,
    ):
        extra = tighten(extra, Limits(max_total_paise=int(Decimal(match[1]) * 100)))
    for match in re.finditer(r"(\d+)\s*min(?:ute)?s?\b", text):
        extra = tighten(extra, Limits(max_eta_minutes=int(match[1])))
    return tighten(Limits.model_validate(previous), extra).model_dump(exclude_none=True)


def unresolved_allergy(message: str) -> bool:
    """Reject explicit allergy declarations we cannot map to catalogue labels."""
    text = normalize(message).lower().replace("-", " ")
    if not re.search(r"\ballerg(?:ic|y|ies)\b", text):
        return False
    clauses = re.findall(
        r"(?:allergic to|allergy to|allergies to|allergies:)\s*([^.;!?]+)", text
    )
    if not clauses:
        return not restrictions(message, {}).get("exclude_allergens")
    labels = {key.replace("_", " ") for key in CODES | set(ALIASES)} | {"nut", "nuts"}
    for clause in clauses:
        for item in re.split(r"\s*(?:,|/|&|\band\b|\bor\b)\s*", clause):
            if not item:
                continue
            if not any(item == name or item.startswith(name + " ") for name in labels):
                return True
    return False


def intent(text: str) -> str:
    plain = text.strip().casefold().rstrip(".! ")
    if plain in APPROVALS or plain in {
        "yes",
        "yes please",
        "confirm",
        "place order",
        "place the order",
        "i confirm",
        "confirm order",
        "yes, place it",
        "approve",
    }:
        return "approve"
    if plain in REJECTIONS or plain in {
        "no",
        "no thanks",
        "reject",
        "don't order",
        "never mind",
        "stop",
        "cancel",
    }:
        return "reject"
    if re.fullmatch(
        r"(?:please )?cancel (?:my |the )?(?:last |latest )?order(?: please)?", plain
    ):
        return "cancel"
    if re.fullmatch(
        r"(?:where is|where's|track|status of|check) (?:my |the )?(?:last |latest )?order\??",
        plain,
    ) or re.fullmatch(
        r"(?:mera order (?:kahan tak (?:pahucha|pahuncha)|kahan hai)|मेरा ऑर्डर कहाँ है)\??",
        plain,
    ):
        return "track"
    return "shop"
