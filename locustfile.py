import os

from locust import HttpUser, between, task


SHORT_CODE = os.getenv("SHORT_CODE", "").strip()
EXPECTED_REDIRECT_URL = os.getenv("EXPECTED_REDIRECT_URL", "").strip()

if not SHORT_CODE:
    raise SystemExit("Set SHORT_CODE to a saved link's code before running Locust.")


class URLShortenerUser(HttpUser):
    wait_time = between(0.1, 0.3)

    @task
    def redirect_url(self):
        with self.client.get(
            f"/{SHORT_CODE}",
            name="/{short_code}",
            allow_redirects=False,
            catch_response=True,
        ) as response:
            if response.status_code == 0:
                response.failure(f"Connection error: {response.error!r}")
            elif response.status_code != 302:
                response.failure(f"Expected 302, got {response.status_code}")
            else:
                location = response.headers.get("Location")
                if not location:
                    response.failure("302 response is missing the Location header")
                elif EXPECTED_REDIRECT_URL and location != EXPECTED_REDIRECT_URL:
                    response.failure("Incorrect redirect destination")
