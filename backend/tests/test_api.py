from dataclasses import replace


def test_demo_api_endpoints_are_source_labelled_and_persistent(api_client):
    health = api_client.get("/api/health").json()
    jobs = api_client.get("/api/jobs?page=1&page_size=5").json()
    overview = api_client.get("/api/analytics/overview").json()
    diagnostics = api_client.get("/api/diagnostics").json()

    assert health["mode"] == "DEMO"
    assert health["status"] == "demo"
    assert health["sources"] == ["DEMO_FIXTURE"]
    assert jobs["sources"] == ["DEMO_FIXTURE"]
    assert jobs["total"] >= 12
    assert all(job["source"] == "DEMO_FIXTURE" for job in jobs["items"])
    assert overview["job_count"] == jobs["total"]
    assert diagnostics["sources"] == ["DEMO_FIXTURE"]
    assert diagnostics["items"]


def test_remaining_monitoring_and_analytics_routes(api_client):
    for path in (
        "/api/cluster/status",
        "/api/nodes",
        "/api/queues",
        "/api/reservations",
        "/api/analytics/wait-times",
        "/api/analytics/resources",
        "/api/alerts",
        "/api/logs",
    ):
        response = api_client.get(path)
        assert response.status_code == 200, path
        if path != "/api/cluster/status":
            assert response.json()["sources"]


def test_api_filters_pagination_detail_export_and_refresh(api_client):
    response = api_client.get("/api/jobs?state=held&page=1&page_size=1")
    assert response.status_code == 200
    assert response.json()["total"] == 1
    assert response.json()["items"][0]["state"] == "held"

    job_id = response.json()["items"][0]["job_id"]
    assert api_client.get(f"/api/jobs/{job_id}").json()["job_id"] == job_id
    assert api_client.get("/api/jobs/missing.server").status_code == 404
    assert api_client.get("/api/jobs?page=0").status_code == 422
    assert "text/csv" in api_client.get("/api/export/jobs").headers["content-type"]
    export = api_client.get("/api/export/jobs").text
    assert '"ncpus"' not in export or "requested_resources" in export
    refreshed = api_client.post("/api/collector/refresh")
    assert refreshed.status_code == 200
    assert refreshed.json()["result"]["source"] == "DEMO_SIMULATED"
    assert set(refreshed.json()["sources"]) == {"DEMO_FIXTURE", "DEMO_SIMULATED"}


def test_live_health_does_not_claim_verified_when_client_tools_missing(api_client, monkeypatch):
    import app.main as main

    monkeypatch.setattr(main, "settings", replace(main.settings, mode="LIVE_OPENPBS"))
    monkeypatch.setattr(main.shutil, "which", lambda _: None)

    health = api_client.get("/api/health").json()

    assert health["status"] == "unavailable"
    assert health["connection"]["missing_clients"]
    refresh = api_client.post("/api/collector/refresh")
    assert refresh.status_code == 503
    assert "not installed" in refresh.json()["detail"]
    jobs = api_client.get("/api/jobs").json()
    assert jobs["sources"] == []
    assert jobs["total"] == 0
    assert health["sources"] == []


def test_log_refresh_deduplicates_authorized_copy_lines(api_client, monkeypatch, tmp_path):
    import app.main as main

    log_path = tmp_path / "server.log"
    log_path.write_text(
        "2025-04-12T10:11:12Z pbs_server: Job 123.server started\n"
        "2025-04-12T10:12:12Z pbs_server: Job 123.server failed\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(main, "settings", replace(main.settings, mode="LIVE_OPENPBS", log_files=(str(log_path),)))
    monkeypatch.setattr(
        main,
        "collect_live",
        lambda _: {"source": "LIVE_OPENPBS", "jobs": 0, "nodes": 0, "queues": 0, "warnings": []},
    )

    first = api_client.post("/api/collector/refresh").json()
    second = api_client.post("/api/collector/refresh").json()
    entries = api_client.get("/api/logs").json()

    assert first["result"]["logs_ingested"] == 2
    assert second["result"]["logs_ingested"] == 0
    assert entries["total"] == 2
