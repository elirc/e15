from __future__ import annotations

from pathlib import Path
import uuid

import pytest
from fastapi.testclient import TestClient

from sqlalchemy import create_engine
from sqlalchemy.orm import Session
import app.config as config
import app.main as main_module
import app.services as services
from app.db import get_db
from app.main import app


def login(test_client: TestClient, email: str, password: str = "changeme123") -> None:
    response = test_client.post(
        "/auth/login", json={"email": email, "password": password}
    )
    assert response.status_code == 200, response.text


def test_ticket_lifecycle_transitions(client: TestClient):
    created = client.post(
        "/portal/tickets",
        headers={"Idempotency-Key": str(uuid.uuid4())},
        data={
            "name": "Pat Customer",
            "email": "customer@example.com",
            "subject": "Lifecycle ticket",
            "body": "Please help with my account.",
        },
    )
    assert created.status_code == 200, created.text
    ticket_id = created.json()["id"]

    login(client, "agent@example.com")
    replied = client.post(
        f"/tickets/{ticket_id}/reply",
        data={"body": "We are looking into this."},
        headers={
            "If-Match": str(client.get(f"/tickets/{ticket_id}").json()["version"])
        },
    )
    assert replied.status_code == 200, replied.text
    reply_payload = replied.json()
    assert reply_payload["status"] == "open"
    assert reply_payload["first_responded_at"] is not None

    pending = client.patch(
        f"/tickets/{ticket_id}",
        json={"status": "pending"},
        headers={
            "If-Match": str(client.get(f"/tickets/{ticket_id}").json()["version"])
        },
    )
    assert pending.status_code == 200, pending.text
    assert pending.json()["status"] == "pending"

    resolved = client.patch(
        f"/tickets/{ticket_id}",
        json={"status": "resolved"},
        headers={
            "If-Match": str(client.get(f"/tickets/{ticket_id}").json()["version"])
        },
    )
    assert resolved.status_code == 200, resolved.text
    assert resolved.json()["status"] == "resolved"

    closed = client.patch(
        f"/tickets/{ticket_id}",
        json={"status": "closed"},
        headers={
            "If-Match": str(client.get(f"/tickets/{ticket_id}").json()["version"])
        },
    )
    assert closed.status_code == 200, closed.text
    assert closed.json()["status"] == "closed"


def test_permission_boundaries(client: TestClient):
    other_ticket = client.post(
        "/portal/tickets",
        headers={"Idempotency-Key": str(uuid.uuid4())},
        data={
            "name": "Other Customer",
            "email": "other@example.com",
            "subject": "Other ticket",
            "body": "Do not expose this ticket.",
        },
    )
    assert other_ticket.status_code == 200, other_ticket.text
    other_ticket_id = other_ticket.json()["id"]

    login(client, "customer@example.com")
    forbidden_staff = client.get("/tickets")
    assert forbidden_staff.status_code == 403

    forbidden_portal = client.get(f"/portal/tickets/{other_ticket_id}")
    assert forbidden_portal.status_code == 403

    client.post("/auth/logout")
    login(client, "lightagent@example.com")
    blocked_reply = client.post(
        "/tickets/1/reply", data={"body": "I should not send public replies."}
    )
    assert blocked_reply.status_code == 403


def test_internal_note_isolation(client: TestClient):
    login(client, "agent@example.com")
    note = client.post(
        "/tickets/1/note",
        data={"body": "Internal only note."},
        headers={"If-Match": str(client.get("/tickets/1").json()["version"])},
    )
    assert note.status_code == 200, note.text

    client.post("/auth/logout")
    login(client, "customer@example.com")
    portal_ticket = client.get("/portal/tickets/1")
    assert portal_ticket.status_code == 200, portal_ticket.text
    messages = portal_ticket.json()["messages"]
    assert all(message["kind"] != "internal_note" for message in messages)
    assert all("Internal only note." not in message["body"] for message in messages)


def test_sla_pause_and_resume_behavior(client: TestClient):
    created = client.post(
        "/portal/tickets",
        headers={"Idempotency-Key": str(uuid.uuid4())},
        data={
            "name": "Pat Customer",
            "email": "customer@example.com",
            "subject": "SLA ticket",
            "body": "Need help quickly.",
        },
    )
    ticket_id = created.json()["id"]

    login(client, "agent@example.com")
    detail = client.get(f"/tickets/{ticket_id}")
    assert detail.status_code == 200, detail.text
    assert detail.json()["first_response_due_at"] is not None
    assert detail.json()["resolution_due_at"] is not None

    paused = client.patch(
        f"/tickets/{ticket_id}",
        json={"status": "pending"},
        headers={
            "If-Match": str(client.get(f"/tickets/{ticket_id}").json()["version"])
        },
    )
    assert paused.status_code == 200, paused.text
    paused_payload = paused.json()
    assert paused_payload["first_response_due_at"] is None
    assert paused_payload["resolution_due_at"] is None
    assert "sla_pause" in paused_payload["metadata"]

    resumed = client.patch(
        f"/tickets/{ticket_id}",
        json={"status": "open"},
        headers={
            "If-Match": str(client.get(f"/tickets/{ticket_id}").json()["version"])
        },
    )
    assert resumed.status_code == 200, resumed.text
    resumed_payload = resumed.json()
    assert resumed_payload["first_response_due_at"] is not None
    assert resumed_payload["resolution_due_at"] is not None
    assert "sla_pause" not in resumed_payload["metadata"]


def test_automation_rule_execution(client: TestClient):
    created = client.post(
        "/portal/tickets",
        headers={"Idempotency-Key": str(uuid.uuid4())},
        data={
            "name": "Pat Customer",
            "email": "customer@example.com",
            "subject": "Billing automation",
            "body": "I have a billing problem that should trigger automation.",
        },
    )
    assert created.status_code == 200, created.text
    login(client, "agent@example.com")
    payload = client.get(f"/tickets/{created.json()['id']}").json()
    assert payload["priority"] == "high"
    assert "billing" in payload["tags"]


def test_duplicate_ingestion_is_idempotent(client: TestClient):
    headers = {"Authorization": "Bearer integration-token-demo"}
    payload = {
        "message_id": "msg-123",
        "from_email": "api-customer@example.com",
        "from_name": "API Customer",
        "subject": "Inbound mail",
        "body": "First copy of the email.",
        "headers": {"message-id": "msg-123"},
    }
    first = client.post("/integrations/inbound/email", json=payload, headers=headers)
    assert first.status_code == 200, first.text
    first_json = first.json()
    assert first_json["duplicate"] is False

    second = client.post("/integrations/inbound/email", json=payload, headers=headers)
    assert second.status_code == 200, second.text
    second_json = second.json()
    assert second_json["duplicate"] is True
    assert second_json["ticket_id"] == first_json["ticket_id"]
