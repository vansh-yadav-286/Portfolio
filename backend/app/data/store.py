"""Server-only Supabase access. Repository snapshots are read-only backups."""
import json
import os
from pathlib import Path

import httpx
from fastapi.encoders import jsonable_encoder

from app.utils.helpers import api_error

TABLES = {"projects", "certificates", "experiences", "hackathons"}
API = "https://uxmixxkuaeicejjowzen.supabase.co/rest/v1"
KEY = os.getenv("SUPABASE_SECRET_KEY", "").strip()


def _request(name, method, item_id=None, payload=None):
    if name not in TABLES:
        raise ValueError("Invalid portfolio section")
    if not KEY:
        if method != "GET":
            raise api_error("Database setup incomplete. Changes were not saved.", status_code=503)
        rows = json.loads(Path(__file__).with_name(name + ".json").read_text(encoding="utf-8"))
        return [row for row in rows if item_id is None or row["id"] == item_id]

    if method in {"PATCH", "DELETE"} and item_id is None:
        raise ValueError("A record ID is required")
    params = {"id": f"eq.{int(item_id)}"} if item_id is not None else {}
    headers = {"apikey": KEY, "Prefer": "return=representation"}
    body = jsonable_encoder(payload, exclude={"id"}) if payload is not None else None
    try:
        response = httpx.request(method, f"{API}/{name}", params=params, headers=headers,
                                 json=body, timeout=7.0, follow_redirects=False)
        if response.status_code in (400, 409, 422):
            raise api_error("Check the required fields and record values.", status_code=422)
        response.raise_for_status()
        rows = response.json()
        if not isinstance(rows, list):
            raise ValueError("Invalid database response")
        return rows
    except (httpx.HTTPError, ValueError):
        raise api_error("Database unavailable. Refresh to check the latest records.", status_code=503) from None


def read_all(name: str) -> list[dict]:
    return _request(name, "GET")


def _one(rows, message):
    if not rows:
        raise api_error(message, status_code=404)
    return rows[0]


def get_one(name: str, item_id: int, not_found_message: str) -> dict:
    return _one(_request(name, "GET", item_id), not_found_message)


def create(name: str, data: dict) -> dict:
    return _one(_request(name, "POST", payload=data), "Record not returned")


def update(name: str, item_id: int, changes: dict, not_found_message: str) -> dict:
    return _one(_request(name, "PATCH", item_id, changes), not_found_message)


def delete(name: str, item_id: int, not_found_message: str) -> None:
    _one(_request(name, "DELETE", item_id), not_found_message)
