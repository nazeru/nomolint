import argparse
import json
from dataclasses import asdict

import httpx

from observer.invariants import evaluate


def capture(client: httpx.Client, urls: dict[str, str]) -> dict:
    state = {}
    for service, url in urls.items():
        response = client.get(f"{url.rstrip('/')}/state")
        response.raise_for_status()
        state[service] = response.json()
    return state


def main() -> int:
    parser = argparse.ArgumentParser(description="Check safety on a controlled, stable service state.")
    parser.add_argument("--order", default="http://127.0.0.1:8000")
    parser.add_argument("--inventory", default="http://127.0.0.1:8001")
    parser.add_argument("--payment", default="http://127.0.0.1:8002")
    args = parser.parse_args()
    try:
        with httpx.Client(timeout=5, trust_env=False) as client:
            state = capture(client, vars(args))
    except (httpx.HTTPError, ValueError) as error:
        parser.exit(2, f"Cannot collect service state: {error}\n")
    violations = evaluate(**state)
    print(json.dumps({"state": state, "violations": [asdict(item) for item in violations]},
                     ensure_ascii=False, indent=2))
    return 1 if violations else 0


if __name__ == "__main__":
    raise SystemExit(main())
