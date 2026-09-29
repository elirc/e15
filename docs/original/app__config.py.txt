from __future__ import annotations

from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
UPLOAD_DIR = BASE_DIR / "uploads"
DATA_DIR.mkdir(exist_ok=True)
UPLOAD_DIR.mkdir(exist_ok=True)

DATABASE_URL = f"sqlite:///{(DATA_DIR / 'helpdesk.db').as_posix()}"
SESSION_COOKIE = "helpdesk_session"
SESSION_TTL_DAYS = 14
MAX_ATTACHMENT_SIZE = 5 * 1024 * 1024

