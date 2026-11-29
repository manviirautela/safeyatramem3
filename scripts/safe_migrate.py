"""Run Alembic with an explicitly supplied administrator URL, without logging secrets.

The privileged migration URL is intentionally separate from DATABASE_URL. If it
is absent, the public web process skips schema changes and starts with the
restricted runtime role. Operators run this script as a one-off migration step.
"""

import logging
import os
from alembic import command
from alembic.config import Config

logging.basicConfig(level=logging.INFO)

if not os.environ.get("MIGRATION_DATABASE_URL"):
    logging.info("No administrator migration URL is configured. Skipping schema changes; the web service can use the existing database schema.")
else:
    try:
        command.upgrade(Config("alembic.ini"), "head")
    except Exception as exc:
        logging.error("User database migration unavailable (%s). Starting map and routing services without account storage.", type(exc).__name__)
