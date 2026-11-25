"""Run migrations and supervise the local Python processes in one terminal."""
import argparse
import asyncio
import multiprocessing
import time
from pathlib import Path

import uvicorn

from relay.migrate import upgrade
from relay.outbox import run as publish
from relay.worker import run as consume

PORTS = {"claims": 8001, "refunds": 8002, "budget": 8003, "notifications": 8004}


async def migrations():
    for service in PORTS:
        await upgrade(service)


def serve(service, role):
    if role == "api":
        uvicorn.run(f"relay.{service}.api:app", factory=True, host="127.0.0.1", port=PORTS[service])
    else:
        asyncio.run(publish(service) if role == "publisher" else consume(service))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--omit-claims-publisher", action="store_true")
    parser.add_argument("--stop", action="store_true", help="Stop the native stack running from this checkout")
    args = parser.parse_args()
    stop_file = Path(".local/stop-native")
    stop_file.parent.mkdir(exist_ok=True)
    if args.stop:
        stop_file.touch()
        return
    stop_file.unlink(missing_ok=True)
    asyncio.run(migrations())
    children = []
    context = multiprocessing.get_context("spawn")
    try:
        for service in PORTS:
            roles = ["api", "worker"]
            if service != "notifications" and not (service == "claims" and args.omit_claims_publisher):
                roles.append("publisher")
            for role in roles:
                child = context.Process(target=serve, args=(service, role), name=f"{service}-{role}")
                child.start()
                children.append(child)
        while all(child.is_alive() for child in children):
            if stop_file.exists():
                return
            time.sleep(0.25)
        raise SystemExit("A ClaimRelay process exited. Check its logs above.")
    except KeyboardInterrupt:
        pass
    finally:
        for child in children:
            if child.is_alive():
                child.terminate()
        for child in children:
            child.join()


if __name__ == "__main__":
    main()
