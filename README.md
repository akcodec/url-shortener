# URL Shortener

A local FastAPI system for creating short links, redirecting visitors and measuring clicks. The engineering problem is to keep redirects responsive when popular links receive bursts of traffic and analytics writes fall behind. PostgreSQL owns the link mapping, Redis serves repeat reads and Kafka carries click events to a separate writer.

**Status:** suitable for local experiments. Click delivery is best effort. Load tests exposed connection timeouts, worker exits and lost analytics events. Read the [final review](docs/FINAL_REVIEW.md) before deployment.

## Architecture

```mermaid
flowchart LR
    Client -->|HTTP 8003| N[Nginx]
    N --> A[api1 / two Uvicorn workers]
    N --> B[api2 / two Uvicorn workers]
    A & B --> R[(Redis 7)]
    A & B --> D[(PostgreSQL 16)]
    A & B -->|local queues| K[Kafka KRaft / url-clicks]
    K --> C[analytics-group consumer]
    C --> D
    P[Prometheus] -. scrape .-> A & B
    P -. scrape .-> E[Redis, PostgreSQL and Kafka exporters]
    E -. read .-> R & D & K
    G[Grafana] -->|PromQL| P
```

Python 3.13+, FastAPI, Pydantic, SQLAlchemy, Psycopg 3, Alembic, redis-py and aiokafka run under Docker Compose. The API containers each have one CPU and 256 MiB. Locust exercises redirects and pytest checks behavior.

## Run locally with PowerShell

Install Git, Docker Desktop with Linux containers and uv. Run commands from the repository root. The following setup creates a local environment file only if missing. It reads the disposable database password already configured in Compose and generates a Grafana password. Keep the development credentials local.

```powershell
uv sync --locked
if (!(Test-Path .env)) {
    $env:GRAFANA_ADMIN_PASSWORD = [guid]::NewGuid().ToString('N')
    $pgPassword = (docker compose config --format json | ConvertFrom-Json).services.db.environment.POSTGRES_PASSWORD
    if (!$pgPassword) { throw 'Check Docker Compose configuration' }
    @(
        "DATABASE_URL=postgresql+psycopg://shortener:${pgPassword}@127.0.0.1:5433/shortener"
        "REDIS_URL=redis://127.0.0.1:6380/0"
        "GRAFANA_ADMIN_PASSWORD=$env:GRAFANA_ADMIN_PASSWORD"
    ) | Set-Content .env -Encoding ascii
}
$env:ENABLE_DEV_ANALYTICS = "1"
docker compose config --quiet
docker compose build api1
docker compose up -d db redis kafka
docker compose exec -T db pg_isready -U shortener -d shortener
```

Wait for PostgreSQL to accept connections, then run the following. If you already have a local `.env`, ensure it contains the three settings above. Compose requires the Grafana password even when working with other services. Enable analytics only on a trusted development machine.

```powershell
uv run --env-file .env alembic upgrade head
docker compose up -d
docker compose ps
curl.exe -i http://127.0.0.1:8003/health
```

The shared image is built by api1. The consumer also runs migrations before consuming. Wait for Kafka and the workers to start. The health route checks API responsiveness only. Stop services with `docker compose stop`. PostgreSQL, Kafka, Prometheus and Grafana use named volumes.

## Use the API

```powershell
$base = "http://127.0.0.1:8003"
$link = Invoke-RestMethod -Method Post -Uri "$base/api/v1/links" -ContentType "application/json" -Body '{"original_url":"https://example.org/guide"}'
$link
$code = $link.short_code
curl.exe -i -H "Referer: https://news.example.org/story" "$base/$code"
Invoke-RestMethod "$base/api/v1/links/$code/analytics"
$day = [datetime]::UtcNow.ToString("yyyy-MM-dd")
Invoke-RestMethod "$base/api/v1/links/$code/analytics?start_date=$day&end_date=$day"
```

