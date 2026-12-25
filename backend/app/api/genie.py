"""Authenticated conversation storage and cancellation-aware SSE delivery."""

import asyncio
import base64
import hashlib
import hmac
import json
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID

from cryptography.fernet import Fernet
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import Field
from sqlalchemy import delete as delete_rows
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.agent import events as e
from app.agent import provider
from app.agent.client import connect
from app.agent.provider import ProviderFailure
from app.agent.runtime import Turn
from app.auth.dependencies import Config, Database, Principal
from app.models import Conversation
from app.schemas.accounts import Body
from app.schemas.commerce import CartView

router = APIRouter(prefix="/api", tags=["Genie"])


class Chat(Body):
    utc_offset_minutes: int = Field(default=330, strict=True, ge=-720, le=840)
    conversation_id: UUID
    message: str = Field(min_length=1, max_length=1500, pattern=r"\S")


class Approval(Body):
    challenge: UUID
    action: Literal["approve", "reject"]


def owned(db, user, key):
    row = db.scalar(select(Conversation).filter_by(id=key, user_id=user.id))
    if not row:
        raise HTTPException(404, "Conversation not found")
    return row


def detail(row):
    return {
        "id": row.id,
        "created_at": row.created_at,
        "context": row.context,
        "history": row.history,
    }


@router.post("/conversations", status_code=201)
def create(db: Database, user: Principal):
    row = Conversation(user_id=user.id)
    db.add(row)
    db.commit()
    return detail(row)


@router.get("/conversations")
def conversations(db: Database, user: Principal):
    return [
        {"id": key, "created_at": at, "title": (title or "")[:80]}
        for key, at, title in db.execute(
            select(
                Conversation.id,
                Conversation.created_at,
                Conversation.history[0]["text"].astext,
            )
            .filter_by(user_id=user.id)
            .order_by(Conversation.created_at.desc())
        )
    ]


@router.get("/conversations/{key}")
def retrieve(key: UUID, db: Database, user: Principal):
    return detail(owned(db, user, key))


@router.get("/conversations/{key}/history")
def history(key: UUID, db: Database, user: Principal):
    return owned(db, user, key).history


@router.delete("/conversations/{key}", status_code=204)
def delete(key: UUID, db: Database, user: Principal):
    row = owned(db, user, key)
    if row.busy_until and row.busy_until > datetime.now(UTC):
        raise HTTPException(409, "Turn in progress")
    if not db.execute(
        delete_rows(Conversation).filter_by(
            id=key, user_id=user.id, revision=row.revision
        )
    ).rowcount:
        raise HTTPException(409, "Conversation changed")
    db.commit()


def token(request):
    return request.headers["authorization"].split(" ", 1)[1]


def stream(events):
    return StreamingResponse(
        events, media_type="text/event-stream", headers={"X-Accel-Buffering": "no"}
    )


def save(engine, key, owner, revision, turn, pending, history):
    with Session(engine) as db:
        result = db.execute(
            update(Conversation)
            .filter_by(id=key, user_id=owner, revision=revision)
            .values(
                context=turn.ctx,
                history=history,
                pending=pending,
                busy_until=None,
                revision=revision + 1,
            )
        )
        if not result.rowcount:
            raise ValueError
        db.commit()


