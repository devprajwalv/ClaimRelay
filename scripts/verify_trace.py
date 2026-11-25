"""Verify the approval and all seven async hops in one locally stored Jaeger trace."""
import argparse
import time

import httpx

REQUIRED = {
    "claimrelay-claims-api": {"approve claim"},
    "claimrelay-claims-publisher": {"publish budget.reserve", "publish refund.requested", "publish claim.terminal"},
    "claimrelay-budget-worker": {"process budget.reserve"},
    "claimrelay-budget-publisher": {"publish budget.decided"},
    "claimrelay-refunds-worker": {"process refund.requested"},
    "claimrelay-refunds-publisher": {"publish refund.completed"},
    "claimrelay-claims-worker": {"process budget.decided", "process refund.completed"},
    "claimrelay-notifications-worker": {"process claim.terminal"},
}


def verify(trace_id, claim_id, compensation=False):
    action = "release" if compensation else "consume"
    confirmed = "released" if compensation else "consumed"
    required = {name: set(ops) for name, ops in REQUIRED.items()}
    required["claimrelay-claims-publisher"].add("publish budget." + action)
    required["claimrelay-budget-worker"].add("process budget." + action)
    required["claimrelay-budget-publisher"].add("publish budget." + confirmed)
    required["claimrelay-claims-worker"].add("process budget." + confirmed)
    missing = required
    with httpx.Client(base_url="http://127.0.0.1:16686", timeout=3) as client:
        deadline = time.monotonic() + 40
        while time.monotonic() < deadline:
            response = client.get("/api/traces/" + trace_id)
            if response.status_code == 200 and response.json().get("data"):
                record = response.json()["data"][0]
                seen = {}
                for span in record["spans"]:
                    if any(tag["key"] == "claim_id" and tag["value"] == claim_id for tag in span["tags"]):
                        name = record["processes"][span["processID"]]["serviceName"]
                        seen.setdefault(name, set()).add(span["operationName"])
                missing = {name: sorted(ops - seen.get(name, set())) for name, ops in required.items()
                           if ops - seen.get(name, set())}
                if not missing:
                    print(f"{trace_id}: {len(record['spans'])} spans, {len(seen)} application processes")
                    return
            time.sleep(0.5)
    raise SystemExit(f"Trace {trace_id} incomplete after 40 seconds. Missing {missing}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace_id")
    parser.add_argument("claim_id")
    parser.add_argument("--compensation", action="store_true")
    args = parser.parse_args()
    verify(args.trace_id, args.claim_id, args.compensation)
