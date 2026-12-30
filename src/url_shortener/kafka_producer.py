import asyncio
import json
import logging
import os
from datetime import UTC, datetime
from ipaddress import ip_address
from urllib.parse import urlsplit
from uuid import uuid4

from aiokafka import AIOKafkaProducer
from fastapi import Request

from url_shortener import metrics

logger = logging.getLogger("uvicorn.error")


def referrer_domain(value: str | None) -> str | None:
    try:
        parsed = urlsplit(value or "")
        host = parsed.hostname
        if parsed.scheme not in ("http", "https") or not host:
            return None
    except ValueError:
        return None
    try:
        ip_address(host)
    except ValueError:
        return host
    return None


class ClickPublisher:
    def __init__(self):
        self.topic = os.getenv("KAFKA_TOPIC", "url-clicks")
        self.servers = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:29092")
        self.queue = asyncio.Queue(maxsize=1000)
        self.worker = asyncio.create_task(self.run())

    def enqueue(self, short_code: str, request: Request):
        event = {
            "event_id": str(uuid4()),
            "short_code": short_code,
            "clicked_at": datetime.now(UTC).isoformat(),
            "referrer_domain": referrer_domain(request.headers.get("referer")),
            "user_agent": request.headers.get("user-agent"),
        }
        try:
            self.queue.put_nowait(event)
            metrics.queued.set(self.queue.qsize())
        except asyncio.QueueFull:
            metrics.dropped.inc()
            logger.warning("Click queue full, dropped event %s", event["event_id"])

    async def run(self):
        while True:
            producer = None
            try:
                producer = AIOKafkaProducer(
                    bootstrap_servers=self.servers, acks="all", request_timeout_ms=5000
                )
                await producer.start()
                while True:
                    event = await self.queue.get()
                    metrics.queued.set(self.queue.qsize())
                    try:
                        metadata = await producer.send_and_wait(
                            self.topic,
                            key=event["event_id"].encode(),
                            value=json.dumps(event).encode(),
                        )
                        metrics.published.inc()
                        logger.debug("Delivered click %s partition=%s offset=%s",
                                     event["event_id"], metadata.partition, metadata.offset)
                    except asyncio.CancelledError:
                        metrics.dropped.inc()
                        logger.warning("Shutdown interrupted delivery of %s", event["event_id"])
                        raise
                    except Exception:
                        metrics.failed.inc()
                        metrics.dropped.inc()
                        logger.exception("Click delivery failed for %s", event["event_id"])
                    finally:
                        self.queue.task_done()
            except Exception:
                logger.exception("Kafka unavailable, retrying startup in 5 seconds")
            finally:
                if producer is not None:
                    try:
                        await asyncio.wait_for(producer.stop(), timeout=5)
                    except Exception:
                        logger.exception("Kafka stop failed")
            await asyncio.sleep(5)

    async def close(self):
        try:
            await asyncio.wait_for(self.queue.join(), timeout=5)
        except TimeoutError:
            metrics.dropped.inc(self.queue.qsize())
            logger.warning("Shutdown dropped %d queued clicks", self.queue.qsize())
        finally:
            self.worker.cancel()
            await asyncio.gather(self.worker, return_exceptions=True)
