# SafeYatra PostgreSQL database design

## Responsibility boundary

PostgreSQL stores dynamic account data only: user profiles, password hashes, saved places, server-calculated saved routes, and search history. The Chamoli boundary, road network, 5,948 landslide exposure records, susceptibility overlays, inventory, statistics and model outputs remain unchanged deployment assets under `static/data/`. No GIS or ML dataset is uploaded into PostgreSQL.

## Architecture

```mermaid
flowchart LR
  Browser[Leaflet and account UI] -->|same-origin JSON + session cookie + CSRF token| Flask[Flask on Render]
  Flask -->|DATABASE_URL · TLS · bounded pool| AppRole[safeyatra_app role]
  Alembic[One-off operator migration] -->|temporary admin URL · TLS| Admin[Supabase migration connection]
  AppRole --> PG[(Supabase PostgreSQL)]
  Admin --> PG
  Flask --> GIS[Committed GeoJSON, CSV and raster PNG assets]
  PG --- Users[Users]
  Users --> Places[Saved places]
  Users --> Routes[Saved routes]
  Users --> Searches[Search history]
```

## Entity relationship diagram

```mermaid
erDiagram
  USERS ||--o{ SAVED_PLACES : owns
  USERS ||--o{ SAVED_ROUTES : owns
  USERS ||--o{ SEARCH_HISTORY : records
  USERS {
    uuid id PK
    varchar full_name
    varchar email UK
    varchar password_hash
    timestamptz created_at
    timestamptz updated_at
  }
  SAVED_PLACES {
    uuid id PK
    uuid user_id FK
    varchar name
    double latitude
    double longitude
    timestamptz created_at
  }
  SAVED_ROUTES {
    uuid id PK
    uuid user_id FK
    varchar start_name
    varchar destination_name
    double source_latitude
    double source_longitude
    double destination_latitude
    double destination_longitude
    double distance_km
    double exposure_index "nullable"
    double exposure_coverage "nullable"
    varchar route_type
    jsonb route_geometry
    timestamptz created_at
  }
  SEARCH_HISTORY {
    uuid id PK
    uuid user_id FK
    varchar query
    jsonb selected_location "nullable"
    timestamptz created_at
  }
```

All foreign keys cascade on user deletion. The app currently has no self-service account deletion endpoint. PostgreSQL also enforces coordinate ranges, route type, nonnegative distance, and exposure/coverage ranges. Email uniqueness uses a case-insensitive unique index. Per-user/time indexes support the recent items dashboard.

## Authentication and authorization flow

1. The browser first loads `/api/auth/me` to receive a random CSRF token stored in the signed Flask session cookie.
2. Signup validates name/email/password, normalizes email, computes a Werkzeug scrypt hash, and inserts through SQLAlchemy. Login looks up the account through a narrowly scoped PostgreSQL `SECURITY DEFINER` function, checks the scrypt hash, then regenerates the session.
3. Mutating browser requests send `X-CSRF-Token`; the server checks it using constant-time comparison and rejects cross-origin requests. Passwords are never returned or stored in plaintext.
4. The server signs route snapshots with its `SECRET_KEY`. Saved routes are accepted only when their HMAC, source/destination context, route metrics and one-hour validity window match a route actually returned by SafeYatra. Unknown exposure remains `NULL`.
5. For each authenticated PostgreSQL transaction, the app sets transaction-local `app.user_id`. RLS policies require that value to match the row owner. The `safeyatra_app` login is non-superuser, cannot create roles/databases, and has CRUD only on the four user tables plus execute permission on the account lookup function.

Supabase's public Data API is not used by the website. Keep the Data API disabled if it is not otherwise needed. The server never receives a Supabase service-role key; it uses PostgreSQL over TLS. All SQL values are parameterized.

## Connection and environment configuration

For Render's outbound network, use Supabase's **Session pooler** (Supavisor) connection shown in the project's Connect dialog; do not construct the pooler hostname. Use `sslmode=require`. The session pooler uses its displayed project-scoped database username format; replace the database role/password only as described by the project connection instructions.

Set these values in Render's secret environment settings, not in Git:

