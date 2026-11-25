# ClaimRelay

ClaimRelay models how a support team can approve a synthetic claim, reserve money from a shared INR budget and track a simulated refund. The target workflow uses four Python services with separate PostgreSQL databases and RabbitMQ for delivery. The [project notebook](SKILL.md) records the design, evidence and source credits.

## Local infrastructure

Use Docker Desktop with the Linux container engine running and Docker Compose v2. For native service development install 64-bit Python 3.13. Run these PowerShell commands from the repository root.

```powershell
Copy-Item .env.example .env
# Edit the local passwords in .env before starting the databases.
docker compose config --quiet
docker compose up -d --wait postgres rabbitmq
docker compose ps
docker compose exec postgres psql -U postgres -d postgres -c "\l"
docker compose exec rabbitmq rabbitmq-diagnostics -q check_running
```

Open the [RabbitMQ management UI](http://127.0.0.1:15672) and sign in with the broker credentials from your local environment file. PostgreSQL listens on localhost port 55432. AMQP listens on localhost port 5672. The four application roles own databases named `claims`, `refunds`, `budget` and `notifications`. PostgreSQL creates them when it initializes an empty volume.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
docker compose down
```

Stopping the stack preserves its named volumes. The initial database and broker passwords apply when their volumes are first initialized. See [.env.example](.env.example) for the local connection settings and port overrides.
