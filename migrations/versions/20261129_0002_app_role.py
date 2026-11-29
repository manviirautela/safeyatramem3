"""Create a restricted, server-only database login for the Flask runtime."""

from alembic import op
import os
import sqlalchemy as sa

revision = "20261129_0002"
down_revision = "20261129_0001"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    password = os.environ.get("APP_DB_PASSWORD")
    if not password or len(password) < 24:
        raise RuntimeError("APP_DB_PASSWORD (at least 24 characters) is required to provision the restricted application role.")
    password_literal = bind.execute(sa.text("SELECT quote_literal(:password)"), {"password": password}).scalar_one()
    role_exists = bind.execute(sa.text("SELECT 1 FROM pg_roles WHERE rolname = 'safeyatra_app'")).scalar_one_or_none()
    role_sql = ("ALTER ROLE safeyatra_app WITH LOGIN PASSWORD " if role_exists else "CREATE ROLE safeyatra_app LOGIN PASSWORD ") + str(password_literal)
    role_sql += " NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS CONNECTION LIMIT 5"
    bind.exec_driver_sql(role_sql)
    bind.exec_driver_sql("GRANT CONNECT ON DATABASE " + bind.dialect.identifier_preparer.quote(bind.execute(sa.text("SELECT current_database()")).scalar_one()) + " TO safeyatra_app")
    bind.exec_driver_sql("GRANT USAGE ON SCHEMA public TO safeyatra_app")
    bind.exec_driver_sql("GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.users, public.saved_places, public.saved_routes, public.search_history TO safeyatra_app")
    bind.exec_driver_sql("GRANT EXECUTE ON FUNCTION public.safeyatra_user_by_email(text) TO safeyatra_app")


def downgrade():
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        bind.exec_driver_sql("REVOKE ALL PRIVILEGES ON TABLE public.users, public.saved_places, public.saved_routes, public.search_history FROM safeyatra_app")
        bind.exec_driver_sql("REVOKE ALL ON FUNCTION public.safeyatra_user_by_email(text) FROM safeyatra_app")
        bind.exec_driver_sql("REVOKE ALL PRIVILEGES ON SCHEMA public FROM safeyatra_app")
        bind.exec_driver_sql("DROP ROLE IF EXISTS safeyatra_app")
