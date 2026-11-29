# SafeYatra database integration test report

## Status

The schema is migrated on the existing SafeYatra Supabase project. PR #2 merged to `main` as `c028f129dcdcf3b2e9d482d9d33320caa35169c5`, and Render Free successfully deployed that commit to the existing public URL. Public signup, login, place/history/route saves, and account restoration after a second redeployment all passed. On 2026-11-29, the Render environment editor accepted removal of the legacy `APP_DB_PASSWORD` and `MIGRATION_DATABASE_URL` values and initiated a new deployment. That cleanup deployment and post-cleanup login remain pending final dashboard/public verification.

## Executed checks

| Check | Result |
| --- | --- |
| New database/authentication tests | **7/7 passed** against isolated SQLite. |
| Existing GIS/navigation tests | **12/12 passed**. |
| Alembic migrations | **Passed** on a temporary SQLite database; both revisions reached `20261129_0002` and created users, saved_places, saved_routes and search_history. The PostgreSQL-only role/RLS statements are conditionally skipped on SQLite. |
| Live Supabase connection | **Passed** through the configured session-pooler endpoint over required TLS. The migration connection reached the existing project and completed revisions `20261129_0001` and `20261129_0002`. |
| Live schema and authorization | **Passed**: all four tables present; three user-owned foreign keys, six coordinate/route checks, four RLS-enabled tables and six RLS policies. `safeyatra_app` is non-superuser, cannot create databases/roles, cannot replicate or bypass RLS, and has a five-connection limit. |
| Runtime role connection | **Passed**: `DATABASE_URL` connects as `safeyatra_app` over TLS through the session pooler. The role is not granted access to Alembic's version table, so migrations correctly require the separate admin URL. |
| Live PostgreSQL account data round-trip | **Passed** through Flask's test client and public HTTPS site: registration, profile, saved Chamoli place, search history, real road-network route calculation/save, and new-session login reloaded all three saved data categories. A synthetic QA account with a non-deliverable `.invalid` email domain remains in the live database because this version has no account deletion endpoint. |
| User registration and case-insensitive duplicate check | Passed; password hash persisted as scrypt and no plaintext stored. |
| Login/logout, wrong password, CSRF, input checks and session regeneration | Passed. |
| Place/history insert, deletion and account isolation | Passed. |
| Actual route save | Passed using a real route result from the Chamoli road graph; tampered exposure score rejected by route HMAC. |
| Persistence across login and redeployment | **Passed**: the same public QA account restored one saved place, one route and one search after login, then restored the same counts after a second successful deployment of `c028f12`. A further post-cleanup redeployment check is pending. |
| Concurrent registration | 4 parallel test-client writes passed. This is a local SQLite test, not a PostgreSQL load test. |
| Database outage | Auth endpoint returned controlled HTTP 503 while `/healthz` remained 200. |
| Python compilation, JavaScript syntax and `git diff --check` | Passed. |
| Playwright desktop/tablet/mobile QA | Passed at 1440×1000, 768×1024 and 390×844; no horizontal overflow and no browser JavaScript errors. All three susceptibility layers, individual legends/opacity controls, road exposure, methodology, analytics, route comparison and official Kasba Ghat popup/warning were exercised. |
| Screenshots | Ten actual browser screenshots saved under `screenshots/final/`; machine-readable results are in `screenshots/final/browser-qa.json`. |

## Remaining verification

- The Render environment cleanup was accepted and initiated a new deployment; verify that deployment reaches Live and then repeat public account login/persistence.
- Production concurrent-load testing is not available on this free demo service.

The existing Free Supabase project is migrated and the runtime role was verified over TLS. The latest GIS/ML verification passed **67 checks**, including raster values/alignment/transparency, 5,948 exposure segments, route topology and unknown-exposure handling, and supplied analytics. Public Playwright checks passed on desktop, tablet and mobile, including all interactive raster layers, route comparison, accident blackspot and analytics. No paid plan is used.


## Credential handling

No database URLs, passwords, signing keys, or account passwords are recorded here or in source control. The user chose not to rotate exposed database passwords. The runtime should retain only restricted `DATABASE_URL`; the legacy migration/admin variables were marked for deletion in Render and a cleanup deployment began. Confirm their absence in the saved variable list after that deployment. No privileged migration URL is required by normal application requests.
