# QueueLens

QueueLens is an OpenPBS workload observability and scheduling diagnostics application. It has a FastAPI/SQLite backend, a React dashboard, a read-only OpenPBS command adapter, and an explicitly labelled demonstration mode.

## Quick start

Requirements: Python 3.10+ and Node.js 20+.

```bash
# Terminal 1: API (starts in DEMO mode and creates backend/queuelens.db)
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload

# Terminal 2: dashboard
cd frontend
npm install
npm run dev
```

Open http://localhost:5173. Vite proxies `/api` requests to the backend at http://localhost:8000; interactive API docs are at http://localhost:8000/docs.

## Data sources

DEMO mode is the safe default and uses deterministic records labelled `DEMO_FIXTURE` or `DEMO_SIMULATED`; these are synthetic and are never presented as cluster observations. PBS-shaped fixtures live in `backend/tests/fixtures/openpbs/` and are explicitly not captured cluster output. Set `QUEUELENS_MODE=LIVE_OPENPBS` to enable the real adapter. The API reports a live connection only after a successful collection. Missing PBS commands produce a visible connection error; they do not silently fall back to synthetic data. `POST /api/collector/refresh` advances the deterministic simulator in DEMO mode and collects on demand in live mode.

Each record and aggregate response exposes its source classification: `LIVE_OPENPBS`, `DEMO_FIXTURE`, or `DEMO_SIMULATED`. In DEMO mode the API can return both demo classifications; individual rows retain their own source labels. Existing SQLite databases are migrated at startup from the prior `DEMO` label to `DEMO_FIXTURE`, and added resource columns are initialized without inventing allocation or actual-usage values.

See [PBS_INTEGRATION.md](./PBS_INTEGRATION.md) before connecting to a cluster. Collection invokes only fixed, read-only PBS commands and does not change cluster configuration.

## Documentation

- [Architecture](./ARCHITECTURE.md)
- [PBS integration and configuration](./PBS_INTEGRATION.md)
- [REST API](./API_DOCUMENTATION.md)
- [Testing](./TESTING.md)
- [Development](./DEVELOPMENT.md)

## Current validation

The test suite uses mocked PBS command output. No PBS client or reachable OpenPBS cluster was present in the implementation environment, so live-cluster integration has not been verified.
