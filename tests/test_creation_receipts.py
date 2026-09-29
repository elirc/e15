from concurrent.futures import ThreadPoolExecutor
import uuid

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

import app.main as main
from app.models import InboundMessage, Ticket


def key():
    return {"Idempotency-Key": str(uuid.uuid4())}


def draft():
    return {
        "name": "Receipt learner",
        "email": "receipt@example.invalid",
        "subject": "A repeatable submission",
        "body": "Preserve this draft.",
    }


def test_portal_retry_conflict_and_missing_key(client):
    assert client.post("/portal/tickets", data=draft()).status_code == 428
    headers = key()
    first = client.post("/portal/tickets", data=draft(), headers=headers)
    assert first.status_code == 200, first.text
    replay = client.post("/portal/tickets", data=draft(), headers=headers)
    assert replay.json() == first.json()
    assert set(first.json()) == {"id", "number", "status", "receipt"}
    changed = client.post(
        "/portal/tickets",
        data={**draft(), "body": "Different content"},
        headers=headers,
    )
    assert changed.status_code == 409
    with Session(main.engine) as db:
        assert (
            db.scalar(
                select(func.count())
                .select_from(InboundMessage)
                .where(InboundMessage.source == "portal")
            )
            == 1
        )
        assert (
            db.get(Ticket, first.json()["id"]).messages[0].body
            == "Preserve this draft."
        )


def test_simultaneous_same_key_creates_one_ticket(client):
    headers = key()
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(
            pool.map(
                lambda _: client.post("/portal/tickets", data=draft(), headers=headers),
                range(2),
            )
        )
    assert [item.status_code for item in responses] == [200, 200]
    assert responses[0].json()["id"] == responses[1].json()["id"]
    with Session(main.engine) as db:
        assert (
            db.scalar(
                select(func.count())
                .select_from(InboundMessage)
                .where(InboundMessage.source == "portal")
            )
            == 1
        )


def test_failed_receipt_insert_rolls_back_ticket_and_customer(client, monkeypatch):
    with Session(main.engine) as db:
        before = db.scalar(select(func.count()).select_from(Ticket))

    def fail(*args):
        raise main.HTTPException(status_code=503, detail="Injected receipt failure")

    monkeypatch.setattr(main, "record_receipt", fail)
    response = client.post("/portal/tickets", data=draft(), headers=key())
    assert response.status_code == 503
    with Session(main.engine) as db:
        assert db.scalar(select(func.count()).select_from(Ticket)) == before
        assert (
            db.scalar(
                select(func.count())
                .select_from(InboundMessage)
                .where(InboundMessage.source == "portal")
            )
            == 0
        )


@pytest.mark.parametrize(
    "route,payload",
    [
        (
            "email",
            {
                "message_id": "receipt-1",
                "from_email": "mail@example.invalid",
                "body": "Original",
            },
        ),
        (
            "webhook",
            {
                "external_id": "receipt-1",
                "email": "webhook@example.invalid",
                "body": "Original",
            },
        ),
    ],
)
def test_integration_receipt_detects_changed_payload(client, route, payload):
    headers = {"Authorization": "Bearer integration-token-demo"}
    url = f"/integrations/inbound/{route}"
    first = client.post(url, json=payload, headers=headers)
    assert first.status_code == 200, first.text
    replay = client.post(url, json=payload, headers=headers)
    assert replay.status_code == 200 and replay.json()["duplicate"] is True
    assert replay.json()["ticket_id"] == first.json()["ticket_id"]
    assert (
        client.post(
            url, json={**payload, "body": "Changed"}, headers=headers
        ).status_code
        == 409
    )


def test_legacy_receipt_is_preserved_and_not_blindly_replayed(client):
    with Session(main.engine) as db:
        db.add(
            InboundMessage(
                source="email", external_id="legacy", ticket_id=1, fingerprint=None
            )
        )
        db.commit()
    response = client.post(
        "/integrations/inbound/email",
        json={
            "message_id": "legacy",
            "from_email": "old@example.invalid",
            "body": "Unverifiable",
        },
        headers={"Authorization": "Bearer integration-token-demo"},
    )
    assert response.status_code == 409 and "legacy" in response.json()["detail"]
    with Session(main.engine) as db:
        assert (
            db.scalar(
                select(InboundMessage).where(InboundMessage.external_id == "legacy")
            ).fingerprint
            is None
        )
