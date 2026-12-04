import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.db import Base
from app.models import Job, Node, Queue
from app.pbs.parsers import parse_memory_mb
from app.services.analytics import overview, wait_times
from app.services.collector import collect_live
from app.services.demo import advance_demo, seed_demo
from app.services.diagnostics import build_diagnostics
from app.services.logs import parse_log_line


def make_db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return engine


class FakeRunner:
    outputs = {
        "jobs_json": json.dumps({"Jobs": {"10.server": {
            "Job_Name": "real-sample", "Job_Owner": "test@host", "queue": "workq",
            "job_state": "Q", "qtime": "2025-01-01T00:00:00Z",
            "Resource_List": {"ncpus": 2, "mem": "1gb"},
        }}}),
        "nodes": "node1\n    state = free\n    resources_available.ncpus = 16\n    resources_available.mem = 64gb\n    resources_assigned.ncpus = 4\n",
        "queues_table": "Queue Max Tot Ena Str\nworkq -- 1 yes yes\n",
        "queues_detail": "create queue workq\nset queue workq max_run = 8\nset queue workq started = True\nset queue workq enabled = True\n",
        "server": "Server: pbs.example\n    server_name = pbs.example\n",
        "reservations": "",
    }

    def run(self, operation):
        if operation == "queues_detail":
            return SimpleNamespace(stdout=self.outputs[operation])
        return SimpleNamespace(stdout=self.outputs[operation])


def test_live_collector_persists_records_without_replacing_demo_source():
    engine = make_db()
    with Session(engine) as db:
        db.add(Job(source="DEMO", job_id="10.server", job_name="synthetic", owner="demo", queue="workq", state="queued"))
        db.commit()
        result = collect_live(db, FakeRunner())

        assert result["source"] == "LIVE_OPENPBS"
        live_job = db.get(Job, ("10.server", "LIVE_OPENPBS"))
        demo_job = db.get(Job, ("10.server", "DEMO"))
        assert live_job.job_name == "real-sample"
        assert demo_job.job_name == "synthetic"
        assert db.scalar(select(Node).where(Node.source == "LIVE_OPENPBS")).total_cpus == 16
        assert db.scalar(select(Queue).where(Queue.source == "LIVE_OPENPBS")).max_running == 8


def test_analytics_and_diagnostics_use_stored_evidence():
    engine = make_db()
    now = datetime.now(timezone.utc)
    with Session(engine) as db:
        db.add_all([
            Job(source="DEMO", job_id="queued.server", job_name="large", owner="x", queue="batch", state="queued",
                requested_resources={"ncpus": 100}, allocated_resources={}, submit_time=now - timedelta(hours=3)),
            Job(source="DEMO", job_id="finished.server", job_name="done", owner="y", queue="batch", state="failed",
                requested_resources={"ncpus": 2}, allocated_resources={}, submit_time=now - timedelta(hours=4),
                start_time=now - timedelta(hours=3), end_time=now - timedelta(hours=2),
                execution_duration=3600, waiting_duration=3600, exit_status=1),
            Node(source="DEMO", hostname="node-a", state="offline", total_cpus=8, available_cpus=0,
                 memory_capacity_mb=1024, available_memory_mb=0, assigned_resources={}),
            Node(source="DEMO", hostname="node-b", state="free", total_cpus=8, available_cpus=8,
                 memory_capacity_mb=1024, available_memory_mb=1024, assigned_resources={}),
        ])
        db.commit()

        summary = overview(db, "DEMO")
        wait_data = wait_times(db, "DEMO")
        items = build_diagnostics(db, "DEMO")

    assert summary["job_count"] == 2
    assert summary["average_wait_seconds"] == 3600
    assert wait_data["queue_averages"][0]["queue"] == "batch"
    categories = {item["category"] for item in items}
    assert {"long-wait", "resource-fit", "node-health"} <= categories
    assert all(item["evidence"] and item["suggested_investigation"] for item in items)


def test_demo_fixture_provenance_and_simulator_resource_reconciliation():
    engine = make_db()
    with Session(engine) as db:
        seed_demo(db)
        fixture_jobs = list(db.scalars(select(Job).where(Job.source == "DEMO_FIXTURE")))
        assert len(fixture_jobs) >= 12

        result = advance_demo(db)
        assert result["source"] == "DEMO_SIMULATED"
        assert result["lifecycle_advanced"]

        jobs = list(db.scalars(select(Job).where(Job.source.in_(("DEMO_FIXTURE", "DEMO_SIMULATED")))))
        nodes = list(db.scalars(select(Node).where(Node.source.in_(("DEMO_FIXTURE", "DEMO_SIMULATED")))))
        assert {job.source for job in jobs} == {"DEMO_FIXTURE", "DEMO_SIMULATED"}

        for node in nodes:
            allocated_jobs = [
                job for job in jobs
                if (node.source == "DEMO_SIMULATED" or job.source == node.source)
                and job.state == "running" and job.execution_host == node.hostname
            ]
            allocated_cpus = sum(int(job.allocated_resources.get("ncpus", 0)) for job in allocated_jobs)
            allocated_memory = sum(float(job.allocated_resources.get("mem_mb", 0)) for job in allocated_jobs)
            allocated_gpus = sum(int(job.allocated_resources.get("ngpus", 0)) for job in allocated_jobs)
            assert allocated_cpus <= (node.total_cpus or 0)
            assert allocated_memory <= (node.memory_capacity_mb or 0)
            assert allocated_gpus <= (node.total_gpus or 0)
            assert int(node.assigned_resources.get("ncpus", 0)) == allocated_cpus
            assert parse_memory_mb(node.assigned_resources.get("mem")) == allocated_memory
            assert int(node.assigned_resources.get("ngpus", 0)) == allocated_gpus
            expected_available_cpus = None if node.state == "down" else max((node.total_cpus or 0) - allocated_cpus, 0)
            assert node.available_cpus == expected_available_cpus


def test_log_parser_classifies_events_and_extracts_job_id():
    parsed = parse_log_line(
        "2025-04-12T10:11:12Z pbs_mom: Job 123.server failed with exit status 1",
        "/authorized/copy/mom.log",
    )

    assert parsed["file_name"] == "mom.log"
    assert parsed["severity"] == "error"
    assert parsed["job_id"] == "123.server"
    assert parsed["timestamp"].year == 2025
    assert len(parsed["fingerprint"]) == 64


def test_log_parser_extracts_accounting_and_array_job_ids():
    accounting = parse_log_line(
        "12/02/2026 07:39:00;E;740013.pbs-demo;Exit_status=137",
        "/authorized/copy/accounting.log",
    )
    array = parse_log_line(
        "2025-04-12T10:11:12Z pbs_server: 123[].server started",
        "/authorized/copy/server.log",
    )

    assert accounting["job_id"] == "740013.pbs-demo"
    assert array["job_id"] == "123[].server"
