# Tata Power Solar MES

Solar Module Manufacturing Execution System built with Flask, SQLAlchemy and SQLite. This is a modular monolith designed for a single initial factory and factory-scoped access for future expansion.

## Run on Windows (PowerShell)

```powershell
cd C:\Users\Adecco-AjithK\Desktop\solar_mes_app
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
python -m flask --app run.py db upgrade
python -m flask --app run.py create-admin
python -m flask --app run.py seed-demo
python run.py
```

The admin command prompts for credentials and never installs a default password. `python run.py` prints the login URL and opens it in your default browser. Set `SOLARMES_OPEN_BROWSER=0` to disable browser opening, or set `SOLARMES_PORT` to choose another port. For shared local testing use `waitress-serve --listen=127.0.0.1:8080 run:app`.

Set a private persistent `SECRET_KEY` in `.env` before signing in so sessions remain valid across restarts. Generate one with `python -c "import secrets; print(secrets.token_hex(32))"` and paste the output as the value of `SECRET_KEY`.

## Scope and safety

The application includes administration, master data, production planning, lot execution and movement, process operations, defects, inspections, rework, traceability, audit history, CSV reporting and database backup/restore commands. Process screens are driven by configured route steps and JSON field definitions. Seeded values are explicitly demonstration data. No demonstration acceptance value is a factory standard; engineering and quality must approve real limits.

SQLite is appropriate for development and low-volume single-server use. Its concurrent-write capacity is limited; do not put a shared SQLite database file on a network share for a busy factory. Use a supported client-server database (such as PostgreSQL) for factory deployment after IT/security review. Keep `SECRET_KEY` private and configure it in the environment.

## Migrations

Alembic is configured in `migrations/`. `flask db revision --autogenerate -m "description"` and `flask db upgrade` manage schema changes. Initial local setup uses `init-db` for convenience; production schema changes must use reviewed migrations.

## Backup

Use `python -m flask --app run.py backup-db --output backups/solarmes-backup.sqlite3`. Restore only while the application is stopped: `python -m flask --app run.py restore-db --source backups/solarmes-backup.sqlite3 --confirm`.

## Verification

Run `pytest` from the project root. The test suite covers authentication, access controls, audit logging, lot movements, process quantity reconciliation, inspection and traceability.

## Architecture

Routes are presentation-only; workflow rules live in services and database access uses SQLAlchemy repositories/models. UUIDs are stored as portable strings, timestamps are timezone-aware UTC values, and the schema avoids SQLite-only application logic. See `documentation/architecture.md` and `documentation/erd.md`.
