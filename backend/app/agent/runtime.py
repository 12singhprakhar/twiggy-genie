"""Bounded, MCP-only turn execution and server-owned checkout transitions."""

import json
import re
from datetime import UTC, datetime
from uuid import uuid4

from app.agent import events as e
from app.agent import meals, preferences, provider
from app.agent.language import general_order, localize, mixed, normalize
from app.agent.policy import intent, restrictions, unresolved_allergy
from app.guardrails.commerce import tighten
from app.schemas.commerce import Limits

EDITS = {"add_to_cart", "update_cart_item", "remove_from_cart", "clear_cart"}
CONFLICT = provider.REPLIES["conflict"]


def money(value: int) -> str:
    return f"₹{value // 100}.{value % 100:02d}"


def summary(cart):
    lines = ", ".join(f"{i['quantity']} × {i['name']}" for i in cart["items"])
    return f"{lines or 'Empty cart'}. Total {money(cart['total_paise'])} including {money(cart['delivery_paise'])} delivery."


def search_args(args, limits):
    """Keep structured filters separate from literal name matching."""
    result = args.copy()
    generic = {"meal", "food", "breakfast", "lunch", "dinner", "light"}
    diet = limits.get("diet")
    if diet:
        generic.add(diet)
        if diet == "veg":
            generic.add("vegetarian")
    # Only correct a unit error corroborated by the user's parsed total.
    cap = limits.get("max_total_paise")
    if cap and result.get("max_total_paise") == cap / 100:
        result["max_total_paise"] = cap
    for key in ("query", "cuisine"):
        value = result.get(key)
        if not isinstance(value, str):
            continue
        words = value.casefold().split()
        if words and set(words) <= generic:
            result.pop(key)
        elif key == "cuisine" and words == ["dessert"]:
            result[key] = "Desserts"
    return result


