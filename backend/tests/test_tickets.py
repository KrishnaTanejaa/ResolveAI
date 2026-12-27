"""Integration tests for Ticket API endpoints and PostgreSQL persistence."""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings
from app.models.ticket import Ticket, TicketStatus


@pytest.fixture
def enable_direct_tickets(monkeypatch: pytest.MonkeyPatch) -> None:
    """Temporarily enable the legacy direct ticket creation endpoint for Day 1 tests."""
    monkeypatch.setenv("ENABLE_DIRECT_TICKET_API", "true")
    get_settings.cache_clear()
    try:
        yield
    finally:
        get_settings.cache_clear()


def test_direct_ticket_creation_disabled_by_default(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """POST /api/v1/tickets is rejected (403) by default while GET /api/v1/tickets works."""
    monkeypatch.delenv("ENABLE_DIRECT_TICKET_API", raising=False)
    get_settings.cache_clear()
    try:
        post_resp = client.post(
            "/api/v1/tickets",
            json={
                "title": "Bypass attempt",
                "description": "Trying to create a ticket without HITL approval.",
            },
        )
        assert post_resp.status_code == 403
        assert "disabled" in post_resp.json()["detail"].lower()

        list_resp = client.get("/api/v1/tickets")
        assert list_resp.status_code == 200
    finally:
        get_settings.cache_clear()


def test_create_ticket_success(client: TestClient, enable_direct_tickets: None) -> None:
    """POST /api/v1/tickets creates a ticket with status 'open' and returns HTTP 201."""
    payload = {
        "title": "VPN disconnects every 5 minutes",
        "description": "Corporate VPN drops repeatedly when switching between Wi-Fi access points.",
    }
    response = client.post("/api/v1/tickets", json=payload)
    assert response.status_code == 201

    data = response.json()
    assert uuid.UUID(data["id"])
    assert data["title"] == payload["title"]
    assert data["description"] == payload["description"]
    assert data["status"] == TicketStatus.open.value
    assert data["category"] is None
    assert data["priority"] is None
    assert data["created_at"] is not None
    assert data["updated_at"] is not None


def test_get_ticket_by_id_success(
    client: TestClient, enable_direct_tickets: None
) -> None:
    """GET /api/v1/tickets/{ticket_id} retrieves an existing ticket."""
    create_resp = client.post(
        "/api/v1/tickets",
        json={
            "title": "Cannot access internal Jira",
            "description": "Receiving HTTP 403 after password rotation this morning.",
        },
    )
    assert create_resp.status_code == 201
    ticket_id = create_resp.json()["id"]

    get_resp = client.get(f"/api/v1/tickets/{ticket_id}")
    assert get_resp.status_code == 200
    assert get_resp.json()["id"] == ticket_id
    assert get_resp.json()["title"] == "Cannot access internal Jira"


def test_get_nonexistent_ticket_returns_404(client: TestClient) -> None:
    """GET /api/v1/tickets/{ticket_id} returns HTTP 404 for unknown UUIDs."""
    missing_id = uuid.uuid4()
    response = client.get(f"/api/v1/tickets/{missing_id}")
    assert response.status_code == 404
    assert response.json()["detail"] == "Ticket not found"


def test_list_tickets_pagination_and_deterministic_order(
    client: TestClient, enable_direct_tickets: None
) -> None:
    """GET /api/v1/tickets supports bounded limit/offset and deterministic ordering."""
    created_ids: list[str] = []
    for idx in range(5):
        resp = client.post(
            "/api/v1/tickets",
            json={
                "title": f"Laptop keyboard issue #{idx}",
                "description": f"Detailed description for laptop keyboard issue number {idx}.",
            },
        )
        assert resp.status_code == 201
        created_ids.append(resp.json()["id"])

    page_1 = client.get("/api/v1/tickets?limit=2&offset=0")
    assert page_1.status_code == 200
    body_1 = page_1.json()
    assert body_1["total"] == 5
    assert body_1["limit"] == 2
    assert body_1["offset"] == 0
    assert len(body_1["items"]) == 2

    page_2 = client.get("/api/v1/tickets?limit=2&offset=2")
    assert page_2.status_code == 200
    body_2 = page_2.json()
    assert body_2["total"] == 5
    assert len(body_2["items"]) == 2

    ids_1 = {item["id"] for item in body_1["items"]}
    ids_2 = {item["id"] for item in body_2["items"]}
    assert ids_1.isdisjoint(ids_2)

    # Verify deterministic ordering across repeated identical queries
    repeat_page_1 = client.get("/api/v1/tickets?limit=2&offset=0")
    assert [i["id"] for i in repeat_page_1.json()["items"]] == [
        i["id"] for i in body_1["items"]
    ]


def test_invalid_or_blank_ticket_input_rejected(
    client: TestClient, enable_direct_tickets: None
) -> None:
    """POST /api/v1/tickets rejects blank, whitespace-only, or too-short inputs."""
    invalid_payloads = [
        {"title": "   ", "description": "Valid description with enough characters."},
        {"title": "Valid title", "description": "         "},
        {"title": "ab", "description": "Valid description with enough characters."},
        {"title": "Valid title", "description": "short"},
    ]
    for payload in invalid_payloads:
        response = client.post("/api/v1/tickets", json=payload)
        assert response.status_code == 422


def test_ticket_persists_across_independent_sessions(
    client: TestClient,
    test_engine,
    enable_direct_tickets: None,
) -> None:
    """Tickets created via the API persist in PostgreSQL across independent sessions."""
    response = client.post(
        "/api/v1/tickets",
        json={
            "title": "Printer offline on 3rd floor",
            "description": "Network printer HP-3F-02 is unreachable from all workstations.",
        },
    )
    assert response.status_code == 201
    ticket_id = uuid.UUID(response.json()["id"])

    fresh_session_factory = sessionmaker(bind=test_engine, future=True)
    with fresh_session_factory() as fresh_session:  # type: Session
        persisted = fresh_session.scalar(select(Ticket).where(Ticket.id == ticket_id))
        assert persisted is not None
        assert persisted.title == "Printer offline on 3rd floor"
        assert persisted.status == TicketStatus.open
