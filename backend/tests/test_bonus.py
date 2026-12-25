from datetime import UTC, datetime

from app.agent.meals import period, request
from app.agent.policy import intent, restrictions, unresolved_allergy


def test_mixed_language():
    rules = restrictions("Kuch spicy veg khana order karo 300 ke andar.", {})
    assert rules["max_total_paise"] == 30000 and rules["diet"] == "veg"
    for text in ("Peanut allergy hai, kuch safe suggest karo.", "मूंगफली से एलर्जी है"):
        assert "peanut" in restrictions(text, rules)["exclude_allergens"]
        assert not unresolved_allergy(text)
    assert unresolved_allergy("Sesame allergy hai")
    assert intent("Mera order kahan tak pahucha?") == "track"
    for text in (
        "haan",
        "haan, order mat karo",
        "haan, order kar do?",
        "नहीं",
        "हाँ, लेकिन रुको",
        "Yes, don't order",
    ):
        assert intent(text) != "approve"
    assert intent("हाँ, ऑर्डर कर दो") == "approve"
    assert intent("Haan, order kar do.") == "approve"


def test_time_preferences():
    at = datetime(2026, 12, 25, 10, tzinfo=UTC)
    assert period(at, -180) == "breakfast"
    assert period(at, 330) == "lunch"
    assert period(at, 360) == "evening snacks"
    assert period(at, 540) == "dinner"
    assert request("Suggest breakfast", 540) == "breakfast"
    assert request("order dinner under 300", 330) is None
