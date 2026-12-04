from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.config import settings
from app.models import ClusterSnapshot, Job, Node, Queue, Reservation
from app.pbs.commands import PBSCommandError, PBSCommandRunner
from app.pbs.parsers import (
    parse_jobs_json, parse_jobs_text, parse_nodes_text, parse_qmgr_queues,
    parse_queues_table, parse_reservations, parse_server_text,
)
from app.pbs.parsers import parse_memory_mb
from app.sources import LIVE_OPENPBS


def collect_live(db: Session, runner: PBSCommandRunner | None = None) -> dict:
    runner = runner or PBSCommandRunner()
    warnings: list[str] = []
    try:
        jobs_result = runner.run("jobs_json")
        try:
            jobs = parse_jobs_json(jobs_result.stdout)
        except (ValueError, TypeError):
            jobs = parse_jobs_text(runner.run("jobs_text").stdout)
    except PBSCommandError as error:
        if error.operation != "jobs_json":
            raise
        jobs = parse_jobs_text(runner.run("jobs_text").stdout)

    nodes = parse_nodes_text(runner.run("nodes").stdout)
    table_queues = parse_queues_table(runner.run("queues_table").stdout)
    try:
        queue_details = parse_qmgr_queues(runner.run("queues_detail").stdout)
    except PBSCommandError as error:
        warnings.append(str(error))
        queue_details = {}
    try:
        server = parse_server_text(runner.run("server").stdout)
    except PBSCommandError as error:
        warnings.append(str(error))
        server = {}
    try:
        reservations = parse_reservations(runner.run("reservations").stdout)
    except PBSCommandError as error:
        warnings.append(str(error))
        reservations = []

    counts: dict[str, dict[str, int]] = {}
    for job in jobs:
        item = counts.setdefault(job["queue"], {"job_count": 0, "running_jobs": 0, "queued_jobs": 0})
        item["job_count"] += 1
        if job["state"] == "running":
            item["running_jobs"] += 1
        elif job["state"] in {"queued", "held"}:
            item["queued_jobs"] += 1
    queues = []
    for queue in table_queues:
        details = queue_details.get(queue["queue_name"], {})
        queue.update(counts.get(queue["queue_name"], {}))
        queue["enabled"] = str(details.get("enabled", queue["enabled"])).lower() in {"true", "yes"}
        queue["started"] = str(details.get("started", queue["started"])).lower() in {"true", "yes"}
        queue["max_running"] = _int_or_none(details.get("max_run"))
        queue["configured_resources"] = {
            key: value for key, value in details.items()
            if key.startswith("resources_") or key.startswith("default_")
        }
        queues.append(queue)

    for model in (Job, Node, Queue, Reservation):
        db.execute(delete(model).where(model.source == LIVE_OPENPBS))
    for row in jobs:
        db.add(Job(source=LIVE_OPENPBS, **row))
    for row in nodes:
        db.add(Node(source=LIVE_OPENPBS, **row))
    for row in queues:
        db.add(Queue(source=LIVE_OPENPBS, **row))
    for row in reservations:
        db.add(Reservation(source=LIVE_OPENPBS, **row))
    db.flush()

    active_nodes = [
        node for node in nodes
        if not any(flag in node["state"].lower() for flag in ("offline", "down", "unknown", "maintenance"))
    ]
    cpu_total = sum(node["total_cpus"] or 0 for node in active_nodes)
    cpu_available = sum(node["available_cpus"] or 0 for node in active_nodes)
    cpu_allocated = sum(
        _int_or_none(node["assigned_resources"].get("ncpus")) or
        max((node["total_cpus"] or 0) - (node["available_cpus"] or 0), 0)
        for node in active_nodes
    )
    memory_total = sum(node["memory_capacity_mb"] or 0 for node in active_nodes)
    memory_available = sum(node["available_memory_mb"] or 0 for node in active_nodes)
    memory_allocated = sum(
        parse_memory_mb(node["assigned_resources"].get("mem"))
        for node in active_nodes if "mem" in node["assigned_resources"]
    )
    snapshot = ClusterSnapshot(
        source=LIVE_OPENPBS,
        cluster_id=server.get("server_name") or settings.cluster_id or "unreported",
        job_count=len(jobs),
        node_count=len(nodes),
        cpu_utilization=(100 * cpu_allocated / (cpu_allocated + cpu_available)) if cpu_allocated + cpu_available else None,
        memory_utilization=(100 * memory_allocated / (memory_allocated + memory_available)) if memory_allocated + memory_available else None,
    )
    db.add(snapshot)
    db.commit()
    return {"source": LIVE_OPENPBS, "jobs": len(jobs), "nodes": len(nodes), "queues": len(queues), "warnings": warnings}


def _int_or_none(value) -> int | None:
    try:
        return int(str(value).split()[0])
    except (TypeError, ValueError, IndexError):
        return None
