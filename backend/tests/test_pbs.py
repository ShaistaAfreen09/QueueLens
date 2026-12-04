import json
from types import SimpleNamespace
from pathlib import Path

import pytest

from app.pbs.commands import COMMANDS, PBSCommandError, PBSCommandRunner
from app.pbs.parsers import (
    parse_jobs_json, parse_jobs_text, parse_memory_mb, parse_nodes_text,
    parse_queues_table, parse_qmgr_queues, parse_reservations,
)


def test_json_job_parser_maps_resources_and_durations():
    payload = {
        "Jobs": {
            "42.server": {
                "Job_Name": "simulation",
                "Job_Owner": "ada@example.org",
                "queue": "workq",
                "job_state": "R",
                "qtime": "2025-03-01T10:00:00Z",
                "stime": "2025-03-01T10:15:00Z",
                "Resource_List": {"ncpus": 8, "mem": "4gb"},
                "resources_used": {"ncpus": 8},
                "exec_host": "node01/0*8",
            },
        },
    }

    [job] = parse_jobs_json(json.dumps(payload))

    assert job["job_id"] == "42.server"
    assert job["owner"] == "ada"
    assert job["state"] == "running"
    assert job["requested_resources"]["ncpus"] == 8
    assert job["waiting_duration"] == 900
    assert job["execution_host"] == "node01"


def test_synthetic_openpbs_fixtures_preserve_resource_semantics_and_capacity():
    fixture_dir = Path(__file__).parent / "fixtures" / "openpbs"
    jobs = parse_jobs_json((fixture_dir / "qstat_f_json.json").read_text())
    nodes = parse_nodes_text((fixture_dir / "pbsnodes_a.txt").read_text())

    running_jobs = [job for job in jobs if job["state"] == "running"]
    allocations = {job["execution_host"]: job["allocated_resources"] for job in running_jobs}
    for node in nodes:
        allocation = allocations.get(node["hostname"], {})
        assert allocation.get("ncpus", 0) <= (node["total_cpus"] or 0)
        assert allocation.get("mem_mb", 0) <= (node["memory_capacity_mb"] or 0)
        assert allocation.get("ngpus", 0) <= (node["total_gpus"] or 0)
        if allocation:
            assert node["assigned_resources"]["ncpus"] == str(allocation["ncpus"])

    running = next(job for job in running_jobs if job["job_name"] == "pytorch-weather-train")
    assert running["requested_resources"]["mem"] == "128gb"
    assert running["allocated_resources"]["mem_mb"] == 128 * 1024
    assert running["actual_resources"]["mem"] == "118gb"
    assert running["allocated_resources"] != running["actual_resources"]
    assert next(job for job in jobs if job["job_name"] == "mpi-checkpoint-restart")["state"] == "failed"
    offline_node = next(node for node in nodes if node["state"] == "down")
    assert offline_node["available_cpus"] is None
    assert offline_node["available_memory_mb"] is None


def test_text_job_fallback_parses_resource_attributes():
    output = """Job Id: 20.server
    Job_Name = text-job
    Job_Owner = user@host
    queue = batch
    job_state = Q
    Resource_List.ncpus = 12
    Resource_List.mem = 8gb
"""

    [job] = parse_jobs_text(output)

    assert job["state"] == "queued"
    assert job["requested_resources"] == {"ncpus": "12", "mem": "8gb"}


def test_node_queue_and_reservation_parsers_support_pbs_text_output():
    [node] = parse_nodes_text("""node01
     state = free
     resources_available.ncpus = 32
     resources_available.mem = 128gb
     resources_assigned.ncpus = 8
     resources_assigned.mem = 16gb
""")
    [queue] = parse_queues_table("Queue Max Tot Ena Str\nworkq -- 3 yes yes\n")
    details = parse_qmgr_queues("create queue workq\nset queue workq max_run = 8\nset queue workq started = True\n")
    [reservation] = parse_reservations("""Resv ID: R100.server
    reserve_start = 2025-04-01T10:00:00Z
    reserve_end = 2025-04-01T12:00:00Z
    reserve_state = CONFIRMED
""")

    assert node["total_cpus"] == 32
    assert node["available_cpus"] == 24
    assert node["memory_capacity_mb"] == 128 * 1024
    assert node["available_memory_mb"] == 112 * 1024
    assert queue["job_count"] == 3 and queue["enabled"] and queue["started"]
    assert details["workq"]["max_run"] == "8"
    assert reservation["reservation_id"] == "R100.server"
    assert reservation["state"] == "CONFIRMED"


def test_memory_parser_handles_unit_variants():
    assert parse_memory_mb("1gb") == 1024
    assert parse_memory_mb("1024kb") == 1
    assert parse_memory_mb("invalid") == 0


