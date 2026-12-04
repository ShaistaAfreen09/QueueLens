from collections import defaultdict
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ClusterSnapshot, Job, Node, Queue
from app.pbs.parsers import parse_memory_mb


def _sources(source: str | list[str]) -> list[str]:
    return [source] if isinstance(source, str) else source


def _allocated_resources(nodes: list[Node]) -> tuple[int, int, int, float, float, float]:
    active = [node for node in nodes if not _is_unavailable(node.state)]
    cpu_total = sum(node.total_cpus or 0 for node in nodes)
    cpu_available = sum(node.available_cpus or 0 for node in active if node.available_cpus is not None)
    cpu_allocated = sum(
        _number(node.assigned_resources.get("ncpus"))
        for node in active if "ncpus" in (node.assigned_resources or {})
    )
    memory_total = sum(node.memory_capacity_mb or 0 for node in nodes)
    memory_available = sum(node.available_memory_mb or 0 for node in active if node.available_memory_mb is not None)
    memory_allocated = sum(
        parse_memory_mb(node.assigned_resources.get("mem"))
        for node in active if "mem" in (node.assigned_resources or {})
    )
    return cpu_total, cpu_available, cpu_allocated, memory_total, memory_available, memory_allocated


def overview(db: Session, source: str | list[str]) -> dict:
    sources = _sources(source)
    jobs = list(db.scalars(select(Job).where(Job.source.in_(sources))))
    nodes = list(db.scalars(select(Node).where(Node.source.in_(sources))))
    queues = list(db.scalars(select(Queue).where(Queue.source.in_(sources))))
    terminal = [job for job in jobs if job.state in {"completed", "failed"}]
    successful = [job for job in jobs if job.state == "completed"]
    durations = [job.execution_duration for job in terminal if job.execution_duration is not None]
    waits = [job.waiting_duration for job in jobs if job.waiting_duration is not None]
    failed = sum(job.state == "failed" for job in terminal)
    cpu_total, cpu_available, cpu_allocated, mem_total, mem_available, mem_allocated = _allocated_resources(nodes)
    latest = db.scalar(
        select(ClusterSnapshot).where(ClusterSnapshot.source.in_(sources))
        .order_by(ClusterSnapshot.collected_at.desc()).limit(1)
    )
    return {
        "sources": sources if (jobs or nodes or queues or latest) else [],
        "job_count": len(jobs),
        "running_jobs": sum(job.state == "running" for job in jobs),
        "queued_jobs": sum(job.state == "queued" for job in jobs),
        "held_jobs": sum(job.state == "held" for job in jobs),
        "completed_jobs": sum(job.state == "completed" for job in jobs),
        "failed_jobs": sum(job.state == "failed" for job in jobs),
        "completion_rate": len(successful) / len(jobs) if jobs else 0,
        "failure_rate": failed / len(terminal) if terminal else 0,
        "average_wait_seconds": sum(waits) / len(waits) if waits else 0,
        "average_execution_seconds": sum(durations) / len(durations) if durations else 0,
        "node_count": len(nodes),
        "healthy_nodes": sum(not _is_unavailable(node.state) for node in nodes),
        "cpu_total": cpu_total,
        "cpu_available": cpu_available,
        "cpu_allocated": cpu_allocated,
        "cpu_utilization": cpu_allocated / (cpu_allocated + cpu_available) if cpu_allocated + cpu_available else 0,
        "memory_total_mb": mem_total,
        "memory_available_mb": mem_available,
        "memory_allocated_mb": mem_allocated,
        "memory_utilization": mem_allocated / (mem_allocated + mem_available) if mem_allocated + mem_available else 0,
        "queue_count": len(queues),
        "throughput_per_day": sum(
            job.end_time is not None and (datetime.now(job.end_time.tzinfo) - job.end_time).total_seconds() <= 86400
            for job in successful
        ),
        "latest_snapshot": latest.collected_at if latest else None,
    }


def wait_times(db: Session, source: str | list[str]) -> dict:
    sources = _sources(source)
    jobs = list(db.scalars(select(Job).where(Job.source.in_(sources))))
    grouped: dict[str, list[float]] = defaultdict(list)
    for job in jobs:
        if job.waiting_duration is not None:
            grouped[job.queue or "unknown"].append(job.waiting_duration)
    queue_averages = [
        {"queue": name, "average_wait_seconds": sum(values) / len(values), "sample_count": len(values)}
        for name, values in sorted(grouped.items())
    ]
    known_waits = [job.waiting_duration for job in jobs if job.waiting_duration is not None]
    estimate = sum(known_waits) / len(known_waits) if known_waits else None
    queue_estimates = {row["queue"]: row["average_wait_seconds"] for row in queue_averages}
    queued_estimates = [
        {
            "job_id": job.job_id,
            "queue": job.queue or "unknown",
            "estimated_wait_seconds": queue_estimates.get(job.queue or "unknown", estimate),
            "basis": "queue mean" if (job.queue or "unknown") in queue_estimates else "cluster mean",
        }
        for job in jobs if job.state == "queued"
    ]
    return {
        "sources": sources if jobs else [],
        "overall_average_seconds": estimate,
        "method": "Arithmetic mean of observed waiting durations (start_time - submit_time); no prediction model.",
        "queue_averages": queue_averages,
        "queued_job_estimates": queued_estimates,
        "estimate_heuristic": "For a queued job, use the historical mean for its queue; if fewer than one observation exists, use the cluster-wide observed mean. This is a baseline, not a scheduler decision or guarantee.",
    }


def resource_analytics(db: Session, source: str | list[str]) -> dict:
    sources = _sources(source)
    nodes = list(db.scalars(select(Node).where(Node.source.in_(sources))))
    snapshots = list(db.scalars(
        select(ClusterSnapshot).where(ClusterSnapshot.source.in_(sources))
        .order_by(ClusterSnapshot.collected_at.desc()).limit(24)
    ))
    cpu_total, cpu_available, cpu_allocated, memory_total, memory_available, memory_allocated = _allocated_resources(nodes)
    return {
        "sources": sources if (nodes or snapshots) else [],
        "cpu": {
            "total": cpu_total,
            "available": cpu_available,
            "allocated": cpu_allocated,
        },
        "memory_mb": {
            "total": memory_total,
            "available": memory_available,
            "allocated": memory_allocated,
        },
        "node_health": _health_distribution(nodes),
        "trends": [
            {
                "collected_at": snapshot.collected_at,
                "job_count": snapshot.job_count,
                "node_count": snapshot.node_count,
                "cpu_utilization": snapshot.cpu_utilization,
                "memory_utilization": snapshot.memory_utilization,
                "source": snapshot.source,
            }
            for snapshot in reversed(snapshots)
        ],
    }


def _is_unavailable(state: str) -> bool:
    normalized = state.lower()
    return any(word in normalized for word in ("offline", "down", "unknown", "maintenance"))


def _health_distribution(nodes: list[Node]) -> dict[str, int]:
    result: dict[str, int] = defaultdict(int)
    for node in nodes:
        result["unavailable" if _is_unavailable(node.state) else "available"] += 1
    return dict(result)


def _number(value) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0
