from collections.abc import Generator

from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import settings


class Base(DeclarativeBase):
    pass


connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}
engine = create_engine(settings.database_url, connect_args=connect_args, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def initialize_database() -> None:
    from app import models  # noqa: F401

    Base.metadata.create_all(bind=engine)
    with engine.begin() as connection:
        if connection.dialect.name == "sqlite":
            connection.execute(text(
                "CREATE TRIGGER IF NOT EXISTS inventory_movements_no_update "
                "BEFORE UPDATE ON inventory_movements BEGIN "
                "SELECT RAISE(ABORT, 'inventory movement is immutable'); END"
            ))
            connection.execute(text(
                "CREATE TRIGGER IF NOT EXISTS inventory_movements_no_delete "
                "BEFORE DELETE ON inventory_movements BEGIN "
                "SELECT RAISE(ABORT, 'inventory movement is immutable'); END"
            ))
            connection.execute(text(
                "CREATE TRIGGER IF NOT EXISTS audit_logs_no_update "
                "BEFORE UPDATE ON audit_logs BEGIN "
                "SELECT RAISE(ABORT, 'audit log is immutable'); END"
            ))
            connection.execute(text(
                "CREATE TRIGGER IF NOT EXISTS audit_logs_no_delete "
                "BEFORE DELETE ON audit_logs BEGIN "
                "SELECT RAISE(ABORT, 'audit log is immutable'); END"
            ))
        elif connection.dialect.name == "postgresql":
            connection.execute(text(
                "CREATE OR REPLACE FUNCTION reject_immutable_change() RETURNS trigger "
                "LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION '% is immutable', TG_TABLE_NAME; END $$"
            ))
            for table in ("inventory_movements", "audit_logs"):
                trigger = f"{table}_immutable"
                connection.execute(text(
                    f"DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_trigger "
                    f"WHERE tgname = '{trigger}') THEN "
                    f"CREATE TRIGGER {trigger} BEFORE UPDATE OR DELETE ON {table} "
                    "FOR EACH ROW EXECUTE FUNCTION reject_immutable_change(); "
                    "END IF; END $$"
                ))