def start(request, db, user, cfg, key, message, approval=None, *, offset=330):
    request.app.state.limiter.check("chat", str(user.id), 30)
    row = owned(db, user, key)
    now = datetime.now(UTC)
    if row.busy_until and row.busy_until > now:
        raise HTTPException(409, "Turn in progress")
    if approval and str(approval.challenge) != row.context.get("challenge"):
        raise HTTPException(409, "Approval changed")
    owner = user.id
    revision = row.revision + 1
    context = dict(row.context)
    history = list(row.history)
    secret = hmac.digest(
        cfg.jwt_secret.get_secret_value().encode(),
        f"genie:{owner}:{key}".encode(),
        hashlib.sha256,
    )
    cipher = Fernet(base64.urlsafe_b64encode(secret))
    pending = json.loads(cipher.decrypt(row.pending)) if row.pending else None
    result = db.execute(
        update(Conversation)
        .filter_by(id=key, user_id=owner, revision=row.revision)
        .values(
            revision=revision,
            pending=None,
            busy_until=now + timedelta(seconds=cfg.genie_timeout + 15),
        )
    )
    if not result.rowcount:
        raise HTTPException(409, "Turn in progress")
    db.commit()
    engine = request.app.state.engine
    bearer = token(request)
    queue = asyncio.Queue()
    turn = Turn(cfg, history, context, pending, queue.put_nowait, offset)

    evaluation = user.kind == "eval"

    async def produce():
        usage = []
        handle = provider.usage.set(usage if evaluation else None)
        error = None
        answer = "I couldn't complete that step. Check your cart and latest order before retrying."
        try:
            async with asyncio.timeout(cfg.genie_timeout):
                async with connect(cfg.genie_mcp_url, bearer) as client:
                    try:
                        answer = await turn.run(
                            client, message, approval.action if approval else None
                        )
                    except ProviderFailure:
                        error = "PROVIDER_UNAVAILABLE"
                    except (KeyError, TypeError, ValueError, IndexError):
                        error = "INVALID_TOOL_CALL"
        except TimeoutError:
            error = "TURN_TIMEOUT"
        except asyncio.CancelledError:
            error = "DISCONNECTED"
            raise
        except Exception:  # noqa: BLE001 - redact transport and storage exceptions
            error = "MCP_UNAVAILABLE"
        finally:
            provider.usage.reset(handle)
            if evaluation:
                queue.put_nowait(
                    e.Usage(
                        provider="gemini"
                        if provider.GEMINI_BASE.startswith(
                            "https://generativelanguage.googleapis.com/"
                        )
                        else "compatible",
                        model=cfg.gemini_model,
                        requests=usage,
                    )
                )
            if error:
                turn.ctx.update(state="IDLE")
                turn.ctx.pop("challenge", None)
                turn.notice = turn.pending = None
                queue.put_nowait(e.Error(code=error))
            turn.ctx.pop("preview", None)
            if turn.notice:
                turn.ctx["preview"] = turn.notice.model_dump(mode="json")
            encrypted = (
                cipher.encrypt(json.dumps(turn.pending).encode()).decode()
                if turn.pending
                else None
            )
            updated = history + [
                {"role": "user", "text": message},
                {"role": "assistant", "text": answer},
            ]
            try:
                await asyncio.to_thread(
                    save, engine, key, owner, revision, turn, encrypted, updated
                )
                queue.put_nowait(e.Delta(text=answer))
                if turn.notice:
                    queue.put_nowait(turn.notice)
            except Exception:  # noqa: BLE001 - redact transport and storage exceptions
                queue.put_nowait(e.Error(code="SAVE_FAILED"))
            queue.put_nowait(e.Done())

    async def generate():
        task = asyncio.create_task(produce())
        try:
            yield e.encode(e.Start(conversation_id=key))
            while True:
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=10)
                except TimeoutError:
                    yield ": heartbeat\n\n"
                    continue
                yield e.encode(event)
                if isinstance(event, e.Done):
                    break
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    return stream(generate())


@router.post("/chat")
def chat(body: Chat, request: Request, db: Database, user: Principal, cfg: Config):
    return start(
        request,
        db,
        user,
        cfg,
        body.conversation_id,
        body.message.strip(),
        offset=body.utc_offset_minutes,
    )


@router.post("/conversations/{key}/confirm")
def confirm(
    key: UUID,
    body: Approval,
    request: Request,
    db: Database,
    user: Principal,
    cfg: Config,
):
    return start(request, db, user, cfg, key, body.action, body)


@router.get("/genie/cart")
async def cart(
    request: Request, db: Database, user: Principal, cfg: Config
) -> CartView:
    db.commit()
    try:
        async with (
            asyncio.timeout(cfg.genie_timeout),
            connect(cfg.genie_mcp_url, token(request)) as client,
        ):
            result = await client.call_tool("view_cart", {})
            return CartView.model_validate(result.structuredContent)
    except Exception:  # noqa: BLE001 - redact transport and storage exceptions
        raise HTTPException(503, "Cart unavailable") from None


@router.get("/orders/{order_id}/stream")
async def tracking(
    order_id: UUID, request: Request, db: Database, user: Principal, cfg: Config
):
    db.commit()

    async def generate():
        last = None
        try:
            async with (
                asyncio.timeout(300),
                connect(cfg.genie_mcp_url, token(request)) as client,
            ):
                for _ in range(100):
                    result = await client.call_tool(
                        "track_order", {"order_id": str(order_id)}
                    )
                    if result.isError:
                        yield e.encode(
                            e.Error(code=result.structuredContent["error"]["code"])
                        )
                        break
                    data = result.structuredContent
                    if data["status"] != last:
                        yield e.encode(e.Order(type="order_status_updated", order=data))
                        last = data["status"]
                    if last in {"DELIVERED", "CANCELLED"}:
                        break
                    yield ": heartbeat\n\n"
                    await asyncio.sleep(3)
        except Exception:  # noqa: BLE001 - redact transport and storage exceptions
            yield e.encode(e.Error(code="TRACKING_INTERRUPTED"))
        yield e.encode(e.Done())

    return stream(generate())
