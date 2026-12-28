import asyncio
import json
import os
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from aiokafka import AIOKafkaConsumer, AIOKafkaProducer, TopicPartition
from aiokafka.admin import AIOKafkaAdminClient, NewTopic
from sqlalchemy import select, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://localhost/shortener")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379")

from url_shortener import kafka_consumer as worker


def message():
    payload = dict(event_id=str(uuid4()), short_code="LT00001",
                   clicked_at=datetime.now(UTC).isoformat(),
                   referrer_domain=None, user_agent="test")
    return SimpleNamespace(topic="url-clicks", partition=0, offset=7,
                           value=json.dumps(payload).encode())


def test_write_failure_stops_before_commit(monkeypatch):
    consumer = Mock(commit=AsyncMock())
    save = AsyncMock(side_effect=OperationalError("insert", {}, Exception()))
    monkeypatch.setattr(worker, "save_click", save)
    monkeypatch.setattr(worker.asyncio, "sleep", AsyncMock())
    with pytest.raises(OperationalError):
        asyncio.run(worker.process_message(consumer, message()))
    assert save.await_count == 3
    consumer.commit.assert_not_awaited()


def test_malformed_pauses_partition():
    consumer = Mock(commit=AsyncMock())
    record = message()
    record.value = b"{}"
    asyncio.run(worker.process_message(consumer, record))
    consumer.pause.assert_called_once_with(TopicPartition(record.topic, 0))
    consumer.commit.assert_not_awaited()


def test_postgres_duplicate_and_kafka_restart(monkeypatch):
    if not os.getenv("RUN_LOCAL_KAFKA_TEST"):
        pytest.skip("Requires the local PostgreSQL and Kafka services")

    async def check():
        engine = create_async_engine(os.environ["DATABASE_URL"])
        group = f"test-clicks-{uuid4()}"
        topic = group
        tp = TopicPartition(topic, 0)
        admin = AIOKafkaAdminClient(bootstrap_servers="localhost:29092")
        await admin.start()

        def reader():
            return AIOKafkaConsumer(topic, group_id=group,
                                    bootstrap_servers="localhost:29092",
                                    enable_auto_commit=False, auto_offset_reset="earliest")

        try:
            await admin.create_topics([NewTopic(topic, 1, 1)])
            async with AIOKafkaProducer(bootstrap_servers="localhost:29092") as producer:
                for _ in range(2):
                    await producer.send_and_wait(topic, message().value)
            async with engine.connect() as conn:
                await conn.execute(text(
                    "CREATE TEMP TABLE click_events (LIKE public.click_events INCLUDING ALL)"
                ))
                await conn.commit()
                monkeypatch.setattr(worker, "AsyncSessionLocal", async_sessionmaker(conn))
                async with reader() as first:
                    record = await asyncio.wait_for(first.getone(), 30)
                    for _ in range(2):
                        await worker.process_message(first, record)
                    rows = (await conn.execute(select(worker.ClickEvent.event_id))).scalars().all()
                    assert [str(item) for item in rows] == [json.loads(record.value)["event_id"]]
                async with reader() as second:
                    resumed = await asyncio.wait_for(second.getone(), 30)
                    assert await second.committed(tp) == record.offset + 1
                    assert resumed.offset == record.offset + 1
        finally:
            await engine.dispose()
            try:
                await admin.delete_topics([topic])
            finally:
                await admin.close()

    asyncio.run(check(), loop_factory=asyncio.SelectorEventLoop)
