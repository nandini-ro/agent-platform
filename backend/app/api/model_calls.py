"""The Model logs view: each request to a model, as sent and as received.

    GET    /api/model-calls?agent_id=...&limit=50
    DELETE /api/model-calls?agent_id=...
"""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.model_call import ModelCall

router = APIRouter(prefix="/api/model-calls", tags=["model logs"])


def _iso(value: datetime | None) -> str | None:
    """With its timezone, so the browser shows local time. SQLite hands
    stored times back without one; they are UTC."""
    if value is None:
        return None
    return (value if value.tzinfo else value.replace(tzinfo=timezone.utc)).isoformat()


def _out(call: ModelCall) -> dict:
    return {
        "id": call.id,
        "created_at": _iso(call.created_at),
        "agent_id": call.agent_id,
        "agent_name": call.agent_name,
        "model": call.model,
        "tools": call.tools or [],
        "status": call.status,
        "error": call.error,
        "sent_messages": call.sent_messages,
        "received_messages": call.received_messages,
        "received_model": call.received_model,
        "received_at": _iso(call.received_at),
    }


@router.get("")
def list_model_calls(
    agent_id: str | None = None,
    limit: int = Query(default=50, ge=1, le=300),
    db: Session = Depends(get_db),
) -> list[dict]:
    query = select(ModelCall).order_by(ModelCall.created_at.desc()).limit(limit)
    if agent_id:
        query = query.where(ModelCall.agent_id == agent_id)
    return [_out(c) for c in db.scalars(query)]


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
def clear_model_calls(agent_id: str | None = None, db: Session = Depends(get_db)):
    query = delete(ModelCall)
    if agent_id:
        query = query.where(ModelCall.agent_id == agent_id)
    db.execute(query)
    db.commit()