- **Create** returns 201 with `short_code`, `short_url` and `original_url`. The synchronous handler generates seven alphanumeric characters and tries up to five inserts. A unique constraint resolves collisions. Creation uses an atomic Redis Lua token bucket per client IP, capacity 12, refill one token every five seconds. Exhaustion returns 429 with `Retry-After`. Redis failure returns 503.
- **Redirect** returns 302 with `Location` and `Cache-Control: no-store`. A missing code returns 404. The async handler reads `url-shortener:link:<code>`. On a miss, it attempts a five-second Redis lock, waits up to one second and checks again. The owner fills the cache for 300 seconds after a successful database lookup. A non-owner can fall back to SQL. Missing codes are not cached.
- **Track** enqueues one event after successful resolution, including cache hits. Each worker has a 1,000-entry queue and a background producer. The UUID key distributes events across three partitions on one broker. JSON includes event ID, code, UTC click time, optional referrer domain and user agent. No raw IP field is sent. The consumer validates events, commits an idempotent insert, then commits the next partition offset. A malformed record pauses its partition. Queue overflow, failed sends and process loss can lose clicks.
- **Analytics** is unauthenticated and disabled by default (404). It returns total clicks, ascending daily counts and ten leading referrers. Both UTC date bounds are inclusive. Missing sources become `unknown`. Unknown codes return 404, invalid ranges 422 and unused links zero with empty lists. Allow for consumer lag.

## Data model

| Table | Fields and constraints |
|---|---|
| `links` | `id` bigint identity primary key, unique `short_code` varchar(7), `original_url` text, `created_at` timestamptz |
| `click_events` | `event_id` UUID primary key, `short_code` varchar(7), `clicked_at` and `created_at` timestamptz, nullable `referrer_domain` and `user_agent` text |

Events use a logical code reference without a foreign key. B-tree indexes cover `short_code` and `(short_code, clicked_at)`. See [migrations](migrations/versions/) and [engineering decisions](docs/ENGINEERING_DECISIONS.md).

## Observe the system

Prometheus scrapes each API and three exporters every 10 seconds. A private tmpfs combines the two workers per container. Nginx blocks public `/metrics`. Grafana provisions the datasource and [dashboard](monitoring/dashboards/url-shortener.json). Log in as `admin` unless overridden, using the password set on first startup.

- [API docs](http://127.0.0.1:8003/docs) | [Prometheus targets](http://127.0.0.1:9090/targets) | [Grafana](http://127.0.0.1:3000/d/url-shortener/url-shortener)
- Inspect HTTP rates and percentiles, Redis hits, SQL execution time, API cgroup CPU and memory, queue depth, drops and partition lag. Zero lag cannot detect pre-broker loss.
- Host ports are PostgreSQL 5433, Redis 6380 and Kafka 29092. Containers use db:5432, redis:6379 and kafka:9092.

## Test and benchmark

```powershell
$env:RUN_ANALYTICS_TESTS = "1"
$env:RUN_LOCAL_KAFKA_TEST = "1"
uv run --locked --env-file .env pytest -q
```

The integration tests use temporary PostgreSQL tables and a unique temporary Kafka topic. Without these flags some tests skip. For optional load testing, seed 10,000 local links and export the CSV. Redirects during a run generate real analytics data.

```powershell
uv run --env-file .env python scripts/seed_urls.py
uv run --env-file .env python scripts/seed_urls.py --verify
$scenario = "HotKeyUser"
uv run locust -f locustfile.py $scenario --headless -u 100 -r 10 -t 120s --host http://127.0.0.1:8003
```

Run `RandomURLUser` or `MixedTrafficUser` separately by changing `$scenario`. Hot key uses the first CSV record. Mixed sends 80% to the first 100 codes and 20% to the remainder. The optional `--clear-cache` seed utility clears only verified seed redirect keys.

## Results and next steps

Historical monitored tests with 100 users included failures in every scenario.

| Workload | Average RPS | P95 | Failed / total |
|---|---:|---:|---:|
| Hot key | 103.45 | 2.3 s | 89 / 12,057 |
| Uniform random | 94.25 | 2.7 s | 15 / 11,124 |
| Mixed | 139.70 | 1.6 s | 43 / 16,615 |

See [benchmarks](docs/BENCHMARKS.md) for evidence and confounders. Before public use, address abuse controls, secrets, worker stability, Redis error visibility, pool contention and click durability. The [learning log](docs/LEARNING_LOG.md) explains experiments in Hinglish.