class Turn:
    def __init__(self, config, history, context, pending, emit, offset=330):
        self.offset = offset
        self.cfg = config
        self.history = history
        self.ctx = context
        self.pending = pending
        self.emit = emit
        self.remaining = config.genie_max_calls
        self.notice = None
        self.options = {}
        self.venues = {}
        self.changed = False

    async def call(self, name, **args):
        if self.remaining <= 0 or name not in self.names:
            raise ValueError("Tool unavailable")
        self.remaining -= 1
        label = name.replace("_", " ").capitalize()
        self.emit(
            e.Trace(type="tool_call_start", tool=name, summary=label, status="running")
        )
        result = await self.client.call_tool(name, args)
        data = result.structuredContent
        if not isinstance(data, dict):
            raise TypeError
        self.emit(
            e.Trace(
                type="tool_call_result",
                tool=name,
                summary=label + (" declined" if result.isError else " complete"),
                status="rejected" if result.isError else "ok",
            )
        )
        if not result.isError and name in EDITS | {"view_cart"}:
            self.cart = data
            self.ctx["cart"] = data
            if name in EDITS:
                self.emit(e.Cart(cart=data))
        return data

    def clarify(self, text):
        self.ctx.update(state="CLARIFICATION_REQUIRED", question=text)
        return text

    def failure(self, data):
        code = data["error"]["code"]
        self.emit(e.Error(code=code))
        if code in {
            "CONFIRMATION_EXPIRED",
            "CONFIRMATION_REQUIRED",
            "CART_CHANGED",
            "CONFIRMATION_USED",
        }:
            return self.clarify(
                "That approval is no longer valid. Would you like a fresh preview?"
            )
        if code in {"INVALID_REQUEST", "INVALID_QUANTITY", "EMPTY_CART"}:
            return self.clarify("Which dish and quantity would you like?")
        if code == "LOCATION_REQUIRED":
            return self.clarify(
                "Please add your delivery address in your profile. Shall we retry after that?"
            )
        if code in {
            "DIET_VIOLATION",
            "ALLERGEN_UNKNOWN",
            "ALLERGEN_VIOLATION",
            "BUDGET_EXCEEDED",
            "ETA_EXCEEDED",
            "RESTAURANT_CLOSED",
        }:
            return self.clarify(code.replace("_", " ").capitalize() + ". " + CONFLICT)
        return self.clarify(
            code.replace("_", " ").capitalize()
            + ". Would you like to review your cart or order?"
        )

    def present(self, preview, high=False):
        self.pending = preview
        challenge = uuid4()
        self.ctx.update(
            state="AWAITING_HIGH_VALUE_CONFIRMATION"
            if high
            else "AWAITING_CONFIRMATION",
            challenge=str(challenge),
        )
        cart = preview["cart"]
        self.notice = e.Confirmation(
            challenge=challenge,
            high_value=high,
            total_paise=cart["total_paise"],
            **{
                k: preview[k]
                for k in (
                    "expires_at",
                    "destination",
                    "cart",
                    "requires_extra_approval",
                )
            },
        )
        if high:
            return f"High-value order warning. Confirm {money(cart['total_paise'])} a second time to place this order?"
        return f"{summary(cart)} ETA {preview['eta']['minutes']} minutes to {preview['destination']}. Confirm this order?"

    async def preview(self):
        if not self.cart["items"]:
            return summary(self.cart)
        data = await self.call("preview_order", expected_version=self.cart["version"])
        return self.failure(data) if "error" in data else self.present(data)

    async def approve(self, pending, state):
        if not pending or state not in {
            "AWAITING_CONFIRMATION",
            "AWAITING_HIGH_VALUE_CONFIRMATION",
        }:
            return self.clarify(
                "There is no active approval. Would you like a new preview?"
            )
        if datetime.fromisoformat(pending["expires_at"]) <= datetime.now(UTC):
            return self.failure({"error": {"code": "CONFIRMATION_EXPIRED"}})
        if pending["cart"] != self.cart:
            return self.failure({"error": {"code": "CART_CHANGED"}})
        self.ctx["state"] = "PLACING_ORDER"
        high = state == "AWAITING_HIGH_VALUE_CONFIRMATION"
        result = await self.call(
            "place_order",
            confirmation_id=pending["confirmation_id"],
            stage="high_value" if high else "ordinary",
            request_id=str(uuid4()),
        )
        if "error" in result:
            return self.failure(result)
        if result["state"] == "needs_high_value_approval":
            return self.present(pending, True)
        order = result["order"]
        self.ctx.update(state="ORDER_PLACED", order_id=order["order_id"], cart=None)
        self.emit(e.Order(type="order_placed", order=order))
        if self.hindi:
            return f"आपका ऑर्डर हो गया है। कुल {money(order['total_paise'])}। अनुमानित समय {order['eta']['minutes']} मिनट।"
        if self.hinglish:
            return f"Aapka order place ho gaya. Total {money(order['total_paise'])}. ETA {order['eta']['minutes']} minute."
        return f"Order {order['order_id']} placed for {money(order['total_paise'])}. ETA {order['eta']['minutes']} minutes."

    async def latest(self, action):
        page = await self.call("list_orders", limit=1)
        if "error" in page:
            return self.failure(page)
        if not page["items"]:
            return "You have no orders yet."
        key = page["items"][0]["order_id"]
        result = await self.call(
            "cancel_order" if action == "cancel" else "track_order", order_id=key
        )
        if "error" in result:
            return self.failure(result)
        self.emit(e.Order(type="order_status_updated", order=result))
        if self.hindi:
            return f"आपके ऑर्डर की स्थिति {result['status']} है। शुरुआती अनुमान {result['eta']['minutes']} मिनट था।"
        if self.hinglish:
            return f"Aapke order ka status {result['status']} hai. Original ETA {result['eta']['minutes']} minute tha."
        return f"Order {key} is {result['status']}. Original ETA {result['eta']['minutes']} minutes."

    async def run(self, client, message, action):
        self.hinglish = mixed(message)
        self.hindi = bool(re.search(r"[\u0900-\u097f]", message))
        answer = await self.respond(client, message, action)
        return localize(answer, self.hindi) if self.hinglish else answer

    async def respond(self, client, message, action):
        self.client = client
        tools = (await client.list_tools()).tools
        self.names = {t.name for t in tools}
        pending, self.pending = self.pending, None
        state = self.ctx.get("state")
        self.ctx.pop("challenge", None)
        question = self.ctx.pop("question", None)
        self.ctx["state"] = "IDLE"
        mode = action or intent(message)
        message = normalize(message)
        if (
            pending
            and mode == "shop"
            and re.fullmatch(
                r"(?:haan|han|maybe|okay|ok)[.!?]*", message, re.IGNORECASE
            )
        ):
            return self.clarify("Approval unclear. Would you like a fresh preview?")
        if mode == "reject":
            return "No order placed. Your cart is unchanged."
        if mode in {"track", "cancel"}:
            return await self.latest(mode)
        if unresolved_allergy(message) or self.ctx.get("unsupported_allergy"):
            self.ctx["unsupported_allergy"] = True
            return self.clarify(
                "I cannot verify that allergy from the catalogue, so ordering is paused. Which allergen label do you need verified?"
            )
        data = await self.call("view_cart")
        if "error" in data:
            return self.failure(data)
        renew = (
            mode == "approve"
            and not pending
            and question
            and "fresh preview" in question
        )
        if mode == "approve" and not renew:
            return await self.approve(pending, state)
        self.ctx["state"] = "CART_READY" if data["items"] else "IDLE"
        limits = restrictions(message, self.ctx.get("limits", {}))
        self.ctx["limits"] = limits
        if re.search(r"\bspicy\b", message, re.IGNORECASE):
            self.ctx["spice_preference"] = (
                "less spicy" if "less spicy" in message.lower() else "spicy"
            )
        current = Limits.model_validate(data["limits"])
        if tighten(current, Limits.model_validate(limits)) != current:
            result = await self.call(
                "add_to_cart",
                action="tighten_limits",
                limits=limits,
                expected_version=data["version"],
            )
            if "error" in result:
                return self.failure(result)
            self.changed = True
        if re.fullmatch(r"isko (?:do|2) kar do[.!]?", message, re.IGNORECASE):
            items = self.cart["items"]
            if len(items) != 1:
                return self.clarify(provider.REPLIES["target"])
            return await self.edit_item(items[0], quantity=2)
        swap = re.fullmatch(
            r"(.+?) hata (?:ke|kar) (?:kuch )?less spicy add karo[.!]?",
            message,
            re.IGNORECASE,
        )
        if swap:
            items = [
                x
                for x in self.cart["items"]
                if swap[1].casefold() in x["name"].casefold()
            ]
            if len(items) != 1:
                return self.clarify(provider.REPLIES["target"])
            menu = await self.call(
                "get_menu", restaurant_id=self.cart["restaurant_id"], limit=100
            )
            if "error" in menu:
                return self.failure(menu)
            choices = menu["items"]
            current_spice = next(
                (d["spice_level"] for d in choices if d["id"] == items[0]["dish_id"]), 0
            )
            existing = {x["dish_id"] for x in self.cart["items"]}
            for d in choices:
                if (
                    d["eligible"]
                    and d["id"] not in existing
                    and swap[1].casefold() not in d["name"].casefold()
                    and d["spice_level"] < current_spice
                ):
                    return await self.edit_item(items[0], replacement_dish_id=d["id"])
            return self.clarify(CONFLICT)
        if general_order(message) and not self.cart["items"]:
            return await meals.order_any(
                self, spicy="spicy" in message.casefold().split()
            )
        meal = meals.request(message, self.offset)
        if meal:
            return await meals.suggest(self, meal)
        goal = preferences.request(message)
        if goal:
            return await preferences.respond(self, goal)
        if renew or message.casefold().strip(" .!") in {
            "preview",
            "preview order",
            "show preview",
            "checkout",
            "check out",
        }:
            return await self.preview()
        if (
            re.fullmatch(r"make it (?:two|\d+)[.!]?", message, re.IGNORECASE)
            and len(self.cart["items"]) != 1
        ):
            return self.clarify(
                provider.REPLIES["target"]
                if self.cart["items"]
                else provider.REPLIES["dish"]
            )
        if re.fullmatch(
            r"(?:something|anything)(?: (?:nice|good|tasty|delicious))?[.!?]*",
            message,
            re.IGNORECASE,
        ):
            return self.clarify(provider.REPLIES["dish"])
        return await self.loop(message, provider.declarations(tools))

    async def edit_item(self, item, **changes):
        result = await self.call(
            "update_cart_item",
            dish_id=item["dish_id"],
            expected_version=self.cart["version"],
            **changes,
        )
        return self.failure(result) if "error" in result else await self.preview()

    async def loop(self, message, tools):
        info = {
            "history": [
                item
                for item in self.history[-10:]
                if item["role"] == "user" or "Confirm this order?" not in item["text"]
            ],
            "cart": self.cart,
            "limits": self.ctx.get("limits"),
            "spice_preference": self.ctx.get("spice_preference"),
            "message": message,
        }
        contents = [{"role": "user", "parts": [{"text": json.dumps(info)}]}]
        while self.remaining > 1:
            decision = await provider.decide(self.cfg, tools, contents)
            name = decision["name"]
            args = dict(decision.get("args", {}))
            if name == "finish":
                kind = args["kind"]
                if kind == "show" and self.options:
                    selected = list(self.options.values())[:5]
                    venues = [
                        {
                            **v,
                            "matching_dishes": [
                                d for d in selected if d["restaurant_id"] == key
                            ],
                        }
                        for key, v in self.venues.items()
                        if any(d["restaurant_id"] == key for d in selected)
                    ]
                    self.emit(
                        e.Suggestions(
                            restaurants=venues,
                            dishes=[
                                d
                                for d in selected
                                if d["restaurant_id"] not in self.venues
                            ],
                        )
                    )
                    prefix = "Aapke liye ye options hain:\n" if self.hinglish else ""
                    return prefix + "\n".join(
                        f"{d['name']} ({d['id']}) {money(d['price_paise'])}"
                        for d in list(self.options.values())[:5]
                    )
                if kind == "cart" or (kind == "show" and self.changed):
                    return await self.preview() if self.changed else summary(self.cart)
                return self.clarify(
                    CONFLICT if kind == "show" else provider.REPLIES[kind]
                )
            if name not in provider.ALLOWED or "request_id" in args:
                raise ValueError
            if name == "preview_order":
                return await self.preview()
            if name in EDITS:
                if name == "clear_cart" and not re.fullmatch(
                    r"(?:please )?(?:clear|empty) (?:my |the )?cart[.!]?",
                    message,
                    re.IGNORECASE,
                ):
                    return self.clarify("Do you want to clear the entire cart?")
                if name == "add_to_cart" and args.get("action", "add") not in {
                    "add",
                    "tighten_limits",
                }:
                    raise ValueError
                args["expected_version"] = self.cart["version"]
                target = args.get("replacement_dish_id") or (
                    args.get("dish_id") if name == "add_to_cart" else None
                )
                if (
                    target
                    and target not in self.options
                    and target not in message
                    and not any(i["dish_id"] == target for i in self.cart["items"])
                ):
                    return self.clarify(provider.REPLIES["dish"])
                if "limits" in args:
                    self.ctx["limits"] = tighten(
                        Limits.model_validate(self.ctx["limits"]),
                        Limits.model_validate(args["limits"]),
                    ).model_dump(exclude_none=True)
            if name in {"search_restaurants", "get_menu"}:
                if name == "search_restaurants":
                    args = search_args(args, self.ctx.get("limits") or {})
                limit = args.get("limit", 6)
                if type(limit) is not int or limit < 1:
                    raise ValueError
                args["limit"] = min(6, limit)
            result = await self.call(name, **args)
            if "error" in result:
                return self.failure(result)
            if name in EDITS:
                self.changed = True
                self.ctx["state"] = "CART_READY" if self.cart["items"] else "IDLE"
                if args.get("action") != "tighten_limits":
                    return await self.preview()
            if name in {"search_restaurants", "get_menu"}:
                for entry in result["items"]:
                    if name == "search_restaurants":
                        self.venues[entry["id"]] = entry
                    for dish in entry.get("matching_dishes", [entry]):
                        if dish.get("eligible"):
                            self.options[dish["id"]] = dish
                if not result["items"] or (name == "get_menu" and not self.options):
                    return self.clarify(CONFLICT)
            response = {"name": name, "response": result}
            if "id" in decision:
                response["id"] = decision["id"]
            contents.append({"role": "user", "parts": [{"functionResponse": response}]})
        raise ValueError("Step limit")
