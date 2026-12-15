"""API tests: every endpoint, validation errors, degraded mode.

Uses a model trained on a small synthetic dataset and an in-memory action
store, injected through create_app() — no files, fast, deterministic."""

from dataclasses import replace

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from drug_a_alert.api.actions import ActionStore
from drug_a_alert.api.app import create_app
from drug_a_alert.api.repository import PatientRepository
from drug_a_alert.api.settings import Settings
from drug_a_alert.config import load_params
from drug_a_alert.models.train import train

VALID = {
    "age": 68,
    "gender": "F",
    "physician_type": "EMERGENCY MEDICINE",
    "physician_state": "TX",
    "location_type": "EMERGENCY ROOM - HOSPITAL",
    "insurance_type": "MEDICARE",
    "has_diabetes": True,
    "num_symptoms": 2,
    "days_symptom_to_dx": 3,
    "num_visits_prior_year": 4,
}


def _features(n=600, seed=1) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    loc = rng.choice(["OFFICE", "EMERGENCY ROOM - HOSPITAL", "INPATIENT HOSPITAL"], n, p=[0.5, 0.3, 0.2])
    age = rng.integers(5, 90, n)
    logit = -1.4 + 1.2 * (loc == "OFFICE") - 1.5 * (loc == "INPATIENT HOSPITAL") + 0.02 * (age - 50)
    df = pd.DataFrame(
        {
            "PATIENT_ID": np.arange(1, n + 1),
            "DISEASEX_DT": pd.Timestamp("2022-04-01") + pd.to_timedelta(rng.integers(0, 90, n), unit="D"),
            "PATIENT_AGE": age,
            "PATIENT_GENDER": rng.choice(["M", "F"], n),
            "PHYSICIAN_TYPE": rng.choice(["FAMILY MEDICINE", "EMERGENCY MEDICINE"], n),
            "PHYSICIAN_STATE": rng.choice(["CA", "TX"], n),
            "LOCATION_TYPE": loc,
            "INSURANCE_TYPE": rng.choice(["COMMERCIAL", "MEDICARE"], n),
            "TARGET": (rng.random(n) < 1 / (1 + np.exp(-logit))).astype(int),
        }
    )
    conds = ["DIABETES", "HEART_DISEASE", "IMMUNOCOMPROMISED", "OBESITY", "HYPERTENSION", "MENTAL_HEALTH_DISORDERS"]
    for c in conds:
        df[f"HAS_{c}"] = rng.integers(0, 2, n)
    df["NUM_CONDITIONS"] = df[[f"HAS_{c}" for c in conds]].sum(axis=1)
    df["HAS_DIFFICULTY_BREATHING"] = rng.integers(0, 2, n)
    df["NUM_SYMPTOMS"] = rng.integers(0, 4, n)
    df["DAYS_SYMPTOM_TO_DX"] = rng.integers(-1, 10, n)
    df["CONTRAINDICATION_LEVEL"] = rng.integers(0, 4, n)
    df["NUM_VISITS_PRIOR_YEAR"] = rng.integers(0, 10, n)
    df["IS_HIGH_RISK"] = ((df["PATIENT_AGE"] >= 65) | (df["NUM_CONDITIONS"] >= 1)).astype(int)
    df["IS_ELIGIBLE"] = ((df["PATIENT_AGE"] >= 12) & (df["IS_HIGH_RISK"] == 1)).astype(int)
    return df


@pytest.fixture(scope="module")
def model():
    p = load_params()
    small = replace(
        p.train,
        cv_folds=3,
        logistic_regression={"C": [1.0]},
        gradient_boosting={"max_depth": [2], "learning_rate": [0.1], "max_iter": [30]},
    )
    return train(_features(), replace(p, train=small)).model


@pytest.fixture
def client(model):
    feats = _features().drop(columns="TARGET")
    app = create_app(
        Settings(),
        model=model,
        repository=PatientRepository(feats, model),
        actions=ActionStore(":memory:"),
        load_on_startup=False,
    )
    with TestClient(app) as c:
        yield c


