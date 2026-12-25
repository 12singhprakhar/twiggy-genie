from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel

from app.schemas.commerce import CartView, DishView, Match, OrderView


class Start(BaseModel):
    type: Literal["message_start"] = "message_start"
    conversation_id: UUID


class Delta(BaseModel):
    type: Literal["text_delta"] = "text_delta"
    text: str


class Trace(BaseModel):
    type: Literal["tool_call_start", "tool_call_result"]
    tool: str
    summary: str
    status: Literal["running", "ok", "rejected"]


class Cart(BaseModel):
    type: Literal["cart_updated"] = "cart_updated"
    cart: CartView


class Confirmation(BaseModel):
    type: Literal["confirmation_required"] = "confirmation_required"
    challenge: UUID
    high_value: bool
    expires_at: datetime
    total_paise: int
    destination: str
    cart: CartView
    requires_extra_approval: bool


class Order(BaseModel):
    type: Literal["order_placed", "order_status_updated"]
    order: OrderView


class Suggestions(BaseModel):
    type: Literal["recommendations"] = "recommendations"
    restaurants: list[Match]
    dishes: list[DishView]


class Error(BaseModel):
    type: Literal["error"] = "error"
    code: str


class Usage(BaseModel):
    type: Literal["model_usage"] = "model_usage"
    provider: str
    model: str
    requests: list[dict[str, int | None]]


class Done(BaseModel):
    type: Literal["done"] = "done"


type Event = (
    Start
    | Delta
    | Trace
    | Cart
    | Confirmation
    | Order
    | Suggestions
    | Error
    | Usage
    | Done
)


def encode(event: Event) -> str:
    return f"event: {event.type}\ndata: {event.model_dump_json()}\n\n"
