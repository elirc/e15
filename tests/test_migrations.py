from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sqlite3

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from app.migrations import MigrationError, VERSION_TABLES, migrate_database
from app.models import Customer


def legacy(tmp_path):
    path = tmp_path / "legacy.sqlite3"
    with sqlite3.connect(path) as db:
        db.executescript(
            (
                Path(__file__).parents[1] / "verification/fixtures/legacy-schema.sql"
            ).read_text(encoding="utf-8")
        )
        db.execute(
            "INSERT INTO customers(id,name,email,created_at) VALUES(1,'Preserved customer','kept@example.invalid','2026-09-09 00:00:00')"
        )
        db.execute(
            "INSERT INTO tickets(id,number,subject,requester_id,status,priority,custom_fields_json,metadata_json,archived,deleted,created_at,updated_at) VALUES(1,1001,'Preserved ticket',1,'OPEN','NORMAL','{}','{}',0,0,'2026-09-09 00:00:00','2026-09-09 00:00:00')"
        )
    return path, create_engine(
        f"sqlite:///{path.as_posix()}", connect_args={"check_same_thread": False}
    )


def columns(db, table):
    return {row[1] for row in db.execute(f'PRAGMA table_info("{table}")')}


def test_additive_upgrade_preserves_records_and_original_schema_in_consistent_backup(
    tmp_path,
):
    path, engine = legacy(tmp_path)
    result = migrate_database(engine, tmp_path / "backups")
    assert result["migrated"] and Path(result["backup"]).is_file()
    with sqlite3.connect(path) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 1
        assert db.execute("SELECT name,version FROM customers").fetchone() == (
            "Preserved customer",
            1,
        )
        assert db.execute("SELECT subject,version FROM tickets").fetchone() == (
            "Preserved ticket",
            1,
        )
        assert all("version" in columns(db, table) for table in VERSION_TABLES)
        assert "fingerprint" in columns(db, "inbound_messages")
    with sqlite3.connect(result["backup"]) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 0
        assert (
            db.execute("SELECT subject FROM tickets").fetchone()[0]
            == "Preserved ticket"
        )
        assert all("version" not in columns(db, table) for table in VERSION_TABLES)
        assert "fingerprint" not in columns(db, "inbound_messages")
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    engine.dispose()


def test_repeated_startup_does_not_reset_records_or_create_another_backup(tmp_path):
    path, engine = legacy(tmp_path)
    migrate_database(engine, tmp_path / "backups")
    with Session(engine) as db:
        db.get(Customer, 1).name = "Edited after migration"
        db.commit()
    result = migrate_database(engine, tmp_path / "backups")
    assert not result["migrated"] and result["backup"] is None
    assert len(list((tmp_path / "backups").glob("*.sqlite3"))) == 1
    with Session(engine) as db:
        assert db.get(Customer, 1).name == "Edited after migration"
    engine.dispose()


def test_two_startups_perform_one_migration(tmp_path):
    path, engine = legacy(tmp_path)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(
            pool.map(lambda _: migrate_database(engine, tmp_path / "backups"), range(2))
        )
    assert sum(result["migrated"] for result in results) == 1
    assert len(list((tmp_path / "backups").glob("*.sqlite3"))) == 1
    engine.dispose()


def test_orm_compare_and_swap_rejects_a_stale_customer_write(tmp_path):
    path, engine = legacy(tmp_path)
    migrate_database(engine, tmp_path / "backups")
    with Session(engine) as left, Session(engine) as right:
        winner, loser = left.get(Customer, 1), right.get(Customer, 1)
        winner.name = "Accepted edit"
        left.commit()
        loser.name = "Losing edit"
        with pytest.raises(StaleDataError):
            right.commit()
        right.rollback()
    with Session(engine) as db:
        accepted = db.get(Customer, 1)
        assert accepted.name == "Accepted edit" and accepted.version == 2
    engine.dispose()


def test_future_schema_is_refused_without_backup_or_reset(tmp_path):
    path, engine = legacy(tmp_path)
    with sqlite3.connect(path) as db:
        db.execute("PRAGMA user_version=99")
    before = path.read_bytes()
    with pytest.raises(MigrationError, match="unsupported"):
        migrate_database(engine, tmp_path / "backups")
    assert path.read_bytes() == before and not (tmp_path / "backups").exists()
    engine.dispose()


def test_unknown_layout_is_refused_without_removing_a_column(tmp_path):
    path, engine = legacy(tmp_path)
    with sqlite3.connect(path) as db:
        db.execute("ALTER TABLE tickets ADD COLUMN custom_extension TEXT")
    with pytest.raises(MigrationError, match="unsupported layout"):
        migrate_database(engine, tmp_path / "backups")
    with sqlite3.connect(path) as db:
        assert "custom_extension" in columns(
            db, "tickets"
        ) and "version" not in columns(db, "tickets")
    assert not (tmp_path / "backups").exists()
    engine.dispose()


def test_mid_migration_failure_rolls_back_schema_and_keeps_backup(tmp_path):
    path, engine = legacy(tmp_path)

    def fail(_conn, _cursor, statement, _params, _context, _many):
        if statement.startswith('ALTER TABLE "teams"'):
            raise RuntimeError("Injected DDL failure")

    event.listen(engine, "before_cursor_execute", fail)
    with pytest.raises(RuntimeError, match="Injected"):
        migrate_database(engine, tmp_path / "backups")
    event.remove(engine, "before_cursor_execute", fail)
    with sqlite3.connect(path) as db:
        assert all("version" not in columns(db, table) for table in VERSION_TABLES)
        assert db.execute("PRAGMA user_version").fetchone()[0] == 0
    assert len(list((tmp_path / "backups").glob("*.sqlite3"))) == 1
    engine.dispose()


def test_existing_orphan_reference_is_preserved_for_review(tmp_path):
    path, engine = legacy(tmp_path)
    with sqlite3.connect(path) as db:
        db.execute("UPDATE tickets SET requester_id=999")
    with pytest.raises(MigrationError, match="foreign-key"):
        migrate_database(engine, tmp_path / "backups")
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT requester_id FROM tickets").fetchone()[0] == 999
    engine.dispose()


def test_new_database_creates_current_schema_without_a_migration_backup(tmp_path):
    engine = create_engine(f"sqlite:///{(tmp_path / 'new.sqlite3').as_posix()}")
    result = migrate_database(engine, tmp_path / "backups")
    assert result == {"created": True, "migrated": False, "backup": None, "version": 1}
    assert not (tmp_path / "backups").exists()
    with Session(engine) as db:
        customer = Customer(name="New", email="new@example.invalid")
        db.add(customer)
        db.commit()
        assert customer.version == 1
    engine.dispose()
