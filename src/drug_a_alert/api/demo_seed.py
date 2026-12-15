"""Record SYNTHETIC alert actions through a running API, for demos of the Outcomes view.

Every action is recorded as user "demo-seed", and the Outcomes view states how many
demo actions it includes, so demo data can never be mistaken for real clinical outcomes.
Outcomes and reasons are drawn at random from fixed lists (seeded, reproducible);
they say nothing about real prescribing.

    python -m drug_a_alert.api.demo_seed                     # 150 actions on open alerts
    python -m drug_a_alert.api.demo_seed --n 50 --url http://localhost:8000
    docker compose exec api python -m drug_a_alert.api.demo_seed

To remove them, delete the action store (data/app/actions.db, or `docker compose down -v`).
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import urllib.error
import urllib.request

from drug_a_alert.api.outcomes import DEMO_USER

OUTCOME_WEIGHTS = {
    "prescribed": 0.35,
    "acknowledged": 0.20,
    "not_appropriate": 0.25,
    "patient_declined": 0.10,
    "dismissed": 0.10,
}
REASONS = {
    "prescribed": [None, "Discussed with patient"],
    "acknowledged": ["Will review at follow-up", None],
    "not_appropriate": [
        "Interacting medication cannot be paused",
        "Symptoms started more than 5 days ago",
        "Severe renal impairment",
        "Admitted to hospital for IV treatment",
    ],
    "patient_declined": ["Concerned about side effects", "Prefers to wait", "Cost of prescription"],
    "dismissed": ["Already prescribed at another site", "Mild symptoms, resolving"],
}


def _call(base: str, method: str, path: str, body: dict | None = None) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(base + path, data=data, method=method, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read() or b"{}")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Record synthetic demo actions (user 'demo-seed')")
    parser.add_argument("--url", default="http://localhost:8000")
    parser.add_argument("--n", type=int, default=150, help="number of open alerts to act on")
    parser.add_argument("--seed", type=int, default=7)
    args = parser.parse_args(argv)
    base = args.url.rstrip("/")
    try:
        return _seed(base, args.n, random.Random(args.seed))
    except urllib.error.URLError as exc:
        print(
            f"Could not reach the API at {base} ({getattr(exc, 'reason', exc)}).\n"
            "Start it first in another terminal and wait for 'Uvicorn running':\n"
            "    uvicorn drug_a_alert.api.app:app --reload\n"
            "Running with Docker? Use: docker compose exec api python -m drug_a_alert.api.demo_seed\n"
            "API on another address? Add --url, e.g. --url http://localhost:8001",
            file=sys.stderr,
        )
        return 1


def _seed(base: str, n: int, rng: random.Random) -> int:
    ids: list[int] = []
    offset = 0
    while len(ids) < n:
        page = _call(base, "GET", f"/api/v1/patients?flagged=true&status=open&limit=200&offset={offset}")
        ids += [i["patient_id"] for i in page["items"]]
        offset += 200
        if offset >= page["total"]:
            break
    chosen = rng.sample(ids, min(n, len(ids)))
    outcomes, weights = zip(*OUTCOME_WEIGHTS.items(), strict=True)
    for pid in chosen:
        action = rng.choices(outcomes, weights)[0]
        _call(
            base,
            "POST",
            f"/api/v1/patients/{pid}/actions",
            {"action": action, "reason": rng.choice(REASONS[action]), "user": DEMO_USER},
        )
    print(f"Recorded {len(chosen)} synthetic demo actions as user '{DEMO_USER}'.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
