"""
Unit tests for the NSFW responses router.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from main import app
from routers import nsfw_responses


class DummyNSFWService:
    """In-memory stub used to avoid real MySQL calls."""

    def __init__(self):
        self.storage = {"DEFAULT": "Default fallback response"}

    def ensure_table(self):
        return None

    def fetch_response(self, nsfw_class: str, allow_default: bool = True):
        key = nsfw_class.upper()
        message = self.storage.get(key)

        if message is None and allow_default:
            return self.storage.get("DEFAULT")

        return message

    def upsert_response(self, nsfw_class: str, response_text: str):
        self.storage[nsfw_class.upper()] = response_text


@pytest.fixture()
def client():
    dummy_service = DummyNSFWService()

    def override_dependency():
        return dummy_service

    app.dependency_overrides[nsfw_responses.get_nsfw_service] = override_dependency

    with TestClient(app) as test_client:
        yield test_client, dummy_service

    app.dependency_overrides.pop(nsfw_responses.get_nsfw_service, None)


def test_upsert_creates_response(client):
    test_client, _ = client
    payload = {"response_text": "Inappropriate content cannot be processed."}

    response = test_client.put("/api/nsfw-responses/nsfw_irrelevant", json=payload)

    assert response.status_code == 201
    assert response.json()["nsfw_class"] == "NSFW_IRRELEVANT"
    assert response.json()["response_text"] == payload["response_text"]


def test_fetch_existing_response(client):
    test_client, dummy_service = client
    dummy_service.upsert_response("NSFW_IRRELEVANT", "Static mock response.")

    response = test_client.get("/api/nsfw-responses/nsfw_irrelevant")

    assert response.status_code == 200
    assert response.json() == {
        "nsfw_class": "NSFW_IRRELEVANT",
        "response_text": "Static mock response.",
    }


def test_fetch_uses_default_when_missing(client):
    test_client, dummy_service = client
    dummy_service.storage["DEFAULT"] = "Default only."

    response = test_client.get("/api/nsfw-responses/does-not-exist?allow_default=true")

    assert response.status_code == 200
    assert response.json() == {
        "nsfw_class": "DEFAULT",
        "response_text": "Default only.",
    }


def test_fetch_without_default_returns_404(client):
    test_client, dummy_service = client
    dummy_service.storage.pop("DEFAULT", None)

    response = test_client.get("/api/nsfw-responses/unknown?allow_default=false")

    assert response.status_code == 404

