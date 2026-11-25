"""Run migrations and supervise the local Python processes in one terminal."""
import argparse
import asyncio
import subprocess
import sys
import time

from relay.migrate import upgrade

PORTS = {"claims": 8001, "refunds": 8002, "budget": 8003, "notifications": 8004}


async def migrations():
    for service in PORTS:
        await upgrade(service)


def commands(omit_claims_publisher=False):
    for service, port in PORTS.items():
        yield ["uvicorn", f"relay.{service}.api:app", "--factory", "--host", "127.0.0.1", "--port", str(port)]
        yield ["relay.worker", service]
        if service != "notifications" and not (omit_claims_publisher and service == "claims"):
            yield ["relay.outbox", service]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--omit-claims-publisher", action="store_true")
    args = parser.parse_args()
    asyncio.run(migrations())
    children = []
    try:
        for command in commands(args.omit_claims_publisher):
            children.append(subprocess.Popen([sys.executable, "-m", *command]))
        while all(child.poll() is None for child in children):
            time.sleep(0.5)
        raise SystemExit("A ClaimRelay process exited. Check its logs above.")
    except KeyboardInterrupt:
        pass
    finally:
        for child in children:
            if child.poll() is None:
                child.terminate()
        for child in children:
            child.wait()


if __name__ == "__main__":
    main()
