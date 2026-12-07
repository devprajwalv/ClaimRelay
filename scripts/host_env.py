"""Generate a private .env before initializing a new installation."""
import argparse
import getpass
import os
import re
import secrets
import subprocess
from pathlib import Path


def reviewer_hash():
    password = getpass.getpass("Choose the reviewer's HTTPS password: ")
    if len(password) < 12:
        raise SystemExit("Use at least 12 characters")
    hashed = subprocess.run(["docker", "run", "--rm", "-i", "caddy:2.10-alpine", "caddy",
                             "hash-password", "--algorithm", "bcrypt"],
                            input=(password + "\n").encode(), stdout=subprocess.PIPE, check=True).stdout.decode().strip()
    if not re.fullmatch(r"\$2[aby]\$\d\d\$[./A-Za-z0-9]{53}", hashed):
        raise RuntimeError("Caddy returned an unexpected password hash")
    return hashed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("hostname", nargs="?", help="Set a hostname to configure hosted HTTPS")
    host = parser.parse_args().hostname
    if host and not re.fullmatch(r"(?:[a-zA-Z0-9-]+\.)+[a-zA-Z]{2,}", host):
        parser.error("Enter a DNS hostname such as claimrelay.example.org")
    if Path(".env").exists():
        parser.exit(1, "An environment file already exists. Keep its credentials for existing volumes.\n")
    lines = []
    for line in Path(".env.example").read_text().splitlines():
        key, _, _ = line.partition("=")
        if key.endswith("_PASSWORD") or key in {"ADMIN_TOKEN", "RABBITMQ_DEFAULT_PASS"}:
            line = f"{key}={secrets.token_urlsafe(32)}"
        elif key == "RABBITMQ_DEFAULT_USER":
            line = f"{key}=relay_{secrets.token_hex(8)}"
        lines.append(line)
    if host:
        hashed = reviewer_hash()
        lines.extend([f"DEMO_HOST={host}", f"DEMO_PASSWORD_HASH='{hashed}'"])
    with os.fdopen(os.open(".env", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as output:
        output.write("\n".join(lines) + "\n")
    print("Created private .env.")


if __name__ == "__main__":
    main()
