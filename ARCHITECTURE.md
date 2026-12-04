# QueueLens architecture

QueueLens separates collection, persistence, analysis, and presentation. The frontend calls only the FastAPI REST API; PBS commands are isolated in the backend adapter.

```mermaid
flowchart LR
  Browser[React + TypeScript dashboard] -->|HTTP / JSON| API[FastAPI routes]
  API --> Services[Collectors / analytics / diagnostics / log parser]
  Services --> DB[(SQLite history)]
  Services --> Adapter[Allowlisted PBS command adapter]
  Adapter -->|read-only PBS client commands| Server[PBS Server / pbs_comm]
  Server --> Scheduler[Scheduler]
  Server --> Mom[Execution MoM daemons]
  API -->|DEMO_FIXTURE + DEMO_SIMULATED| Simulator[Demonstration data simulator]
```

## OpenPBS components

- **PBS Server** stores jobs, queues, reservations, and server/queue attributes; it accepts client requests and coordinates job lifecycle state.
- **Scheduler** evaluates queued work against policy and reported resources, then communicates scheduling actions to the server. QueueLens does not reimplement or claim to know its private decision process.
- **MoM** (Mother Superior / execution daemon) launches and monitors jobs on execution hosts and reports node/job status.
- **pbs_comm** provides communication routing between PBS components in deployments that use it.
- **PBS clients** (`qstat`, `pbsnodes`, `qmgr`, `pbs_rstat`) are the read-only interface used by QueueLens.

Typical job lifecycle: submission creates a queued job; the scheduler may start it when eligible resources and policy permit; MoMs execute it; PBS records terminal state and exit information. Hold, rerun, delete, and reservation states can alter that path.

```mermaid
sequenceDiagram
  participant UI as Dashboard
  participant API as FastAPI
  participant C as PBS collector
  participant PBS as PBS Server
  participant DB as SQLite
  UI->>API: POST /api/collector/refresh
  API->>C: collect fixed operations
  C->>PBS: qstat / pbsnodes / qmgr
  PBS-->>C: JSON or documented text output
  C->>DB: source-labelled upsert + timestamped snapshot
  API-->>UI: collection result and source
  UI->>API: GET analytics / diagnostics
  API->>DB: query active source only
```

## Data flow and source isolation

`QUEUELENS_MODE` selects `DEMO` or `LIVE_OPENPBS`. Stored records carry one of three provenance labels: `LIVE_OPENPBS`, `DEMO_FIXTURE`, or `DEMO_SIMULATED`. Live mode queries only live records; DEMO mode queries the two labelled synthetic sources, and rows and aggregate responses expose their provenance. The two demo labels are never rewritten as live data. Snapshots are append-only historical observations. Live rows are replaced on a successful collection while their snapshots preserve prior observations. Startup updates older SQLite schemas with the added nullable/resource fields and reclassifies the prior `DEMO` label as `DEMO_FIXTURE`.

The backend creates SQLite tables at startup. DEMO mode parses deterministic PBS-shaped synthetic command-output fixtures in `backend/tests/fixtures/openpbs/` for jobs, nodes, queues, server attributes, reservations, and log examples. Those fixtures follow documented PBS conventions but were not captured from a cluster. Each demo refresh advances at most one eligible queued job, updates the affected resource inventory, records simulator provenance, and adds a snapshot. It never silently switches to demo when a live collection fails.

## Diagnostics and analytics

Diagnostics are transparent rules over collected attributes and explicitly report condition, evidence, possible explanation, and investigation steps. They describe correlation and resource fit only; they do not claim a definitive scheduler reason. Analytics use observed submit/start/end times, node capacities, and collected snapshots. The wait-time estimate is an observed queue mean, falling back to an observed cluster mean when a queue has no sample; it is not machine learning or a guarantee.

## Limits

PBS output fields differ across OpenPBS/PBS Professional versions and local resource definitions. The adapter handles documented JSON output and selected text fallbacks, but must be checked against the target installation. Collection is on-demand in this initial version. SQLite and the synchronous client adapter suit local/single-operator development rather than high-volume multi-user deployment. See [PBS_INTEGRATION.md](./PBS_INTEGRATION.md) for operational constraints.
