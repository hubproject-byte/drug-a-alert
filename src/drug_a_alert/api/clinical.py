"""Clinical context shown with each patient: treatment window and interaction risk.

Pure rules, kept in one place so the clinical advisor can review them:

- Treatment window: Drug A must start within N days of symptom onset
  (params.yaml -> alert.treatment_window_days, 5 per the brief). In this
  case-study data the clock is evaluated AT DIAGNOSIS (symptoms recorded
  before diagnosis). In production the API would add the days elapsed since
  diagnosis, so the countdown reflects today.
- Interaction risk: the highest contraindicated-medication level on record.
  A high level is a reason to check interactions before prescribing — the
  alert prompts a review, it must not push an unsafe prescription.
"""

from __future__ import annotations

WINDOW_URGENCY = {"last_day": 0, "open": 1, "unknown": 2, "closed": 3}
_LEVELS = {0: "none", 1: "low", 2: "medium", 3: "high"}


def treatment_window(days_symptom_to_dx: int | None, window_days: int) -> dict:
    """Where the patient is in the treatment window at diagnosis."""
    if days_symptom_to_dx is None or int(days_symptom_to_dx) < 0:
        return {
            "days_since_symptoms": None,
            "days_left": None,
            "status": "unknown",
            "label": "Symptom onset not recorded",
        }
    days = int(days_symptom_to_dx)
    left = window_days - days
    if left < 0:
        status, label = "closed", f"Past the {window_days}-day window ({days} days since symptoms)"
    elif left == 0:
        status, label = "last_day", "Last day of the treatment window"
    else:
        status, label = "open", f"{left} day{'s' if left != 1 else ''} left of {window_days}"
    return {"days_since_symptoms": days, "days_left": left, "status": status, "label": label}


def window_sort_key(status: str, days_left: int | None) -> tuple[int, int]:
    """Most urgent first: last day, then fewest days left, then unknown onset, then window passed."""
    return (WINDOW_URGENCY.get(status, 9), days_left if days_left is not None else 99)


def interaction_risk(level: int | None) -> dict:
    """Contraindicated-medication level, with a warning for high."""
    lvl = int(level or 0)
    name = _LEVELS.get(lvl, "unknown")
    message = {
        "high": "High-level contraindicated medication on record: check drug interactions before prescribing.",
        "medium": "Medium-level contraindicated medication on record: review interactions.",
    }.get(name)
    return {"level": lvl, "label": name, "warning": lvl >= 3, "message": message}
