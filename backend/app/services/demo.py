from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Alert, ClusterSnapshot, Job, LogEntry, Node, Queue, Reservation
from app.pbs.parsers import parse_memory_mb


def _upsert(db: Session, model, key: str, records: list[dict], source: str = "DEMO") -> None:
    for record in records:
        identity = record[key]
        current = db.get(model, (identity, source))
        if current is None:
            db.add(model(source=source, **record))
        else:
            for name, value in record.items():
                setattr(current, name, value)
            current.source = source


def seed_demo(db: Session) -> None:
    if db.scalar(select(Job.job_id).where(Job.source == "DEMO").limit(1)) is not None:
        return
    now = datetime.now(timezone.utc)
    jobs = []
    states = ["running", "running", "queued", "queued", "held", "completed", "failed", "running", "queued", "completed", "queued", "failed", "failed", "queued", "queued"]
    queues = ["workq", "workq", "workq", "short", "workq", "short", "gpu", "gpu", "short", "workq", "gpu", "short", "short", "workq", "workq"]
    for index, (state, queue) in enumerate(zip(states, queues), start=1):
        submitted = now - timedelta(hours=5 + index * 3)
        started = submitted + timedelta(minutes=20 + index * 12) if state in {"running", "completed", "failed"} else None
        ended = started + timedelta(minutes=35 + index * 17) if state in {"completed", "failed"} and started else None
        jobs.append({
            "job_id": f"104{index:03d}.server",
            "job_name": ["climate-model", "mpi-sweep", "genome-map", "render-batch"][index % 4],
            "owner": ["alice", "bob", "chen"][index % 3],
            "queue": queue,
            "state": state,
            "requested_resources": {
                "ncpus": [8, 16, 4, 64][index % 4],
                "mem": ["8gb", "16gb", "4gb", "128gb"][index % 4],
                **({"ngpus": 2} if queue == "gpu" else {}),
            },
            "allocated_resources": {
                "ncpus": [8, 16, 4, 32][index % 4] if state == "running" else 0,
                "mem": ["7gb", "12gb", "3gb", "40gb"][index % 4] if state == "running" else "0kb",
            },
            "submit_time": submitted,
            "start_time": started,
            "end_time": ended,
            "execution_duration": (ended - started).total_seconds() if ended and started else None,
            "waiting_duration": (started - submitted).total_seconds() if started else None,
            "exit_status": 0 if state == "completed" else (1 if state == "failed" else None),
            "execution_host": f"node{(index % 6) + 1}" if state == "running" else None,
        })
    # Explicit congestion and resource-fit examples make diagnostics reproducible.
    jobs[2]["submit_time"] = now - timedelta(hours=9)
    jobs[2]["requested_resources"] = {"ncpus": 256, "mem": "1tb"}
    jobs[4]["submit_time"] = now - timedelta(hours=11)
    jobs[4]["requested_resources"] = {"ncpus": 8, "mem": "8gb"}
    _upsert(db, Job, "job_id", jobs)

    nodes = []
    for index in range(1, 7):
        total_cpu = 32 if index < 6 else 64
        used_cpu = [16, 28, 8, 32, 0, 64][index - 1]
        mem_mb = 256 * 1024 if index < 6 else 512 * 1024
        used_mem = [64, 224, 96, 200, 0, 480][index - 1] * 1024
        nodes.append({
            "hostname": f"node{index}",
            "state": "offline" if index == 5 else ("job-busy" if used_cpu else "free"),
            "total_cpus": total_cpu,
            "available_cpus": max(total_cpu - used_cpu, 0),
            "memory_capacity_mb": mem_mb,
            "available_memory_mb": max(mem_mb - used_mem, 0),
            "assigned_resources": {"ncpus": used_cpu, "mem_mb": used_mem},
        })
    _upsert(db, Node, "hostname", nodes)
    queue_records = [
        {"queue_name": "workq", "enabled": True, "started": True, "job_count": 7, "running_jobs": 2, "queued_jobs": 3, "max_running": 8, "configured_resources": {"resources_max.ncpus": 128}},
        {"queue_name": "short", "enabled": True, "started": True, "job_count": 5, "running_jobs": 0, "queued_jobs": 2, "max_running": 12, "configured_resources": {"resources_max.walltime": "02:00:00"}},
        {"queue_name": "gpu", "enabled": True, "started": True, "job_count": 3, "running_jobs": 1, "queued_jobs": 1, "max_running": 4, "configured_resources": {"resources_available.ngpus": 8}},
    ]
    _upsert(db, Queue, "queue_name", queue_records)
    reservation_records = [{
        "reservation_id": "R1001.server",
        "start_time": now + timedelta(hours=2),
        "end_time": now + timedelta(hours=5),
        "state": "confirmed",
        "resource_allocation": {"ncpus": 32, "nodes": "node1+node2"},
    }]
    _upsert(db, Reservation, "reservation_id", reservation_records)
    for offset in range(7, 0, -1):
        stamp = now - timedelta(hours=offset * 6)
        db.add(ClusterSnapshot(
            source="DEMO", collected_at=stamp, cluster_id="demo-cluster",
            job_count=8 + offset, node_count=6,
            cpu_utilization=48 + offset * 3, memory_utilization=42 + offset * 2.5,
        ))
    db.add(ClusterSnapshot(
        source="DEMO", cluster_id="demo-cluster", job_count=len(jobs), node_count=len(nodes),
        cpu_utilization=100 * (sum(n["total_cpus"] - n["available_cpus"] for n in nodes) / sum(n["total_cpus"] for n in nodes)),
        memory_utilization=100 * (sum(n["memory_capacity_mb"] - n["available_memory_mb"] for n in nodes) / sum(n["memory_capacity_mb"] for n in nodes)),
    ))
    db.add_all([
        Alert(source="DEMO", id="demo-alert-1", category="node-health", severity="warning", message="node5 is reported offline in demonstration data."),
        Alert(source="DEMO", id="demo-alert-2", category="queue-congestion", severity="warning", message="workq has queued work and a configured running limit in demonstration data."),
    ])
    db.add_all([
        LogEntry(source="DEMO", file_name="demo-server.log", timestamp=now - timedelta(minutes=45), severity="info", event="Job 104001.server started on node1/0", job_id="104001.server"),
        LogEntry(source="DEMO", file_name="demo-scheduler.log", timestamp=now - timedelta(minutes=22), severity="warning", event="Insufficient available resources for queued job 104003.server", job_id="104003.server"),
        LogEntry(source="DEMO", file_name="demo-mom.log", timestamp=now - timedelta(minutes=8), severity="error", event="Job 104007.server exited with status 1", job_id="104007.server"),
    ])
    db.commit()


