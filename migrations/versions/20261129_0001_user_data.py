"""Create persistent user profile and user-generated data tables."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261129_0001"
down_revision = None
branch_labels = None
depends_on = None


def _json_type():
    return sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def upgrade():
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("full_name", sa.String(length=120), nullable=False),
        sa.Column("email", sa.String(length=254), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_users"),
        sa.UniqueConstraint("email", name="uq_users_email"),
    )
    op.create_index("uq_users_email_lower", "users", [sa.text("lower(email)")], unique=True)

    op.create_table(
        "saved_places",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("latitude", sa.Float(), nullable=False),
        sa.Column("longitude", sa.Float(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("latitude >= -90 AND latitude <= 90", name="ck_saved_places_latitude"),
        sa.CheckConstraint("longitude >= -180 AND longitude <= 180", name="ck_saved_places_longitude"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_saved_places_user_id_users", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name="pk_saved_places"),
    )
    op.create_index("ix_saved_places_user_created", "saved_places", ["user_id", "created_at"])

    op.create_table(
        "saved_routes",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("start_name", sa.String(length=160), nullable=False),
        sa.Column("destination_name", sa.String(length=160), nullable=False),
        sa.Column("source_latitude", sa.Float(), nullable=False),
        sa.Column("source_longitude", sa.Float(), nullable=False),
        sa.Column("destination_latitude", sa.Float(), nullable=False),
        sa.Column("destination_longitude", sa.Float(), nullable=False),
        sa.Column("distance_km", sa.Float(), nullable=False),
        sa.Column("exposure_index", sa.Float(), nullable=True),
        sa.Column("exposure_coverage", sa.Float(), nullable=True),
        sa.Column("route_type", sa.String(length=24), nullable=False),
        sa.Column("route_geometry", _json_type(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("distance_km >= 0", name="ck_saved_routes_distance"),
        sa.CheckConstraint("exposure_index IS NULL OR (exposure_index >= 0 AND exposure_index <= 100)", name="ck_saved_routes_exposure"),
        sa.CheckConstraint("exposure_coverage IS NULL OR (exposure_coverage >= 0 AND exposure_coverage <= 100)", name="ck_saved_routes_coverage"),
        sa.CheckConstraint("route_type IN ('shortest', 'alternative')", name="ck_saved_routes_type"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_saved_routes_user_id_users", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name="pk_saved_routes"),
    )
    op.create_index("ix_saved_routes_user_created", "saved_routes", ["user_id", "created_at"])

    op.create_table(
        "search_history",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("query", sa.String(length=240), nullable=False),
        sa.Column("selected_location", _json_type(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_search_history_user_id_users", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name="pk_search_history"),
    )
    op.create_index("ix_search_history_user_created", "search_history", ["user_id", "created_at"])

    if op.get_bind().dialect.name == "postgresql":
        op.execute("""
            CREATE FUNCTION public.safeyatra_user_by_email(p_email text)
            RETURNS TABLE(id uuid, full_name text, email text, password_hash text)
            LANGUAGE sql STABLE SECURITY DEFINER
            SET search_path = pg_catalog, public
            AS $safe_yatra$
                SELECT u.id, u.full_name::text, u.email::text, u.password_hash::text
                FROM public.users AS u
                WHERE lower(u.email) = lower(p_email)
                LIMIT 1
            $safe_yatra$
        """)
        op.execute("REVOKE ALL ON FUNCTION public.safeyatra_user_by_email(text) FROM PUBLIC")
        for table in ("users", "saved_places", "saved_routes", "search_history"):
            op.execute(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY")
        user_context = "nullif(current_setting('app.user_id', true), '')::uuid"
        op.execute(f"CREATE POLICY users_select_self ON public.users FOR SELECT USING (id = {user_context})")
        op.execute(f"CREATE POLICY users_insert_self ON public.users FOR INSERT WITH CHECK (id = {user_context})")
        op.execute(f"CREATE POLICY users_update_self ON public.users FOR UPDATE USING (id = {user_context}) WITH CHECK (id = {user_context})")
        for table in ("saved_places", "saved_routes", "search_history"):
            op.execute(f"CREATE POLICY {table}_owner_only ON public.{table} USING (user_id = {user_context}) WITH CHECK (user_id = {user_context})")


def downgrade():
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP FUNCTION IF EXISTS public.safeyatra_user_by_email(text)")
    op.drop_index("ix_search_history_user_created", table_name="search_history")
    op.drop_table("search_history")
    op.drop_index("ix_saved_routes_user_created", table_name="saved_routes")
    op.drop_table("saved_routes")
    op.drop_index("ix_saved_places_user_created", table_name="saved_places")
    op.drop_table("saved_places")
    op.drop_index("uq_users_email_lower", table_name="users")
    op.drop_table("users")
