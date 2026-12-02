from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Job, Node, Queue, Reservation
from app.pbs.parsers import parse_memory_mb

WAIT_THRESHOLD_SECONDS = 60 * 60


def build_diagnostics(db: Session, source: str) -> list[dict]:
    jobs = list(db.scalars(select(Job).where(Job.source == source)))
    nodes = list(db.scalars(select(Node).where(Node.source == source)))
    queues = list(db.scalars(select(Queue).where(Queue.source == source)))
    reservations = list(db.scalars(select(Reservation).where(Reservation.source == source)))
    diagnostics: list[dict] = []

    def add(category, severity, affected_type, affected_id, condition, evidence, explanation, investigation):
        diagnostics.append({
            "category": category, "severity": severity, "affected_type": affected_type,
            "affected_id": affected_id, "observed_condition": condition, "evidence": evidence,
            "possible_explanation": explanation, "suggested_investigation": investigation,
            "source": source,
        })

    for job in jobs:
        if job.state in {"queued", "held"} and job.submit_time:
            from datetime import datetime, timezone
            submitted = job.submit_time
            now = datetime.now(submitted.tzinfo) if submitted.tzinfo else datetime.now()
            waiting = job.waiting_duration if job.waiting_duration is not None else (now - submitted).total_seconds()
            if waiting >= WAIT_THRESHOLD_SECONDS and job.state == "queued":
                add("long-wait", "warning", "job", job.job_id, "Queued for over one hour",
                    f"Observed queue wait is approximately {waiting / 3600:.1f} hours; queue={job.queue or 'unknown'}.",
                    "The queue may be congested, requested resources may be constrained, or policy/priorities may apply; this evidence does not identify a scheduler decision.",
                    "Inspect qstat -f, queue limits, scheduler logs and node resources for this job.")
        if job.state == "held":
            add("held-job", "warning", "job", job.job_id, "Job is held",
                f"PBS job state is held; queue={job.queue or 'unknown'}.",
                "A user, operator, or policy may have placed the job on hold.",
                "Inspect qstat -f for hold-related attributes and consult the job owner; QueueLens does not infer the hold reason.")
        if job.state == "queued":
            req = job.requested_resources or {}
            cpus = _number(req.get("ncpus"))
            mem = parse_memory_mb(req.get("mem"))
            if nodes and (
                cpus and cpus > sum(node.total_cpus for node in nodes)
                or mem and mem > sum(node.memory_capacity_mb for node in nodes)
            ):
                add("resource-fit", "critical", "job", job.job_id, "Request exceeds aggregate configured cluster capacity",
                    f"Requested ncpus={cpus or 'not reported'}, memory={mem:.0f} MiB; aggregate node capacity is {sum(n.total_cpus for n in nodes)} CPUs and {sum(n.memory_capacity_mb for n in nodes):.0f} MiB.",
                    "The request may be unsatisfiable with the currently collected node inventory; PBS resource definitions or uncollected hosts may change this assessment.",
                    "Verify the request and all execution-vnode resource definitions with the cluster administrator.")
            if cpus >= 32 or mem >= 64 * 1024:
                add("high-resource-demand", "info", "job", job.job_id, "Queued job has a high CPU or memory request",
                    f"Requested ncpus={cpus}; memory={mem:.0f} MiB.",
                    "Large requests have fewer eligible placement opportunities and may wait longer.",
                    "Compare the request with node resources and consider whether the application needs the full allocation.")

    for queue in queues:
        if queue.queued_jobs >= 3 or (queue.max_running and queue.running_jobs >= queue.max_running):
            add("queue-congestion", "warning", "queue", queue.queue_name, "Queue has pending work or reached its running-job limit",
                f"Queued={queue.queued_jobs}, running={queue.running_jobs}, max_running={queue.max_running}.",
                "A queue limit or competing workload may be contributing to pending jobs.",
                "Review qstat -Qf/qmgr queue policy and scheduler logs; this observation does not establish a specific scheduling cause.")

    for node in nodes:
        if any(word in node.state.lower() for word in ("offline", "down", "unknown")):
            add("node-health", "critical", "node", node.hostname, f"Node state is {node.state}",
                f"PBS node state reported as '{node.state}'.",
                "The node may be unavailable to the scheduler.",
                "Inspect pbsnodes -av and MoM/server logs; coordinate any repair with the cluster administrator.")

    allocated = [(node.hostname, node.total_cpus - node.available_cpus, node.total_cpus) for node in nodes if node.total_cpus]
    if len(allocated) >= 2:
        fractions = [(host, used / total) for host, used, total in allocated]
        busiest = max(fractions, key=lambda row: row[1])
        average = sum(value for _, value in fractions) / len(fractions)
        if busiest[1] >= 0.9 and busiest[1] - average >= 0.25:
            add("allocation-imbalance", "info", "node", busiest[0], "CPU allocation is concentrated on one node",
                f"{busiest[0]} is {busiest[1]:.0%} allocated versus {average:.0%} mean allocation across reported nodes.",
                "Placement constraints, node state or workload shape may explain the distribution.",
                "Review vnode assignments and scheduler policy; imbalance alone is not proof of a scheduler fault.")

    by_queue: dict[str, list[Job]] = defaultdict(list)
    for job in jobs:
        if job.state in {"failed", "completed"}:
            by_queue[job.queue or "unknown"].append(job)
    for queue_name, records in by_queue.items():
        failures = [job for job in records if job.state == "failed"]
        if len(failures) >= 2 and len(failures) / len(records) >= 0.25:
            add("failure-pattern", "warning", "queue", queue_name, "Repeated job failures observed",
                f"{len(failures)} of {len(records)} terminal jobs ({len(failures) / len(records):.0%}) in this collected sample are failed.",
                "Application errors, resource limits or node issues may contribute; this sample alone does not establish a common cause.",
                "Compare exit statuses, PBS accounting records and authorized server/MoM logs for the affected jobs.")

    for reservation in reservations:
        if reservation.state.lower() in {"confirmed", "running"}:
            queued = [job for job in jobs if job.state == "queued"]
            if queued:
                add("reservation-context", "info", "reservation", reservation.reservation_id,
                    "Active or confirmed reservation exists while jobs are queued",
                    f"Reservation state={reservation.state}, start={reservation.start_time}, end={reservation.end_time}; {len(queued)} queued jobs observed.",
                    "Reserved resources can constrain general scheduling capacity during the reservation window.",
                    "Compare the reservation's assigned vnodes and time window with queued job requirements; collected data cannot prove it caused a wait.")
                break
    return diagnostics


def _number(value) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0