# ------------------------------- health ----------------------------------- #
def test_health_ok(client):
    body = client.get("/health").json()
    assert body["status"] == "ok" and body["model_loaded"] and body["patients_loaded"] == 600


def test_degraded_when_model_missing():
    app = create_app(Settings(), load_on_startup=False)
    with TestClient(app) as c:
        assert c.get("/health").json()["status"] == "degraded"
        r = c.post("/api/v1/predict", json=VALID)
        assert r.status_code == 503 and "pipeline" in r.json()["detail"]


# ------------------------------- predict ---------------------------------- #
def test_predict_returns_likelihood_alert_and_reasons(client):
    r = client.post("/api/v1/predict", json=VALID)
    assert r.status_code == 200
    body = r.json()
    assert 0 <= body["likelihood_of_treatment"] <= 1
    assert body["is_eligible"] is True  # 68 and diabetic
    assert body["alert"] == (body["likelihood_of_treatment"] < body["threshold"])
    assert body["lowers_likelihood"] or body["raises_likelihood"]
    assert r.headers["X-Request-ID"]


def test_eligibility_is_computed_not_trusted(client):
    """A healthy 30-year-old is never eligible, whatever the model says."""
    healthy = {**VALID, "age": 30, "has_diabetes": False}
    body = client.post("/api/v1/predict", json=healthy).json()
    assert body["is_eligible"] is False and body["alert"] is False


def test_predict_validation_errors_name_the_field(client):
    r = client.post("/api/v1/predict", json={**VALID, "age": 200, "gender": "X"})
    assert r.status_code == 422
    fields = {e["loc"][-1] for e in r.json()["detail"]}
    assert {"age", "gender"} <= fields


def test_predict_rejects_unknown_fields(client):
    assert client.post("/api/v1/predict", json={**VALID, "hack": 1}).status_code == 422


def test_unseen_category_is_handled(client):
    r = client.post("/api/v1/predict", json={**VALID, "location_type": "SPACE STATION"})
    assert r.status_code == 200


def test_batch_predict(client):
    r = client.post("/api/v1/predict/batch", json={"patients": [VALID, {**VALID, "age": 30, "has_diabetes": False}]})
    assert r.status_code == 200 and len(r.json()["predictions"]) == 2


def test_batch_limit_enforced(model):
    app = create_app(Settings(max_batch_size=1), model=model, load_on_startup=False)
    with TestClient(app) as c:
        assert c.post("/api/v1/predict/batch", json={"patients": [VALID, VALID]}).status_code == 413


# ------------------------------ patients ---------------------------------- #
def test_worklist_flagged_only_and_sorted(client):
    body = client.get("/api/v1/patients", params={"flagged": True, "limit": 20}).json()
    likes = [i["likelihood_of_treatment"] for i in body["items"]]
    assert all(i["alert"] and i["is_eligible"] for i in body["items"])
    assert likes == sorted(likes)  # most urgent first
    assert body["total"] >= len(body["items"])


def test_worklist_paging(client):
    a = client.get("/api/v1/patients", params={"limit": 5, "offset": 0}).json()["items"]
    b = client.get("/api/v1/patients", params={"limit": 5, "offset": 5}).json()["items"]
    assert {i["patient_id"] for i in a}.isdisjoint({i["patient_id"] for i in b})


def test_worklist_rejects_bad_sort(client):
    assert client.get("/api/v1/patients", params={"sort": "drop table"}).status_code == 422


def test_patient_detail(client):
    body = client.get("/api/v1/patients/1").json()
    assert body["patient_id"] == 1
    assert {"features", "prediction", "actions", "num_conditions"} <= set(body)


def test_patient_not_found(client):
    r = client.get("/api/v1/patients/999999")
    assert r.status_code == 404 and r.json()["request_id"]


