# Host ClaimRelay on a free Linux VM

The hosted Compose overlay runs the complete application on one Linux machine. Caddy publishes an HTTPS entry point for reviewers. PostgreSQL, RabbitMQ, Jaeger, OTLP and the four direct API ports bind to loopback. One PostgreSQL server owns four isolated service databases. This reduces the demo's cost and creates one shared database failure domain.

## Get a host and a DNS name

1. In your OCI home region, create an Ubuntu **Always Free eligible** `VM.Standard.A1.Flex` instance. If your tenancy's allowance is unused, select 2 OCPUs and 12 GB RAM and the default 50 GB boot volume. The free limits apply across the tenancy. Check the console label and estimated cost before creating the VM. Free capacity can be unavailable, and Oracle can reclaim idle VMs. [Oracle limits](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm) · [Launch an instance](https://docs.oracle.com/en-us/iaas/Content/Compute/Tasks/launchinginstance.htm)
2. Download or use your own SSH key and connect as `ubuntu`. Restrict SSH ingress to the administrative network. Allow incoming TCP 80 and 443 in the OCI network rules and host firewall. Keep all database, broker and application ports private.
3. Configure DNS for the VM. A free Duck DNS subdomain works. [Duck DNS](https://www.duckdns.org/about.jsp)
4. Install Docker Engine and the Compose plugin on Ubuntu. The commands below assume your SSH user has permission to use the Docker CLI. [Docker's Ubuntu installation guide](https://docs.docker.com/engine/install/ubuntu/)

## Transfer a reviewed build

Clone the repository on the VM once the reviewed changes are on your branch. To deploy reviewed local changes without pushing them, use PowerShell in the project root. Substitute your VM's SSH alias for `claimrelay-vm`. The archive contains application source, tests and configuration templates.

```powershell
$archive = Join-Path $env:TEMP 'claimrelay-source.tar.gz'
tar -czf $archive --exclude=__pycache__ --exclude=*.pyc Dockerfile .dockerignore .env.example compose.yaml compose.hosted.yaml requirements.txt pytest.ini infra relay tests scripts
scp $archive claimrelay-vm:claimrelay-source.tar.gz
ssh claimrelay-vm
```

On the VM, unpack into a fresh directory. For an upgrade of an existing installation, back up the data first and stop the old application processes before running the migrations. The migrations convert existing balances and transactions to decimal rupees. Start the upgraded services together so they use the same schema. Named volumes persist through `docker compose down`.

```bash
mkdir -p ~/claimrelay
tar -xzf ~/claimrelay-source.tar.gz -C ~/claimrelay
cd ~/claimrelay
python3 scripts/host_env.py YOUR-SUBDOMAIN.duckdns.org
export COMPOSE_FILE=compose.yaml:compose.hosted.yaml
docker compose config --quiet
docker compose build claims
docker compose up --no-build -d --wait --wait-timeout 300
docker compose ps --all
docker compose --profile checks run --rm --no-deps tests
```

The environment setup prompts for the reviewer's password, generates independent service credentials and writes a private `.env` with mode 0600. Run it once for new volumes. Keep that file across redeployments. Export `COMPOSE_FILE` again in new shell sessions.

Open `https://YOUR-SUBDOMAIN.duckdns.org/docs`. Sign in as `reviewer` with the password you chose. Submit, approve and read a claim. The same origin also offers `GET /budget`, `GET /refunds/{claim_id}` and `GET /notifications/{claim_id}`. Recovery APIs are accessible on the VM's loopback service ports with the admin token. Verify HTTPS from a different network. Caddy obtains certificates when DNS resolution and ports 80/443 are working. [Caddy automatic HTTPS](https://caddyserver.com/docs/automatic-https)

## Refund a test payment through Stripe

1. Create a Stripe sandbox and a captured INR payment for the demo. Use a captured test payment of ₹500.00 and copy its PaymentIntent identifier. [Stripe testing](https://docs.stripe.com/testing) · [PaymentIntent creation](https://docs.stripe.com/api/payment_intents/create)
2. In the VM's private `.env`, set `STRIPE_SANDBOX_ENABLED=1` and `STRIPE_TEST_KEY` to a test-mode secret. For restricted keys, grant PaymentIntent read and refunds read/write. Only the Refunds worker receives the key in Compose.
3. Recreate the affected containers with `docker compose up --no-build -d --wait claims refunds-worker`. In Swagger submit `{"amount_rupees":"500.00","payment_intent":"pi_YOUR_TEST_PAYMENT"}`, then approve. This demo supports one full refund per captured payment. Omitting `payment_intent` selects the deterministic simulator.
4. Check `GET /refunds/{claim_id}`, then look up its `provider_refund_id` in the Stripe sandbox. For pending refunds the worker polls Stripe every 30 seconds. It validates the currency, full amount, payment identity and claim metadata. A definitive decline releases the reservation. Uncertain outcomes retain the hold for reconciliation. [Stripe refund API](https://docs.stripe.com/api/refunds/create)

The refund worker resubmits with a claim-specific idempotency key and checks Stripe for an existing matching refund first. After 23 hours it may reconcile an existing refund, but a missing match requires operator review. This avoids repeating an uncertain request after Stripe's key retention window. [Stripe idempotency](https://docs.stripe.com/api/idempotent_requests)

## Send a terminal notification by email

Set `EMAIL_DELIVERY=resend`, `RESEND_API_KEY`, `RESEND_FROM` and `RESEND_TO` in the VM's private `.env`. For the test sender, use the recipient authorized by the provider account. Other recipients require a verified sending domain. The destination is controlled by the operator. The free plan lists 100 emails/day and 3,000/month. [Resend sender rules](https://resend.com/docs/knowledge-base/403-error-resend-dev-domain) · [Free limits](https://resend.com/pricing)

Recreate the worker with `docker compose up --no-build -d --wait notifications-worker`. Submit a fresh claim and check its notification. The field `email_delivery` moves from `pending` to `done` when Resend accepts it. The returned `email_id` correlates the notice with Resend's dashboard and delivery status. Each request uses an idempotency key per claim and outcome. The worker stops uncertain retries before the provider's 24-hour key expiry. [Resend idempotency](https://resend.com/docs/dashboard/emails/idempotency-keys)

## Inspect and recover

Refunds and Notifications commit provider jobs and inbox markers in the same local transaction. Workers lock one job at a time, retry transient errors with increasing delay and flag a job for review after six consecutive errors. The protected `GET /admin/provider-jobs` lists pending and review jobs. After checking the provider and resolving the cause, `POST /admin/provider-jobs/{key}/retry` schedules a review job again. Retrying retains the original identity and safety window. If the email window has elapsed, check the provider dashboard before any manual action. A provider acceptance receipt alone does not establish inbox delivery.

For example, open an SSH tunnel from your PC with `ssh -L 18002:localhost:8002 claimrelay-vm`. Open Refunds Swagger at `http://localhost:18002/docs` and authorize with the VM's `ADMIN_TOKEN`. Use port 8004 similarly for Notifications.

The repository includes a Linux Docker check on amd64 and arm64. On a fresh CI runner it builds the app image, starts all services, runs the integration suite and three live demo scenarios, checks gateway authentication over loopback TLS, and shuts down the disposable stack. Standard GitHub-hosted runners are free for public repositories. Publish a pass or a live URL only after observing it on your target. [GitHub runner details](https://docs.github.com/en/actions/reference/runners/github-hosted-runners)
