# OpenPBS integration

QueueLens supports two explicit modes. Set `QUEUELENS_MODE=DEMO` (default) for labelled synthetic data, or `QUEUELENS_MODE=LIVE_OPENPBS` for real collection. Live mode never substitutes demo records: absent clients, command failures, and unreachable servers are exposed as connection errors.

DEMO records use the separate `DEMO_FIXTURE` and `DEMO_SIMULATED` labels. The deterministic files under `backend/tests/fixtures/openpbs/` are synthetic examples shaped to documented PBS command conventions, not output captured from a real cluster. Live records are labelled `LIVE_OPENPBS`; the UI and API retain these per-record distinctions.

## Connection setup

Install the OpenPBS client package appropriate for the cluster and ensure the service account can reach the configured PBS server using the site's normal PBS client configuration (commonly `PBS_CONF_FILE` and the site-managed server configuration). QueueLens does not accept or store PBS passwords. Do not copy production credentials into frontend settings.

```bash
export QUEUELENS_MODE=LIVE_OPENPBS
export QUEUELENS_CLUSTER_ID=research-pbs
export QUEUELENS_COMMAND_TIMEOUT=10
# Optional: comma-separated paths to authorized log copies
export QUEUELENS_LOG_FILES=/data/authorized-copies/server_logs,/data/authorized-copies/sched_logs
```

Restart the backend, inspect `GET /api/health`, then use **Verify connection & collect** or `POST /api/collector/refresh`. A live connection is reported as `connected` only after a complete required data collection succeeds. Client binary presence by itself is `not_verified`; missing clients are `unavailable`.

## Fixed commands and output formats

The adapter accepts operation names internally, never frontend-supplied commands. It resolves each executable on `PATH`, passes an argument array to `subprocess.run` (no shell), applies a timeout, captures exit status/stdout/stderr, and reports errors without exposing credentials.

| Data | Invocation | Parsing |
|---|---|---|
| Jobs | `qstat -f -F json` | JSON `Jobs` object; on unsupported JSON/format, `qstat -f` stanza parser |
| Queue summary | `qstat -Q` | PBS queue table |
| Queue configuration | `qmgr -c "list queue"` | Read-only queue attribute text |
| Server configuration | `qstat -Bf` | Read-only server attribute text |
| Nodes | `pbsnodes -a` | Node blocks and resource attributes |
| Reservations | `pbs_rstat -f` | Reservation text when command/feature is present |

`qstat -Q`, `qmgr`, node text, and reservation output can vary by version and site configuration. Reservation, queue-detail, and server-detail failures are surfaced as collection warnings where possible; missing required job/node/queue-summary data fails the collection. JSON is used for jobs where supported; text fallback parses only known PBS records and does not execute parsed content.

### Version verification checklist

There is no PBS installation in the QueueLens development environment. Before enabling production collection, on a non-production test account and representative cluster version:

1. Record `qstat --version` (or the site's supported version command).
2. Run each tabled query manually and compare fields against representative jobs, nodes, and queues.
3. Confirm whether that version accepts `qstat -f -F json` and inspect its exact JSON shape; verify text fallback if JSON is unsupported.
4. Confirm `pbs_rstat -f` exists and the account is authorized; reservations are optional.
5. Test timeout, unavailable-server, and permission-denied behavior without modifying cluster configuration.
6. Run the mocked test suite, then an operator-authorized read-only integration check.

Do not treat this compatibility checklist as a claim that a real cluster has been tested.

## Security and operations

- Read-only requests only; no `qmgr` mutations, job control, privileged commands, or writes to cluster configuration.
- Command allowlist is fixed in `backend/app/pbs/commands.py`. The API contains no arbitrary-command route.
- Place QueueLens behind appropriate network controls before exposing it beyond localhost.
- For logs, configure paths only to authorized copies. The parser opens files read-only and iterates line by line; it never edits source logs. Access control to these files remains the operator's responsibility.
- Ingested log lines are deduplicated using a hash of the source path, line number, and content; the full configured path is not returned by the API.
- The default SQLite database is `backend/queuelens.db`. SQLite is the validated database target for this initial version.
- QueueLens does not expose command stderr credentials by design; do not enable shell tracing or place secrets in PBS environment variables visible to the process.

## Output limitations

Resource names and memory suffixes are site/version-specific. Unknown resources remain visible in raw request/allocation maps, while numeric capacity calculations use recognized CPU and memory fields. Missing values are not interpreted as zero evidence of scheduler failure. QueueLens recommendations are investigative hints, not policy changes.
