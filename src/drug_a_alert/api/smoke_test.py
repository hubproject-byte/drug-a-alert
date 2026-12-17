"""Smoke test for a running API — proves the service works end to end.

Uses only the standard library, so it runs anywhere the package is installed,
including inside the API container:

    docker compose exec api python -m drug_a_alert.api.smoke_test
    python -m drug_a_alert.api.smoke_test --url http://localhost:8000     # from your machine

Exit code 0 = all checks passed, 1 = something failed (usable in CI/CD).
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request

PATIENT = {
    "age": 68,
    "gender": "F",
    "physician_type": "EMERGENCY MEDICINE",
    "physician_state": "TX",
    "location_type": "EMERGENCY ROOM - HOSPITAL",
    "insurance_type": "MEDICARE",
    "has_diabetes": True,
    "has_hypertension": True,
    "num_symptoms": 2,
    "days_symptom_to_dx": 3,
    "num_visits_prior_year": 4,
}


def call(base: str, method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(base + path, data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Smoke-test the Drug A Treatment - Review API")
    parser.add_argument("--url", default="http://localhost:8000")
    base = parser.parse_args(argv).url.rstrip("/")
    results: list[tuple[str, bool, str]] = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        results.append((name, ok, detail))

    try:
        status, h = call(base, "GET", "/health")
    except OSError as exc:
        print(f"FAIL  API not reachable at {base}: {exc}")
        return 1
    check(
        "health is ok",
        status == 200 and h.get("status") == "ok",
        f"status={h.get('status')}, model={h.get('model_version')}, patients={h.get('patients_loaded')}",
    )

    status, p = call(base, "POST", "/api/v1/predict", PATIENT)
    check(
        "predict returns a likelihood",
        status == 200 and 0 <= p.get("likelihood_of_treatment", -1) <= 1,
        f"likelihood={p.get('likelihood_of_treatment')}, eligible={p.get('is_eligible')}, alert={p.get('alert')}",
    )
    check(
        "predict explains eligibility",
        status == 200 and p.get("eligibility", {}).get("is_eligible") is True,
        f"conditions={p.get('eligibility', {}).get('high_risk_conditions')}",
    )
    check(
        "predict gives reasons",
        bool(p.get("lowers_likelihood") or p.get("raises_likelihood")),
        (p.get("lowers_likelihood") or [{}])[0].get("label", ""),
    )

    status, child = call(base, "POST", "/api/v1/predict", {**PATIENT, "age": 10})
    check("child is never alerted", status == 200 and child.get("is_eligible") is False and child.get("alert") is False)

    status, bad = call(base, "POST", "/api/v1/predict", {**PATIENT, "age": 200})
    check("invalid input is rejected (422)", status == 422)

    status, wl = call(base, "GET", "/api/v1/patients?flagged=true&limit=3")
    items = wl.get("items", [])
    check(
        "worklist returns flagged patients",
        status == 200 and wl.get("total", 0) > 0 and all(i["alert"] for i in items),
        f"total flagged={wl.get('total')}",
    )

    if items:
        pid = items[0]["patient_id"]
        status, d = call(base, "GET", f"/api/v1/patients/{pid}")
        check("patient detail loads", status == 200 and d.get("patient_id") == pid, f"patient {pid}")
        status, a = call(
            base,
            "POST",
            f"/api/v1/patients/{pid}/actions",
            {"action": "acknowledged", "reason": "smoke test", "user": "smoke-test"},
        )
        check("action is recorded", status == 201 and a.get("user") == "smoke-test", f"action id {a.get('id')}")

    status, _ = call(base, "GET", "/api/v1/patients/99999999")
    check("unknown patient is 404", status == 404)

    status, m = call(base, "GET", "/api/v1/metrics")
    check(
        "metrics count predictions",
        status == 200 and m.get("model", {}).get("predictions", 0) >= 2,
        f"predictions={m.get('model', {}).get('predictions')}, alert_rate={m.get('model', {}).get('alert_rate')}",
    )

    width = max(len(n) for n, _, _ in results)
    for name, ok, detail in results:
        print(f"{'PASS' if ok else 'FAIL'}  {name:<{width}}  {detail}")
    failed = sum(not ok for _, ok, _ in results)
    print(f"\n{len(results) - failed}/{len(results)} checks passed against {base}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
