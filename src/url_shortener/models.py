from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    Identity,
    Index,
    String,
    Text,
    DateTime,
    func
)
from sqlalchemy.orm import Mapped, mapped_column

from url_shortener.database import Base


class Link(Base):
    __tablename__ = "links"

    id: Mapped[int] = mapped_column(
        BigInteger,
        Identity(),
        primary_key=True
    )

    short_code: Mapped[str] = mapped_column(
        String(7),
        unique=True,
        nullable=False
    )

    original_url: Mapped[str] = mapped_column(
        Text,
        nullable=False
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False
    )


class ClickEvent(Base):
    __tablename__ = "click_events"
    __table_args__ = (
        Index(
            "idx_click_events_short_code_clicked_at",
            "short_code",
            "clicked_at",
        ),
    )

    event_id: Mapped[UUID] = mapped_column(primary_key=True)
    short_code: Mapped[str] = mapped_column(String(7), index=True)
    clicked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    referrer_domain: Mapped[str | None] = mapped_column(Text)
    user_agent: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
