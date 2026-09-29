from types import SimpleNamespace

import pytest
from fastapi import HTTPException, Request

from app import contracts as c
from app.main import check_expected_version


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"subject": None},
        {"status": "unknown"},
        {"priority": 2},
        {"team_id": "1"},
        {"assignee_id": True},
        {"requester_id": 1},
        {"deleted": True},
        {"tags": None},
        {"custom_fields": {"cost": float("inf")}},
        {"subject": "line\nbreak"},
        {"type": "\ud800"},
        {"subject": " " * 10},
    ],
)
def test_ticket_patch_rejects_wrong_types_unknown_fields_and_invalid_text(payload):
    with pytest.raises(c.ContractError):
        c.validate(payload, c.TicketPatch, patch=True)


def test_partial_update_keeps_omitted_fields_distinct_from_explicit_null():
    assert c.validate({"subject": "  New subject  "}, c.TicketPatch, patch=True) == {
        "subject": "New subject"
    }
    assert c.validate(
        {"team_id": None, "assignee_id": None}, c.TicketPatch, patch=True
    ) == {"team_id": None, "assignee_id": None}


@pytest.mark.parametrize(
    "payload",
    [
        {"name": "SLA", "pause_on_hold": "false"},
        {"name": "SLA", "first_response_minutes": True},
        {"name": "SLA", "resolution_minutes": -1},
        {"name": "SLA", "resolution_minutes": 525601},
    ],
)
def test_sla_contract_does_not_coerce_invalid_values(payload):
    with pytest.raises(c.ContractError):
        c.validate(payload, c.SLABody)


def test_zero_minute_sla_is_preserved_and_not_replaced_by_default():
    assert (
        c.validate({"name": "Immediate", "first_response_minutes": 0}, c.SLABody)[
            "first_response_minutes"
        ]
        == 0
    )


def test_automation_typo_and_missing_action_are_rejected():
    for actions in [{"set_priorty": "high"}, {}]:
        with pytest.raises(c.ContractError):
            c.validate(
                {"name": "Rule", "event": "on_create", "actions": actions},
                c.AutomationBody,
            )


def test_automation_accepts_known_conditions_and_actions():
    value = c.validate(
        {
            "name": "Route",
            "event": "on_create",
            "conditions": {"priority": ["high"]},
            "actions": {"assign_team_id": 2},
        },
        c.AutomationBody,
    )
    assert value["conditions"] == {"priority": ["high"]} and value["actions"] == {
        "assign_team_id": 2
    }


def test_duplicate_members_are_rejected_before_database_work():
    with pytest.raises(c.ContractError):
        c.validate({"name": "Team", "member_ids": [1, 1]}, c.TeamBody)


def test_large_message_and_deep_custom_data_are_rejected():
    with pytest.raises(c.ContractError):
        c.validate({"body": "x" * 20001}, c.MessageBody)
    value = "leaf"
    for _ in range(8):
        value = {"child": value}
    with pytest.raises(c.ContractError):
        c.validate({"custom_fields": value}, c.TicketPatch, patch=True)


@pytest.mark.parametrize(
    "header,status",
    [(None, 428), ("1", 409), ("*", 422), ('"2', 422), ("0", 422), ("2,3", 422)],
)
def test_missing_stale_or_malformed_version_headers_reject(header, status):
    headers = [] if header is None else [(b"if-match", header.encode())]
    request = Request({"type": "http", "headers": headers})
    with pytest.raises(HTTPException) as error:
        check_expected_version(request, SimpleNamespace(version=2))
    assert error.value.status_code == status


def test_exact_reviewed_version_accepts_plain_or_quoted_header():
    for value in [b"2", b'"2"']:
        check_expected_version(
            Request({"type": "http", "headers": [(b"if-match", value)]}),
            SimpleNamespace(version=2),
        )
