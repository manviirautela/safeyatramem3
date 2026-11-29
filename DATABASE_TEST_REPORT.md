# SafeYatra database integration test report

## Status

The implementation and local verification are complete on the feature branch. Live Supabase project provisioning, PostgreSQL connection testing, Render environment configuration and public deployment are pending the owner-created Supabase database credential. Do not interpret local SQLite tests as a successful Supabase or production migration.

## Executed checks

| Check | Result |
| --- | --- |
| New database/authentication tests | **7/7 passed** against isolated SQLite. |
| Existing GIS/navigation tests | **12/12 passed**. |
| Alembic migrations | **Passed** on a temporary SQLite database; both revisions reached `20261129_0002` and created users, saved_places, saved_routes and search_history. The PostgreSQL-only role/RLS statements are conditionally skipped on SQLite. |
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

- Live PostgreSQL/Supabase migration, RLS enforcement and restricted-role grants.
- Supabase restart/pause-resume persistence and production concurrent-load checks.
- Render database environment settings, deployed account flows and post-redeploy account persistence.
- Live account/dashboard browser QA against Supabase and mobile/tablet signed-in flows.

These require the named SafeYatra free Supabase project and its Render environment secrets. The implementation does not claim those external tests are complete yet.


## Deployment gate

The Supabase project form is prepared in the account owner's signed-in browser. Supabase requires the owner to replace a weak browser-autofilled password with a generated strong password and submit project creation. No credential was read or transmitted by the agent. After the project is ready, the owner must set the three secrets in Render's environment settings (admin pooler URL, restricted runtime pooler URL, and app-role password); the values must never be sent in chat. Then startup migrations and live PostgreSQL account tests can be completed.