def advance_demo(db: Session) -> dict:
    nodes = list(db.scalars(select(Node).where(Node.source == "DEMO")))
    queued_jobs = db.scalars(
        select(Job).where(Job.source == "DEMO", Job.state == "queued").order_by(Job.submit_time)
    ).all()
    queued = None
    chosen_node = None
    for job in queued_jobs:
        resources = job.requested_resources or {}
        try:
            requested_cpus = int(resources.get("ncpus", 0))
        except (TypeError, ValueError):
            requested_cpus = 0
        requested_memory = parse_memory_mb(resources.get("mem"))
        chosen_node = next(
            (
                node for node in nodes
                if not any(flag in node.state.lower() for flag in ("offline", "down", "unknown"))
                and requested_cpus <= node.available_cpus
                and requested_memory <= node.available_memory_mb
                and (not resources.get("ngpus") or int(resources["ngpus"]) <= int(node.assigned_resources.get("ngpus_available", 0)))
            ),
            None,
        )
        if chosen_node:
            queued = job
            break
    if queued:
        now = datetime.now(timezone.utc)
        queued.state = "running"
        queued.start_time = now
        queued.execution_host = chosen_node.hostname
        submitted = queued.submit_time
        if submitted and submitted.tzinfo is None:
            submitted = submitted.replace(tzinfo=timezone.utc)
        queued.waiting_duration = max((now - submitted).total_seconds(), 0) if submitted else None
        queued.allocated_resources = dict(queued.requested_resources or {})
        requested = queued.requested_resources or {}
        requested_cpus = int(requested.get("ncpus", 0))
        requested_memory = parse_memory_mb(requested.get("mem"))
        chosen_node.available_cpus = max(chosen_node.available_cpus - requested_cpus, 0)
        chosen_node.available_memory_mb = max(chosen_node.available_memory_mb - requested_memory, 0)
        assigned = dict(chosen_node.assigned_resources or {})
        assigned["ncpus"] = int(assigned.get("ncpus", 0)) + requested_cpus
        assigned["mem_mb"] = float(assigned.get("mem_mb", 0)) + requested_memory
        chosen_node.assigned_resources = assigned
        chosen_node.state = "job-busy"
    for queue in db.scalars(select(Queue).where(Queue.source == "DEMO")):
        queue_jobs = db.scalars(select(Job).where(Job.source == "DEMO", Job.queue == queue.queue_name)).all()
        queue.job_count = len(queue_jobs)
        queue.running_jobs = sum(job.state == "running" for job in queue_jobs)
        queue.queued_jobs = sum(job.state == "queued" for job in queue_jobs)
    db.add(ClusterSnapshot(
        source="DEMO", cluster_id="demo-cluster",
        job_count=db.query(Job).filter_by(source="DEMO").count(),
        node_count=db.query(Node).filter_by(source="DEMO").count(),
        cpu_utilization=100 * (
            sum(node.total_cpus - node.available_cpus for node in nodes) / sum(node.total_cpus for node in nodes)
        ) if sum(node.total_cpus for node in nodes) else 0,
        memory_utilization=100 * (
            sum(node.memory_capacity_mb - node.available_memory_mb for node in nodes) /
            sum(node.memory_capacity_mb for node in nodes)
        ) if sum(node.memory_capacity_mb for node in nodes) else 0,
    ))
    db.commit()
    return {"source": "DEMO", "jobs": db.query(Job).filter_by(source="DEMO").count(), "nodes": db.query(Node).filter_by(source="DEMO").count(), "lifecycle_advanced": bool(queued)}
