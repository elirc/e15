import asyncio
import uuid

import pytest
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

import app.main as main_module
from app.models import Attachment, Customer, MessageKind, Ticket, TicketMessage
from app.services import (
    add_message,
    apply_ticket_updates,
    get_or_create_customer,
    get_ticket,
    merge_tickets,
    split_ticket,
)
from test_visibility import fixture


def test_public_intake_cannot_edit_or_disclose_an_existing_profile(client):
    with Session(main_module.engine) as db:
        customer = db.scalar(
            select(Customer).where(Customer.email == "customer@example.com")
        )
        original = (customer.name, customer.phone, customer.company)
    response = client.post(
        "/portal/tickets",
        headers={"Idempotency-Key": str(uuid.uuid4())},
        data={
            "name": "Forged profile name",
            "email": "CUSTOMER@example.com",
            "phone": "555-changed",
            "company": "Changed company",
            "subject": "Unverified intake",
            "body": "Please review this request.",
        },
    )
    assert response.status_code == 200, response.text
    assert set(response.json()) == {"id", "number", "status", "receipt"}
    with Session(main_module.engine) as db:
        customer = db.scalar(
            select(Customer).where(Customer.email == "customer@example.com")
        )
        assert (customer.name, customer.phone, customer.company) == original
        ticket = get_ticket(db, response.json()["id"])
        assert ticket.metadata_json["identity_verified"] is False
        assert ticket.messages[0].author_customer_id is None
    assert client.get(f"/portal/tickets/{response.json()['id']}").status_code == 401


@pytest.mark.parametrize(
    "name,email",
    [
        ("", "a@example.invalid"),
        ("Name", "invalid"),
        ("Name", "a@example.invalid\n"),
        ("N\nName", "a@example.invalid"),
    ],
)
def test_invalid_customer_identity_rejects_before_creation(fixture, name, email):
    db, users, tickets = fixture
    count = len(db.scalars(select(Customer)).all())
    with pytest.raises(HTTPException) as error:
        get_or_create_customer(db, name, email)
    assert error.value.status_code == 422
    assert len(db.scalars(select(Customer)).all()) == count


def test_cross_requester_merge_rejects_without_moving_history(fixture):
    db, users, tickets = fixture
    with pytest.raises(HTTPException) as error:
        merge_tickets(db, tickets[0], tickets[6], users["admin"])
    assert error.value.status_code == 409
    assert tickets[6].merged_into_id is None


def test_merge_moves_message_and_attachment_together_and_locks_source(fixture):
    db, users, tickets = fixture
    target, source = tickets[0], tickets[1]
    message = TicketMessage(
        ticket=source, kind=MessageKind.PUBLIC, body="Source conversation"
    )
    db.add(message)
    message.attachments.append(
        Attachment(
            ticket_id=source.id,
            filename="proof.txt",
            content_type="text/plain",
            size=4,
            storage_path="synthetic-unused-path",
        )
    )
    db.add(message)
    db.commit()
    attachment = message.attachments[0]
    merge_tickets(db, target, source, users["admin"])
    db.commit()
    assert message.ticket_id == attachment.ticket_id == target.id
    assert source.merged_into_id == target.id and source.archived
    with pytest.raises(HTTPException) as error:
        apply_ticket_updates(db, source, {"subject": "Should reject"}, users["admin"])
    assert error.value.status_code == 409
    with pytest.raises(HTTPException):
        asyncio.run(
            add_message(
                db,
                source,
                body="Should reject",
                kind=MessageKind.PUBLIC,
                actor_user=users["admin"],
            )
        )


def test_split_moves_selected_message_and_attachment_to_same_new_ticket(fixture):
    db, users, tickets = fixture
    source = tickets[0]
    message = TicketMessage(
        ticket=source, kind=MessageKind.PUBLIC, body="Split conversation"
    )
    db.add(message)
    message.attachments.append(
        Attachment(
            ticket_id=source.id,
            filename="proof.txt",
            content_type="text/plain",
            size=4,
            storage_path="synthetic-unused-path",
        )
    )
    db.add(message)
    db.commit()
    attachment = message.attachments[0]
    result = split_ticket(db, source, [message.id], users["agent"])
    db.commit()
    assert result.id != source.id and result.requester_id == source.requester_id
    assert message.ticket_id == attachment.ticket_id == result.id


@pytest.mark.parametrize("ids", [[], [999999], [1, 1], [True], ["1"]])
def test_split_rejects_invalid_selection_before_new_ticket(fixture, ids):
    db, users, tickets = fixture
    before = len(db.scalars(select(Ticket)).all())
    with pytest.raises(HTTPException) as error:
        split_ticket(db, tickets[0], ids, users["agent"])
    assert error.value.status_code == 422
    assert len(db.scalars(select(Ticket)).all()) == before


def test_light_agent_cannot_edit_split_or_merge(fixture):
    db, users, tickets = fixture
    for operation in [
        lambda: apply_ticket_updates(
            db, tickets[0], {"subject": "Denied"}, users["light"]
        ),
        lambda: split_ticket(db, tickets[0], [1], users["light"]),
        lambda: merge_tickets(db, tickets[0], tickets[1], users["light"]),
    ]:
        with pytest.raises(HTTPException) as error:
            operation()
        assert error.value.status_code == 403
