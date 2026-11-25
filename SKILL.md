---
project: ClaimRelay
track: backend
level: advanced
started: 2026-11-25
shipped:
repo: https://github.com/devprajwalv/ClaimRelay
live: local demo
---

# 1. What this project is

ClaimRelay lets a support team follow an approved claim through to a simulated refund. Four Python services coordinate through versioned RabbitMQ messages, with Claims persisting each step of the saga.

# 2. Problem it solves

A support agent needs to know whether a refund finished, why it failed and whether its budget is available again. The local demo is designed to make those questions answerable even if a worker stops between two steps or the broker delivers a request twice.

# 3. Architecture

Each service owns the database shown next to it. The Claims API accepts the approval before workers perform the asynchronous steps.

```mermaid
flowchart LR
    Agent -->|HTTP| Claims
    Claims <-->|commands and replies| RabbitMQ
    RabbitMQ <--> Budget
    RabbitMQ <--> Refunds
    RabbitMQ --> Notifications
    Claims --> C[(Claim and saga)]
    Budget --> B[(Funds and reservations)]
    Refunds --> R[(Simulated refunds)]
    Notifications --> N[(Outcome notices)]
```

- Claims owns approval and status. FastAPI provides validation and an interactive Swagger UI.
- Budget uses a PostgreSQL transaction to serialize competing reservations against a finite balance.
- Refunds owns deterministic simulated provider outcomes. One row per claim makes repeated requests inspectable.
- Notifications stores a timestamped terminal outcome locally so the demo needs no email account.
- RabbitMQ buffers work while services restart. Each service uses its own PostgreSQL login and database. One PostgreSQL process keeps local setup small.

# 4. Key decisions and trade-offs

| Decision | Options I considered | What I chose | Why | What I gave up |
|---|---|---|---|---|
| Local data isolation | Four servers or four databases | Four databases on one server | Service roles can be denied connections to sibling databases | All four share an instance failure domain |
| Delivery | Distributed commit or local transactions with redelivery | Local outbox and inbox | A stopped publisher can resume from PostgreSQL | More writes, queue delay and duplicate deliveries |
| Budget concurrency | Read then write, or guarded SQL update | Subtract only when sufficient funds remain | Concurrent transactions recheck the balance under PostgreSQL's row lock | A single hot row serializes reservations |

# 5. Skills demonstrated

- [x] Transactional outbox with mandatory routing and confirms. [Publisher](relay/outbox.py)
- [x] Inbox deduplication, a single PostgreSQL transaction and post-commit acknowledgement. [Worker](relay/worker.py)
- [x] Conditional reservation updates and budget restoration after decline. [Budget handler](relay/budget/handler.py)
- [x] Concurrent approvals and competing reservations. [Approval test](tests/test_outbox.py) and [budget test](tests/test_budget.py)
- [x] Distributed tracing across eight application processes. Local Jaeger returned 18 spans for claim `941992b4-60fc-4c01-92c4-4d5f1a39afc8`, trace `5010d925b685933424811347ac5368e2`. [Trace verifier](scripts/verify_trace.py)

# 6. Numbers I measured

| Metric | Before | After | How I measured it |
|---|---|---|---|
| Unpublished approval messages | 1 | 0 | `python -m pytest tests/test_outbox.py -q`. Ten simultaneous HTTP approvals for one claim in a fresh PostgreSQL schema. The publisher was offline for approval and then ran against a fresh RabbitMQ queue. |

# 7. Things that broke and how I fixed them

1. Re-delivering a refund request challenged two different uniqueness rules. The same event ID hit the inbox constraint. A new ID for the same claim reached the handler and hit the refund primary key. The integration test observed one refund and one outgoing result for three deliveries. [Duplicate delivery test](tests/test_refunds.py)
2. A simulated provider decline left money held until the release command arrived. A conditional transition from held to released restored the original balance. Sending a second release with a fresh ID left the balance at 1,000,000 paise. [Compensation test](tests/test_workflow.py)

3. Windows launcher processes complicated shutdown. Stopping a wrapper could leave its Python interpreter listening. The native launcher now uses multiprocessing handles and an explicit stop command. I verified a zero exit code and all four API ports closed after shutdown.
4. Reviewing wire validation revealed that producer defaults could fill in a missing event ID on receipt. The receiver now validates envelope completeness before constructing a typed event. Each of the seven missing-field cases raises a validation error. [Contract regression tests](tests/test_contract.py)

