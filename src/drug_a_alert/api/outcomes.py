"""Alert outcomes: what clinicians did with the alerts (pure aggregation).

This is the business KPI view: is the alert leading to prescriptions, and when
it isn't, why? The latest action per patient is that patient's outcome.
"Not clinically appropriate" and "dismissed" reasons are the most valuable
feedback: they show what the model cannot see, and guide the next features.
"""

from __future__ import annotations

import re
from collections import Counter

import pandas as pd

OUTCOMES = ["prescribed", "acknowledged", "not_appropriate", "patient_declined", "dismissed"]
REASON_OUTCOMES = ["not_appropriate", "patient_declined", "dismissed"]
DEMO_USER = "demo-seed"


def _normalise_reason(text: str | None) -> str | None:
    if not text or not text.strip():
        return None
    t = re.sub(r"\s+", " ", text.strip().rstrip(".")).lower()
    return t[:1].upper() + t[1:]


def summarise(actions: list[dict], worklist: pd.DataFrame, top_n: int = 5) -> dict:
    """actions: rows from ActionStore.all_actions(); worklist: PatientRepository.worklist()."""
    flagged_ids = set(worklist.loc[worklist["alert"], "PATIENT_ID"].astype(int))
    latest: dict[int, dict] = {}
    for a in actions:  # oldest first, so the last write wins
        latest[int(a["patient_id"])] = a
    outcome_rows = list(latest.values())
    on_alerts = [a for a in outcome_rows if a["patient_id"] in flagged_ids]

    by_outcome = Counter(a["action"] for a in on_alerts)
    actioned = len(on_alerts)
    prescribed = by_outcome.get("prescribed", 0)

    # Breakdown by place of diagnosis and physician specialty (alerted patients only)
    meta = worklist.set_index("PATIENT_ID")[["LOCATION_TYPE", "PHYSICIAN_TYPE"]]
    frame = pd.DataFrame(on_alerts, columns=["patient_id", "action"])

    def breakdown(column: str) -> list[dict]:
        if frame.empty:
            return []
        f = frame.join(meta, on="patient_id")
        g = f.groupby(column)["action"]
        rows = [
            {
                "group": str(name),
                "actioned": int(len(s)),
                "prescribed": int((s == "prescribed").sum()),
                "not_appropriate": int((s == "not_appropriate").sum()),
                "prescribed_rate": float((s == "prescribed").mean()),
            }
            for name, s in g
        ]
        return sorted(rows, key=lambda r: -r["actioned"])[:8]

    reasons = {}
    for outcome in REASON_OUTCOMES:
        counts = Counter(
            r for r in (_normalise_reason(a.get("reason")) for a in on_alerts if a["action"] == outcome) if r
        )
        reasons[outcome] = [{"reason": r, "count": c} for r, c in counts.most_common(top_n)]

    days = Counter(str(a["created_at"])[:10] for a in on_alerts)
    recent = sorted(actions, key=lambda a: a["id"], reverse=True)[:10]

    return {
        "flagged": len(flagged_ids),
        "actioned": actioned,
        "actioned_rate": actioned / len(flagged_ids) if flagged_ids else 0.0,
        "prescribed": prescribed,
        "acceptance_rate": prescribed / actioned if actioned else None,
        "by_outcome": {o: by_outcome.get(o, 0) for o in OUTCOMES},
        "by_place": breakdown("LOCATION_TYPE"),
        "by_specialty": breakdown("PHYSICIAN_TYPE"),
        "top_reasons": reasons,
        "by_day": [{"date": d, "actioned": n} for d, n in sorted(days.items())],
        "recent": [
            {k: a[k] for k in ("id", "patient_id", "action", "reason", "user", "created_at", "likelihood")}
            for a in recent
        ],
        # Counted outcomes that are synthetic: a real action on the same patient replaces the demo one
        "demo_actions": sum(1 for a in on_alerts if a.get("user") == DEMO_USER),
    }
