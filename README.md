# ClaimRelay

ClaimRelay is an event-driven claims and refunds platform built with FastAPI, PostgreSQL, and RabbitMQ. A support agent submits and approves a claim in Indian rupees. Workers reserve the refund amount, process the refund, and record the final outcome. If the provider declines, the reserved funds return to the budget before the claim is marked `failed`.

The default setup simulates refunds and records notifications in PostgreSQL. Optional integrations support Stripe sandbox refunds and email delivery through Resend.

## Quick start

Run the following commands in PowerShell from the repository root. Start Docker Desktop in Linux container mode with Docker Compose available. The setup command uses Python 3 to generate a private `.env` on the first run. You can also create this file from the [configuration template](.env.example) and fill in the required settings.

```powershell
if (!(Test-Path .env)) { python scripts/host_env.py }
docker compose config --quiet
docker compose build claims
docker compose up --no-build -d --wait --wait-timeout 300
docker compose ps --all
```

Compose starts the four services, PostgreSQL, RabbitMQ, and Jaeger. Each migration container exits with code 0 after upgrading its database. A new database starts with **₹10,000.00** available for refunds. Keep the same `.env` when restarting an existing installation.

## Submit and approve a claim

Use the interactive API to submit a claim, approve it, and check its outcome. [Claims Swagger](http://localhost:8001/docs)

1. Call `POST /claims` with `{"amount_rupees":"12.50"}`. A successful submission returns `201 Created` and a claim ID. Amounts must be positive and have at most two decimal places. A decimal string preserves the exact value.
2. Use the returned ID in `POST /claims/{claim_id}/approve`. A first approval returns `202 Accepted` with state `budget_pending`. At this point the approval and its outgoing reservation command are committed to PostgreSQL.
3. Poll `GET /claims/{claim_id}` until the state is `refunded` or `failed`. A failed claim includes a `failure_reason`. Use the same ID to look up the refund and notification in their respective APIs.

## Services

| Service | Responsibility | Local API |
| --- | --- | --- |
| Claims | Owns the claim and coordinates each workflow transition. | [Claims Swagger](http://localhost:8001/docs) |
| Refund Budget | Reserves funds, consumes successful reservations, and releases declined ones. | [Budget Swagger](http://localhost:8003/docs) |
| Refunds | Processes refund requests and reconciles pending Stripe sandbox refunds. | [Refunds Swagger](http://localhost:8002/docs) |
| Notifications | Records terminal outcomes and tracks optional email delivery. | [Notifications Swagger](http://localhost:8004/docs) |

Each service owns a separate database on the same PostgreSQL instance. An outgoing command is saved alongside the state change in a transactional outbox. The publisher can resume after an interruption, and the receiving service records the event ID to handle duplicate delivery. The architecture notes describe the state transitions, budget locking, and design references. [Architecture notes](SKILL.md)

## Testing

With the stack running, execute the integration suite inside Docker.

```powershell
docker compose --profile checks run --rm --no-deps tests
```

Tests use isolated PostgreSQL schemas and RabbitMQ queues. They cover concurrent reservations, duplicate delivery, recovery after a publisher or consumer interruption, and compensation after a declined refund. Provider tests use controlled HTTP responses. The CI workflow also builds the image and exercises the running services and hosted gateway. [Docker integration workflow](.github/workflows/compose.yml)

To exercise the running application directly, use the demo script. Each invocation creates a claim and waits for its terminal notification.

```powershell
powershell -NoProfile -ExecutionPolicy RemoteSigned -File scripts/demo.ps1 success
```

| Script argument | Expected result |
| --- | --- |
| `success` | A ₹12.50 claim becomes `refunded`. The available budget decreases by ₹12.50. |
| `decline` | The simulated provider declines a ₹12.50 refund. The claim becomes `failed` after Budget restores the reservation. |
| `insufficient` | A ₹10,000.01 claim exceeds the initial allowance. It becomes `failed` before a refund is requested. |

## Inspection and recovery

- **Budget and refunds.** Read `GET /budget` for the available balance, `GET /refunds/{claim_id}` for the refund outcome, and `GET /notifications/{claim_id}` for recorded notifications. Use the corresponding service in the table above.
- **Message delivery.** Open **Queues and Streams** to inspect queue depth and delivery rates. A healthy consumer can acknowledge a message before it appears in the dashboard. [RabbitMQ Management](http://localhost:15672)
- **Request tracing.** Open the trace ID printed by the demo script or returned in the first approval’s `X-Trace-ID` header to follow the request across services. Jaeger stores local traces in memory. [Jaeger](http://localhost:16686)
- **Failed messages.** Each receiving service archives deliveries that exhaust their retries. Use its protected `GET /admin/failures` endpoint to inspect failures and `POST /admin/failures/{id}/replay` to replay a message after resolving the cause.
- **Startup issues.** Run `docker compose ps --all` to identify the affected service, then inspect its logs with a command such as `docker compose logs claims-migrate claims-worker`.

To stop the stack, run `docker compose down`. PostgreSQL and RabbitMQ retain their data in named volumes.

## Native development on Windows

To debug the Python services on the host, start PostgreSQL, RabbitMQ, and Jaeger with Compose. If the full Compose stack is running, stop it first so the API ports are available. Use 64-bit Python 3.13 and the same private environment file as in the quick start.

```powershell
docker compose up -d --wait postgres rabbitmq jaeger
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m relay.local
```

Keep the launcher open. In a second PowerShell window, run `.\.venv\Scripts\python.exe -m pytest -q`. When finished, run `.\.venv\Scripts\python.exe -m relay.local --stop`, then `docker compose down`.

## Deployment

The hosted Compose configuration exposes a reviewer-facing HTTPS gateway and keeps the database, broker, and direct service ports private. The deployment guide covers single-VM setup, upgrades, and optional Stripe and Resend configuration. [Deployment guide](infra/HOSTING.md)
