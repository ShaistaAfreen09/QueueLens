from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Alert, ClusterSnapshot, Job, LogEntry, Node, Queue, Reservation
from app.pbs.parsers import (
    parse_jobs_json,
    parse_memory_mb,
    parse_nodes_text,
    parse_qmgr_queues,
    parse_queues_table,
    parse_reservations,
    parse_server_text,
)
from app.services.logs import iter_log_file
from app.sources import DEMO_FIXTURE, DEMO_SIMULATED, DEMO_SOURCES

FIXTURE_DIR = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "openpbs"


def _read_fixture(name: str) -> str:
    return (FIXTURE_DIR / name).read_text(encoding="utf-8")


def _int_or_none(value) -> int | None:
    try:
        return int(str(value).split()[0])
    except (TypeError, ValueError, IndexError):
        return None


def _fixture_records() -> tuple[list[dict], list[dict], list[dict], list[dict], dict[str, str]]:
    jobs = parse_jobs_json(_read_fixture("qstat_f_json.json"))
    nodes = parse_nodes_text(_read_fixture("pbsnodes_a.txt"))
    queues = parse_queues_table(_read_fixture("qstat_Q.txt"))
    queue_details = parse_qmgr_queues(_read_fixture("qmgr_list_queue.txt"))
    reservations = parse_reservations(_read_fixture("pbs_rstat_f.txt"))
    server = parse_server_text(_read_fixture("qstat_Bf.txt"))

    counts: dict[str, dict[str, int]] = {}
    for job in jobs:
        count = counts.setdefault(job["queue"], {"job_count": 0, "running_jobs": 0, "queued_jobs": 0})
        count["job_count"] += 1
        if job["state"] == "running":
            count["running_jobs"] += 1
        elif job["state"] == "queued":
            count["queued_jobs"] += 1

    for queue in queues:
        details = queue_details.get(queue["queue_name"], {})
        queue.update(counts.get(queue["queue_name"], {}))
        queue["enabled"] = str(details.get("enabled", queue["enabled"])).lower() in {"true", "yes"}
        queue["started"] = str(details.get("started", queue["started"])).lower() in {"true", "yes"}
        queue["max_running"] = _int_or_none(details.get("max_run"))
        queue["configured_resources"] = {
            key: value for key, value in details.items()
            if key.startswith(("resources_", "default_")) or key in {"queue_type", "Priority", "comment"}
        }
    return jobs, nodes, queues, reservations, server


def _cluster_utilization(nodes: list[Node]) -> tuple[float, float]:
    schedulable = [
        node for node in nodes
        if not any(flag in node.state.lower() for flag in ("offline", "down", "unknown", "maintenance"))
    ]
    cpu_allocated = sum(
        max((node.total_cpus or 0) - (node.available_cpus or 0), 0)
        for node in schedulable
    )
    cpu_available = sum(node.available_cpus or 0 for node in schedulable)
    memory_allocated = sum(
        parse_memory_mb((node.assigned_resources or {}).get("mem"))
        for node in schedulable
    )
    memory_available = sum(node.available_memory_mb or 0 for node in schedulable)
    cpu_ratio = cpu_allocated / (cpu_allocated + cpu_available) if cpu_allocated + cpu_available else 0
    memory_ratio = memory_allocated / (memory_allocated + memory_available) if memory_allocated + memory_available else 0
    return cpu_ratio * 100, memory_ratio * 100


def seed_demo(db: Session) -> None:
    existing = db.scalar(select(Job.job_id).where(Job.source.in_(DEMO_SOURCES)).limit(1))
    if existing is not None:
        return

    jobs, nodes, queues, reservations, server = _fixture_records()
    db.add_all([Job(source=DEMO_FIXTURE, **row) for row in jobs])
    db.add_all([Node(source=DEMO_FIXTURE, **row) for row in nodes])
    db.add_all([Queue(source=DEMO_FIXTURE, **row) for row in queues])
    db.add_all([Reservation(source=DEMO_FIXTURE, **row) for row in reservations])
    db.flush()

    parsed_nodes = [Node(source=DEMO_FIXTURE, **row) for row in nodes]
    cpu_utilization, memory_utilization = _cluster_utilization(parsed_nodes)
    collected_at = datetime.now(timezone.utc)
    db.add(ClusterSnapshot(
        source=DEMO_FIXTURE,
        collected_at=collected_at,
        cluster_id=server.get("server_name", "synthetic-openpbs-fixture"),
        job_count=len(jobs),
        node_count=len(nodes),
        cpu_utilization=cpu_utilization,
        memory_utilization=memory_utilization,
    ))
    db.add_all([
        Alert(
            source=DEMO_FIXTURE,
            id="fixture-alert-node-offline",
            category="node-health",
            severity="warning",
            message="Synthetic fixture reports compute05 in PBS state down.",
        ),
        Alert(
            source=DEMO_FIXTURE,
            id="fixture-alert-queue-congestion",
            category="queue-congestion",
            severity="warning",
            message="Synthetic fixture reports three queued workq jobs.",
        ),
    ])
    for name in ("server.log", "scheduler.log", "mom.log", "accounting.log"):
        db.add_all(LogEntry(**entry) for entry in iter_log_file(str(FIXTURE_DIR / name), DEMO_FIXTURE))
    db.commit()


