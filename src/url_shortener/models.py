from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Identity,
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