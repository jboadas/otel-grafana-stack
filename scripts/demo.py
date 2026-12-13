#!/usr/bin/env python3
"""Generate traffic so the RED dashboard and traces have data."""

from __future__ import annotations

import argparse
import os

import httpx


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--url",
        default=os.getenv("DEMO_APP_URL", "http://localhost:8000"),
        help="Base URL of the demo service.",
    )
    parser.add_argument("--requests", type=int, default=50)
    args = parser.parse_args()

    failures = 0
    with httpx.Client(base_url=args.url, timeout=10.0) as client:
        for index in range(args.requests):
            response = client.get(
                "/work",
                params={
                    "document_id": f"demo-{index:03d}",
                    "retry_count": index % 3,
                },
            )
            failures += response.status_code >= 500
            print(f"{index:03d} {response.status_code} {response.text[:80]}")

    print(f"sent {args.requests} requests, {failures} synthetic failures")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
