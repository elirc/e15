from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import create_db_engine
from app.migrations import migrate_database
from app.models import User, Customer
from app.setup import initialize
from app.storage_audit import inspect_storage
from app.security import verify_password


def test_new_schema_has_no_demo_accounts_and_owner_setup_is_explicit(tmp_path):
    engine = create_db_engine(f"sqlite:///{(tmp_path / 'new.db').as_posix()}")
    migrate_database(engine, tmp_path / "backups")
    with Session(engine) as db:
        assert db.scalars(select(User)).all() == []
        initialize(
            db,
            "owner",
            name="Learning owner",
            email="OWNER@example.invalid",
            password="Long local password 123!",
        )
        db.commit()
        users = db.scalars(select(User)).all()
        assert len(users) == 1 and users[0].email == "owner@example.invalid"
        assert verify_password("Long local password 123!", users[0].password_hash)
        with pytest.raises(ValueError, match="already exist"):
            initialize(db, "demo")
        assert len(db.scalars(select(User)).all()) == 1
    engine.dispose()


def test_demo_setup_refuses_existing_non_account_data(tmp_path):
    engine = create_db_engine(f"sqlite:///{(tmp_path / 'existing.db').as_posix()}")
    migrate_database(engine, tmp_path / "backups")
    with Session(engine) as db:
        db.add(Customer(name="Preserved", email="kept@example.invalid"))
        db.commit()
        with pytest.raises(ValueError, match="empty database"):
            initialize(db, "demo")
        assert db.scalar(select(Customer)).name == "Preserved"
        assert db.scalars(select(User)).all() == []
    engine.dispose()


def test_storage_audit_reports_orphans_without_deleting_them(tmp_path):
    engine = create_db_engine(f"sqlite:///{(tmp_path / 'audit.db').as_posix()}")
    migrate_database(engine, tmp_path / "backups")
    root = tmp_path / "uploads"
    root.mkdir()
    orphan = root / "uncommitted.blob"
    orphan.write_bytes(b"preserve evidence")
    with Session(engine) as db:
        result = inspect_storage(db, root)
        assert result["record_issues"] == [] and result["unreferenced_files"] == [
            str(orphan)
        ]
        assert orphan.read_bytes() == b"preserve evidence"
    engine.dispose()
