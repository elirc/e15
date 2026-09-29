# Help Desk MVP

A pragmatic MVP for a multi-team support desk. It includes:

- role-based auth for staff, customers, and integration bots
- ticket queues with assignment, followers, tags, and status changes
- public replies and staff-only internal notes
- SLA timers with business-hours awareness
- basic automation rules and canned replies
- customer portal, staff workspace, and admin settings pages
- idempotent inbound email/webhook ingestion
- baseline reports and audit logging

## Quick start

1. Create a virtual environment and install dependencies:

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -e .[dev]
   ```

2. Run the app:

   ```powershell
   uvicorn app.main:app --reload
   ```

3. Open `http://127.0.0.1:8000`.

## Demo accounts

The app seeds a few users on first start:

- `admin@example.com` / `changeme123`
- `manager@example.com` / `changeme123`
- `agent@example.com` / `changeme123`
- `lightagent@example.com` / `changeme123`
- `customer@example.com` / `changeme123`
- `integration@example.com` / `changeme123`

## Test

```powershell
pytest
```