| Variable | Purpose |
| --- | --- |
| `DATABASE_URL` | Runtime session-pooler URL for the restricted `safeyatra_app` role, with `sslmode=require`. |
| `MIGRATION_DATABASE_URL` | Temporary admin session-pooler URL used only for a one-off Alembic operation. It is not required by the public service and should be removed from Render after migration. |
| `APP_DB_PASSWORD` | Temporary random password used to provision/rotate the restricted role. Keep it out of the runtime environment after provisioning. |
| `SECRET_KEY` | Existing persistent Flask signing key; preserve the current Render value. |
| `APP_ENV=production` | Requires `SECRET_KEY` and turns on secure cookies. |
| `COOKIE_SECURE=true` | Secure HTTPS session cookie. |

`database.py` normalizes PostgreSQL URLs to psycopg 3 and forces `sslmode=require` if omitted. Each Gunicorn worker uses a small SQLAlchemy pool (2 connections, no overflow, pre-ping and 5-minute recycle). With the current single worker, this stays within the Free database connection budget. The admin URL is not used by the Flask request pool.

The migration runner uses only `MIGRATION_DATABASE_URL`; it never elevates the restricted `DATABASE_URL` connection. If the admin URL is absent, it skips migrations and lets Flask start with the existing schema. Account endpoints return a controlled HTTP 503 until PostgreSQL is reachable and migrated. `/healthz` intentionally checks the map data/road graph independently of the account database.

## Schema migrations

Migration revisions are versioned under `migrations/versions/`:

- `20261129_0001`: creates the four data tables, indexes, checks, the login lookup function and PostgreSQL RLS policies.
- `20261129_0002`: provisions the least-privilege `safeyatra_app` role from `APP_DB_PASSWORD` and grants only the needed table/function privileges. SQLite skips this production-only role migration.

Local development may use SQLite:

```powershell
$env:DATABASE_URL = "sqlite:///safeyatra-dev.sqlite"
python -m alembic upgrade head
```

Run `python scripts/safe_migrate.py` as a one-off operator task with `MIGRATION_DATABASE_URL` set in the process environment. Do not configure the administrator URL or `APP_DB_PASSWORD` in the long-lived Render runtime. To inspect migration state in a secure shell, run `alembic current` with the admin URL in the environment; never put credentials on the command line or in shell history. Future schema changes use the same one-off migration step before deploying application code.

## Legacy file-store migration

The latest checked-out repository has no `users.json`; no existing account records were available to migrate. The app does not fall back to JSON storage. `scripts/migrate_users_json.py` can import an explicitly supplied legacy file if a trusted runtime copy is found later. It imports only compatible password hashes, does not print identity/hash data, skips duplicate users, and does not read Git history. It is repeatable and leaves the source file untouched. Run it only with the elevated migration connection available in the environment; test in a non-production database first. Plaintext passwords and unrecognized hashes are never imported.

Historical password hashes from old Git commits are not an account source and must not be restored.

## Retention, plan limits and limitations

Saved route geometry is the exact GeoJSON geometry returned by the server for the route calculation. Its distance/exposure/coverage values are those same signed server results. Search history is stored only for signed-in users. Deleting a place, route or history is user-scoped; PostgreSQL RLS independently restricts row access.

The current Free plan is adequate for a demonstration, not durable production accounts: current Supabase documentation lists 500 MB storage and pausing after a week of inactivity; automatic backups are not included on Free. See the [Supabase Free plan](https://supabase.com/pricing) and [PostgreSQL connection methods](https://supabase.com/docs/guides/database/connecting-to-postgres). Keep a separate backup before risky changes and monitor Free quota. The in-process IP rate limiter resets on deploy and is not shared across instances; replace it with a persistent limiter before scaling. Password recovery, MFA and self-service account deletion are not implemented.

## Test evidence

See [`DATABASE_TEST_REPORT.md`](DATABASE_TEST_REPORT.md) for executed checks and remaining external Postgres/deployment checks. Automated tests use isolated SQLite files; they do not create accounts in Supabase or alter the live Render deployment.
