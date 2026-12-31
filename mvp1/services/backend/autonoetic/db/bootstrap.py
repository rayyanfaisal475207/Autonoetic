"""Run migrations as the database owner and ensure the application login roles exist.

    python -m autonoetic.db.bootstrap

Reads ``AUTONOETIC_OWNER_DATABASE_URL`` and the login-role passwords
(``AUTONOETIC_API_DB_PASSWORD``, ``AUTONOETIC_EVAL_DB_PASSWORD``,
``AUTONOETIC_RELAY_DB_PASSWORD``, ``AUTONOETIC_SYNC_DB_PASSWORD``). Safe to run repeatedly.
"""

from pathlib import Path

from alembic import command
from alembic.config import Config
from psycopg import sql
from sqlalchemy import create_engine, pool, text

from autonoetic.config import get_settings
from autonoetic.db.roles import LOGIN_ROLES, LoginRole

MIGRATIONS_DIR = Path(__file__).with_name("migrations")


def alembic_config(owner_url: str) -> Config:
    config = Config()
    config.set_main_option("script_location", str(MIGRATIONS_DIR))
    config.set_main_option("sqlalchemy.url", owner_url.replace("%", "%%"))
    return config


def migrate(owner_url: str) -> None:
    command.upgrade(alembic_config(owner_url), "head")


def ensure_login_roles(owner_url: str, passwords: dict[LoginRole, str]) -> None:
    """Create or update each login role as a member of its group roles."""
    engine = create_engine(owner_url, poolclass=pool.NullPool)
    try:
        with engine.begin() as conn:
            raw = conn.connection.driver_connection
            if raw is None:
                raise RuntimeError("no DBAPI connection")
            for role in LOGIN_ROLES:
                password = passwords.get(role)
                if not password:
                    raise ValueError(f"missing password for login role {role.login}")
                exists = conn.execute(
                    text("SELECT 1 FROM pg_roles WHERE rolname = :name"), {"name": role.login}
                ).first()
                verb = sql.SQL("ALTER") if exists else sql.SQL("CREATE")
                statement = sql.SQL(
                    "{} ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS PASSWORD {}"
                ).format(verb, sql.Identifier(role.login), sql.Literal(password))
                conn.exec_driver_sql(statement.as_string(raw))
                for group in role.groups:
                    grant = sql.SQL("GRANT {} TO {}").format(
                        sql.Identifier(group), sql.Identifier(role.login)
                    )
                    conn.exec_driver_sql(grant.as_string(raw))
    finally:
        engine.dispose()


def bootstrap(owner_url: str, passwords: dict[LoginRole, str]) -> None:
    migrate(owner_url)
    ensure_login_roles(owner_url, passwords)


def main() -> int:
    settings = get_settings()
    passwords = settings.login_role_passwords()
    bootstrap(settings.owner_database_url, passwords)
    print("migrations applied; login roles ensured")
    # The prompt versions this deployment sends (REQ-4.22-14, MVP3 R1), once per manifest.
    from autonoetic.clock import SystemClock
    from autonoetic.llm_gateway.prompt_catalog import record_deployment

    engine = create_engine(settings.owner_database_url, poolclass=pool.NullPool)
    try:
        if record_deployment(engine, SystemClock().now()):
            print("prompt versions recorded")
    finally:
        engine.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
