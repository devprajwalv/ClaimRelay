import os

from relay.external import Delivery, NeedsReview, within_retry_window


async def deliver(conn, client, job, event):
    if not within_retry_window(job):
        raise NeedsReview("Email delivery window elapsed. Reconcile in the Resend dashboard")
    key = os.getenv("RESEND_API_KEY")
    if not key or not job["config"]["to"] or not job["config"]["from"]:
        raise NeedsReview("Configure the Resend API key, sender and demo recipient")
    response = await client.post("https://api.resend.com/emails",
        headers={"Authorization": f"Bearer {key}", "Idempotency-Key": job["job_key"]},
        json={"from": job["config"]["from"], "to": [job["config"]["to"]],
              "subject": f"ClaimRelay demo: {event.payload.outcome}",
              "text": f"Synthetic claim {event.claim_id} has reached the {event.payload.outcome} state."})
    response.raise_for_status()
    return Delivery(response.json()["id"])