# 8. What I would do differently at 100x scale

- If lock wait time on the shared budget dominates latency, allocate capped sub-budgets by tenant and reconcile transfers through a ledger. Enforce the overall allowance during allocation.
- If the oldest pending outbox row exceeds the refund processing target, measure broker confirm latency, publish in bounded batches and add workers. Preserve the claim state guard and per-claim reservation key.
- If inbox and outbox history dominates storage, partition by time and archive completed rows. Define a replay horizon before expiring deduplication keys, and retain the business uniqueness constraints.

# 9. Interview answers I have rehearsed

Draft answers for rehearsal.

**What happens if PostgreSQL commits before RabbitMQ publication?** Approval and its outgoing message share a transaction. The API can return while the publisher is down. On restart the publisher reads pending rows, routes the original event and waits for a broker confirmation before marking it published. A crash after confirmation can publish it twice. The receiving database accepts that event ID once.

**How does Budget release a failed refund, including a duplicate release?** Claims records the decline by entering `release_pending` and saving a release command. Budget changes the reservation from held to released, adds its amount back and saves the confirmation in one transaction. A duplicate ID hits the inbox constraint. A fresh ID for the same release finds no held row. Claims marks the claim failed only after the confirmation arrives.

**What complexity did service boundaries introduce?** A claim can be approved while its money is still held or its provider outcome is unknown. I had to define those intermediate states, give each command an owner, handle redelivery and compensate a failed refund. An operator needs correlation IDs, a trace and a replay history to reconstruct a single request. Separate databases make ownership clear, but a simple status change can take several durable messages.

# 10. Honest limitations

The demo has one budget, a simulated provider, database notifications and an in-memory trace store. The four databases share one PostgreSQL instance. Production identity, independent failure domains, retention policies and payout reconciliation are outside its scope.

On Windows, the clean-checkout native run took 72.18 seconds from copying the example environment through a new virtual environment, pinned dependency installation, four migrations, health checks and Swagger responses. PostgreSQL 17.6, RabbitMQ 4.1.4 and Jaeger 2.2.0 were already running. The PostgreSQL cluster and RabbitMQ node were dedicated to that checkout. The full suite passed 24 tests. Both the success and compensation traces had 18 spans across eight application processes. All twelve attempts by service users to connect to a sibling database were denied.

Compose v2.39.4 validated the configuration. This Windows host lacked a Docker daemon and WSL, so image build, container startup, containerized tests, shutdown and Compose cold-start time remain unverified. The shipped field stays open for that check.

# 11. How to run it

From the checkout root on Windows with infrastructure available at the ports in `.env.example`:

```powershell
Copy-Item .env.example .env
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m relay.local
# Run in a second PowerShell window
powershell -NoProfile -ExecutionPolicy RemoteSigned -File scripts/demo.ps1 success
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m relay.local --stop
```

Open [Claims Swagger](http://127.0.0.1:8001/docs) and [Jaeger](http://127.0.0.1:16686). Copying the template sets the four service passwords, PostgreSQL administrator password, broker user and password, admin token, trace endpoint and local port defaults. See the [README](README.md#start-the-full-stack) for the full Compose setup, environment variable names and failure demos.

# 12. Credits

- Resume Project Vault supplied the B3 event-driven order processing idea and the twelve-section project notebook template.
- The local OTLP receiver, query service and in-memory trace storage use Jaeger’s [version 2 configuration example](https://github.com/jaegertracing/jaeger/blob/v2.2.0/cmd/jaeger/config.yaml).
- The request/status split follows the queue-backed asynchronous workflow described in Donne Martin's [System Design Primer](https://github.com/donnemartin/system-design-primer#message-queues).
- Binh Nguyen's architecture reading list informed the choice to make cross-service payment state and distributed tracing explicit design topics. [Awesome Scalability](https://github.com/binhnguyennus/awesome-scalability)
- The separation of a coordinator, simulated payment provider and notification service draws on the service boundaries in Google's [Online Boutique](https://github.com/GoogleCloudPlatform/microservices-demo#architecture).
