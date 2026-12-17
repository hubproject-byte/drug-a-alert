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
3. **Robust on small data** — 2,678 eligible patients, ~18% treated.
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

A wider benchmark (Decision 4b) also tested XGBoost, LightGBM, Random Forest and a neural network, each
tuned with HyperOpt; none justified replacing the production pair.

### 4. Champion rule: simplicity wins ties
Keep Logistic Regression unless Gradient Boosting beats it on **training-period CV ROC-AUC** by more
than **0.01** (`train.champion_margin`). The holdout is for reporting only.

> **Amended 2026-12-17.** The rule originally compared the models on the single holdout. After adopting
> the stricter label and same-day cut-off (see "Label and history rules" below), Gradient Boosting led on
> the holdout by 0.017 (0.710 vs 0.693), above the margin, while 25 repeated training-period splits
> showed a tie (GB −0.004, winning 12 of 25). A single holdout moves by about ±0.02, and choosing on it
> means using the test set for selection. The rule now uses training-period CV, which is what the
> benchmark already did to evaluate XGBoost. This change was made after seeing results and is recorded
> here for transparency; under it, Logistic Regression remains champion (CV 0.724 vs 0.725).

**Result (current label and history rules):** Logistic Regression CV 0.724 vs Gradient Boosting 0.725
(holdout 0.693 vs 0.710). *(Original rules: holdout 0.681 vs 0.675, CV 0.707 vs 0.711.)*
The models are statistically indistinguishable; Logistic Regression is the champion.
The absence of a gain from boosting is itself informative: the signal is mostly additive
(place of diagnosis, age, physician specialty/state), with no strong interactions to exploit.

### 4b. Wider benchmark: 6 model families, HyperOpt tuning
*Re-run on 2026-12-17 under the current label and history rules.*
`experiments/model_benchmark.py` → `reports/model_benchmark.md`. Each model got 30 HyperOpt (TPE) trials on
5-fold CV in the training period, then one holdout score; the top models were re-compared over 25 paired
splits (5×5 repeated CV) because picking the best of 6 on one 514-patient holdout overstates the winner.

| Model | Holdout ROC-AUC | Mean over 25 splits | vs LR (25 splits) | Beats LR |
|---|---|---|---|---|
| LightGBM | 0.703 | 0.722 | +0.005 | 17/25 |
| Random Forest | 0.702 | 0.716 | −0.001 | 11/25 |
| XGBoost | 0.701 | 0.723 | +0.006 | 18/25 |
| Neural Network (MLP) | 0.699 | — | — | — |
| **Logistic Regression** | 0.693 | 0.717 | — | — |
| Gradient Boosting (sklearn) | 0.681 | — | — | — |

A second tuner, **Optuna** (`experiments/optuna_tuning.py` → `reports/optuna_tuning.md`), run with the
same protocol, matched HyperOpt within 0.002 holdout ROC-AUC for Logistic Regression, XGBoost and LightGBM —
the search strategy is not the bottleneck.

The best challengers lead by under 0.01 on the single holdout (bootstrap 95% intervals all include 0), and
XGBoost, the strongest over repeated splits, leads by only **+0.006** — below the 0.01 champion margin and
well within split-to-split noise (±0.02). *(Original rules: XGBoost +0.005, 17 of 25.)* HyperOpt tuning of
Logistic Regression found C ≈ 0.41, which scores the same as the grid search's C = 1.0 (CV 0.724 for both). With the stricter rules the neural network
caught up with the others (0.699 on the holdout), but it was not in the top three to re-test.
**Conclusion:** the ~0.70 ceiling comes from the information in the data, not the algorithm or tuning.
Logistic Regression stays champion. Revisit XGBoost/LightGBM when richer features or more data arrive —
the benchmark script re-runs in a few minutes, and the explanation method already works for any model.

### 5. Feature set for the model
Condition **flags** (HAS_DIABETES, …) are used instead of NUM_CONDITIONS / NUM_BRIEF_CONDITIONS: the counts
are exact sums of the flags (redundant), and flags give clearer explanations. CV showed no loss
(flags only 0.704 vs flags + counts 0.704). IS_ELIGIBLE / IS_HIGH_RISK are not inputs — they are constant
in the eligible population and are applied as business rules instead. Rare categories (< 30 patients) are
grouped as "infrequent", which also handles categories never seen in training.

### 6. Metrics
- **ROC-AUC** (primary, ranking quality), **PR-AUC** (more honest with ~20% positives; baseline 0.20),
- **Brier score + calibration curve** (likelihoods must be trustworthy),
- **Alert threshold table** (business translation: alert volume, alert precision, untreated patients reached),
- **Accuracy, balanced accuracy, precision, recall, F1 and confusion matrix** — reported, but not used to
  choose the model. With 81% untreated, always predicting "not treated" is **81.3% accurate** and finds no
  one; the model at the default 0.5 cut-off is 79.6% accurate. Reported views (holdout):
  - *treated* at the F1-optimal cut-off **0.19, chosen on training out-of-fold predictions** (choosing it on the
    holdout would inflate F1): accuracy 63.2%, precision 28.6%, recall 64.6%, **F1 0.40**;
  - *the alert* (positive = not treated, alert below 0.15): **precision 89.5%, recall 53.1%, F1 0.67**;
    198 correct alerts, 23 unnecessary, 214 untreated missed, 82 correctly quiet.

### 7. Alert threshold = 0.15 (configurable)
At 0.15 on the holdout: 48% of eligible patients alerted; **90% of alerts are patients with no Drug A
recorded** (vs 81% if everyone were alerted); alerts reach 53% of them. Lower thresholds give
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
- (−) Small holdout (514 patients) → a few points of uncertainty in each metric.

## What would improve it (future work)

- More data and richer features: symptom severity, prior antiviral use, pharmacy access, physician's
  past Drug A prescribing rate (likely strong, needs care to avoid leakage).
- Monitor drift — prescribing behaviour early in a drug's life changes fast; retrain monthly at first.
- Measure real impact with an A/B or stepped rollout: prescriptions per eligible patient, alert acceptance rate.

## Label and history rules (added 2026-12-17)

Adopted from a design review of the same case study:

- **TARGET = 1 only when Drug A is recorded on or after the diagnosis date** (same day counts). Drug A
  recorded only before diagnosis is not treatment for this episode. Treated patients: 631 → 568.
- **Model history is recorded strictly before the diagnosis date.** The workbook has dates but no times,
  so the order of events on the diagnosis day is unknown. This applies to conditions (and therefore
  eligibility: 2,701 → 2,678 eligible), symptoms and contraindications. Diagnosis-event details (place,
  physician, insurance) are still used.
- The treatment-window estimate in the UI still counts symptoms recorded on the diagnosis day. It is
  display-only (`SYMPTOM_ONSET_DAYS`), not a model input; applying the cut-off there would leave 85% of
  patients with no onset estimate.

Both rules are switchable in `params.yaml` (`features.include_diagnosis_day`,
`features.target_on_or_after_diagnosis`).
