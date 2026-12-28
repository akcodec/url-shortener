import csv
import os
import random
from functools import cache
from pathlib import Path

from locust import HttpUser, between, task
from locust.exception import StopUser


@cache
def load_urls():
    path = Path(__file__).resolve().parent / "test_data" / "urls.csv"
    with path.open(newline="", encoding="utf-8") as source:
        rows = tuple((row["short_code"], row["original_url"]) for row in csv.DictReader(source))
    if len(rows) != 10_000 or len(dict(rows)) != 10_000:
        raise ValueError("Generate the 10,000 test URLs with scripts/seed_urls.py first.")
    return rows[:100], rows[100:]


class RedirectUser(HttpUser):
    abstract = True
    wait_time = between(0.1, 0.3)

    def check_redirect(self, code, expected, name):
        with self.client.get(
            f"/{code}", name=name, allow_redirects=False, catch_response=True
        ) as response:
            if response.status_code == 0:
                response.failure(f"Connection error: {response.error!r}")
            elif response.status_code != 302:
                response.failure(f"Expected 302, got {response.status_code}")
            else:
                location = response.headers.get("Location")
                if not location:
                    response.failure("302 response is missing the Location header")
                elif expected and location != expected:
                    response.failure("Incorrect redirect destination")


class URLShortenerUser(RedirectUser):
    def on_start(self):
        self.code = os.getenv("SHORT_CODE", "").strip()
        self.expected = os.getenv("EXPECTED_REDIRECT_URL", "").strip()
        if not self.code:
            raise StopUser("Set SHORT_CODE to a saved link's code.")

    @task
    def redirect_url(self):
        self.check_redirect(self.code, self.expected, "/{short_code}")


class HotKeyUser(RedirectUser):
    def on_start(self):
        self.link = load_urls()[0][0]

    @task
    def redirect_url(self):
        self.check_redirect(*self.link, "Hot key")


class RandomURLUser(RedirectUser):
    def on_start(self):
        popular, remaining = load_urls()
        self.links = popular + remaining

    @task
    def redirect_url(self):
        self.check_redirect(*random.choice(self.links), "Uniform random")


class MixedTrafficUser(RedirectUser):
    def on_start(self):
        self.popular, self.remaining = load_urls()

    @task
    def redirect_url(self):
        if random.random() < 0.8:
            self.check_redirect(*random.choice(self.popular), "Mixed: popular")
        else:
            self.check_redirect(*random.choice(self.remaining), "Mixed: remaining")
