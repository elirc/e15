import io

from sqlalchemy import select
from sqlalchemy.orm import Session

import app.main as main
from app.models import Attachment, Ticket
from test_mvp import login


def version(client, url):
    response = client.get(url)
    assert response.status_code == 200, response.text
    return {"If-Match": str(response.json()["version"])}


def test_customer_crud_conflict_validation_pagination_and_roles(client):
    login(client, "admin@example.com")
    root = "/manage/customers"
    body = {
        "name": "CRUD % learner",
        "email": "crud@example.invalid",
        "notes": "First note",
    }
    created = client.post(root, json=body)
    assert created.status_code == 200, created.text
    identifier = created.json()["id"]
    url = f"{root}/{identifier}"
    assert client.post(root, json=body).status_code == 409
    initial = version(client, url)
    assert client.put(url, json=body).status_code == 428
    assert (
        client.put(url, json={**body, "unknown": "typo"}, headers=initial).status_code
        == 422
    )
    saved = client.put(url, json={**body, "name": "Changed % learner"}, headers=initial)
    assert saved.status_code == 200, saved.text
    assert client.put(url, json=body, headers=initial).status_code == 409
    assert (
        client.get(root, params={"search": "%"}).json()["items"][0]["name"]
        == "Changed % learner"
    )
    page = client.get(root, params={"page": 1, "page_size": 1}).json()
    assert len(page["items"]) == 1 and page["has_more"] is True
    assert client.get(root, params={"page_size": 101}).status_code == 422
    assert client.delete(url, headers=version(client, url)).status_code == 200
    assert client.get(url).status_code == 404
    client.post("/auth/logout")
    login(client, "agent@example.com")
    assert client.get(root).status_code == 403
    assert client.post(root, json=body).status_code == 403


def test_management_resource_crud_and_reference_guards(client):
    login(client, "admin@example.com")
    cases = [
        (
            "business-hours",
            {
                "name": "Weekend study",
                "timezone": "UTC",
                "schedule": {"6": [["09:00", "12:00"]]},
            },
        ),
        ("teams", {"name": "Unreferenced learning team", "member_ids": []}),
        ("channels", {"name": "Learning channel", "type": "api"}),
        ("slas", {"name": "Learning SLA", "first_response_minutes": 0}),
        (
            "canned-replies",
            {"title": "Learning greeting", "body_template": "Hello learner"},
        ),
        (
            "automations",
            {
                "name": "Learning disabled rule",
                "event": "on_update",
                "enabled": False,
                "actions": {"set_priority": "high"},
            },
        ),
    ]
    for kind, body in cases:
        root = f"/manage/{kind}"
        created = client.post(root, json=body)
        assert created.status_code == 200, (kind, created.text)
        url = f"{root}/{created.json()['id']}"
        field = "title" if kind == "canned-replies" else "name"
        updated = client.put(
            url,
            json={**body, field: body[field] + " edited"},
            headers=version(client, url),
        )
        assert updated.status_code == 200, (kind, updated.text)
        assert client.delete(url, headers=version(client, url)).status_code == 200
    assert (
        client.post(
            "/manage/teams", json={"name": "Bad refs", "member_ids": [999999]}
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/manage/channels",
            json={"name": "Bad channel", "type": "api", "routing_team_id": 999999},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/manage/slas", json={"name": "Other default", "is_default": True}
        ).status_code
        == 409
    )
    assert (
        client.delete(
            "/manage/customers/1", headers=version(client, "/manage/customers/1")
        ).status_code
        == 409
    )
    assert client.get("/manage/customers/1").status_code == 200


def test_ticket_stale_edit_terminal_timers_reopen_and_soft_delete(client):
    login(client, "admin@example.com")
    url = "/tickets/1"
    old = version(client, url)
    assert client.patch(url, json={"team_id": 999999}, headers=old).status_code == 422
    assert version(client, url) == old
    closed = client.patch(url, json={"status": "closed"}, headers=old)
    assert closed.status_code == 200, closed.text
    assert closed.json()["closed_at"] and closed.json()["resolved_at"]
    assert all(
        closed.json()[field] is None
        for field in [
            "first_response_due_at",
            "next_response_due_at",
            "resolution_due_at",
        ]
    )
    assert client.patch(url, json={"subject": "stale"}, headers=old).status_code == 409
    reopened = client.patch(url, json={"status": "open"}, headers=version(client, url))
    assert reopened.status_code == 200, reopened.text
    assert (
        reopened.json()["closed_at"] is None and reopened.json()["resolved_at"] is None
    )
    assert reopened.json()["resolution_due_at"] is not None
    deleted = client.delete(url, headers=version(client, url))
    assert deleted.status_code == 200, deleted.text
    assert client.get(url).status_code == 404
    with Session(main.engine) as db:
        ticket = db.get(Ticket, 1)
        assert ticket.deleted and len(ticket.messages) > 0


def test_upload_authorization_download_and_rollback_cleanup(client, monkeypatch):
    login(client, "admin@example.com")
    url = "/tickets/1"
    response = client.post(
        url + "/note",
        data={"body": "Private attachment"},
        files={
            "files": ("proof.html", b"<script>literal download</script>", "text/html")
        },
        headers=version(client, url),
    )
    assert response.status_code == 200, response.text
    attachment = response.json()["messages"][-1]["attachments"][0]
    download = client.get(f"/attachments/{attachment['id']}")
    assert (
        download.status_code == 200
        and download.content == b"<script>literal download</script>"
    )
    assert "attachment" in download.headers["content-disposition"]
    assert download.headers["content-type"] == "application/octet-stream"
    upload_dir = main.services.UPLOAD_DIR
    before = set(upload_dir.iterdir())
    response = client.post(
        url + "/reply",
        data={"body": "Too large"},
        files={
            "files": (
                "large.bin",
                b"x" * (5 * 1024 * 1024 + 1),
                "application/octet-stream",
            )
        },
        headers=version(client, url),
    )
    assert response.status_code == 413, response.text
    assert set(upload_dir.iterdir()) == before
    assert (
        client.post(
            url + "/reply",
            data={"body": "Bad filename"},
            files={"files": ("../outside.txt", b"x")},
            headers=version(client, url),
        ).status_code
        == 422
    )
    assert set(upload_dir.iterdir()) == before

    # File written successfully, then an automation fails before commit.
    def fail(*args, **kwargs):
        raise main.HTTPException(status_code=503, detail="Injected after-file failure")

    monkeypatch.setattr(main.services, "run_automations", fail)
    response = client.post(
        url + "/reply",
        data={"body": "Rollback file"},
        files={"files": ("rollback.txt", b"rollback")},
        headers=version(client, url),
    )
    assert response.status_code == 503 and set(upload_dir.iterdir()) == before
    client.post("/auth/logout")
    login(client, "customer@example.com")
    assert client.get(f"/attachments/{attachment['id']}").status_code == 403
    with Session(main.engine) as db:
        record = db.get(Attachment, attachment["id"])
        record.storage_path = str(upload_dir.parent / "outside.txt")
        db.commit()
    client.post("/auth/logout")
    login(client, "admin@example.com")
    assert client.get(f"/attachments/{attachment['id']}").status_code == 404
