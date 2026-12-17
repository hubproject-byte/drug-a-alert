"""FastAPI service: predictions, patient worklist, alert actions, monitoring.

Run locally:
    uvicorn drug_a_alert.api.app:app --reload          # http://localhost:8000/docs

Design notes
- `create_app()` takes its dependencies (model, repository, action store) as
  arguments, so tests inject fakes and production wires real ones.
- If the model or data is missing, the service still starts in a "degraded"
  state: /health reports it and prediction endpoints return 503 with a clear
  message, instead of the container crash-looping.
- Every response carries an X-Request-ID; every request is logged with route,
  status and latency, and counted in /metrics.
"""

from __future__ import annotations

import json
import logging
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime

import pandas as pd
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from drug_a_alert.api.actions import ActionStore
from drug_a_alert.api.clinical import interaction_risk, treatment_window, window_sort_key
from drug_a_alert.api.monitoring import Metrics
from drug_a_alert.api.outcomes import summarise
from drug_a_alert.api.repository import PatientRepository
from drug_a_alert.api.schemas import (
    FEATURE_COLUMNS,
    Action,
    ActionRequest,
    BatchPrediction,
    BatchPredictRequest,
    Eligibility,
    ErrorResponse,
    Health,
    InteractionRisk,
    MetricInfo,
    ModelHistory,
    ModelInfo,
    ModelRun,
    Outcomes,
    PatientDetail,
    PatientFeatures,
    PatientList,
    PatientSummary,
    Prediction,
    Stats,
    ThresholdPoint,
    ThresholdSimulation,
    TreatmentWindow,
    features_to_frame,
)
from drug_a_alert.api.settings import Settings, get_settings
from drug_a_alert.config import load_params
from drug_a_alert.features.build_model_table import add_business_rules
from drug_a_alert.models.alert_model import FEATURE_LABELS, AlertModel
from drug_a_alert.models.registry import COMPARED_METRICS, load_history, record_from_metadata

logger = logging.getLogger("drug_a_alert.api")
API_PREFIX = "/api/v1"
_COLUMN_TO_FIELD = {v: k for k, v in FEATURE_COLUMNS.items()}


# --------------------------------------------------------------------------- #
# App state and dependencies
# --------------------------------------------------------------------------- #
class AppState:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.model: AlertModel | None = None
        self.repo: PatientRepository | None = None
        self.actions: ActionStore | None = None
        self.metrics = Metrics()
        self.startup_errors: list[str] = []


def get_state(request: Request) -> AppState:
    return request.app.state.ctx


def require_model(state: AppState = Depends(get_state)) -> AlertModel:
    if state.model is None:
        raise HTTPException(503, "Model not loaded. Train it with: python -m drug_a_alert.pipeline all")
    return state.model


def require_repo(state: AppState = Depends(get_state)) -> PatientRepository:
    if state.repo is None:
        raise HTTPException(503, "Patient data not loaded. Run: python -m drug_a_alert.pipeline all")
    return state.repo


def require_actions(state: AppState = Depends(get_state)) -> ActionStore:
    if state.actions is None:
        raise HTTPException(503, "Action store unavailable")
    return state.actions


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def _drivers(items) -> list[dict]:
    return list(items) if isinstance(items, list) else []


def _eligibility(features: pd.Series) -> Eligibility:
    """Spell out the eligibility rule for one patient, using the live params."""
    p = load_params()
    age = int(features["PATIENT_AGE"])
    conditions = [
        FEATURE_LABELS.get(f"HAS_{c}", c.title())
        for c in p.features.risk_conditions
        if int(features.get(f"HAS_{c}", 0)) == 1
    ]
    return Eligibility(
        age=age,
        min_age=p.eligibility.min_age,
        high_risk_age=p.eligibility.high_risk_age,
        meets_min_age=age >= p.eligibility.min_age,
        high_risk_by_age=age >= p.eligibility.high_risk_age,
        high_risk_conditions=conditions,
        is_high_risk=bool(features["IS_HIGH_RISK"]),
        is_eligible=bool(features["IS_ELIGIBLE"]),
    )


