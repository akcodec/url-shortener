"""Bounded labels only. Each API container has its own worker metrics directory."""
import os
from pathlib import Path
from time import perf_counter

from fastapi import Response
from prometheus_client import (
    CONTENT_TYPE_LATEST, REGISTRY, CollectorRegistry, Counter, Gauge, Histogram,
    generate_latest, multiprocess,
)
from prometheus_client.core import CounterMetricFamily, GaugeMetricFamily
from sqlalchemy import event

requests = Counter("shortener_requests", "HTTP responses", ["route", "status"])
duration = Histogram("shortener_request_seconds", "HTTP request duration", ["route"])
cache = Counter("shortener_cache", "Initial redirect cache lookup", ["result"])
queries = Histogram("shortener_query_seconds", "Successful SQL cursor execution time",
                    buckets=(.0005, .001, .0025, .005, .01, .025, .05, .1, .25, .5, 1, 5))
published = Counter("shortener_published", "Kafka acknowledged clicks")
failed = Counter("shortener_publish_failures", "Kafka send failures")
dropped = Counter("shortener_dropped", "Clicks abandoned locally")
queued = Gauge("shortener_queued", "Clicks awaiting delivery", multiprocess_mode="livesum")
for result in ("hit", "miss"):
    cache.labels(result)


class RequestMetrics:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["path"] == "/metrics":
            return await self.app(scope, receive, send)

        started = perf_counter()
        status = 500

        async def record_status(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, record_status)
        finally:
            route = getattr(scope.get("route"), "path", "unmatched")
            requests.labels(route, str(status)).inc()
            duration.labels(route).observe(perf_counter() - started)


def monitor_sql(engine):
    @event.listens_for(engine, "before_cursor_execute")
    def before(conn, cursor, statement, parameters, context, many):
        context.query_start = perf_counter()

    @event.listens_for(engine, "after_cursor_execute")
    def after(conn, cursor, statement, parameters, context, many):
        queries.observe(perf_counter() - context.query_start)


class ContainerMetrics:
    def collect(self):
        # Read the API container's cgroup once per scrape, not once per worker.
        root = Path("/sys/fs/cgroup")
        try:
            cpu = dict(line.split() for line in (root / "cpu.stat").read_text().splitlines())
            memory = int((root / "memory.current").read_text())
            seconds = int(cpu["usage_usec"]) / 1_000_000
        except (OSError, KeyError, ValueError):
            return
        yield CounterMetricFamily("shortener_container_cpu_seconds", "API CPU time", value=seconds)
        yield GaugeMetricFamily("shortener_container_memory_bytes", "API cgroup memory", value=memory)


def scrape():
    registry = REGISTRY
    if os.getenv("PROMETHEUS_MULTIPROC_DIR"):
        registry = CollectorRegistry()
        multiprocess.MultiProcessCollector(registry)
        registry.register(ContainerMetrics())
    return Response(generate_latest(registry), media_type=CONTENT_TYPE_LATEST)


def worker_exit():
    if os.getenv("PROMETHEUS_MULTIPROC_DIR"):
        multiprocess.mark_process_dead(os.getpid())
