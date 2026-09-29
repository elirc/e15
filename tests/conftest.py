from __future__ import annotations

from pathlib import Path
from functools import lru_cache

import pytest
from fastapi.testclient import TestClient
from fastapi import Request

from sqlalchemy import create_engine
from sqlalchemy.orm import Session
import app.config as config
import app.main as main_module
import app.services as services
from app.db import create_db_engine, get_db
from app.main import app
from app.migrations import migrate_database
from app.security import hash_password


@lru_cache(maxsize=4)
def fixture_password(password):
    # Cache the real hash for synthetic test identities only; authentication still
    # executes the production verifier. Application/demo setup keeps random salts.
    return hash_password(password)


@pytest.fixture()
def client(tmp_path: Path, monkeypatch):
    """Every test owns a new database and upload directory; no existing data is deleted."""
    test_engine = create_db_engine(
        f"sqlite:///{(tmp_path / 'helpdesk-test.db').as_posix()}"
    )
    upload_dir = tmp_path / "uploads"
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "UPLOAD_DIR", upload_dir)
    monkeypatch.setattr(services, "UPLOAD_DIR", upload_dir)
    monkeypatch.setattr(main_module, "engine", test_engine)
    monkeypatch.setattr(services, "hash_password", fixture_password)
    config.prepare_storage()
    migrate_database(test_engine, tmp_path / "migration-backups")
    with Session(test_engine) as db:
        db.connection().exec_driver_sql("BEGIN IMMEDIATE")
        services.seed_database(db)
        db.commit()

    def isolated_db(request: Request):
        with Session(test_engine, autoflush=False, expire_on_commit=False) as db:
            if request.method not in {"GET", "HEAD", "OPTIONS"}:
                db.connection().exec_driver_sql("BEGIN IMMEDIATE")
            try:
                yield db
            finally:
                if db.in_transaction():
                    db.rollback()

    previous = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = isolated_db
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        if previous is None:
            app.dependency_overrides.pop(get_db, None)
        else:
            app.dependency_overrides[get_db] = previous
        test_engine.dispose()