def _prediction(row: pd.Series, model: AlertModel, features: pd.Series) -> Prediction:
    return Prediction(
        likelihood_of_treatment=float(row["likelihood_of_treatment"]),
        is_eligible=bool(row["is_eligible"]),
        alert=bool(row["alert"]),
        threshold=model.threshold,
        model_version=model.version,
        eligibility=_eligibility(features),
        treatment_window=TreatmentWindow(
            **treatment_window(
                features.get("SYMPTOM_ONSET_DAYS", features.get("DAYS_SYMPTOM_TO_DX")),
                load_params().alert.treatment_window_days,
            )
        ),
        interaction_risk=InteractionRisk(**interaction_risk(features.get("CONTRAINDICATION_LEVEL"))),
        lowers_likelihood=_drivers(row.get("lowers_likelihood")),
        raises_likelihood=_drivers(row.get("raises_likelihood")),
    )


def _score_requests(items: list[PatientFeatures], model: AlertModel, state: AppState) -> list[Prediction]:
    frame = features_to_frame(items)
    params = load_params()
    flags = [f"HAS_{c}" for c in params.features.risk_conditions]
    frame["NUM_CONDITIONS"] = frame[flags].sum(axis=1)
    frame = add_business_rules(frame, params)  # eligibility = business rule, not user input
    scored = model.score(frame, explain=True)
    state.metrics.record_predictions(scored["likelihood_of_treatment"], scored["alert"])
    return [_prediction(row, model, frame.iloc[i]) for i, (_, row) in enumerate(scored.iterrows())]


def _features_model(row: pd.Series) -> PatientFeatures:
    data = {}
    for col, fld in _COLUMN_TO_FIELD.items():
        v = row[col]
        data[fld] = bool(v) if fld.startswith("has_") else (int(v) if not isinstance(v, str) else v)
    return PatientFeatures(**data)


def _action_model(d: dict) -> Action:
    return Action(**{**d, "created_at": datetime.fromisoformat(d["created_at"])})


# --------------------------------------------------------------------------- #
# Routes
# --------------------------------------------------------------------------- #
router = APIRouter(prefix=API_PREFIX)


@router.post(
    "/predict", response_model=Prediction, tags=["predictions"], summary="Likelihood of treatment for one patient"
)
def predict(
    features: PatientFeatures, model: AlertModel = Depends(require_model), state: AppState = Depends(get_state)
) -> Prediction:
    """Accepts a patient's features as JSON and returns the likelihood of being
    treated with Drug A, whether they are eligible, whether the alert fires, and
    the main reasons."""
    return _score_requests([features], model, state)[0]


@router.post(
    "/predict/batch",
    response_model=BatchPrediction,
    tags=["predictions"],
    summary="Likelihood of treatment for many patients",
)
def predict_batch(
    req: BatchPredictRequest, model: AlertModel = Depends(require_model), state: AppState = Depends(get_state)
) -> BatchPrediction:
    if len(req.patients) > state.settings.max_batch_size:
        raise HTTPException(413, f"Batch too large: max {state.settings.max_batch_size} patients")
    preds = _score_requests(req.patients, model, state)
    return BatchPrediction(predictions=preds, alerts=sum(p.alert for p in preds))