def advance_demo(db: Session) -> dict:
    nodes = list(db.scalars(select(Node).where(Node.source.in_(DEMO_SOURCES))))
    queued_jobs = db.scalars(
        select(Job).where(Job.source.in_(DEMO_SOURCES), Job.state == "queued").order_by(Job.submit_time)
    ).all()
    queued = None
    chosen_node = None
    for job in queued_jobs:
        resources = job.requested_resources or {}
        requested_cpus = _int_or_none(resources.get("ncpus"))
        requested_memory = parse_memory_mb(resources.get("mem")) if "mem" in resources else None
        requested_gpus = _int_or_none(resources.get("ngpus"))
        for node in nodes:
            if any(flag in node.state.lower() for flag in ("offline", "down", "unknown", "maintenance")):
                continue
            if requested_cpus is None or node.available_cpus is None or requested_cpus > node.available_cpus:
                continue
            if requested_memory is not None and (
                node.available_memory_mb is None or requested_memory > node.available_memory_mb
            ):
                continue
            if requested_gpus is not None and (
                node.available_gpus is None or requested_gpus > node.available_gpus
            ):
                continue
            queued, chosen_node = job, node
            break
        if queued:
            break

    if queued and chosen_node:
        now = datetime.now(timezone.utc)
        queued.source = DEMO_SIMULATED
        queued.state = "running"
        queued.start_time = now
        queued.execution_host = chosen_node.hostname
        submitted = queued.submit_time
        if submitted and submitted.tzinfo is None:
            submitted = submitted.replace(tzinfo=timezone.utc)
        queued.waiting_duration = max((now - submitted).total_seconds(), 0) if submitted else None
        requested = queued.requested_resources or {}
        cpus = _int_or_none(requested.get("ncpus"))
        memory = parse_memory_mb(requested.get("mem")) if "mem" in requested else None
        gpus = _int_or_none(requested.get("ngpus"))
        queued.allocated_resources = {
            **({"ncpus": cpus} if cpus is not None else {}),
            **({"mem_mb": memory} if memory is not None else {}),
            **({"ngpus": gpus} if gpus is not None else {}),
            "exec_vnodes": [chosen_node.hostname],
        }
        queued.actual_resources = {}

        chosen_node.source = DEMO_SIMULATED
        chosen_node.available_cpus = max(chosen_node.available_cpus - cpus, 0) if cpus is not None else chosen_node.available_cpus
        if memory is not None and chosen_node.available_memory_mb is not None:
            chosen_node.available_memory_mb = max(chosen_node.available_memory_mb - memory, 0)
        if gpus is not None and chosen_node.available_gpus is not None:
            chosen_node.available_gpus = max(chosen_node.available_gpus - gpus, 0)
        assigned = dict(chosen_node.assigned_resources or {})
        if cpus is not None:
            assigned["ncpus"] = str((_int_or_none(assigned.get("ncpus")) or 0) + cpus)
        if memory is not None:
            current_mem = parse_memory_mb(assigned.get("mem")) if "mem" in assigned else 0
            assigned["mem"] = f"{current_mem + memory:g}mb"
        if gpus is not None:
            assigned["ngpus"] = str((_int_or_none(assigned.get("ngpus")) or 0) + gpus)
        chosen_node.assigned_resources = assigned
        chosen_node.state = "job-busy"
        db.add(LogEntry(
            source=DEMO_SIMULATED,
            file_name="queuelens-simulator.log",
            timestamp=now,
            severity="info",
            event=f"Job {queued.job_id} started on {chosen_node.hostname} in deterministic demo simulation.",
            job_id=queued.job_id,
        ))

    all_jobs = list(db.scalars(select(Job).where(Job.source.in_(DEMO_SOURCES))))
    for queue in db.scalars(select(Queue).where(Queue.source.in_(DEMO_SOURCES))):
        if queue.queue_name not in {job.queue for job in all_jobs}:
            continue
        queue.source = DEMO_SIMULATED
        queue_jobs = [job for job in all_jobs if job.queue == queue.queue_name]
        queue.job_count = len(queue_jobs)
        queue.running_jobs = sum(job.state == "running" for job in queue_jobs)
        queue.queued_jobs = sum(job.state == "queued" for job in queue_jobs)

    cpu_utilization, memory_utilization = _cluster_utilization(nodes)
    db.add(ClusterSnapshot(
        source=DEMO_SIMULATED,
        cluster_id="synthetic-openpbs-fixture",
        job_count=len(all_jobs),
        node_count=len(nodes),
        cpu_utilization=cpu_utilization,
        memory_utilization=memory_utilization,
    ))
    db.commit()
    return {
        "source": DEMO_SIMULATED,
        "jobs": len(all_jobs),
        "nodes": len(nodes),
        "lifecycle_advanced": bool(queued),
    }
