import re

CODES = {"peanut", "tree_nut", "soy", "shellfish", "dairy", "gluten", "egg"}
ALIASES = {
    "peanuts": "peanut",
    "groundnut": "peanut",
    "groundnuts": "peanut",
    "milk": "dairy",
    "eggs": "egg",
    "soya": "soy",
    "tree_nuts": "tree_nut",
}


def label(value: str) -> str:
    return re.sub(r"[\s_-]+", "_", value.strip().casefold())


def normalize_allergen(value: str) -> str:
    key = label(value)
    code = ALIASES.get(key, key)
    if code not in CODES:
        raise ValueError("unrecognized allergen")
    return code
