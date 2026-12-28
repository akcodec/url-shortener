import argparse
import csv
import os
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import make_url

CSV_PATH = Path(__file__).resolve().parents[1] / "test_data" / "urls.csv"
ROWS = {
    f"LT{i:05d}": f"https://example.com/url-shortener-load-test/product/{i}"
    for i in range(1, 10_001)
}
BATCH_SIZE = 1_000


def check_local(name, scheme, port, database):
    url = make_url(os.environ.get(name, ""))
    if (url.drivername, url.host, url.port, url.database) != (
        scheme, "127.0.0.1", port, database
    ) or url.query:
        raise SystemExit(f"{name} must point to the local Docker development service.")


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--verify", action="store_true")
    mode.add_argument("--clear-cache", action="store_true")
    args = parser.parse_args()
    check_local("DATABASE_URL", "postgresql+psycopg", 5433, "shortener")
    if args.clear_cache:
        check_local("REDIS_URL", "redis", 6380, "0")

    from url_shortener.database import engine
    from url_shortener.models import Link

    engine.echo = False
    codes = list(ROWS)
    try:
        with engine.begin() as db:
            for start in range(0, len(codes), BATCH_SIZE):
                batch = codes[start:start + BATCH_SIZE]
                expected = {code: ROWS[code] for code in batch}
                if not (args.verify or args.clear_cache):
                    db.execute(
                        insert(Link).on_conflict_do_nothing(index_elements=[Link.short_code]),
                        [{"short_code": code, "original_url": url} for code, url in expected.items()],
                    )
                actual = dict(db.execute(
                    select(Link.short_code, Link.original_url).where(Link.short_code.in_(batch))
                ).all())
                if actual != expected:
                    raise SystemExit("Seed records are missing or a short code conflicts with existing data.")
    finally:
        engine.dispose()

    if args.clear_cache:
        from url_shortener.cache import redis_client

        with redis_client:
            removed = sum(
                redis_client.unlink(*(f"url-shortener:link:{code}" for code in codes[start:start + BATCH_SIZE]))
                for start in range(0, len(codes), BATCH_SIZE)
            )
        print(f"Removed {removed} seeded redirect cache keys.")
    elif args.verify:
        with CSV_PATH.open(newline="", encoding="utf-8") as source:
            exported = [(row["short_code"], row["original_url"]) for row in csv.DictReader(source)]
        if exported != list(ROWS.items()):
            raise SystemExit("CSV does not match the 10,000 verified database records.")
        print(f"Verified {len(ROWS):,} PostgreSQL rows and CSV entries.")
    else:
        CSV_PATH.parent.mkdir(exist_ok=True)
        temp_path = CSV_PATH.with_suffix(".tmp")
        with temp_path.open("w", newline="", encoding="utf-8") as output:
            writer = csv.writer(output)
            writer.writerow(["short_code", "original_url"])
            writer.writerows(ROWS.items())
        temp_path.replace(CSV_PATH)
        print(f"Exported {len(ROWS):,} URLs to {CSV_PATH}.")


if __name__ == "__main__":
    main()
