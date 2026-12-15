"""Outcome aggregation tests."""

import pandas as pd

from drug_a_alert.api.outcomes import summarise


def _worklist():
    return pd.DataFrame(
        {
            "PATIENT_ID": [1, 2, 3, 4],
            "alert": [True, True, True, False],
            "LOCATION_TYPE": ["OFFICE", "EMERGENCY ROOM - HOSPITAL", "OFFICE", "OFFICE"],
            "PHYSICIAN_TYPE": ["FAMILY MEDICINE", "EMERGENCY MEDICINE", "FAMILY MEDICINE", "FAMILY MEDICINE"],
        }
    )


def _a(i, pid, action, reason=None, user="dr.rao", day="2026-12-15"):
    return {
        "id": i,
        "patient_id": pid,
        "action": action,
        "reason": reason,
        "user": user,
        "created_at": f"{day}T10:00:00+00:00",
        "likelihood": 0.05,
    }


def test_latest_action_is_the_outcome_and_rates():
    actions = [
        _a(1, 1, "acknowledged"),
        _a(2, 1, "prescribed"),  # supersedes the acknowledgement
        _a(3, 2, "not_appropriate", "Severe renal impairment."),
        _a(4, 4, "prescribed"),  # patient 4 is not flagged: excluded from alert outcomes
    ]
    s = summarise(actions, _worklist())
    assert s["flagged"] == 3 and s["actioned"] == 2
    assert s["by_outcome"]["prescribed"] == 1 and s["by_outcome"]["acknowledged"] == 0
    assert s["acceptance_rate"] == 0.5
    assert s["top_reasons"]["not_appropriate"] == [{"reason": "Severe renal impairment", "count": 1}]


def test_breakdown_by_place_and_demo_count():
    actions = [
        _a(1, 1, "prescribed", user="demo-seed"),
        _a(2, 3, "not_appropriate", "Pregnancy", user="demo-seed"),
        _a(3, 2, "dismissed", "mild symptoms", day="2026-12-16"),
    ]
    s = summarise(actions, _worklist())
    office = next(r for r in s["by_place"] if r["group"] == "OFFICE")
    assert office["actioned"] == 2 and office["prescribed"] == 1 and office["prescribed_rate"] == 0.5
    assert s["demo_actions"] == 2
    assert [d["date"] for d in s["by_day"]] == ["2026-12-15", "2026-12-16"]
    assert s["top_reasons"]["dismissed"][0]["reason"] == "Mild symptoms"


def test_no_actions_yet():
    s = summarise([], _worklist())
    assert s["actioned"] == 0 and s["acceptance_rate"] is None and s["by_place"] == []
