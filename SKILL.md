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

ClaimRelay lets a support team follow an approved claim through to a simulated refund. The planned Python system uses a persisted saga to coordinate four services through versioned RabbitMQ messages.

# 2. Problem it solves

A support agent needs to know whether a refund finished, why it failed and whether its budget is available again. The local demo is designed to make those questions answerable even if a worker stops between two steps or the broker delivers a request twice.

# 3. Architecture

Target workflow. Each database belongs to the service shown above it.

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

# 8. What I would do differently at 100x scale

# 9. Interview answers I have rehearsed

Draft rehearsal answers will accompany the implemented workflows.

# 10. Honest limitations

Synthetic INR claims and simulated provider outcomes. All endpoints in the local stack bind to loopback.

# 11. How to run it

See the [infrastructure startup and shutdown commands](README.md#local-infrastructure).

# 12. Credits

- Resume Project Vault supplied the B3 event-driven order processing idea and the twelve-section project notebook template.
- The local OTLP receiver, query service and in-memory trace storage use Jaeger’s [version 2 configuration example](https://github.com/jaegertracing/jaeger/blob/v2.2.0/cmd/jaeger/config.yaml).
- The request/status split follows the queue-backed asynchronous workflow described in Donne Martin's [System Design Primer](https://github.com/donnemartin/system-design-primer#message-queues).
- Binh Nguyen's architecture reading list informed the choice to make cross-service payment state and distributed tracing explicit design topics. [Awesome Scalability](https://github.com/binhnguyennus/awesome-scalability)
- The separation of a coordinator, simulated payment provider and notification service draws on the service boundaries in Google's [Online Boutique](https://github.com/GoogleCloudPlatform/microservices-demo#architecture).
