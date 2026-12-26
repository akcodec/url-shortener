from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, DeclarativeBase

from url_shortener.config import DATABASE_URL



engine = create_engine(
    DATABASE_URL,
    pool_size=5,
    max_overflow=0,
    pool_timeout=5,
    pool_pre_ping=True,
    echo=True
)


SessionLocal = sessionmaker(bind=engine)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()

    try:
        yield db
    finally:
        db.close()