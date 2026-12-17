# Tata Power Solar MES architecture

Tata Power Solar MES is a Flask modular monolith. Blueprints provide web presentation, services enforce manufacturing rules, SQLAlchemy provides database access, and Alembic owns schema evolution. SQLite is the development database; model identifiers are portable UUID strings, and the schema avoids application-level SQLite-specific SQL.

## Layers

- Presentation: Flask routes, Jinja templates, static assets, CSRF-protected forms.
- Security: Flask-Login sessions, Werkzeug password hashes, permission decorator, factory grants.
- Business: production and quality workflow services with transaction boundaries and immutable audit events.
- Data: SQLAlchemy relational models and repository-style ORM queries.
- Reporting: stored operation and inspection records, CSV export; pandas/openpyxl can support later analytical and Excel exports.
- Operations: interactive admin creation, demonstration seeding and SQLite backup/restore CLI commands.

## Database and concurrency

Use a separate SQLAlchemy session per request. Critical workflows lock rows where supported and validate state in services; SQLite itself serializes writes and has limited concurrency. Do not share a SQLite network file for busy factory operation. Move to PostgreSQL for multi-user factory deployment and review deployment security, backups, access controls and IT approval.

## Security notes

Set a private `SECRET_KEY` through environment configuration. Password hashes use Werkzeug. CSRF is enabled for forms. Routes enforce permission codes and factory checks for transactional operations. The first administrator is created interactively and receives the wildcard permission. Keep administrative access restricted and use TLS and a hardened reverse proxy in production.

## Manufacturing data safety

Route steps and process form fields are configuration driven. Operation completion verifies quantity reconciliation and route order; lot movements require the current operation. Audit records are append-only from application screens. Corrections must be implemented as separately audited reversal/correction transactions before production release. Seeded names are marked DEMO DATA, and example specification data explicitly says no acceptance limits were supplied.
