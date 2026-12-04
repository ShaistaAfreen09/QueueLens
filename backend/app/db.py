from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import settings


class Base(DeclarativeBase):
    pass


connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}
pool_args = {"poolclass": StaticPool} if settings.database_url in {"sqlite://", "sqlite:///:memory:"} else {}
engine = create_engine(settings.database_url, connect_args=connect_args, **pool_args)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def migrate_existing_schema(target_engine=engine) -> None:
    if target_engine.dialect.name != "sqlite":
        return
    with target_engine.begin() as connection:
        inspector = inspect(connection)
        additions = {
            "jobs": {
                "priority": "INTEGER",
                "actual_resources": "JSON NOT NULL DEFAULT '{}'",
            },
            "nodes": {
                "total_gpus": "INTEGER",
                "available_gpus": "INTEGER",
            },
        }
        tables = set(inspector.get_table_names())
        for table, columns in additions.items():
            if table not in tables:
                continue
            existing = {column["name"] for column in inspector.get_columns(table)}
            for name, definition in columns.items():
                if name not in existing:
                    connection.execute(text(f'ALTER TABLE "{table}" ADD COLUMN "{name}" {definition}'))
        for table in ("jobs", "nodes", "queues", "reservations", "cluster_snapshots", "alerts", "log_entries"):
            if table not in tables:
                continue
            columns = {column["name"] for column in inspector.get_columns(table)}
            if "source" in columns:
                connection.execute(
                    text(f'UPDATE "{table}" SET source = :new WHERE source = :old'),
                    {"new": "DEMO_FIXTURE", "old": "DEMO"},
                )


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
