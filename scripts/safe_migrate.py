"""Run Alembic at Render startup without logging database credentials/details."""

import logging
import os
from alembic import command
from alembic.config import Config

logging.basicConfig(level=logging.INFO)

if not (os.environ.get("MIGRATION_DATABASE_URL") or os.environ.get("DATABASE_URL")):
    logging.warning("No PostgreSQL migration URL is configured. Account storage remains unavailable; map services will start.")
else:
    try:
        command.upgrade(Config("alembic.ini"), "head")
    except Exception as exc:
        logging.error("User database migration unavailable (%s). Starting map and routing services without account storage.", type(exc).__name__)
