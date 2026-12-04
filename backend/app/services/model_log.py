"""The record behind the Model logs view.

Two halves of each call meet here:

* record_sent  - what this app sent, written as the request leaves
                 (OpenAIProvider._create).
* record_received - what reached the model after the gateway was done with
                 it, written by the capture endpoint when the gateway routes
                 a model there. It is matched to the call it came from by
                 the user's text and the agent's system prompt.

Recording never gets in the way of a call: any failure here is logged and
swallowed.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import delete, select

from app.db.base import utcnow
from app.db.session import SessionLocal
from app.models.model_call import ModelCall

logger = logging.getLogger(__name__)

# Older calls are dropped, so the table stays small.
KEEP = 300
# A forwarded request is matched only to a call sent this recently.
MATCH_WINDOW = timedelta(minutes=3)
# Longer message text is cut when stored.
_MAX_TEXT = 20000


def text_of(content: Any) -> str:
    """A message's content as plain text, whatever shape it came in."""
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text":
                parts.append(str(block.get("text", "")))
            elif isinstance(block, dict) and block.get("type") == "image_url":
                parts.append("[image]")
            else:
                parts.append(json.dumps(block))
        return "\n".join(parts)
    return json.dumps(content)


def clean(messages: list[dict] | None) -> list[dict]:
    """Messages as stored: role, text, and any tool calls. Images become
    "[image]" and very long text is cut."""
    out = []
    for m in messages or []:
        item: dict[str, Any] = {
            "role": m.get("role"),
            "content": text_of(m.get("content"))[:_MAX_TEXT],
        }
        if m.get("tool_calls"):
            item["tool_calls"] = m["tool_calls"]
        if m.get("tool_call_id"):
            item["tool_call_id"] = m["tool_call_id"]
        out.append(item)
    return out


def _tool_names(tools: list[dict] | None) -> list[str]:
    return [
        t.get("function", {}).get("name", "") for t in tools or [] if isinstance(t, dict)
    ]


def record_sent(
    agent_id: str, agent_name: str, model: str, messages: list[dict], tools
) -> str | None:
    try:
        with SessionLocal() as db:
            call = ModelCall(
                agent_id=agent_id,
                agent_name=agent_name[:120],
                model=(model or "")[:120],
                tools=_tool_names(tools),
                sent_messages=clean(messages),
            )
            db.add(call)
            db.commit()
            _prune(db)
            return call.id
    except Exception:  # noqa: BLE001 - never break a call over its log
        logger.exception("model log: could not record a sent call")
        return None


def record_result(call_id: str | None, error: str | None) -> None:
    if not call_id:
        return
    try:
        with SessionLocal() as db:
            call = db.get(ModelCall, call_id)
            if call is None:
                return
            call.status = "error" if error else "ok"
            call.error = error[:4000] if error else None
            db.commit()
    except Exception:  # noqa: BLE001
        logger.exception("model log: could not record a call's result")


def _last_user_text(messages: list[dict]) -> str | None:
    for m in reversed(messages):
        if m.get("role") == "user":
            return m.get("content") or ""
    return None


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _match_score(sent: list[dict], received: list[dict]) -> int:
    score = 0
    user = _last_user_text(sent)
    if user is not None and user == _last_user_text(received):
        score += 2
    system = next((m["content"] for m in sent if m.get("role") == "system"), "")
    if system and any(
        m.get("role") == "system" and system in (m.get("content") or "")
        for m in received
    ):
        score += 1
    return score


def record_received(body: dict) -> str | None:
    """Attach what reached the model to the call it came from, or keep it on
    its own when no call matches."""
    try:
        received = clean(body.get("messages"))
        with SessionLocal() as db:
            cutoff = datetime.now(timezone.utc) - MATCH_WINDOW
            candidates = [
                c
                for c in db.scalars(
                    select(ModelCall)
                    .where(ModelCall.received_messages.is_(None))
                    .where(ModelCall.sent_messages.is_not(None))
                    .order_by(ModelCall.created_at.desc())
                    .limit(50)
                )
                if _aware(c.created_at) >= cutoff
            ]
            best, best_score = None, 0
            # Oldest first, so of two equally good matches the earlier call
            # (the one the gateway forwarded first) wins.
            for call in reversed(candidates):
                score = _match_score(call.sent_messages or [], received)
                if score > best_score:
                    best, best_score = call, score

            if best is None:
                best = ModelCall(
                    agent_name="(no matching call)",
                    model="",
                    tools=_tool_names(body.get("tools")),
                    status="ok",
                )
                db.add(best)
            best.received_messages = received
            best.received_model = str(body.get("model") or "")[:120]
            best.received_at = utcnow()
            db.commit()
            return best.id
    except Exception:  # noqa: BLE001
        logger.exception("model log: could not record a received call")
        return None


def _prune(db) -> None:
    keep = select(ModelCall.id).order_by(ModelCall.created_at.desc()).limit(KEEP)
    db.execute(
        delete(ModelCall).where(ModelCall.id.not_in(keep.scalar_subquery()))
    )
    db.commit()
