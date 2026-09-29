from datetime import timedelta

from app.db import utcnow
from app.models import TicketStatus
from app.services import (
    public_reply_state,
    refresh_sla,
    add_business_minutes,
    team_business_hours,
    default_sla,
)
from test_visibility import fixture


def pending_ticket(db, ticket):
    now = utcnow()
    ticket.status = TicketStatus.PENDING
    ticket.first_responded_at = now - timedelta(hours=1)
    ticket.first_response_due_at = None
    ticket.next_response_due_at = None
    ticket.resolution_due_at = None
    ticket.metadata_json = {
        "sla_pause": {"next_response_minutes": 1, "resolution_minutes": 20}
    }
    return now


def test_customer_followup_replaces_paused_next_response_with_new_window(fixture):
    db, users, tickets = fixture
    ticket = tickets[0]
    now = pending_ticket(db, ticket)
    public_reply_state(db, ticket, now, actor_customer=ticket.requester)
    refresh_sla(ticket, db)
    expected = add_business_minutes(
        now, default_sla(db).next_response_minutes, team_business_hours(ticket, db)
    )
    assert (
        ticket.status == TicketStatus.OPEN and ticket.next_response_due_at == expected
    )
    assert "sla_pause" not in ticket.metadata_json


def test_staff_reply_clears_resumed_next_response_timer(fixture):
    db, users, tickets = fixture
    ticket = tickets[0]
    now = pending_ticket(db, ticket)
    public_reply_state(db, ticket, now, actor_user=users["agent"])
    refresh_sla(ticket, db)
    assert ticket.status == TicketStatus.OPEN and ticket.next_response_due_at is None
    assert ticket.first_response_due_at is None and ticket.resolution_due_at is not None
