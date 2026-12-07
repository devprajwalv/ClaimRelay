"""Full INR refunds for captured Stripe sandbox PaymentIntents."""
import os

from sqlalchemy import text

from relay.events import Outcome, RefundCompleted
from relay.external import Delivery, NeedsReview, within_retry_window
from relay.outbox import emit

API = "https://api.stripe.com/v1"


async def find_refund(client, auth, intent, claim):
    params = {"payment_intent": intent, "limit": 100}
    while True:
        response = await client.get(API + "/refunds", auth=auth, params=params)
        response.raise_for_status()
        page = response.json()
        for refund in page["data"]:
            if refund.get("metadata", {}).get("claim_id") == str(claim):
                return refund
        if not page["has_more"]:
            return None
        params["starting_after"] = page["data"][-1]["id"]


async def eligible_payment(client, auth, intent, amount):
    response = await client.get(API + "/payment_intents/" + intent, auth=auth)
    if response.status_code == 404 and response.json().get("error", {}).get("code") == "resource_missing":
        return False
    response.raise_for_status()
    payment = response.json()
    if payment.get("livemode") is not False:
        raise NeedsReview("Only sandbox payments are supported")
    return payment["currency"] == "inr" and payment["status"] == "succeeded" and payment["amount_received"] == amount


def refund_receipt(response):
    response.raise_for_status()
    refund = response.json()
    if not isinstance(refund, dict):
        raise NeedsReview("Invalid refund receipt from provider")
    return refund


async def deliver(conn, client, job, event):
    key = os.getenv("STRIPE_TEST_KEY", "")
    if not key.startswith(("sk_test_", "rk_test_")):
        raise NeedsReview("Configure a Stripe sandbox credential")
    auth = (key, "")
    intent = event.payload.payment_intent
    if not intent or event.payload.simulate_decline:
        raise NeedsReview("Invalid stored Stripe refund request")
    amount = int(event.payload.amount_rupees * 100)
    refund = None
    if job["provider_id"]:
        response = await client.get(API + "/refunds/" + job["provider_id"], auth=auth)
        refund = refund_receipt(response)
    elif job["config"].get("submission_started") is False:
        if await eligible_payment(client, auth, intent, amount):
            # Commit this marker before issuing any POST, including across a worker crash.
            await conn.execute(text("""
                UPDATE external_jobs SET config = jsonb_set(config, '{submission_started}', 'true'::jsonb)
                WHERE job_key=:key
            """), {"key": job["job_key"]})
            return Delivery(retry_after=0)
    else:
        # Legacy jobs have no marker and may already have reached the provider.
        refund = await find_refund(client, auth, intent, event.claim_id)
        if refund is None:
            if not within_retry_window(job):
                raise NeedsReview("No matching refund found after the safe submission window")
            if not await eligible_payment(client, auth, intent, amount):
                raise NeedsReview("Payment unavailable or ineligible after submission started")
            response = await client.post(API + "/refunds", auth=auth,
                headers={"Idempotency-Key": job["job_key"]},
                data={"payment_intent": intent, "amount": str(amount), "metadata[claim_id]": str(event.claim_id)})
            refund = refund_receipt(response)
    outcome = "declined"
    ref = None
    if refund is not None:
        ref = refund["id"]
        if (refund.get("payment_intent") != intent or refund.get("amount") != amount
                or refund.get("currency") != "inr" or refund.get("metadata", {}).get("claim_id") != str(event.claim_id)):
            raise NeedsReview("Provider refund does not match the claim")
        if refund["status"] == "pending":
            return Delivery(ref, retry_after=30)
        if refund["status"] == "succeeded":
            outcome = "succeeded"
        elif refund["status"] not in ("failed", "canceled"):
            raise NeedsReview("Provider refund needs operator attention")
    await conn.execute(text("""
        UPDATE refunds SET outcome=:outcome,provider_refund_id=:ref WHERE claim_id=:id
    """), {"outcome": outcome, "ref": ref, "id": event.claim_id})
    await emit(conn, RefundCompleted(claim_id=event.claim_id, correlation_id=event.correlation_id,
                                     payload=Outcome(outcome=outcome)))
    return Delivery(ref)
