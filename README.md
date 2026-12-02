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

DEMO mode is the safe default and uses synthetic records labelled `DEMO`; it never presents them as cluster data. Set `QUEUELENS_MODE=LIVE_OPENPBS` to enable the real adapter. The API reports a live connection only after a successful collection. Missing PBS commands produce a visible connection error; they do not silently fall back to simulated data. `POST /api/collector/refresh` collects data on demand.

See [PBS_INTEGRATION.md](./PBS_INTEGRATION.md) before connecting to a cluster. Collection invokes only fixed, read-only PBS commands and does not change cluster configuration.

## Documentation

- [Architecture](./ARCHITECTURE.md)
- [PBS integration and configuration](./PBS_INTEGRATION.md)
- [REST API](./API_DOCUMENTATION.md)
- [Testing](./TESTING.md)
- [Development](./DEVELOPMENT.md)

## Current validation

The test suite uses mocked PBS command output. No PBS client or reachable OpenPBS cluster was present in the implementation environment, so live-cluster integration has not been verified.
