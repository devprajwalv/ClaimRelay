# ClaimRelay

ClaimRelay tracks a support claim from approval to a simulated INR refund. An approval returns HTTP 202 after one PostgreSQL transaction. Workers reserve budget, run the simulated refund, settle the reservation and record the outcome. The claim lookup shows the last committed step and any terminal failure reason.

## Architecture

```mermaid
sequenceDiagram
    actor Agent
    participant C as Claims
    participant B as Refund Budget
    participant R as Refunds
    participant N as Notifications
    Agent->>C: Submit and approve
    C-->>Agent: 202, current state
    C--)B: Reserve
    B--)C: Decision
    alt Insufficient funds
        C--)N: Failed
    else Funds held
        C--)R: Request refund
        R--)C: Simulated outcome
        alt Success
            C--)B: Consume reservation
            B--)C: Consumed
            C--)N: Refunded
        else Provider decline
            C--)B: Release reservation
            B--)C: Released
            C--)N: Failed
        end
    end
```

Every asynchronous arrow uses a transactional outbox, a durable RabbitMQ queue and a consumer inbox. PostgreSQL hosts four databases with distinct owners. Each application process receives its own database credentials in Compose.

| Service | Owns | Local API |
|---|---|---|
| Claims | Claim amount, saga state, failure reason, allowed transitions | [Swagger on 8001](http://127.0.0.1:8001/docs) |
| Refunds | One simulated provider record per claim | [Swagger on 8002](http://127.0.0.1:8002/docs) |
| Refund Budget | Available INR and one reservation per claim | [Swagger on 8003](http://127.0.0.1:8003/docs) |
| Notifications | Timestamped terminal notice per claim and outcome | [Swagger on 8004](http://127.0.0.1:8004/docs) |

## Start the full stack

From the checkout root, use Windows PowerShell and Docker Desktop with Linux containers and Compose v2. A first build downloads images and Python wheels. All published ports bind to localhost. Copy the example once and choose local passwords and an admin token in the ignored file.

```powershell
Copy-Item .env.example .env
docker compose config --quiet
docker compose up --build -d --wait
docker compose ps --all
8001..8004 | ForEach-Object { Invoke-RestMethod "http://127.0.0.1:$_/health" }
```

PostgreSQL runs [init.sql](infra/init.sql) on its first volume initialization. Each one-shot migration process then upgrades its own database to the Alembic head. A successful migration container exits with code 0. APIs and workers depend on their migration. The seed is **1,000,000 paise (₹10,000)**. RabbitMQ and PostgreSQL retain data in named volumes. Jaeger stores recent traces in memory. [RabbitMQ management](http://127.0.0.1:15672) · [Jaeger](http://127.0.0.1:16686)

```powershell
docker compose --profile checks run --rm tests
docker compose down
```

## Windows Python services

Use 64-bit Python 3.13. Start only the infrastructure in Compose when running the applications on the host. The native launcher applies all four migrations, then runs four APIs, four consumers and three publishers in separate processes. Keep its terminal open.

```powershell
# First setup in a fresh checkout
Copy-Item .env.example .env
docker compose up -d --wait postgres rabbitmq jaeger
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m relay.local
```

In a second PowerShell window, from the same checkout:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m relay.local --stop
docker compose down
```

For individually run processes, use `python -m relay.migrate claims`, `python -m uvicorn relay.claims.api:app --factory --port 8001`, `python -m relay.worker claims`, and `python -m relay.outbox claims` with the virtual environment's interpreter. Substitute the service name and port from the table. Notifications needs an API and a consumer only.

An existing native PostgreSQL 17 instance, RabbitMQ 4.1 broker and Jaeger 2.2 collector can also supply the infrastructure. Use an empty PostgreSQL instance for initial setup, set the four service password environment variables from your local environment file in the psql process, and run `psql -U postgres -d postgres -v ON_ERROR_STOP=1 -f infra/init.sql`. Set up a broker user with configure, write and read permissions on the default vhost. For a native Jaeger, set `$env:JAEGER_LISTEN_HOST='127.0.0.1'` and launch `jaeger --config=infra/jaeger.yaml`. With the ports and credentials in `.env` matching those services, the Python startup and shutdown commands above run independently of Docker.

### Configuration

| Variable | Use |
|---|---|
| `POSTGRES_PASSWORD` | Initial database administrator password, used only by infrastructure |
| `CLAIMS_DB_PASSWORD`, `REFUNDS_DB_PASSWORD`, `BUDGET_DB_PASSWORD`, `NOTIFICATIONS_DB_PASSWORD` | Initial login passwords and application connections for the four service databases |
| `RABBITMQ_DEFAULT_USER`, `RABBITMQ_DEFAULT_PASS` | Initial broker login and AMQP clients |
| `ADMIN_TOKEN` | Local recovery API key, passed in the `X-Admin-Token` header |
| `POSTGRES_PORT`, `AMQP_PORT`, `RABBITMQ_UI_PORT` | Host ports, default 55432, 5672 and 15672 |
| `PG_HOST`, `AMQP_HOST` | Optional host overrides for native processes, default loopback |
| `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT` | Native OTLP/HTTP endpoint including `/v1/traces`. Compose supplies its internal Jaeger address. |

Local example values are in [.env.example](.env.example). PostgreSQL and RabbitMQ initialize credentials on first startup. When reusing volumes, use their existing passwords. If a service fails to start, inspect `docker compose logs postgres claims-migrate rabbitmq claims-worker`.

## Demo

Each command creates a new synthetic claim and waits up to 45 seconds for its notification. The success run spends 1,250 paise. The decline run restores its reservation. The insufficient run asks for one paise more than the initial budget. The output includes the claim ID, trace ID and remaining balance.

```powershell
powershell -NoProfile -ExecutionPolicy RemoteSigned -File scripts/demo.ps1 success
powershell -NoProfile -ExecutionPolicy RemoteSigned -File scripts/demo.ps1 decline
powershell -NoProfile -ExecutionPolicy RemoteSigned -File scripts/demo.ps1 insufficient
```

To drive Swagger yourself, submit `{"amount_paise":1250,"simulate_decline":false}` using `POST /claims`. Copy the returned UUID into `POST /claims/{claim_id}/approve`, then use `GET /claims/{claim_id}`. Set `simulate_decline` to true for a provider failure. Refunds exposes `GET /refunds/{claim_id}`, Notifications exposes `GET /notifications/{claim_id}`, and Budget exposes `GET /budget`.

Search Jaeger using the approval's `X-Trace-ID` header. For a success claim, check the full path with `.\.venv\Scripts\python.exe scripts/verify_trace.py <trace-id> <claim-id>`. Add `--compensation` for a provider decline. Each application event log includes service, claim, event, correlation and trace IDs.

## Recovery demos

**Pause the publisher.** On the Compose stack, stop just the Claims publisher, submit and approve, inspect its pending row, then restart it. The other processes can stay up throughout.

```powershell
docker compose stop claims-publisher
$c = Invoke-RestMethod -Method Post http://127.0.0.1:8001/claims -ContentType application/json -Body '{"amount_paise":1200}'
$url = "http://127.0.0.1:8001/claims/$($c.id)"
Invoke-RestMethod -Method Post "$url/approve"
docker compose exec postgres psql -U postgres -d claims -c "SELECT event_id, published_at FROM outbox WHERE body->>'claim_id'='$($c.id)'"
docker compose start claims-publisher
Invoke-RestMethod $url
```

The first status is `budget_pending`. Publication fills `published_at`. Repeat the lookup until the claim becomes `refunded`. For the native equivalent, start `relay.local --omit-claims-publisher`, approve, then start `.\.venv\Scripts\python.exe -m relay.outbox claims` in another terminal.

**Retry, inspect and replay.** Each receiver retries a transient failure after 250 ms and 500 ms. After the third failed attempt, it publishes the original bytes and diagnostics to its own durable `<service>.dead` queue. Invalid envelopes go there immediately. A second consumer archives the message in that service's database before acknowledging it. The database retains the failure after the broker queue drains.

Open the receiving service's Swagger UI, click **Authorize**, and enter the local admin token. Use `GET /admin/failures` to list the latest 100 failures, `GET /admin/failures/{id}` to inspect the original envelope and replay history, and `POST /admin/failures/{id}/replay` after recovery. Replay preserves the bytes and IDs. An interrupted replay can remain pending or unconfirmed and can be retried.

The following demos introduce faults in disposable database schemas and queues. The first forces a PostgreSQL rejection, recovers on retry, exhausts a second case, and replays after recovery. The second forces duplicate publication and closes the consumer connection after commit and before acknowledgement.

```powershell
.\.venv\Scripts\python.exe -m pytest -v tests/test_recovery.py tests/test_crash_windows.py
.\.venv\Scripts\python.exe -m pytest -v tests/test_outbox.py tests/test_budget.py tests/test_workflow.py
```

## Verification on Windows

A fresh local checkout reached all four healthy APIs and Swagger pages in **72.18 seconds**, including Python environment creation, dependency installation and migrations. The timer started with PostgreSQL, RabbitMQ and Jaeger already available. A separate empty PostgreSQL cluster and RabbitMQ node served this run. All **24 tests passed**. Both a live success and a simulated decline produced an 18-span Jaeger trace across eight application processes. Every service role could access its own database, and all twelve sibling database connection attempts were refused.

Compose v2.39.4 validated the configuration. The verification machine had no Docker engine. Image build, container startup, containerized tests and Compose shutdown still require a Docker-enabled host.

## Delivery guarantees and limits

Approval takes a row lock. Each transition checks the persisted state before emitting another command. Consumers commit the inbox marker, business update and next outbox event together. Publishers lock a pending row and require mandatory routing and a positive broker confirmation before marking it published. If a process exits in either commit gap, the same envelope can be seen again. Financial side effects also have business keys. Only a held reservation can become consumed or released.

This is a local portfolio demo with synthetic INR, a single budget row and simulated provider outcomes. The database sink represents a sent notification. Tests use fresh schemas inside the four service databases and uniquely named queues. The [project notebook](SKILL.md) contains verification evidence, the measured recovery result, interview answers and source credits.
