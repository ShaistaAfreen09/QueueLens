from collections import defaultdict
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ClusterSnapshot, Job, Node, Queue


def overview(db: Session, source: str) -> dict:
    jobs = list(db.scalars(select(Job).where(Job.source == source)))
    nodes = list(db.scalars(select(Node).where(Node.source == source)))
    queues = list(db.scalars(select(Queue).where(Queue.source == source)))
    terminal = [job for job in jobs if job.state in {"completed", "failed"}]
    successful = [job for job in jobs if job.state == "completed"]
    durations = [job.execution_duration for job in terminal if job.execution_duration is not None]
    waits = [job.waiting_duration for job in jobs if job.waiting_duration is not None]
    failed = sum(job.state == "failed" for job in terminal)
    cpu_total = sum(node.total_cpus for node in nodes)
    cpu_available = sum(node.available_cpus for node in nodes)
    mem_total = sum(node.memory_capacity_mb for node in nodes)
    mem_available = sum(node.available_memory_mb for node in nodes)
    latest = db.scalar(
        select(ClusterSnapshot).where(ClusterSnapshot.source == source)
        .order_by(ClusterSnapshot.collected_at.desc()).limit(1)
    )
    return {
        "source": source,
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
        "cpu_allocated": max(cpu_total - cpu_available, 0),
        "cpu_utilization": (cpu_total - cpu_available) / cpu_total if cpu_total else 0,
        "memory_total_mb": mem_total,
        "memory_available_mb": mem_available,
        "memory_allocated_mb": max(mem_total - mem_available, 0),
        "memory_utilization": (mem_total - mem_available) / mem_total if mem_total else 0,
        "queue_count": len(queues),
        "throughput_per_day": sum(
            job.end_time is not None and (datetime.now(job.end_time.tzinfo) - job.end_time).total_seconds() <= 86400
            for job in successful
        ),
        "latest_snapshot": latest.collected_at if latest else None,
    }


def wait_times(db: Session, source: str) -> dict:
    jobs = list(db.scalars(select(Job).where(Job.source == source)))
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
        "source": source,
        "overall_average_seconds": estimate,
        "method": "Arithmetic mean of observed waiting durations (start_time - submit_time); no prediction model.",
        "queue_averages": queue_averages,
        "queued_job_estimates": queued_estimates,
        "estimate_heuristic": "For a queued job, use the historical mean for its queue; if fewer than one observation exists, use the cluster-wide observed mean. This is a baseline, not a scheduler decision or guarantee.",
    }


def resource_analytics(db: Session, source: str) -> dict:
    nodes = list(db.scalars(select(Node).where(Node.source == source)))
    snapshots = list(db.scalars(
        select(ClusterSnapshot).where(ClusterSnapshot.source == source)
        .order_by(ClusterSnapshot.collected_at.desc()).limit(24)
    ))
    return {
        "source": source,
        "cpu": {
            "total": sum(node.total_cpus for node in nodes),
            "available": sum(node.available_cpus for node in nodes),
            "allocated": sum(max(node.total_cpus - node.available_cpus, 0) for node in nodes),
        },
        "memory_mb": {
            "total": sum(node.memory_capacity_mb for node in nodes),
            "available": sum(node.available_memory_mb for node in nodes),
            "allocated": sum(max(node.memory_capacity_mb - node.available_memory_mb, 0) for node in nodes),
        },
        "node_health": _health_distribution(nodes),
        "trends": [
            {
                "collected_at": snapshot.collected_at,
                "job_count": snapshot.job_count,
                "node_count": snapshot.node_count,
                "cpu_utilization": snapshot.cpu_utilization,
                "memory_utilization": snapshot.memory_utilization,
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
