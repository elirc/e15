"""Authentication failure contracts against an isolated SQLite database."""

import base64
from datetime import timedelta

import pytest
from fastapi import HTTPException, Request, Response
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.db import Base, utcnow
from app.main import login, resolve_token_user
from app.models import ApiToken, Role, Session as LoginSession, User
from app.security import hash_password, hash_token, verify_password


@pytest.mark.parametrize(
    "stored",
    [
        None,
        42,
        "",
        "not base64",
        "\u2603" * 64,
        "A" * 64,
        base64.b64encode(b"x" * 47).decode(),
        base64.b64encode(b"x" * 49).decode(),
    ],
)
def test_malformed_password_hash_rejects_without_server_error(stored):
    assert verify_password("a sample password", stored) is False


def test_existing_hash_roundtrip_and_wrong_password():
    stored = hash_password("a sample password", salt=b"0123456789abcdef")
    assert verify_password("a sample password", stored)
    assert not verify_password("different password", stored)


def test_password_input_types_size_and_encoding_are_bounded():
    stored = hash_password("valid")
    for password in [None, {}, 1, "x" * 1025, "\ud800"]:
        assert verify_password(password, stored) is False


@pytest.fixture()
def db(tmp_path):
    engine = create_engine(f"sqlite:///{(tmp_path / 'auth.db').as_posix()}")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        user = User(
            full_name="Test agent",
            email="test@example.invalid",
            password_hash=hash_password("valid"),
            role=Role.AGENT,
            is_active=True,
        )
        session.add(user)
        session.commit()
        yield session, user
    engine.dispose()


@pytest.mark.parametrize(
    "expires,active,expected",
    [(-60, True, False), (60, True, True), (None, True, True), (60, False, False)],
)
def test_api_token_expiry_and_account_activity(db, expires, active, expected):
    session, user = db
    user.is_active = active
    token = ApiToken(
        user_id=user.id,
        label="Isolated fixture",
        token_hash=hash_token("fixture-token"),
        expires_at=None if expires is None else utcnow() + timedelta(seconds=expires),
    )
    session.add(token)
    session.commit()
    found = resolve_token_user(session, "fixture-token")
    assert (found is not None) is expected
    assert (token.last_used_at is not None) is expected


def test_inactive_login_does_not_create_a_session(db):
    session, user = db
    user.is_active = False
    session.commit()
    request = Request({"type": "http", "headers": [], "client": ("127.0.0.1", 1234)})
    with pytest.raises(HTTPException) as error:
        login({"email": user.email, "password": "valid"}, request, Response(), session)
    assert error.value.status_code == 401
    assert session.scalar(select(func.count()).select_from(LoginSession)) == 0


@pytest.mark.parametrize(
    "payload",
    [
        {"email": [], "password": "valid"},
        {"email": "test@example.invalid", "password": {}},
        {"email": "x" * 256, "password": "valid"},
    ],
)
def test_invalid_login_field_shapes_reject_without_session(db, payload):
    session, user = db
    request = Request({"type": "http", "headers": [], "client": ("127.0.0.1", 1234)})
    with pytest.raises(HTTPException) as error:
        login(payload, request, Response(), session)
    assert error.value.status_code == 401
    assert session.scalar(select(func.count()).select_from(LoginSession)) == 0
