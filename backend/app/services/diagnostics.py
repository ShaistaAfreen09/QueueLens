from collections import defaultdict
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Job, Node, Queue, Reservation
from app.pbs.parsers import parse_memory_mb

WAIT_THRESHOLD_SECONDS = 60 * 60


def build_diagnostics(db: Session, source: str | list[str]) -> list[dict]:
    sources = [source] if isinstance(source, str) else source
    jobs = list(db.scalars(select(Job).where(Job.source.in_(sources))))
    nodes = list(db.scalars(select(Node).where(Node.source.in_(sources))))
    queues = list(db.scalars(select(Queue).where(Queue.source.in_(sources))))
    reservations = list(db.scalars(select(Reservation).where(Reservation.source.in_(sources))))
    diagnostics: list[dict] = []

    def add(category, severity, affected_type, affected_id, condition, evidence, explanation, investigation, record_source):
        diagnostics.append({
            "category": category,
            "severity": severity,
            "affected_type": affected_type,
            "affected_id": affected_id,
            "observed_condition": condition,
            "evidence": evidence,
            "possible_explanation": explanation,
            "suggested_investigation": investigation,
            "source": record_source,
        })

    schedulable_nodes = [node for node in nodes if not _is_unavailable(node.state)]
    total_cpus = sum(node.total_cpus or 0 for node in schedulable_nodes)
    total_memory = sum(node.memory_capacity_mb or 0 for node in schedulable_nodes)
    reported_gpu_nodes = [node for node in schedulable_nodes if node.total_gpus is not None]

    for job in jobs:
        if job.state in {"queued", "held"} and job.submit_time:
            submitted = job.submit_time
            now = datetime.now(submitted.tzinfo) if submitted.tzinfo else datetime.now()
            waiting = job.waiting_duration if job.waiting_duration is not None else (now - submitted).total_seconds()
            if waiting >= WAIT_THRESHOLD_SECONDS and job.state == "queued":
                add(
                    "long-wait", "warning", "job", job.job_id, "Queued for over one hour",
                    f"Observed queue wait is approximately {waiting / 3600:.1f} hours; queue={job.queue or 'unknown'}, priority={job.priority if job.priority is not None else 'unreported'}.",
                    "The queue may be congested, requested resources may be constrained, or policy/priorities may apply; this evidence does not identify a scheduler decision.",
                    "Inspect qstat -f, queue limits, scheduler logs and node resources for this job.", job.source,
                )
        if job.state == "held":
            add(
                "held-job", "warning", "job", job.job_id, "Job is held",
                f"PBS job state is held; queue={job.queue or 'unknown'}, priority={job.priority if job.priority is not None else 'unreported'}.",
                "A user, operator, or policy may have placed the job on hold.",
                "Inspect qstat -f for Hold_Types and hold-related attributes; QueueLens does not infer the hold reason.", job.source,
            )
        if job.state == "queued":
            request = job.requested_resources or {}
            cpus = _number(request.get("ncpus"))
            memory = parse_memory_mb(request.get("mem"))
            if schedulable_nodes and (
                (cpus and cpus > total_cpus) or (memory and memory > total_memory)
            ):
                add(
                    "resource-fit", "critical", "job", job.job_id,
                    "Request exceeds aggregate schedulable node capacity",
                    f"Requested ncpus={cpus or 'unreported'}, memory={memory:.0f} MiB; currently schedulable capacity is {total_cpus} CPUs and {total_memory:.0f} MiB.",
                    "The request appears larger than the collected schedulable inventory; PBS resource definitions or uncollected hosts may change this assessment.",
                    "Verify the request, select chunks, and all execution-vnode resource definitions with the cluster administrator.", job.source,
                )
            requested_gpus = _number(request.get("ngpus"))
            if requested_gpus and reported_gpu_nodes:
                free_gpus = sum(node.available_gpus or 0 for node in reported_gpu_nodes)
                if requested_gpus > free_gpus:
                    add(
                        "gpu-availability", "warning", "job", job.job_id,
                        "Queued GPU request exceeds currently reported free GPUs",
                        f"Requested ngpus={requested_gpus}; reported free ngpus={free_gpus} across {len(reported_gpu_nodes)} nodes with GPU inventory.",
                        "GPU resources are allocated at collection time; this does not prove a scheduler decision or future availability.",
                        "Inspect pbsnodes resource assignments, GPU queue policy, and scheduler logs.", job.source,
                    )
            if cpus >= 32 or memory >= 64 * 1024:
                add(
                    "high-resource-demand", "info", "job", job.job_id,
                    "Queued job has a high CPU or memory request",
                    f"Requested ncpus={cpus}; memory={memory:.0f} MiB; priority={job.priority if job.priority is not None else 'unreported'}.",
                    "Large requests have fewer eligible placement opportunities and may wait longer.",
                    "Compare the request with node resources and consider whether the application needs the full allocation.", job.source,
                )

    for queue in queues:
        if queue.queued_jobs >= 3 or (queue.max_running and queue.running_jobs >= queue.max_running):
            add(
                "queue-congestion", "warning", "queue", queue.queue_name,
                "Queue has pending work or reached its running-job limit",
                f"Queued={queue.queued_jobs}, running={queue.running_jobs}, max_running={queue.max_running}.",
                "A queue limit or competing workload may be contributing to pending jobs.",
                "Review qstat -Q, qmgr queue policy, and scheduler logs; this observation does not establish a specific scheduling cause.", queue.source,
            )

    for node in nodes:
        if _is_unavailable(node.state):
            add(
                "node-health", "critical", "node", node.hostname, f"Node state is {node.state}",
                f"PBS node state reported as '{node.state}'.",
                "The node may be unavailable to the scheduler.",
                "Inspect pbsnodes -a and MoM/server logs; coordinate any repair with the cluster administrator.", node.source,
            )

    allocated = [
        (node, _node_allocated_cpus(node))
        for node in schedulable_nodes if node.total_cpus
    ]
    if len(allocated) >= 2:
        fractions = [(node, used / node.total_cpus) for node, used in allocated if node.total_cpus]
        if fractions:
            busiest_node, busiest_fraction = max(fractions, key=lambda row: row[1])
            average = sum(value for _, value in fractions) / len(fractions)
            if busiest_fraction >= 0.9 and busiest_fraction - average >= 0.25:
                add(
                    "allocation-imbalance", "info", "node", busiest_node.hostname,
                    "CPU allocation is concentrated on one node",
                    f"{busiest_node.hostname} is {busiest_fraction:.0%} allocated versus {average:.0%} mean allocation across reported schedulable nodes.",
                    "Placement constraints, node state or workload shape may explain the distribution.",
                    "Review vnode assignments and scheduler policy; imbalance alone is not proof of a scheduler fault.", busiest_node.source,
                )

    by_queue: dict[str, list[Job]] = defaultdict(list)
    for job in jobs:
        if job.state in {"failed", "completed"}:
            by_queue[job.queue or "unknown"].append(job)
    for queue_name, records in by_queue.items():
        failures = [job for job in records if job.state == "failed"]
        if len(failures) >= 2 and len(failures) / len(records) >= 0.25:
            add(
                "failure-pattern", "warning", "queue", queue_name,
                "Repeated job failures observed",
                f"{len(failures)} of {len(records)} terminal jobs ({len(failures) / len(records):.0%}) in this collected sample are failed.",
                "Application errors, resource limits or node issues may contribute; this sample alone does not establish a common cause.",
                "Compare exit statuses, PBS accounting records and authorized server/MoM logs for the affected jobs.", records[0].source,
            )

    for reservation in reservations:
        if reservation.state.lower() in {"confirmed", "resv_confirmed", "running"}:
            queued = [job for job in jobs if job.state == "queued"]
            if queued:
                add(
                    "reservation-context", "info", "reservation", reservation.reservation_id,
                    "Active or confirmed reservation exists while jobs are queued",
                    f"Reservation state={reservation.state}, start={reservation.start_time}, end={reservation.end_time}; {len(queued)} queued jobs observed.",
                    "Reserved resources can constrain general scheduling capacity during the reservation window.",
                    "Compare reservation resources and time window with queued job requirements; collected data cannot prove it caused a wait.", reservation.source,
                )
                break
    return diagnostics


def _number(value) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0


def _node_allocated_cpus(node: Node) -> float:
    assigned = (node.assigned_resources or {}).get("ncpus")
    if assigned is not None:
        return _number(assigned)
    if node.total_cpus is not None and node.available_cpus is not None:
        return max(node.total_cpus - node.available_cpus, 0)
    return 0


def _is_unavailable(state: str) -> bool:
    normalized = state.lower()
    return any(word in normalized for word in ("offline", "down", "unknown", "maintenance"))
