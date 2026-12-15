"""Clinical context rules: treatment window and interaction risk."""

from drug_a_alert.api.clinical import interaction_risk, treatment_window, window_sort_key


def test_window_counts_down_from_symptom_onset():
    assert treatment_window(2, 5) == {
        "days_since_symptoms": 2,
        "days_left": 3,
        "status": "open",
        "label": "3 days left of 5",
    }
    assert treatment_window(4, 5)["label"] == "1 day left of 5"
    assert treatment_window(5, 5)["status"] == "last_day"
    closed = treatment_window(7, 5)
    assert closed["status"] == "closed" and closed["days_left"] == -2


def test_unknown_onset():
    assert treatment_window(-1, 5)["status"] == "unknown"
    assert treatment_window(None, 5)["days_left"] is None


def test_most_urgent_first():
    keys = {
        "last": window_sort_key("last_day", 0),
        "one_left": window_sort_key("open", 1),
        "four_left": window_sort_key("open", 4),
        "unknown": window_sort_key("unknown", None),
        "closed": window_sort_key("closed", -2),
    }
    assert sorted(keys, key=keys.get) == ["last", "one_left", "four_left", "unknown", "closed"]


def test_interaction_risk_warns_only_when_high():
    assert interaction_risk(3)["warning"] is True and "check drug interactions" in interaction_risk(3)["message"]
    assert interaction_risk(2)["warning"] is False and interaction_risk(2)["message"]
    assert interaction_risk(0) == {"level": 0, "label": "none", "warning": False, "message": None}
