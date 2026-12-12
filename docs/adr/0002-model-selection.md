# ADR 0002 — Model selection, evaluation and alert threshold

- **Status:** Accepted
- **Date:** 2026-12-12
- **Scope:** Step 3 (classification model). Numbers below are from `reports/model_report.md`
  (regenerated on every training run — check it for the latest values).

## Context

The alert must flag Disease X patients who are **eligible for Drug A but unlikely to be treated**.
The model's job is narrow: estimate each eligible patient's **likelihood of being treated** at the moment
of diagnosis. Requirements that shape the choice:

1. **Explainable** — the UI must show a clinician *why* a patient was flagged; healthcare reviewers and
   compliance teams must be able to audit it.
2. **Calibrated** — the API returns a likelihood; a "15%" must mean roughly 15 in 100 such patients are treated.
3. **Robust on small data** — 2,701 eligible patients, ~20% treated.
4. **Cheap to serve and maintain** — real-time scoring in the EMR, small team, easy retraining.

## Decisions

### 1. Train on eligible patients only
Including ineligible patients (e.g. under-12s, who are never treated) makes the task look easier than it
is — ROC-AUC 0.755 on all patients vs 0.70 on eligible patients in exploration — without improving the
decision we actually make. The alert only ever fires for eligible patients, so the model is trained and
judged on them.

### 2. Time-based holdout, not a random split
The latest ~20% of diagnoses (after 2022-06-25) are held out. This mimics production: train on the past,
score the future. Hyper-parameters are tuned with stratified 5-fold CV **inside** the training period only;
the holdout is touched once, for the final comparison.

### 3. Two candidates: Logistic Regression vs Gradient Boosting
- **Logistic Regression** — linear, naturally calibrated, every effect is inspectable, tiny artifact (~13 KB),
  millisecond scoring.
- **Gradient Boosting** (scikit-learn `HistGradientBoostingClassifier`) — captures non-linear effects and
  interactions; the standard strong baseline for tabular data.

Random Forest was also tried in exploration (CV ROC-AUC ~0.70) and dropped: no gain, larger artifact.
LightGBM/XGBoost were not needed — scikit-learn's gradient boosting gives the same model family without an
extra dependency (which also matters for new Python versions and Docker image size).

### 4. Champion rule: simplicity wins ties
Keep Logistic Regression unless Gradient Boosting beats it on holdout ROC-AUC by more than **0.01**
(`train.champion_margin`). The rule is fixed before looking at the holdout, so the choice is not
cherry-picked.

**Result:** Logistic Regression 0.681 vs Gradient Boosting 0.675 holdout ROC-AUC (CV 0.707 vs 0.711).
The models are statistically indistinguishable; Logistic Regression is the champion.
The absence of a gain from boosting is itself informative: the signal is mostly additive
(place of diagnosis, age, physician specialty/state), with no strong interactions to exploit.

### 5. Feature set for the model
Condition **flags** (HAS_DIABETES, …) are used instead of NUM_CONDITIONS / NUM_BRIEF_CONDITIONS: the counts
are exact sums of the flags (redundant), and flags give clearer explanations. CV showed no loss
(flags only 0.704 vs flags + counts 0.704). IS_ELIGIBLE / IS_HIGH_RISK are not inputs — they are constant
in the eligible population and are applied as business rules instead. Rare categories (< 30 patients) are
grouped as "infrequent", which also handles categories never seen in training.

### 6. Metrics
- **ROC-AUC** (primary, ranking quality), **PR-AUC** (more honest with ~20% positives; baseline 0.20),
- **Brier score + calibration curve** (likelihoods must be trustworthy),
- **Alert threshold table** (business translation: alert volume, alert precision, untreated patients reached).

### 7. Alert threshold = 0.15 (configurable)
At 0.15 on the holdout: 43% of eligible patients alerted; **90% of alerts are truly untreated patients**
(vs 80% if everyone were alerted); alerts reach 48% of untreated eligible patients. Lower thresholds give
fewer, more precise alerts (0.10 → 26% alerted, 93% precise, 30% reached). This is a **business decision**
for the Drug A and clinical teams, so it lives in `params.yaml` (`alert.threshold`) and can be changed
without code. Recommended: pilot at a conservative threshold to limit alert fatigue, then tune with
real feedback (alert acceptance, prescriptions after alert).

### 8. Explanations: "what-if against a typical patient"
For each feature, replace the patient's value with the typical eligible patient's value (most common
category / median) and measure the change in likelihood. Shown in the UI as e.g.
*"Place of diagnosis: Emergency room — lowers likelihood by 12 points."* Model-agnostic (works if the
champion ever changes), one extra prediction per feature, so fine for real time. Chosen over SHAP to avoid
a heavy dependency; with a linear model the two give closely aligned rankings.

### 9. Model artifact and traceability
One `AlertModel` object (`models/alert_model.joblib`) holds the pipeline, feature list, threshold,
explanation reference values and metadata: version (`<timestamp>-<model>-<data hash>`), git commit, training
data SHA-256, metrics, parameters. Any prediction can be traced to the code, data and settings that made it.
DVC versions the artifact (`dvc.yaml` → `train` stage); metrics are tracked with `dvc metrics`.

## Consequences

- (+) Transparent, calibrated, fast model that clinicians and reviewers can understand.
- (+) Threshold and features are configuration; retraining is one command.
- (−) Moderate accuracy (ROC-AUC ~0.68–0.70). The model is a **prioritization aid**, not an oracle — it
  improves alert precision from 80% to ~90% and focuses attention on the settings where gaps are largest.
- (−) Small holdout (517 patients) → a few points of uncertainty in each metric.

## What would improve it (future work)

- More data and richer features: symptom severity, prior antiviral use, pharmacy access, physician's
  past Drug A prescribing rate (likely strong, needs care to avoid leakage).
- Monitor drift — prescribing behaviour early in a drug's life changes fast; retrain monthly at first.
- Measure real impact with an A/B or stepped rollout: prescriptions per eligible patient, alert acceptance rate.
