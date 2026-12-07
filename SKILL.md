# ClaimRelay architecture

Claims coordinates a refund across four services. Each service has its own PostgreSQL database and credentials. RabbitMQ carries commands and replies between them. The databases share one PostgreSQL instance, so a database server outage affects all four services.

## Claim lifecycle

Approval returns HTTP 202 once Claims has committed the approval and the budget reservation command. Clients can poll `GET /claims/{claim_id}` to see the outcome.

| Event | Claim state | Next action |
| --- | --- | --- |
| Claim approved | `budget_pending` | Budget attempts to reserve the requested amount. |
| Insufficient budget | `failed` | Claims records the reason and emits a terminal notification event. |
| Budget reserved | `refund_pending` | Refunds simulates the outcome or submits the refund to the Stripe sandbox. The reservation stays held while the outcome is unknown. |
| Refund succeeds | `consume_pending` | Budget consumes the reservation and confirms. Claims then marks the claim `refunded`. |
| Provider declines | `release_pending` | Budget restores the reserved funds and confirms. Claims then marks the claim `failed`. |

Notifications records each terminal outcome. When email delivery is enabled, it also tracks Resend's acceptance of the message. [Claims state transitions](relay/claims/handler.py) · [Notifications handler](relay/notifications/handler.py)

## Message delivery and recovery

Each service that emits an event commits its state change and an outbox row in one transaction. If the publisher stops after that commit, the row stays pending. On restart, the publisher sends the stored event to RabbitMQ and marks the row published after broker confirmation. A crash between confirmation and the database update can cause a second delivery of the same event. [Outbox publisher](relay/outbox.py)

A consumer commits the event ID in its inbox alongside the business update, then acknowledges the message. The inbox handles repeat deliveries of the same event. A separate business rule handles a new command ID for an already released reservation. Only a held reservation can transition to released, so a second release cannot credit the budget again. [Consumer](relay/worker.py) · [Crash recovery tests](tests/test_crash_windows.py) · [Budget handler](relay/budget/handler.py)

## Budget concurrency

Budget stores the shared INR allowance across 16 rows. It first attempts to debit one row selected from the claim UUID. If that row has insufficient funds, Budget locks all rows in a consistent order and checks the total available. It records how much each row contributed so a release restores the original balances. Small claims on distinct rows can proceed concurrently. Reservations that need several rows can delay other claims. [Concurrency and migration tests](tests/test_budget_buckets.py)

## Design references

- The event-driven workflow adapts the B3 order-processing project from Resume Project Vault.
- The queue-backed request and status flow draws on the [System Design Primer](https://github.com/donnemartin/system-design-primer#message-queues).
- The architecture case studies informed the treatment of cross-service payment state and tracing. [Awesome Scalability](https://github.com/binhnguyennus/awesome-scalability)
- The coordinator, payment and notification service boundaries draw on Google's [Online Boutique](https://github.com/GoogleCloudPlatform/microservices-demo#architecture).
- The local trace collector and in-memory storage configuration follow the [Jaeger v2 configuration example](https://github.com/jaegertracing/jaeger/blob/v2.2.0/cmd/jaeger/config.yaml).
