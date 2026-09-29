import csv
import io
from datetime import timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db import Base, utcnow
from app.models import (
    Customer,
    MessageKind,
    Role,
    Team,
    TeamMember,
    Ticket,
    TicketFollower,
    TicketMessage,
    TicketPriority,
    TicketStatus,
    User,
)
from app.services import (
    csv_cell,
    get_ticket,
    report_csv,
    report_summary,
    serialize_ticket,
    staff_ticket_query,
    ticket_is_visible_to_user,
)


@pytest.fixture()
def fixture(tmp_path):
    engine = create_engine(f"sqlite:///{(tmp_path / 'visibility.db').as_posix()}")
    Base.metadata.create_all(engine)
    with Session(engine, expire_on_commit=False) as db:
        customers = [
            Customer(name="Customer A", email="a@example.invalid"),
            Customer(name="Customer B", email="b@example.invalid"),
        ]
        teams = [Team(name="A"), Team(name="B")]
        db.add_all(customers + teams)
        db.flush()
        users = {
            name: User(
                full_name=name,
                email=f"{name}@example.invalid",
                password_hash="unused",
                role=role,
                is_active=True,
            )
            for name, role in [
                ("admin", Role.INSTANCE_ADMIN),
                ("agent", Role.AGENT),
                ("solo", Role.AGENT),
                ("light", Role.LIGHT_AGENT),
                ("customer", Role.CUSTOMER),
                ("bot", Role.INTEGRATION_BOT),
            ]
        }
        users["customer"].customer_id = customers[0].id
        db.add_all(users.values())
        db.flush()
        db.add_all(
            [
                TeamMember(team_id=teams[0].id, user_id=users[name].id)
                for name in ["agent", "light"]
            ]
        )
        now = utcnow()
        tickets = []
        for index in range(1, 8):
            ticket = Ticket(
                number=index,
                subject="=1+1" if index == 1 else f"Ticket {index}",
                requester_id=customers[1 if index == 7 else 0].id,
                team_id=None if index == 1 else teams[0 if index == 2 else 1].id,
                assignee_id=users["agent"].id if index == 4 else None,
                status=TicketStatus.RESOLVED if index in [3, 4] else TicketStatus.OPEN,
                priority=TicketPriority.NORMAL,
                deleted=index == 6,
                created_at=now,
                first_responded_at=now + timedelta(minutes=10 if index == 4 else 999)
                if index in [3, 4]
                else None,
                resolved_at=now + timedelta(minutes=20 if index == 4 else 999)
                if index in [3, 4]
                else None,
                metadata_json={"private": "routing-secret"},
                custom_fields_json={"private": "staff-only"},
            )
            db.add(ticket)
            tickets.append(ticket)
        db.flush()
        db.add_all(
            [
                TicketFollower(ticket_id=tickets[4].id, user_id=users["agent"].id),
                TicketFollower(ticket_id=tickets[2].id, user_id=users["solo"].id),
            ]
        )
        db.add_all(
            [
                TicketMessage(
                    ticket_id=tickets[0].id,
                    author_user_id=users["agent"].id,
                    kind=MessageKind.PUBLIC,
                    body="Public answer",
                ),
                TicketMessage(
                    ticket_id=tickets[0].id,
                    author_user_id=users["agent"].id,
                    kind=MessageKind.INTERNAL,
                    body="Internal answer",
                ),
                TicketMessage(
                    ticket_id=tickets[2].id,
                    author_user_id=users["admin"].id,
                    kind=MessageKind.PUBLIC,
                    body="Hidden answer",
                ),
            ]
        )
        db.commit()
        db.expire_all()
        yield db, users, tickets
    engine.dispose()


@pytest.mark.parametrize(
    "name,expected",
    [
        ("admin", {1, 2, 3, 4, 5, 7}),
        ("agent", {1, 2, 4, 5}),
        ("solo", {1, 3}),
        ("light", {1, 2}),
        ("customer", {1, 2, 3, 4, 5}),
        ("bot", set()),
    ],
)
def test_sql_visibility_matches_detail_visibility_for_every_role(
    fixture, name, expected
):
    db, users, tickets = fixture
    listed = {
        ticket.number
        for ticket in db.scalars(staff_ticket_query(users[name])).unique().all()
    }
    detailed = {
        ticket.number
        for ticket in tickets
        if ticket_is_visible_to_user(ticket, users[name])
    }
    assert listed == detailed == expected


def test_summary_counts_averages_channel_volume_and_activity_only_visible_tickets(
    fixture,
):
    db, users, tickets = fixture
    result = report_summary(db, users["agent"])
    assert result["open_backlog"] == 3 and result["closed_tickets"] == 1
    assert result["average_first_response_minutes"] == 10
    assert result["average_resolution_minutes"] == 20
    assert sum(row["count"] for row in result["ticket_volume_by_channel"]) == 4
    assert result["agent_activity"] == [{"agent": "agent", "public_replies": 1}]


def test_csv_uses_the_same_scope_and_neutralizes_formula_text(fixture):
    db, users, tickets = fixture
    rows = list(csv.DictReader(io.StringIO(report_csv(db, users["agent"]))))
    assert {int(row["ticket_number"]) for row in rows} == {1, 2, 4, 5}
    assert rows[0]["subject"] == "'=1+1"


def test_customer_serialization_excludes_internal_fields_and_message_actor_ids(fixture):
    db, users, tickets = fixture
    ticket = get_ticket(db, tickets[0].id)
    result = serialize_ticket(ticket, staff_view=False)
    assert [message["body"] for message in result["messages"]] == ["Public answer"]
    assert (
        not {
            "metadata",
            "custom_fields",
            "followers",
            "tags",
            "assignee",
            "channel",
            "first_response_due_at",
        }
        & result.keys()
    )
    assert (
        "author_user_id" not in result["messages"][0]
        and "author_customer_id" not in result["messages"][0]
    )
    assert (
        serialize_ticket(ticket, staff_view=True)["metadata"]["private"]
        == "routing-secret"
    )


@pytest.mark.parametrize(
    "value", ["=1+1", " +formula", "-formula", "@formula", "\ttext", "\rtext", "\ntext"]
)
def test_csv_dangerous_prefixes_are_text(value):
    assert csv_cell(value) == "'" + value


def test_csv_keeps_ordinary_text_and_numbers():
    assert csv_cell('ordinary, quoted "text"') == 'ordinary, quoted "text"'
    assert csv_cell(12) == 12
