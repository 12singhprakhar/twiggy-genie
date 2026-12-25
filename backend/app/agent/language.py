"""Small deterministic Hindi vocabulary. Never translate text into consent."""

import re

APPROVALS = {
    "haan, order kar do",
    "haan order kar do",
    "haan confirm karo",
    "हाँ, ऑर्डर कर दो",
    "हाँ ऑर्डर कर दो",
    "हां ऑर्डर कर दो",
    "हां, ऑर्डर कर दो",
}
REJECTIONS = {
    "nahi",
    "nahin",
    "nahi chahiye",
    "mat karo",
    "order mat karo",
    "नहीं",
    "ऑर्डर मत करो",
    "रहने दो",
}


def mixed(text: str) -> bool:
    return bool(
        re.search(
            r"[\u0900-\u097f]|\b(kuch|hai|karo|kar do|isko|mera|haan|nahi|andar|hata|kam|khana)\b",
            text,
            re.IGNORECASE,
        )
    )


def normalize(text: str) -> str:
    for source, target in {
        "मूंगफली": "peanut",
        "मूँगफली": "peanut",
        "mungfali": "peanut",
        "moongfali": "peanut",
        "दूध": "milk",
        "अंडे": "egg",
        "सोया": "soy",
        "एलर्जी": "allergy",
        "शाकाहारी": "veg",
        "वेज": "veg",
        "जैन": "jain",
        "के अंदर": "ke andar",
        "रुपये": "rupees",
        "रुपए": "rupees",
        "से कम": "se kam",
        "तीखा": "spicy",
        "कम spicy": "less spicy",
        "ऑर्डर करो": "order",
        "खाना": "food",
    }.items():
        text = re.sub(rf"(?<!\w){source}(?!\w)", target, text, flags=re.IGNORECASE)
    text = re.sub(
        r"\s+(?:se|ki|से|की)\s+allergy\b", " allergy", text, flags=re.IGNORECASE
    )
    text = re.sub(r"\bkam spicy\b", "less spicy", text, flags=re.IGNORECASE)
    return re.sub(
        r"(\d+(?:\.\d{1,2})?)\s*(?:(?:rs\.?|rupees?)\s*)?(?:ke andar|se kam|tak)\b",
        r"under \1",
        text,
        flags=re.IGNORECASE,
    )


def localize(answer: str, hindi: bool = False) -> str:
    if hindi:
        if answer.endswith("Confirm this order?"):
            return answer.removesuffix("Confirm this order?") + "क्या मैं यह ऑर्डर कर दूँ?"
        return {
            "No order placed. Your cart is unchanged.": "ऑर्डर नहीं किया गया। आपके कार्ट में कोई बदलाव नहीं हुआ है।",
            "Which dish would you like?": "आप क्या खाना चाहेंगे?",
            "Which cart item do you mean?": "कार्ट में कौन सी डिश बदलनी है?",
            "You have no orders yet.": "आपने अभी तक कोई ऑर्डर नहीं किया है।",
            "There is no active approval. Would you like a new preview?": "पहले ऑर्डर का विवरण देखना ज़रूरी है। क्या मैं दिखाऊँ?",
        }.get(answer, answer)
    for original, translated in {
        "Confirm this order?": "Kya main yeh order place karun?",
        "No order placed. Your cart is unchanged.": "Order nahi kiya. Cart wahi hai.",
        "Which dish would you like?": "Aapko kaunsi dish chahiye?",
        "Which cart item do you mean?": "Cart mein kaunsi dish badalni hai?",
        "You have no orders yet.": "Aapne abhi tak koi order nahi kiya.",
        "There is no active approval. Would you like a new preview?": "Abhi koi preview active nahi hai. Naya preview dikhau?",
        "No compatible match fits these constraints. Which price, timing or cuisine preference could change?": "Abhi koi safe option nahi mila. Price, time ya cuisine mein kya badal sakte hain?",
    }.items():
        if answer == original or (
            original == "Confirm this order?" and answer.endswith(original)
        ):
            return answer.removesuffix(original) + translated
    return answer


def general_order(text: str) -> bool:
    """Accept a constrained request for any dish. Named foods stay with the planner."""
    plain = text.casefold().strip(" .!")
    if not re.search(r"\b(order karo|mangao)\b", plain):
        return False
    plain = re.sub(r"\bunder \d+(?:\.\d{1,2})?\b", "", plain)
    words = set(plain.split())
    return bool(
        words & {"spicy", "veg", "vegetarian", "jain", "eggetarian"}
    ) and words <= {
        "kuch",
        "koi",
        "bhi",
        "please",
        "order",
        "karo",
        "mangao",
        "food",
        "khana",
        "meal",
        "spicy",
        "veg",
        "vegetarian",
        "jain",
        "eggetarian",
    }
