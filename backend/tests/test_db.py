from sqlalchemy import create_engine, inspect, text

from app.db import migrate_existing_schema


def test_existing_sqlite_schema_adds_resource_columns_and_relabels_demo_data():
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.execute(text(
            "CREATE TABLE jobs (job_id TEXT NOT NULL, source TEXT NOT NULL, state TEXT NOT NULL, "
            "PRIMARY KEY (job_id, source))"
        ))
        connection.execute(text(
            "INSERT INTO jobs (job_id, source, state) VALUES ('1.server', 'DEMO', 'queued')"
        ))
        connection.execute(text(
            "CREATE TABLE nodes (hostname TEXT NOT NULL, source TEXT NOT NULL, PRIMARY KEY (hostname, source))"
        ))

    migrate_existing_schema(engine)

    job_columns = {column["name"] for column in inspect(engine).get_columns("jobs")}
    node_columns = {column["name"] for column in inspect(engine).get_columns("nodes")}
    with engine.connect() as connection:
        job = connection.execute(text(
            "SELECT source, priority, actual_resources FROM jobs WHERE job_id = '1.server'"
        )).one()

    assert {"priority", "actual_resources"} <= job_columns
    assert {"total_gpus", "available_gpus"} <= node_columns
    assert job.source == "DEMO_FIXTURE"
    assert job.priority is None
    assert job.actual_resources == "{}"