# ------------------------------- actions ---------------------------------- #
def test_record_action_updates_status_and_stats(client):
    pid = client.get("/api/v1/patients", params={"flagged": True, "limit": 1}).json()["items"][0]["patient_id"]
    r = client.post(
        f"/api/v1/patients/{pid}/actions",
        json={"action": "prescribed", "reason": "Discussed with patient", "user": "dr.smith"},
    )
    assert r.status_code == 201 and r.json()["model_version"]
    detail = client.get(f"/api/v1/patients/{pid}").json()
    assert detail["actions"][0]["action"] == "prescribed"
    stats = client.get("/api/v1/stats").json()
    assert stats["actioned"] == 1 and stats["by_status"]["prescribed"] == 1
    status_filter = client.get("/api/v1/patients", params={"status": "prescribed"}).json()
    assert [i["patient_id"] for i in status_filter["items"]] == [pid]


def test_invalid_action_rejected(client):
    assert client.post("/api/v1/patients/1/actions", json={"action": "delete_patient"}).status_code == 422


def test_action_on_unknown_patient(client):
    r = client.post("/api/v1/patients/999999/actions", json={"action": "acknowledged", "user": "Dr Rao"})
    assert r.status_code == 404


# ------------------------------ reference --------------------------------- #
def test_model_info_and_options(client):
    info = client.get("/api/v1/model").json()
    assert info["model_version"] and 0 < info["threshold"] < 1
    opts = client.get("/api/v1/options").json()
    assert "OFFICE" in opts["location_type"]


def test_metrics_count_predictions(client):
    client.post("/api/v1/predict", json=VALID)
    m = client.get("/api/v1/metrics").json()
    assert m["model"]["predictions"] >= 1
    assert m["routes"]["POST /api/v1/predict"]["requests"] >= 1


def test_prediction_explains_eligibility(client):
    """The response says WHY a patient is eligible, so the UI can show it."""
    e = client.post(
        "/api/v1/predict", json={**VALID, "age": 15, "has_diabetes": False, "has_immunocompromised": True}
    ).json()["eligibility"]
    assert e["meets_min_age"] and not e["high_risk_by_age"]
    assert e["high_risk_conditions"] == ["Immunocompromised"]
    assert e["is_high_risk"] and e["is_eligible"]


def test_eligibility_by_age_alone_and_too_young(client):
    old = client.post("/api/v1/predict", json={**VALID, "age": 70, "has_diabetes": False}).json()["eligibility"]
    assert old["high_risk_by_age"] and old["high_risk_conditions"] == [] and old["is_eligible"]
    child = client.post("/api/v1/predict", json={**VALID, "age": 10}).json()["eligibility"]
    assert not child["meets_min_age"] and child["is_high_risk"] and not child["is_eligible"]


def test_patient_detail_includes_eligibility(client):
    body = client.get("/api/v1/patients/1").json()
    e = body["prediction"]["eligibility"]
    assert e["age"] == body["features"]["age"] and e["min_age"] == 12


def test_action_requires_a_reviewer_name(client):
    """No silent 'demo.user': an action without a real name is rejected."""
    r = client.post("/api/v1/patients/1/actions", json={"action": "acknowledged"})
    assert r.status_code == 422 and r.json()["detail"][0]["loc"][-1] == "user"
    assert client.post("/api/v1/patients/1/actions", json={"action": "acknowledged", "user": "    "}).status_code == 422


# ------------------------------ model history ------------------------------ #
def _history_client(model, path):
    app = create_app(Settings(model_history_path=path), model=model, load_on_startup=False)
    return TestClient(app)


def test_model_history_falls_back_to_serving_model(model, tmp_path):
    with _history_client(model, tmp_path / "history.jsonl") as c:
        body = c.get("/api/v1/model/history").json()
    assert body["serving_version"] == model.version
    assert [v["status"] for v in body["versions"]] == ["serving"]
    assert body["note"] and "retrain" in body["note"]
    assert {"roc_auc", "alert_precision", "alert_recall", "alert_f1"} <= set(body["versions"][0]["metrics"])
    assert {m["key"] for m in body["metrics"]} >= {"roc_auc", "brier"}


