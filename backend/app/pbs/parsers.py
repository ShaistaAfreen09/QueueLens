import json
import re
from datetime import datetime, timezone
from typing import Any


def parse_datetime(value: Any) -> datetime | None:
    if not value:
        return None
    if isinstance(value, datetime):
        return value
    text = str(value).strip()
    for candidate in (text, text.replace(" ", "T", 1)):
        try:
            parsed = datetime.fromisoformat(candidate.replace("Z", "+00:00"))
            return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    for fmt in ("%a %b %d %H:%M:%S %Y", "%a %b %d %H:%M:%S %Y %Z", "%m/%d/%Y %H:%M:%S"):
        try:
            return datetime.strptime(text, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            pass
    return None


def parse_memory_mb(value: Any) -> float:
    if value is None:
        return 0.0
    text = str(value).strip().lower()
    match = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)\s*([a-z]*)", text)
    if not match:
        return 0.0
    amount = float(match.group(1))
    unit = match.group(2)
    factors = {
        "": 1 / 1024, "b": 1 / (1024 * 1024), "kb": 1 / 1024, "k": 1 / 1024,
        "kib": 1 / 1024, "mb": 1, "m": 1, "mib": 1, "gb": 1024, "g": 1024,
        "gib": 1024, "tb": 1024 * 1024, "t": 1024 * 1024, "tib": 1024 * 1024,
    }
    factor = factors.get(unit)
    return amount * factor if factor is not None else 0.0


def _parse_qstat_stanzas(text: str, marker: str) -> list[tuple[str, dict[str, str]]]:
    records: list[tuple[str, dict[str, str]]] = []
    current_id = ""
    attrs: dict[str, str] = {}
    last_key: str | None = None
    for line in text.splitlines():
        if line.startswith(marker):
            if current_id:
                records.append((current_id, attrs))
            current_id = line[len(marker):].strip()
            attrs, last_key = {}, None
        elif current_id:
            match = re.match(r"\s+([A-Za-z0-9_.\[\]-]+)\s*=\s*(.*)", line)
            if match:
                last_key = match.group(1)
                attrs[last_key] = match.group(2).strip()
            elif last_key and line[:1].isspace():
                attrs[last_key] += line.strip()
    if current_id:
        records.append((current_id, attrs))
    return records


def _job_record(job_id: str, attrs: dict[str, Any]) -> dict[str, Any]:
    requested = dict(attrs.get("Resource_List", {})) if isinstance(attrs.get("Resource_List", {}), dict) else {}
    allocated = dict(attrs.get("resources_used", {})) if isinstance(attrs.get("resources_used", {}), dict) else {}
    for key, value in attrs.items():
        if key.startswith("Resource_List."):
            requested[key[len("Resource_List."):]] = value
        elif key.startswith("resources_used."):
            allocated[key[len("resources_used."):]] = value
    if isinstance(requested, str):
        requested = {"raw": requested}
    if isinstance(allocated, str):
        allocated = {"raw": allocated}
    state_map = {"Q": "queued", "R": "running", "H": "held", "E": "exiting", "F": "completed", "C": "completed", "X": "failed"}
    state_code = str(attrs.get("job_state", "")).upper()
    submit = parse_datetime(attrs.get("qtime") or attrs.get("ctime") or attrs.get("stime"))
    start = parse_datetime(attrs.get("stime"))
    end = parse_datetime(attrs.get("obittime") or attrs.get("mtime")) if state_code in {"F", "C", "X"} else None
    execution = max((end - start).total_seconds(), 0) if end and start else None
    waiting = max((start - submit).total_seconds(), 0) if start and submit else None
    exec_host = attrs.get("exec_host")
    return {
        "job_id": job_id,
        "job_name": attrs.get("Job_Name", attrs.get("job_name", job_id)),
        "owner": str(attrs.get("Job_Owner", attrs.get("job_owner", ""))).split("@", 1)[0],
        "queue": attrs.get("queue", ""),
        "state": state_map.get(state_code, state_code.lower() or "unknown"),
        "requested_resources": requested,
        "allocated_resources": allocated,
        "submit_time": submit,
        "start_time": start,
        "end_time": end,
        "execution_duration": execution,
        "waiting_duration": waiting,
        "exit_status": _int_or_none(attrs.get("Exit_status")),
        "execution_host": str(exec_host).split("/", 1)[0] if exec_host else None,
    }


