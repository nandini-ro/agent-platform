from datetime import datetime

from sqlalchemy import JSON, DateTime, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, created_column, pk_column


class ModelCall(Base):
    """One request to an agent's model, for the Model logs view.

    `sent_messages` is what this app sent to the endpoint (a gateway, usually).
    `received_messages` is what actually reached the model after the gateway
    was done with it - known only when the gateway routes that model through
    the capture endpoint (app/api/capture.py).
    """

    __tablename__ = "model_calls"

    id: Mapped[str] = pk_column()
    created_at: Mapped[datetime] = created_column()
    agent_id: Mapped[str | None] = mapped_column(String(36), index=True, nullable=True)
    agent_name: Mapped[str] = mapped_column(String(120), default="")
    model: Mapped[str] = mapped_column(String(120), default="")
    tools: Mapped[list] = mapped_column(JSON, default=list)
    sent_messages: Mapped[list | None] = mapped_column(JSON, nullable=True)
    # pending -> ok | error, once the endpoint answers.
    status: Mapped[str] = mapped_column(String(20), default="pending")
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    received_messages: Mapped[list | None] = mapped_column(JSON, nullable=True)
    received_model: Mapped[str | None] = mapped_column(String(120), nullable=True)
    received_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
