# SafeYatra database integration test report

## Status

The schema is migrated on the existing SafeYatra Supabase project. PR #2 merged to `main` as `c028f129dcdcf3b2e9d482d9d33320caa35169c5`, and Render Free deployed it at the unchanged public URL. The Render environment update accepted removal of the legacy migration/admin settings and triggered a third deployment; Render's logs reported successful build, live service, and repeated `/healthz` HTTP 200 responses. After that deployment, public login restored the pre-existing persisted account; logout/login, a new saved place, route calculation/save, and search-history save all returned HTTP 200. The added test rows were removed; the synthetic QA user row remains because the app has no account deletion endpoint and the database's least-privilege/RLS policies do not permit an ordinary runtime transaction to delete a user.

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
| Persistence across login and redeployment | **Passed**: the public QA account restored its saved place, route, and search after login following the cleanup deployment. Test writes were subsequently removed from the account. |
| Concurrent registration | 4 parallel test-client writes passed. This is a local SQLite test, not a PostgreSQL load test. |
| Database outage | Auth endpoint returned controlled HTTP 503 while `/healthz` remained 200. |
| Python compilation, JavaScript syntax and `git diff --check` | Passed. |
| Playwright desktop/tablet/mobile QA | Passed at 1440×1000, 768×1024 and 390×844; no horizontal overflow and no browser JavaScript errors. All three susceptibility layers, individual legends/opacity controls, road exposure, methodology, analytics, route comparison and official Kasba Ghat popup/warning were exercised. |
| Screenshots | Ten actual browser screenshots saved under `screenshots/final/`; machine-readable results are in `screenshots/final/browser-qa.json`. |

## Remaining verification and cleanup limits

- Render's saved-environment update and subsequent successful deployment were observed, but the saved variable-name list was not re-opened after the browser safety guard blocked final dashboard navigation. Secret values were not read or exposed. Successful account requests show that the restricted runtime connection still works.
- Production concurrent-load testing is not available on this free demo service.
- The synthetic QA user row is the only remaining test account. Its places, routes, and searches were deleted. Full user deletion requires an administrative database operation; the application has no supported self-delete endpoint, and no privileged database credential was retained for ad hoc deletion.

The existing Free Supabase project is migrated and the runtime role was verified over TLS. The latest GIS/ML verification passed **67 checks**, including raster values/alignment/transparency, 5,948 exposure segments, route topology and unknown-exposure handling, and supplied analytics. Public Playwright checks passed on desktop, tablet and mobile, including all interactive raster layers, route comparison, accident blackspot and analytics. No paid plan is used.

## Non-mutating production database probe — 2026-11-30

After the routing/memory deployment, `GET /api/auth/me` returned HTTP 200 for a guest session. A login lookup using a deliberately nonexistent `.invalid` identity returned the application's normal HTTP 401 `Invalid email or password` response, not a database availability error. This confirms the public login lookup reached the PostgreSQL-backed query path. The probe did not create an account or change any records.

This is not a real-account login or persistence test. No existing account credentials were supplied for this final verification, and no new production QA account was created. The prior account round-trip/persistence evidence above is retained as historical testing; it was not repeated against the current deployment. Render Free memory/OOM application logs were not retrievable in this verification session.


## Credential handling

No database URLs, passwords, signing keys, or account passwords are recorded here or in source control. The user chose not to rotate database passwords. The environment update removing migration/admin settings was accepted and a successful deployment followed, but absence of the variable names was not independently read back. Normal request serving passed with the restricted runtime connection; migration privileges are not used by application requests.
