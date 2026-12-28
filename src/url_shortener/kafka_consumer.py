import asyncio
import logging
import os
import signal
from uuid import UUID

from aiokafka import AIOKafkaConsumer, TopicPartition
from pydantic import AwareDatetime, BaseModel, Field, ValidationError
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError

from url_shortener.database import AsyncSessionLocal, async_engine
from url_shortener.models import ClickEvent

logger = logging.getLogger(__name__)


class Click(BaseModel):
    event_id: UUID
    short_code: str = Field(pattern=r"^[A-Za-z0-9]{7}$")
    clicked_at: AwareDatetime
    referrer_domain: str | None
    user_agent: str | None


async def save_click(click: Click):
    statement = (
        insert(ClickEvent)
        .values(**click.model_dump())
        .on_conflict_do_nothing(index_elements=[ClickEvent.event_id])
    )
    async with AsyncSessionLocal.begin() as db:
        await db.execute(statement)


async def process_message(consumer, message):
    partition = TopicPartition(message.topic, message.partition)
    try:
        click = Click.model_validate_json(message.value or b"")
    except ValidationError:
        # Keep this offset pending. Other partitions can still make progress.
        consumer.pause(partition)
        logger.error("Malformed click at %s offset %d. Partition paused.",
                     partition, message.offset)
        return

    for attempt in range(3):
        try:
            await save_click(click)
            break
        except SQLAlchemyError:
            if attempt == 2:
                logger.error("Write failed at %s offset %d. Stopping.", partition, message.offset)
                raise
            logger.warning("Retrying write at %s offset %d", partition, message.offset)
            await asyncio.sleep(2 ** attempt)

    # The transaction context has already committed, including for duplicates.
    await consumer.commit({partition: message.offset + 1})


async def main():
    stopping = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stopping.set)

    async_engine.echo = False
    consumer = AIOKafkaConsumer(
        os.getenv("KAFKA_TOPIC", "url-clicks"),
        bootstrap_servers=os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:29092"),
        group_id="analytics-group",
        auto_offset_reset="earliest",
        enable_auto_commit=False,
    )
    try:
        await consumer.start()
        while not stopping.is_set():
            records = await consumer.getmany(timeout_ms=1000, max_records=1)
            for messages in records.values():
                for message in messages:
                    await process_message(consumer, message)
    finally:
        await consumer.stop()
        await async_engine.dispose()


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING)
    asyncio.run(main())