def test_json_parser_handles_epoch_and_array_job_ids():
    payload = {
        "Jobs": {
            "44[].server": {
                "Job_Name": "array-job",
                "Job_Owner": "ada@example.org",
                "queue": "workq",
                "job_state": "R",
                "qtime": 1735689600,
                "stime": 1735690200,
            },
        },
    }

    [job] = parse_jobs_json(json.dumps(payload))

    assert job["job_id"] == "44[].server"
    assert job["waiting_duration"] == 600


def test_exec_vnode_preserves_chunked_cpu_gpu_mpi_and_memory_allocation():
    payload = {
        "Jobs": {
            "43.server": {
                "Job_Name": "mpi-gpu",
                "Job_Owner": "ada@example.org",
                "queue": "gpu",
                "job_state": "R",
                "qtime": "2025-03-01T10:00:00Z",
                "stime": "2025-03-01T10:15:00Z",
                "Resource_List": {"ncpus": 8, "mpiprocs": 4, "ngpus": 2, "mem": "16gb"},
                "exec_vnode": "(node01:ncpus=4:mpiprocs=2:ngpus=1:mem=8gb)+(node02:ncpus=4:mpiprocs=2:ngpus=1:mem=8gb)",
            },
        },
    }

    [job] = parse_jobs_json(json.dumps(payload))

    assert job["allocated_resources"]["ncpus"] == 8
    assert job["allocated_resources"]["mpiprocs"] == 4
    assert job["allocated_resources"]["ngpus"] == 2
    assert job["allocated_resources"]["mem_mb"] == 16384
    assert job["allocated_resources"]["exec_vnodes"] == ["node01", "node02"]


@pytest.mark.parametrize(
    ("pbs_state", "normalized"),
    [
        ("Q", "queued"),
        ("R", "running"),
        ("H", "held"),
        ("S", "suspended"),
        ("B", "array"),
        ("F", "completed"),
    ],
)
def test_job_parser_normalizes_pbs_job_states(pbs_state, normalized):
    [job] = parse_jobs_json(json.dumps({
        "Jobs": {"44.server": {"job_state": pbs_state, "Job_Name": "state-test"}},
    }))
    assert job["state"] == normalized


def test_command_runner_uses_fixed_args_and_captures_output(monkeypatch):
    seen = {}
    monkeypatch.setattr("app.pbs.commands.shutil.which", lambda _: "/usr/bin/qstat")

    def fake_run(command, **kwargs):
        seen["command"] = command
        seen["kwargs"] = kwargs
        return SimpleNamespace(returncode=0, stdout="pbs output", stderr="")

    monkeypatch.setattr("app.pbs.commands.subprocess.run", fake_run)
    result = PBSCommandRunner(timeout=3).run("jobs_json")

    assert result.stdout == "pbs output"
    assert result.command == ("/usr/bin/qstat", "-f", "-F", "json")
    assert seen["kwargs"]["timeout"] == 3
    assert seen["kwargs"].get("shell", False) is False
    assert "jobs_json" in COMMANDS


def test_command_runner_reports_missing_client_timeout_and_nonzero(monkeypatch):
    runner = PBSCommandRunner(timeout=0.01)
    monkeypatch.setattr("app.pbs.commands.shutil.which", lambda _: None)
    with pytest.raises(PBSCommandError, match="not installed"):
        runner.run("jobs_json")

    monkeypatch.setattr("app.pbs.commands.shutil.which", lambda _: "/usr/bin/qstat")
    def timed_out(*_, **__):
        raise __import__("subprocess").TimeoutExpired("qstat", 0.01)
    monkeypatch.setattr("app.pbs.commands.subprocess.run", timed_out)
    with pytest.raises(PBSCommandError, match="timed out"):
        runner.run("jobs_json")

    monkeypatch.setattr(
        "app.pbs.commands.subprocess.run",
        lambda *_, **__: SimpleNamespace(returncode=1, stdout="", stderr="permission denied password=hunter2"),
    )
    with pytest.raises(PBSCommandError, match="permission denied") as error:
        runner.run("jobs_json")
    assert "hunter2" not in str(error.value)
    monkeypatch.setattr(
        "app.pbs.commands.subprocess.run",
        lambda *_, **__: SimpleNamespace(returncode=1, stdout="", stderr="Authorization: Bearer abc123.token"),
    )
    with pytest.raises(PBSCommandError) as error:
        runner.run("jobs_json")
    assert "abc123.token" not in str(error.value)


def test_command_runner_rejects_unknown_operation():
    with pytest.raises(ValueError, match="Unsupported"):
        PBSCommandRunner().run("arbitrary")
