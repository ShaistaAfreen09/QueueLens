# Development

## Requirements

- Python 3.10+ (FastAPI/Pydantic/SQLAlchemy backend)
- Node.js 20+ (React, TypeScript, Vite)
- Optional: a supported OpenPBS client installation for live collection

## Run locally

In the repository root:

```bash
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

In a second terminal:

```bash
cd frontend
npm install
npm run dev
```

Open the Vite URL (normally `http://localhost:5173`). The API is at `http://localhost:8000`; OpenAPI docs are at `/docs`. The default mode is DEMO, and SQLite is created at `backend/queuelens.db`.

## Configuration

| Variable | Default | Description |
|---|---|---|
| `QUEUELENS_MODE` | `DEMO` | Exactly `DEMO` or `LIVE_OPENPBS` |
| `QUEUELENS_DATABASE_URL` | Backend SQLite file | SQLite database URL (other database backends are not validated) |
| `QUEUELENS_COMMAND_TIMEOUT` | `10` | Per-command timeout in seconds |
| `QUEUELENS_CLUSTER_ID` | `configured-cluster` | Fallback live cluster identifier |
| `QUEUELENS_LOG_FILES` | unset | Comma-separated authorized log-copy paths |
| `VITE_API_BASE_URL` | Same-origin (`/api`) | Set an API origin only when not using the Vite proxy/reverse proxy |

Vite proxies `/api` to the backend on `127.0.0.1:8000`, which also works with forwarded Codespaces ports. For a separately hosted frontend, set `VITE_API_BASE_URL` to the backend origin and configure CORS accordingly. Production deployments should reverse-proxy the frontend and API on one origin or set that variable at build time. The UI shows the active source and verified connection status. Changing `QUEUELENS_MODE` requires a backend restart.

## Quality checks

Run backend tests and frontend production compilation/build as shown in [TESTING.md](./TESTING.md). Do not use production PBS credentials or run mutations as part of tests. See [ARCHITECTURE.md](./ARCHITECTURE.md) for service boundaries.
