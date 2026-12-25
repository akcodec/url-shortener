
import string
import secrets
from threading import Lock

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, AnyHttpUrl

app = FastAPI(title="URL Shortener")

# In-memory storage
links: dict[str, str] = {}
links_lock = Lock()


class CreateLinkRequest(BaseModel):
    original_url: AnyHttpUrl


def generate_short_code(length: int = 7) -> str:
    characters = string.ascii_letters + string.digits

    return "".join(
        secrets.choice(characters)
        for _ in range(length)
    )


@app.get("/health")
def health_check():
    return {"status": "ok"}


@app.post("/api/v1/links", status_code=201)
def create_link(data: CreateLinkRequest, request: Request):

    original_url = str(data.original_url)

    for _ in range(5):
        short_code = generate_short_code()

        with links_lock:
            if short_code in links:
                continue

            links[short_code] = original_url
            break

    else:
        raise HTTPException(
            status_code=503,
            detail="Unable to generate short code"
        )

    return {
        "short_code": short_code,
        "short_url": str(
            request.url_for(
                "redirect_link",
                short_code=short_code
            )
        ),
        "original_url": original_url
    }


@app.get("/{short_code}")
def redirect_link(short_code: str):

    with links_lock:
        original_url = links.get(short_code)

    if original_url is None:
        raise HTTPException(
            status_code=404,
            detail="Short URL not found"
        )

    return RedirectResponse(
        url=original_url,
        status_code=302
    )
