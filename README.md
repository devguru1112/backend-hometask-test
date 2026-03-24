
# Global Backend Test — Full v3

This repository contains a small FastAPI service (Core API) and an ETL pipeline for data-reliability tasks used for the assignment.

## Summary
- API endpoints: `/login`, `/earn`, `/event`, `/balance`, `/events`, `/stats`, `/track`, `/run-pipeline`, `/af/postback`
- ETL: `scripts/process_data.py` — dedupe purchases, reconciliation, ROAS (7-day avg + anomalies), ARPDAU
- Persistence: SQLite by default (file at `data/app.db`)

## Prerequisites
- Docker & docker-compose (recommended)
- Python 3.11+ (for local runs)

## Quick run (Docker, recommended)
1. Build (only needed after changes to requirements or code):
```bash
docker compose build
```
2. Start the stack:
```bash
docker compose up -d
```
The API listens on http://localhost:8000.

## Run locally (no Docker)
1. Create a virtualenv and install dependencies:
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```
2. Start the app:
```bash
export DATABASE_URL="sqlite:////$(pwd)/data/app.db"
export JWT_SECRET="test_secret"
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

## API usage examples
- Obtain a token (returns JSON {"token":"..."}):
```bash
curl -s -X POST http://localhost:8000/login \
  -H "Content-Type: application/json" \
  -d '{"userId":"u1", "username":"tester"}'
```
- Use the token for protected endpoints (replace $TOKEN):
```bash
curl -X POST http://localhost:8000/earn \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: my-unique-key" \
  -d '{"amount":10.0, "reason":"bonus"}'
```
- Post an event:
```bash
curl -X POST http://localhost:8000/event \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"eventType":"click","payload":{"x":1},"amount":0.0}'
```
- Read balance / events / stats:
```bash
curl -H "Authorization: Bearer $TOKEN" http://localhost:8000/balance
curl -H "Authorization: Bearer $TOKEN" http://localhost:8000/events
curl -H "Authorization: Bearer $TOKEN" http://localhost:8000/stats
```

## ETL / pipeline
- Trigger via HTTP (the endpoint will spawn the process inside the container):
```bash
curl -X POST http://localhost:8000/run-pipeline
```
- Recommended: run deterministically inside the container so you can see logs:
```bash
docker compose exec web python /app/scripts/process_data.py
```
- Inputs (in `data/`): `purchases_raw.csv`, `confirmed_purchases.csv`, `costs_daily.csv`, `sessions.csv`.
- Outputs (in `reports/`): `purchases_curated.csv`, `reconciliation.json`, `roas_report.json`, `roas_anomalies.json`, `arpdau_report.json`, `arpdau_d1.json`.

## Tests
- Run locally:
```bash
pip install -r requirements.txt
pip install pytest pytest-asyncio
pytest -q
```
- Run inside Docker (ephemeral):
```bash
docker compose run --rm test
```
```bash
docker compose run --rm web /bin/sh -c "python -m pip install pytest pytest-asyncio && pytest -q"
```

## Smoke tests
- A smoke script `scripts/smoke_test.py` exercises core endpoints. Use it inside the container:
```bash
docker compose exec web python /app/scripts/smoke_test.py
```

## Postman collection
- `postman_collection.json` contains ready-made requests (login, earn, event, balance, events, stats, run-pipeline, af postback). The AF postback request includes a pre-request script to compute the HMAC header.

## Environment variables
- `DATABASE_URL` — e.g. `sqlite:////app/data/app.db`
- `JWT_SECRET` — secret used for token signing (default in compose: `test_secret`)
- `JWT_TTL_MIN` — token TTL in minutes
- `AF_SECRET` — secret used to verify AppsFlyer-style postbacks

## Troubleshooting
- Stuck container / permission denied when stopping a container:
  - Try restarting the Docker daemon (preferred): `sudo systemctl restart docker` then `docker compose up -d --build`.
  - Or remove the stuck container explicitly: `sudo docker rm -f <container-id>` then `docker compose up -d --build`.
  - As a fallback reboot the host.
- File-permission issues for `data/` or `reports/`: ensure the host directories are writeable by the container process:
```bash
sudo chown -R $(id -u):$(id -g) ./data ./reports
```

## Notes & assumptions
- SQLite is used for simplicity and easier grading. For production use migrate to Postgres or a managed DB.
- Idempotency is implemented for POST `/earn` and `/event` via the `Idempotency-Key` header. AppsFlyer postbacks are verified via HMAC-SHA256 using `AF_SECRET`.

