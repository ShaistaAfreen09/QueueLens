# REST API

Base URL: `http://localhost:8000`. Interactive OpenAPI is available at `/docs`. Responses expose source provenance using `LIVE_OPENPBS`, `DEMO_FIXTURE`, or `DEMO_SIMULATED`. In live mode only live records are returned; DEMO mode reads synthetic fixture and simulator records, with a source label on every stored record.

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health` | Mode, connection verification, missing client tools, last collection |
| GET | `/api/cluster/status` | Active cluster identifier, latest timestamp, summary metrics |
| GET | `/api/jobs` | Paginated jobs; optional `search`, `state`, `queue` |
| GET | `/api/jobs/{job_id}` | Active-source job detail |
| GET | `/api/nodes` | Paginated node status; optional `state` substring |
| GET | `/api/queues` | Queue state, counts, limits, configured resources |
| GET | `/api/reservations` | Reservation windows and allocation when supported |
| GET | `/api/analytics/overview` | Workload rates, durations, capacity, throughput |
| GET | `/api/analytics/wait-times` | Observed wait averages and heuristic explanation |
| GET | `/api/analytics/resources` | CPU/memory, node health, snapshot trends |
| GET | `/api/diagnostics` | Explainable scheduling signals and evidence |
| GET | `/api/alerts` | Stored source-specific alerts |
| GET | `/api/logs` | Parsed log entries; optional `severity`, `search` |
| POST | `/api/collector/refresh` | Advance DEMO data or request live collection |
| GET | `/api/export/jobs` | Active-source jobs as CSV |

## Pagination and filtering

List endpoints return:

```json
{
  "items": [],
  "total": 0,
  "page": 1,
  "page_size": 20,
  "sources": ["DEMO_FIXTURE"]
}
```

`sources` lists the source values represented in the returned page; each `items[]` row also includes its own `source`. Analytics and diagnostic responses include a `sources` list describing the records used. `page` starts at 1; `page_size` is bounded (up to 100 for jobs/logs and 200 for smaller inventories). Invalid pagination receives HTTP 422. Job search matches job ID, name, or owner. Job resources are separated into `requested_resources` (PBS `Resource_List`), `allocated_resources` (reported execution-vnode allocation when available), and `actual_resources` (PBS `resources_used`). Job waiting-time analytics include a per-queued-job baseline using that queue's observed mean, falling back to the cluster observed mean; it is descriptive, not a scheduler forecast. The API returns HTTP 404 for a job absent from the active source.

## Health and collection

DEMO mode returns `status: demo`; seeded command-shaped synthetic records are `DEMO_FIXTURE`, and records advanced by the simulator are `DEMO_SIMULATED`. Fixtures are documented as constructed examples, not captured cluster output. Live statuses are `unavailable` (required PBS binaries missing), `not_verified` (binaries exist but no successful collection yet), and `connected` (collection verified). Failed collection returns HTTP 503 with a diagnostic detail and does not claim success. Optional reservation/configuration/log issues are warnings when collection can continue.

Example:

```bash
curl http://localhost:8000/api/jobs?page=1\&page_size=10\&state=queued
curl -X POST http://localhost:8000/api/collector/refresh
```

The API is intended for a trusted local development environment; configure a reverse proxy/authentication layer before shared deployment.