def test_model_history_marks_previous_serving_and_newer(model, tmp_path):
    import json

    from drug_a_alert.config import load_params
    from drug_a_alert.models.registry import append_history, record_from_metadata

    gate = load_params().quality_gate
    serving = record_from_metadata(model.metadata, gate)
    older = {**serving, "model_version": "older", "trained_at": "2000-01-01T00:00:00+00:00"}
    newer = {**serving, "model_version": "newer", "trained_at": "2999-01-01T00:00:00+00:00"}
    for rec in (older, serving, newer):
        append_history(tmp_path, json.loads(json.dumps(rec)))
    with _history_client(model, tmp_path / "history.jsonl") as c:
        body = c.get("/api/v1/model/history").json()
    assert [(v["model_version"], v["status"]) for v in body["versions"]] == [
        ("newer", "newer_not_serving"),
        (model.version, "serving"),
        ("older", "previous"),
    ]
    assert body["note"] is None
    assert body["quality_gate"]["min_roc_auc"] == gate.min_roc_auc


# --------------------------- treatment window & safety --------------------- #
def test_prediction_includes_window_and_interaction_risk(client):
    body = client.post("/api/v1/predict", json={**VALID, "days_symptom_to_dx": 4, "contraindication_level": 3}).json()
    assert body["treatment_window"]["days_left"] == 1 and body["treatment_window"]["status"] == "open"
    assert body["interaction_risk"]["warning"] is True


def test_worklist_sorts_by_window_and_hides_high_interaction(client):
    items = client.get("/api/v1/patients", params={"sort": "window", "limit": 200}).json()["items"]
    order = {"last_day": 0, "open": 1, "unknown": 2, "closed": 3}
    ranks = [
        (order[i["window_status"]], i["window_days_left"] if i["window_days_left"] is not None else 99) for i in items
    ]
    assert ranks == sorted(ranks)
    hidden = client.get("/api/v1/patients", params={"hide_high_interaction": True, "limit": 200}).json()
    assert all(i["interaction_level"] < 3 for i in hidden["items"])
    everyone = client.get("/api/v1/patients", params={"limit": 200}).json()
    assert hidden["total"] < everyone["total"]


# --------------------------- threshold simulation -------------------------- #
def test_threshold_simulation(client, model):
    body = client.get("/api/v1/model/threshold-simulation").json()
    pts = body["points"]
    assert body["current_threshold"] == model.threshold and len(pts) == 36
    assert [p["threshold"] for p in pts][:2] == [0.05, 0.06]
    alerts = [p["alerts_now"] for p in pts]
    assert alerts == sorted(alerts)  # higher threshold -> at least as many alerts
    assert all(0 <= p["recall"] <= 1 for p in pts)
    at_current = next(p for p in pts if abs(p["threshold"] - model.threshold) < 1e-9)
    flagged = client.get("/api/v1/stats").json()["flagged"]
    assert at_current["alerts_now"] == flagged  # matches the live worklist


def test_threshold_simulation_needs_curve(model):
    from dataclasses import replace

    old = replace(model, metadata={k: v for k, v in model.metadata.items() if k != "threshold_curve"})
    feats = _features().drop(columns="TARGET")
    app = create_app(
        Settings(),
        model=old,
        repository=PatientRepository(feats, old),
        actions=ActionStore(":memory:"),
        load_on_startup=False,
    )
    with TestClient(app) as c:
        r = c.get("/api/v1/model/threshold-simulation")
    assert r.status_code == 404 and "Retrain" in r.json()["detail"]


# --------------------------------- outcomes -------------------------------- #
def test_outcomes_reflect_recorded_actions(client):
    ids = [
        i["patient_id"] for i in client.get("/api/v1/patients", params={"flagged": True, "limit": 3}).json()["items"]
    ]
    client.post(f"/api/v1/patients/{ids[0]}/actions", json={"action": "prescribed", "user": "Dr Rao"})
    client.post(
        f"/api/v1/patients/{ids[1]}/actions",
        json={"action": "not_appropriate", "reason": "Pregnancy", "user": "Dr Rao"},
    )
    body = client.get("/api/v1/outcomes").json()
    assert body["actioned"] == 2 and body["acceptance_rate"] == 0.5
    assert body["top_reasons"]["not_appropriate"][0]["reason"] == "Pregnancy"
    assert body["recent"][0]["patient_id"] == ids[1] and body["demo_actions"] == 0