@router.get("/patients", response_model=PatientList, tags=["patients"], summary="Patient worklist (filter, sort, page)")
def list_patients(
    flagged: bool | None = Query(None, description="Only patients with an active alert (true) / without (false)"),
    eligible: bool | None = Query(None),
    status: str | None = Query(
        None, description="open, acknowledged, prescribed, not_appropriate, patient_declined, dismissed"
    ),
    location_type: str | None = None,
    physician_type: str | None = None,
    sort: str = Query("likelihood", pattern="^-?(likelihood|window|diagnosis_date|age|patient_id)$"),
    hide_high_interaction: bool = Query(False, description="Leave out patients with a high-level contraindication"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    repo: PatientRepository = Depends(require_repo),
    actions: ActionStore = Depends(require_actions),
) -> PatientList:
    df = repo.worklist()
    statuses = actions.latest_status()
    df["status"] = df["PATIENT_ID"].map(statuses).fillna("open")
    if flagged is not None:
        df = df[df["alert"] == flagged]
    if eligible is not None:
        df = df[df["is_eligible"] == eligible]
    if status:
        df = df[df["status"] == status]
    if location_type:
        df = df[df["LOCATION_TYPE"] == location_type.upper()]
    if physician_type:
        df = df[df["PHYSICIAN_TYPE"] == physician_type.upper()]
    if hide_high_interaction:
        df = df[df["CONTRAINDICATION_LEVEL"] < 3]

    window_days = load_params().alert.treatment_window_days
    onset_col = "SYMPTOM_ONSET_DAYS" if "SYMPTOM_ONSET_DAYS" in df.columns else "DAYS_SYMPTOM_TO_DX"
    windows = df[onset_col].map(lambda d: treatment_window(d, window_days))
    df = df.assign(
        window_info=windows,
        window_rank=windows.map(lambda w: window_sort_key(w["status"], w["days_left"])),
    )

    key = {
        "likelihood": "likelihood_of_treatment",
        "window": "window_rank",
        "diagnosis_date": "DISEASEX_DT",
        "age": "PATIENT_AGE",
        "patient_id": "PATIENT_ID",
    }[sort.lstrip("-")]
    secondary = "likelihood_of_treatment" if key == "window_rank" else "PATIENT_ID"
    df = df.sort_values([key, secondary], ascending=[not sort.startswith("-"), True])
    page = df.iloc[offset : offset + limit]

    items = [
        PatientSummary(
            patient_id=int(r.PATIENT_ID),
            diagnosis_date=r.DISEASEX_DT.date(),
            age=int(r.PATIENT_AGE),
            gender=r.PATIENT_GENDER,
            location_type=r.LOCATION_TYPE,
            physician_type=r.PHYSICIAN_TYPE,
            physician_state=r.PHYSICIAN_STATE,
            likelihood_of_treatment=float(r.likelihood_of_treatment),
            is_eligible=bool(r.is_eligible),
            alert=bool(r.alert),
            top_reason=(
                f"{r.lowers_likelihood[0]['label']}: {r.lowers_likelihood[0]['value']}" if r.lowers_likelihood else None
            ),
            status=r.status,
            window_status=r.window_info["status"],
            window_days_left=r.window_info["days_left"],
            window_label=r.window_info["label"],
            interaction_level=int(r.CONTRAINDICATION_LEVEL),
        )
        for r in page.itertuples()
    ]
    return PatientList(total=len(df), limit=limit, offset=offset, items=items)


@router.get(
    "/patients/{patient_id}",
    response_model=PatientDetail,
    tags=["patients"],
    summary="One patient: features, prediction, reasons, action history",
    responses={404: {"model": ErrorResponse}},
)
def get_patient(
    patient_id: int, repo: PatientRepository = Depends(require_repo), actions: ActionStore = Depends(require_actions)
) -> PatientDetail:
    if not repo.exists(patient_id):
        raise HTTPException(404, f"Patient {patient_id} not found")
    feats = repo.features(patient_id)
    return PatientDetail(
        patient_id=patient_id,
        diagnosis_date=feats["DISEASEX_DT"].date(),
        features=_features_model(feats),
        num_conditions=int(feats["NUM_CONDITIONS"]),
        is_high_risk=bool(feats["IS_HIGH_RISK"]),
        prediction=_prediction(repo.prediction(patient_id), repo.model, feats),
        actions=[_action_model(a) for a in actions.for_patient(patient_id)],
    )


@router.post(
    "/patients/{patient_id}/actions",
    response_model=Action,
    status_code=201,
    tags=["alerts"],
    summary="Record what was done about an alert",
    responses={404: {"model": ErrorResponse}},
)
def add_action(
    patient_id: int,
    req: ActionRequest,
    repo: PatientRepository = Depends(require_repo),
    actions: ActionStore = Depends(require_actions),
) -> Action:
    if not repo.exists(patient_id):
        raise HTTPException(404, f"Patient {patient_id} not found")
    pred = repo.prediction(patient_id)
    saved = actions.add(
        patient_id, req.action.value, req.reason, req.user, repo.model.version, float(pred["likelihood_of_treatment"])
    )
    logger.info(
        json.dumps({"event": "alert_action", "patient_id": patient_id, "action": req.action.value, "user": req.user})
    )
    return _action_model(saved)


@router.get("/outcomes", response_model=Outcomes, tags=["alerts"], summary="What clinicians did with the alerts")
def outcomes(
    repo: PatientRepository = Depends(require_repo), actions: ActionStore = Depends(require_actions)
) -> Outcomes:
    """Alert acceptance and outcomes: latest action per alerted patient, broken down by outcome, place of
    diagnosis and specialty, with the most common reasons for not prescribing."""
    return Outcomes(**summarise(actions.all_actions(), repo.worklist()))


@router.get("/stats", response_model=Stats, tags=["patients"], summary="Worklist summary counts")
def stats(repo: PatientRepository = Depends(require_repo), actions: ActionStore = Depends(require_actions)) -> Stats:
    df = repo.worklist()
    statuses = actions.latest_status()
    flagged_ids = set(df.loc[df["alert"], "PATIENT_ID"])
    by_status = {"open": 0}
    for pid in flagged_ids:
        s = statuses.get(pid, "open")
        by_status[s] = by_status.get(s, 0) + 1
    return Stats(
        patients=len(df),
        eligible=int(df["is_eligible"].sum()),
        flagged=len(flagged_ids),
        actioned=len(flagged_ids) - by_status["open"],
        by_status=by_status,
        threshold=repo.model.threshold,
        model_version=repo.model.version,
    )


@router.get("/options", tags=["reference"], summary="Allowed values for filters and forms")
def options(repo: PatientRepository = Depends(require_repo)) -> dict[str, list[str]]:
    df = repo.worklist()
    cols = {
        "location_type": "LOCATION_TYPE",
        "physician_type": "PHYSICIAN_TYPE",
        "physician_state": "PHYSICIAN_STATE",
        "insurance_type": "INSURANCE_TYPE",
    }
    return {k: sorted(df[c].dropna().unique().tolist()) for k, c in cols.items()}


@router.get("/model", response_model=ModelInfo, tags=["model"], summary="Deployed model details")
def model_info(model: AlertModel = Depends(require_model)) -> ModelInfo:
    md = model.metadata
    champ = "logistic_regression" if "logistic" in md.get("model_version", "") else "gradient_boosting"
    hold = md.get("holdout_metrics", {}).get(champ, {})
    return ModelInfo(
        model_version=model.version,
        model_type=md.get("model_type", "unknown"),
        trained_at=md.get("trained_at", ""),
        threshold=model.threshold,
        holdout_roc_auc=hold.get("roc_auc", float("nan")),
        holdout_pr_auc=hold.get("pr_auc", float("nan")),
        training_patients=md.get("split", {}).get("n_patients", 0),
        features=md.get("features", {}),
    )


@router.get(
    "/model/history",
    response_model=ModelHistory,
    tags=["model"],
    summary="All trained model versions with holdout metrics, newest first",
)
def model_history(
    limit: int = Query(20, ge=1, le=200),
    model: AlertModel = Depends(require_model),
    state: AppState = Depends(get_state),
) -> ModelHistory:
    """Every training run's holdout metrics, for comparing the serving model with earlier
    (and newer, not yet deployed) versions. Falls back to the serving model's own metadata
    when no history has been recorded yet."""
    gate = load_params().quality_gate
    runs = load_history(state.settings.model_history_path)
    note = None
    if not any(r.get("model_version") == model.version for r in runs):
        runs = [record_from_metadata(model.metadata, gate), *runs]
        runs.sort(key=lambda r: r.get("trained_at") or "", reverse=True)
        if len(runs) == 1:
            note = "Only one model version so far. Each training run adds one; retrain to compare."
    serving_at = model.metadata.get("trained_at") or ""
    versions = []
    for r in runs[:limit]:
        if r.get("model_version") == model.version:
            status = "serving"
        elif (r.get("trained_at") or "") > serving_at:
            status = "newer_not_serving"
        else:
            status = "previous"
        versions.append(
            ModelRun(
                **{k: r.get(k) for k in ModelRun.model_fields if k not in ("status", "metrics", "passes_gate")},
                metrics=r.get("metrics", {}),
                passes_gate=bool(r.get("passes_gate")),
                status=status,
            )
        )
    return ModelHistory(
        serving_version=model.version,
        quality_gate={"min_roc_auc": gate.min_roc_auc, "min_alert_precision": gate.min_alert_precision},
        metrics=[MetricInfo(key=k, label=lbl, higher_is_better=hib) for k, (lbl, hib) in COMPARED_METRICS.items()],
        versions=versions,
        note=note,
    )


@router.get(
    "/model/threshold-simulation",
    response_model=ThresholdSimulation,
    tags=["model"],
    summary="What each alert threshold would do: alerts now, holdout precision and recall",
    responses={404: {"model": ErrorResponse}},
)
def threshold_simulation(repo: PatientRepository = Depends(require_repo)) -> ThresholdSimulation:
    """For thresholds 5–40%: how many current eligible patients would be alerted, and the
    precision/recall that threshold achieved on patients the model never saw. Read-only:
    the live threshold is changed in params.yaml through review, not from here."""
    model = repo.model
    curve = model.metadata.get("threshold_curve")
    if not curve:
        raise HTTPException(404, "This model has no threshold curve. Retrain: python -m drug_a_alert.pipeline train")
    df = repo.worklist()
    likelihood = df.loc[df["is_eligible"], "likelihood_of_treatment"].to_numpy()
    n = len(likelihood)
    points = [
        ThresholdPoint(
            threshold=pt["threshold"],
            alerts_now=int((likelihood < pt["threshold"]).sum()),
            alert_rate_now=float((likelihood < pt["threshold"]).mean()) if n else 0.0,
            precision=pt["precision"],
            recall=pt["recall"],
        )
        for pt in curve
    ]
    return ThresholdSimulation(
        current_threshold=model.threshold,
        eligible_patients=n,
        holdout_patients=model.metadata.get("split", {}).get("n_holdout"),
        model_version=model.version,
        points=points,
    )


@router.get("/metrics", tags=["monitoring"], summary="Service and model monitoring counters")
def metrics(state: AppState = Depends(get_state)) -> dict:
    ref = None
    if state.model is not None:
        ref = {"target_positive_rate": state.model.metadata.get("target_positive_rate")}
    return state.metrics.snapshot(ref)


def _health(state: AppState) -> Health:
    ok = state.model is not None and state.repo is not None and state.actions is not None
    return Health(
        status="ok" if ok else "degraded",
        model_loaded=state.model is not None,
        model_version=state.model.version if state.model else None,
        patients_loaded=len(state.repo) if state.repo else 0,
    )


# --------------------------------------------------------------------------- #
# App factory
# --------------------------------------------------------------------------- #
def create_app(
    settings: Settings | None = None,
    model: AlertModel | None = None,
    repository: PatientRepository | None = None,
    actions: ActionStore | None = None,
    load_on_startup: bool = True,
) -> FastAPI:
    settings = settings or get_settings()
    state = AppState(settings)
    state.model, state.repo, state.actions = model, repository, actions

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if load_on_startup:
            _load(state)
        yield
        if state.actions is not None:
            state.actions.close()

    app = FastAPI(
        title="Drug A Treatment - Review API",
        version="1.0.0",
        description="Scores Disease X patients for likelihood of Drug A treatment and manages "
        "EMR alerts for eligible patients unlikely to be treated.",
        lifespan=lifespan,
    )
    app.state.ctx = state
    app.add_middleware(
        CORSMiddleware, allow_origins=settings.cors_origins, allow_methods=["GET", "POST"], allow_headers=["*"]
    )

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:12]
        request.state.request_id = request_id
        start = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:  # noqa: BLE001 — logged and converted to a clean 500
            logger.exception("unhandled error request_id=%s path=%s", request_id, request.url.path)
            response = JSONResponse({"detail": "Internal server error", "request_id": request_id}, 500)
        latency = (time.perf_counter() - start) * 1000
        route = request.scope.get("route")
        route_path = getattr(route, "path", request.url.path)
        state.metrics.record_request(f"{request.method} {route_path}", response.status_code, latency)
        response.headers["X-Request-ID"] = request_id
        logger.info(
            json.dumps(
                {
                    "request_id": request_id,
                    "method": request.method,
                    "path": route_path,
                    "status": response.status_code,
                    "latency_ms": round(latency, 1),
                }
            )
        )
        return response

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException):
        return JSONResponse(
            {"detail": exc.detail, "request_id": getattr(request.state, "request_id", None)},
            status_code=exc.status_code,
        )

    @app.get("/health", response_model=Health, tags=["monitoring"], summary="Liveness/readiness")
    def health() -> Health:
        return _health(state)

    app.include_router(router)
    return app


def _load(state: AppState) -> None:
    """Load model, data and action store; record problems instead of crashing."""
    s = state.settings
    try:
        if state.model is None:
            state.model = AlertModel.load(s.model_path)
            logger.info("loaded model %s", state.model.version)
    except Exception as exc:  # noqa: BLE001
        state.startup_errors.append(str(exc))
        logger.error("model not loaded: %s", exc)
    try:
        if state.repo is None and state.model is not None:
            state.repo = PatientRepository.from_directory(s.data_dir, state.model)
    except Exception as exc:  # noqa: BLE001
        state.startup_errors.append(str(exc))
        logger.error("patient data not loaded: %s", exc)
    try:
        if state.actions is None:
            state.actions = ActionStore(s.actions_db)
    except Exception as exc:  # noqa: BLE001
        state.startup_errors.append(str(exc))
        logger.error("action store not available: %s", exc)


logging.basicConfig(level=get_settings().log_level, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
app = create_app()
