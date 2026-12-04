"""A stand-in model that shows what a gateway actually forwards.

    POST /capture/v1/chat/completions
    Authorization: Bearer <CAPTURE_TOKEN>

Our backend only sees the request it sends. A gateway in between (Agios /
LiteLLM) may block, mask or rewrite it before the model gets it. Point one of
the gateway's models at this URL instead of a real model, and every request
the gateway forwards is logged here in full ("model received: ...") and echoed
back as the reply, so the chat window shows it too.

It never calls a real model. It exists only when CAPTURE_TOKEN is set, and the
gateway must send that token as its API key.
"""

from __future__ import annotations

import json
import logging
import secrets
import time
import uuid

from fastapi import APIRouter, Header, HTTPException, Request, status
from fastapi.responses import JSONResponse, StreamingResponse

from app.config.settings import get_settings
from app.services import model_log

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/capture", tags=["capture"], include_in_schema=False)

# A message longer than this is cut in the log (not in the echo).
_LOG_LIMIT = 4000


def _check(authorization: str | None) -> None:
    expected = get_settings().capture_token
    if not expected:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not Found")
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not secrets.compare_digest(
        token.strip().encode(), expected.encode()
    ):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid capture token.")


def _text(content) -> str:
    """A message's content as text, whatever shape it came in."""
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text":
                parts.append(str(block.get("text", "")))
            else:
                parts.append(json.dumps(block))
        return "\n".join(parts)
    return json.dumps(content)


def describe(body: dict) -> str:
    """Every message the gateway forwarded, in order, as plain text."""
    lines = []
    for m in body.get("messages") or []:
        line = f"[{m.get('role')}] {_text(m.get('content'))}"
        if m.get("tool_calls"):
            line += f" tool_calls={json.dumps(m['tool_calls'])}"
        lines.append(line)
    return "\n".join(lines)


@router.get("/v1/models")
async def models(authorization: str | None = Header(default=None)):
    _check(authorization)
    return {"object": "list", "data": [{"id": "capture", "object": "model"}]}


@router.post("/v1/chat/completions")
async def chat_completions(
    request: Request, authorization: str | None = Header(default=None)
):
    _check(authorization)
    raw = await request.body()
    try:
        body = json.loads(raw)
    except ValueError:
        logger.warning("model received a body that is not JSON: %r", raw[:_LOG_LIMIT])
        body = {}

    seen = describe(body)
    tools = [t.get("function", {}).get("name") for t in body.get("tools") or []]
    logger.info(
        "model received: model=%r, %d message(s), tools=%s\n%s",
        body.get("model"),
        len(body.get("messages") or []),
        tools,
        "\n".join(line[:_LOG_LIMIT] for line in seen.splitlines()),
    )

    # Shown next to the call it came from in the Model logs view.
    model_log.record_received(body)

    reply = "Received by the model:\n" + seen
    model = body.get("model") or "capture"
    created = int(time.time())
    reply_id = f"chatcmpl-{uuid.uuid4().hex}"

    if not body.get("stream"):
        return JSONResponse(
            {
                "id": reply_id,
                "object": "chat.completion",
                "created": created,
                "model": model,
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": reply},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
            }
        )

    def chunk(delta: dict, finish: str | None = None) -> str:
        data = {
            "id": reply_id,
            "object": "chat.completion.chunk",
            "created": created,
            "model": model,
            "choices": [{"index": 0, "delta": delta, "finish_reason": finish}],
        }
        return f"data: {json.dumps(data)}\n\n"

    def events():
        yield chunk({"role": "assistant", "content": reply})
        yield chunk({}, "stop")
        yield "data: [DONE]\n\n"

    return StreamingResponse(events(), media_type="text/event-stream")
