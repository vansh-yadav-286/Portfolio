import os

os.environ.setdefault("SESSION_SECRET", "test-session-secret")
os.environ.setdefault("ADMIN_EMAIL", "admin@example.com")
os.environ.setdefault("FRONTEND_URL", "http://localhost:5500")
os.environ.setdefault("BACKEND_URL", "http://localhost:8000")

import json
from datetime import datetime, timezone

import httpx

import pytest
from fastapi.testclient import TestClient

from app.core.dependencies import SESSION_COOKIE
from app.core.security import create_session_token
from app.data import store
from app.main import app

SEED_FILES = ["projects", "certificates", "experiences", "hackathons"]


@pytest.fixture(autouse=True)
def isolated_data_dir(tmp_path, monkeypatch):
    # Exercise the real store against a local PostgREST test double.
    for name in SEED_FILES:
        write_items(tmp_path, name, [])
    monkeypatch.setattr(store, "KEY", "test-only")

    def database_request(method, url, **kwargs):
        name = url.rsplit("/", 1)[-1]
        assert name in SEED_FILES and url == f"{store.API}/{name}"
        rows = json.loads((tmp_path / f"{name}.json").read_text())
        match_id = kwargs["params"].get("id")
        matches = [row for row in rows if not match_id or match_id == f"eq.{row['id']}"]
        now = datetime.now(timezone.utc).isoformat()
        if method == "POST":
            item = dict(kwargs["json"], id=max((row["id"] for row in rows), default=0) + 1,
                        created_at=now, updated_at=now)
            rows.append(item)
            matches = [item]
        elif method == "PATCH":
            for row in matches:
                row.update(kwargs["json"], updated_at=now)
        elif method == "DELETE":
            rows = [row for row in rows if row not in matches]
        else:
            assert method == "GET"
        if method != "GET":
            write_items(tmp_path, name, rows)
        return httpx.Response(200, request=httpx.Request(method, url), json=matches)

    monkeypatch.setattr(store.httpx, "request", database_request)
    yield tmp_path


@pytest.fixture()
def client():
    from app.core.rate_limit import limiter

    limiter.reset()
    with TestClient(app) as c:
        yield c


def _login_as(client: TestClient, email: str, role: str, name: str = "Test User", provider: str = "google"):
    token, csrf = create_session_token(email=email, name=name, role=role, provider=provider)
    client.cookies.set(SESSION_COOKIE, token)
    return csrf


@pytest.fixture()
def admin_csrf(client):
    """Logs `client` in as the admin (matching ADMIN_EMAIL) and returns the CSRF
    token to attach as X-CSRF-Token on mutating requests - mirrors a real
    frontend, which gets this value from GET /api/auth/me after OAuth login.
    """
    return _login_as(client, email="admin@example.com", role="admin")


@pytest.fixture()
def user_csrf(client):
    return _login_as(client, email="visitor@example.com", role="user")


def write_items(tmp_path, name: str, items: list[dict]) -> None:
    with (tmp_path / f"{name}.json").open("w") as f:
        json.dump(items, f, default=str)