def _int_or_none(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def parse_jobs_json(text: str) -> list[dict[str, Any]]:
    data = json.loads(text)
    jobs = data.get("Jobs", data.get("jobs", {}))
    if isinstance(jobs, list):
        return [_job_record(str(item.get("id", item.get("job_id", ""))), item) for item in jobs]
    if not isinstance(jobs, dict):
        raise ValueError("qstat JSON did not contain a Jobs object")
    return [_job_record(job_id, attrs) for job_id, attrs in jobs.items()]


def parse_jobs_text(text: str) -> list[dict[str, Any]]:
    records = []
    for job_id, attrs in _parse_qstat_stanzas(text, "Job Id:"):
        # Text output serializes resource lists as comma-delimited values.
        for key in ("Resource_List", "resources_used"):
            if key in attrs and isinstance(attrs[key], str):
                attrs[key] = dict(
                    part.split("=", 1) for part in attrs[key].split(",")
                    if "=" in part
                )
        records.append(_job_record(job_id, attrs))
    return records


def _parse_attrs(text: str) -> dict[str, str]:
    attrs: dict[str, str] = {}
    last_key: str | None = None
    for line in text.splitlines():
        match = re.match(r"\s+([A-Za-z0-9_.\[\]-]+)\s*=\s*(.*)", line)
        if match:
            last_key = match.group(1)
            attrs[last_key] = match.group(2).strip()
        elif last_key and line[:1].isspace():
            attrs[last_key] += line.strip()
    return attrs


def parse_nodes_text(text: str) -> list[dict[str, Any]]:
    nodes = []
    current = ""
    block: list[str] = []
    for line in text.splitlines():
        if line and not line[:1].isspace() and "=" not in line:
            if current:
                nodes.append(_node_record(current, _parse_attrs("\n".join(block))))
            current, block = line.strip(), []
        elif current:
            block.append(line)
    if current:
        nodes.append(_node_record(current, _parse_attrs("\n".join(block))))
    return nodes


def _node_record(host: str, attrs: dict[str, str]) -> dict[str, Any]:
    def resource_map(raw: str) -> dict[str, str]:
        return dict(part.split("=", 1) for part in raw.split(",") if "=" in part)
    available_map = resource_map(attrs.get("resources_available", ""))
    assigned_map = resource_map(attrs.get("resources_assigned", ""))
    for key, value in attrs.items():
        if key.startswith("resources_available."):
            available_map[key[len("resources_available."):]] = value
        elif key.startswith("resources_assigned."):
            assigned_map[key[len("resources_assigned."):]] = value
    total = _int_or_none(available_map.get("ncpus")) or _int_or_none(attrs.get("np")) or 0
    used = _int_or_none(assigned_map.get("ncpus")) or 0
    mem = parse_memory_mb(available_map.get("mem"))
    used_mem = parse_memory_mb(assigned_map.get("mem"))
    return {
        "hostname": host,
        "state": attrs.get("state", "unknown").split(",", 1)[0],
        "total_cpus": total,
        "available_cpus": max(total - used, 0),
        "memory_capacity_mb": mem,
        "available_memory_mb": max(mem - used_mem, 0),
        "assigned_resources": assigned_map,
    }


def parse_queues_table(text: str) -> list[dict[str, Any]]:
    queues = []
    for line in text.splitlines():
        columns = line.split()
        if len(columns) < 5 or columns[0].lower() in {"queue", "----"}:
            continue
        if columns[-2].lower() not in {"yes", "no"} or columns[-1].lower() not in {"yes", "no"}:
            continue
        queues.append({
            "queue_name": columns[0],
            "enabled": columns[-2].lower() == "yes",
            "started": columns[-1].lower() == "yes",
            "job_count": _int_or_none(columns[-3]) or 0,
            "max_running": None,
            "configured_resources": {},
        })
    return queues


def parse_qmgr_queues(text: str) -> dict[str, dict[str, Any]]:
    queues: dict[str, dict[str, Any]] = {}
    current: str | None = None
    for line in text.splitlines():
        match = re.match(r"\s*create\s+queue\s+(\S+)", line, re.I)
        if match:
            current = match.group(1)
            queues.setdefault(current, {})
            continue
        match = re.match(r"\s*set\s+queue\s+(\S+)\s+([^=]+?)\s*=\s*(.*)", line, re.I)
        if match:
            current, key, value = match.groups()
            queues.setdefault(current, {})[key.strip()] = value.strip()
            continue
        match = re.match(r"\s*set\s+queue\s+([^=]+?)\s*=\s*(.*)", line, re.I)
        if match and current:
            key, value = match.groups()
            queues[current][key.strip()] = value.strip()
    return queues


def parse_reservations(text: str) -> list[dict[str, Any]]:
    results = []
    records = _parse_qstat_stanzas(text, "Reservation Id:")
    if not records:
        records = _parse_qstat_stanzas(text, "Resv ID:")
    for reservation_id, attrs in records:
        results.append({
            "reservation_id": reservation_id,
            "start_time": parse_datetime(attrs.get("reserve_start") or attrs.get("stime")),
            "end_time": parse_datetime(attrs.get("reserve_end") or attrs.get("etime")),
            "state": attrs.get("reserve_state", attrs.get("state", "unknown")),
            "resource_allocation": attrs.get("Resource_List", {}),
        })
    return results


def parse_server_text(text: str) -> dict[str, str]:
    return _parse_attrs(text)
