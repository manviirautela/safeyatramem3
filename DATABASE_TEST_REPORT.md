# SafeYatra database integration test report

## Status

The application schema has now been migrated on the existing SafeYatra Supabase project. The admin URL and app-role password were read from masked Render secret fields into a local process without printing or saving the values. The Render service is still deployed from the old `main` revision until PR #2 is merged; therefore public account endpoints and post-deploy persistence remain to be checked after deployment.

## Executed checks

| Check | Result |
| --- | --- |
| New database/authentication tests | **7/7 passed** against isolated SQLite. |
| Existing GIS/navigation tests | **12/12 passed**. |
| Alembic migrations | **Passed** on a temporary SQLite database; both revisions reached `20261129_0002` and created users, saved_places, saved_routes and search_history. The PostgreSQL-only role/RLS statements are conditionally skipped on SQLite. |
| Live Supabase connection | **Passed** through the configured session-pooler endpoint over required TLS. The migration connection reached the existing project and completed revisions `20261129_0001` and `20261129_0002`. |
| Live schema and authorization | **Passed**: all four tables present; three user-owned foreign keys, six coordinate/route checks, four RLS-enabled tables and six RLS policies. `safeyatra_app` is non-superuser, cannot create databases/roles, cannot replicate or bypass RLS, and has a five-connection limit. |
| Runtime role connection | **Passed**: `DATABASE_URL` connects as `safeyatra_app` over TLS through the session pooler. The role is not granted access to Alembic's version table, so migrations correctly require the separate admin URL. |
| Live PostgreSQL account data round-trip | **Passed** through Flask's test client against Supabase: registration, profile, saved Chamoli place, search history, real road-network route calculation/save, and a fresh-session login reloaded all three saved data categories. A temporary QA account is retained for public post-deploy persistence checks, then will be removed. |
| User registration and case-insensitive duplicate check | Passed; password hash persisted as scrypt and no plaintext stored. |
| Login/logout, wrong password, CSRF, input checks and session regeneration | Passed. |
| Place/history insert, deletion and account isolation | Passed. |
| Actual route save | Passed using a real route result from the Chamoli road graph; tampered exposure score rejected by route HMAC. |
| Persistence across a new test client/login | Passed with the same SQLite database file. This is not a Render process restart or redeployment test. |
| Concurrent registration | 4 parallel test-client writes passed. This is a local SQLite test, not a PostgreSQL load test. |
| Database outage | Auth endpoint returned controlled HTTP 503 while `/healthz` remained 200. |
| Python compilation, JavaScript syntax and `git diff --check` | Passed. |
| Playwright desktop/tablet/mobile QA | Passed at 1440×1000, 768×1024 and 390×844; no horizontal overflow and no browser JavaScript errors. All three susceptibility layers, individual legends/opacity controls, road exposure, methodology, analytics, route comparison and official Kasba Ghat popup/warning were exercised. |
| Screenshots | Ten actual browser screenshots saved under `screenshots/final/`; machine-readable results are in `screenshots/final/browser-qa.json`. |

## Not yet executed

- Render deployment of the merged PostgreSQL-aware application, public account flows, and persistence across an actual Render restart/redeploy.
- Public browser QA for signed-in account features and production concurrent-load checks.
- Removal of the temporary `MIGRATION_DATABASE_URL` and `APP_DB_PASSWORD` values from the Render service after successful application deployment.

The existing Free Supabase project is already migrated and the runtime database role has been verified. The latest project GIS/ML verification also passed all **67 checks**, including source raster value/alignment and transparency, 5,948 exposure segments, 15 actual routes, 3 external distance comparisons, unknown-exposure handling, and Member 2 analytics values. Remaining account checks require deployment of the feature branch to the existing Render service. No paid plan is used.


## Credential handling

No database credentials, secret keys or account passwords appear in this report, source control or command output. The privileged database connection and role-provisioning password are temporary migration inputs; remove them from the long-running Render runtime after the public deployment has passed its smoke and persistence checks. Keep only the restricted `DATABASE_URL` for serving account requests.
