# Testing

Backend tests are deterministic and mock PBS command responses. No actual PBS cluster is required:

```bash
cd backend
python -m pip install -r requirements.txt
pytest -q
```

Covered behaviors include fixed command allowlisting, missing executable/timeout/nonzero errors, JSON and text output parsing, PBS-shaped synthetic fixtures, job/node resource reconciliation, source-isolated database persistence and migration, analytics, rule-based diagnostics, log parsing, API validation/pagination/export, and DEMO refresh. Fixtures are deterministic synthetic examples and are not captured cluster output.

Frontend production build:

```bash
cd frontend
npm install
npm run build
```

## Live cluster checks

The mocked suite is not a real-cluster integration test. Live validation is intentionally not claimed unless an authorized OpenPBS environment is available. Follow the [PBS integration verification checklist](./PBS_INTEGRATION.md#version-verification-checklist) with the target version and a read-only account. Keep any recorded output sanitized and use it to add deterministic parser fixtures.
