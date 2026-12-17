# Assumptions & data decisions

A running log of every judgment call. Add to it as each step is built.

## Requirements vs data: what this data can and cannot support

The brief and the label assume facts the workbook does not record. Each gap below has a documented,
switchable handling (`params.yaml`), so a reviewer can see exactly what the results do and do not mean.
*(Added 2026-12-17 after a design review.)*

| The brief or the label | What the data has | How it is handled |
|---|---|---|
| **Drug A within 5 days of symptom onset** | No onset date; only dated symptom records | **Kept as an estimate**: the earliest symptom recorded in the 14 days before diagnosis (`SYMPTOM_ONSET_DAYS`). Shown to the clinician, labelled "estimate"; **not** used for the label, eligibility or who is alerted. The 5-day rule itself cannot be verified with this data |
| One diagnosis per patient | No episode ID; Disease X is re-recorded at each visit | The earliest Disease X record is the index diagnosis. A record more than 30 days after the previous one may be a new episode (43 patients); production should treat it as a new alert, with the rule agreed with clinical owners |
| Order of events | Dates, no times | Model history stops the day before diagnosis; Drug A on or after the diagnosis date counts as treated (same day included) |
| "Received Drug A" | Whether a Drug A record exists | TARGET means a Drug A record was found under that date rule. It does not prove treatment was appropriate, missed, or started within 5 days |
| Eligibility: over 12, high risk | Birth year only; lung disease, cancer and smoking are not recorded | Age ≥ 12 from years (approximate at 12 and 65); the 6 recorded conditions; a missing record means *not recorded*, not *absent* |

**What this means for the results:** precision, recall and ROC-AUC measure agreement with the *recorded*
treatment label, not the rate of clinically missed treatment. The alert is a prompt for human review: the
model does not diagnose, decide eligibility, prescribe, block care or prove that treatment was missed.

**Why keep the 5-day estimate at all?** It is the clinically most important timing fact in the brief, and an
honest estimate helps the reviewer prioritise ("last day" vs "window passed"). Removing it would hide the
rule; using it in the label would claim a precision the data does not have. Showing it, labelled, is the
middle path. If onset dates become available, the same field is replaced by the real value.

## Step 1 – Data cleaning

| # | Issue found | Decision | Why |
|---|---|---|---|
| 1 | `TXN_DESC` spelled in mixed case (`cough` / `COUGH`, `Low_Contraindication` / `LOW_CONTRAINDICATION`) — 53 raw values collapse to 25 | Trim + upper-case all text columns | Same clinical concept must be one value, or counts and features split |
| 2 | 233 duplicate rows (152 exact + 81 differing only by case) | Drop after standardizing text | A duplicate event would inflate condition/symptom counts |
| 3 | ~9.6k rows have no `PHYSICIAN_ID` (mostly lab events) | Keep them | They still record the patient's conditions/symptoms |
| 4 | ~15.8k rows have no `TXN_LOCATION_TYPE`; ~6.9k say `UNASSIGNED` | Both → `UNKNOWN` | They carry the same (lack of) information |
| 5 | Double spaces in some location names | Collapse to single space | Avoids near-duplicate categories |
| 6 | `dim_physician.GENDER` / `BIRTH_YEAR` mostly empty | Dropped | Not in model_table layout, too sparse to use |
| 7 | `dim_physician.STATE` missing for 2 physicians | → `UNKNOWN` | Keep the physician rather than lose their patients |
| 8 | Some patients born 2020–2022 | Kept in data | Model learns from everyone; the eligibility rule (age ≥ 12) excludes them from alerts later |

Validation checks run every time (fail loudly if broken): valid `TXN_TYPE` / `INSURANCE_TYPE` values,
no transactions for unknown patients or physicians, no future dates.
All checks pass on the provided data.

### Step 1 in plain language (with examples)

**1. Mixed letter case.**
The same thing was written in different ways — coughing appears as both `COUGH` and `cough`,
Drug A as both `DRUG A` and `drug a`. To a computer these are different values, so it would count
"COUGH" patients and "cough" patients separately. We convert all text to capitals, which shrinks
53 different spellings down to the 25 real items:
7 conditions (e.g. diabetes, obesity), 14 symptoms (e.g. fever, cough),
3 contraindication levels (low, medium, high), and Drug A.

**2. Duplicate rows.**
Some events were recorded twice — e.g. the same patient with "diabetes" on the same date, same
doctor, same place, in two identical rows. 152 rows were exact copies, and 81 more became copies
once capitalization was fixed (`diabetes` vs `DIABETES`). Duplicates would make a patient look like
they have more conditions or symptoms than they really do, so we keep one copy of each.

**3. Missing locations.**
Each event should say where it happened (office, hospital, ER…). About 15,800 rows were blank and
about 6,900 said "UNASSIGNED". Both really mean "we don't know", so both are labeled `UNKNOWN` —
one clear category for the model instead of blanks.

**4. Rows with no doctor.**
About 9,600 events (mostly lab tests) have no doctor ID. We keep them, because they still record
real medical facts such as "this patient has obesity". Deleting them would throw that information away.

**5. Validation checks.**
After cleaning, the pipeline automatically checks that:
- every event type is one of the 4 allowed (conditions, symptoms, contraindications, treatments);
- every insurance type is one of the 5 allowed;
- every patient ID in the events exists in the patient table;
- every doctor ID exists in the doctor table;
- no event is dated in the future.

If any check fails, the pipeline stops with an error instead of quietly training a model on bad
data. On the provided workbook, all checks pass.

## Step 2 – Building model_table

### Why a model_table?
- **Shape.** Raw `fact_txn` has ~115k event rows — a different number per patient, spread over years.
  A classification model needs **one row per patient, the same columns for everyone, and one answer
  column (TARGET)**. model_table summarizes each patient's history into that row.
- **Snapshot at diagnosis.** Building it is where we enforce "only facts known when Disease X is diagnosed",
  which is when the alert fires — preventing future information leaking into the model.
- **Required deliverable.** Exercise Step 2 asks for a one-row-per-patient dataset, the `model_table` tab
  defines its columns, and the submission must include it as .csv/.txt/.xlsx.
- **Reused in production.** The same feature code turns a newly diagnosed patient's EMR events into the
  row the live model scores — so it is a tested module, not a one-off notebook step.
- *Plain language:* raw data is the patient's full medical diary; model_table is the one-page summary card
  at diagnosis. The model learns from thousands of these cards.

**Output:** `deliverables/model_table.csv` — 4,020 rows (one per patient), 24 columns, no missing values.
Built by `python -m drug_a_alert.pipeline all`.

**Guiding rule — no peeking into the future.** The EMR alert fires at the moment of diagnosis, so every
feature uses only history recorded **strictly before** the diagnosis date (the data has dates but no
times, so the order of events on the diagnosis day is unknown). Details of the diagnosis event itself —
place, physician, insurance — are used. Only TARGET looks forward. *(Tightened on 2026-12-17 from "on or
before"; see ADR 0002.)*

### How model_table is generated (pipeline walkthrough)

Run everything: `python -m drug_a_alert.pipeline all`
(or one stage: `... pipeline clean` / `... pipeline features`). Design rationale: `docs/adr/0001-data-pipeline-design.md`.

**Stage 1 — clean** (`pipeline.stage_clean`): loads the 3 tables through a `DataSource` (Excel today),
runs Step 1 cleaning + validation (`clean_all`), saves `data/interim/*.parquet`.

**Stage 2 — features** (`pipeline.stage_features`): reads the cleaned Parquet files, builds model_table,
saves `data/processed/model_table.parquet` and `deliverables/model_table.csv`.
Inside it (`src/drug_a_alert/features/build_model_table.py`):

| # | Function | What it does |
|---|---|---|
| 1 | `diagnosis_events()` | For each patient, finds the earliest DISEASE_X row → DISEASEX_DT. Picks the record with a physician and known location; if none has a physician, uses the next DISEASE_X record that does. Joins dim_physician for PHYSICIAN_TYPE / STATE; takes LOCATION_TYPE and INSURANCE_TYPE from that record |
| 2 | `_with_dx_date()` | Adds DAYS_FROM_DX to every event (event date − diagnosis date; negative = before). All later filters use this |
| 3 | `condition_features()` | Keeps the risk conditions (from params.yaml) with DAYS_FROM_DX ≤ 0 → one 0/1 flag each, NUM_CONDITIONS, NUM_BRIEF_CONDITIONS |
| 4 | `symptom_features()` | Symptoms with DAYS_FROM_DX between −14 and 0 → NUM_SYMPTOMS, DAYS_SYMPTOM_TO_DX, HAS_DIFFICULTY_BREATHING |
| 5 | `contraindication_features()` | LOW/MEDIUM/HIGH → 1/2/3 for records up to diagnosis, takes the max |
| 6 | `engagement_features()` | Distinct event dates with DAYS_FROM_DX between −365 and −1 |
| 7 | `add_business_rules()` | IS_HIGH_RISK and IS_ELIGIBLE from the age/condition rules in params.yaml |
| 8 | `build_features()` | Joins demographics (PATIENT_AGE = diagnosis year − birth year) and all feature groups; fills "no records" with 0 (−1 for DAYS_SYMPTOM_TO_DX). **No TARGET — also used for real-time scoring of one patient** |
| 9 | `build_target()` | Patients with any DRUG A record → TARGET = 1 |
| 10 | `build_model_table()` | build_features + TARGET, columns in the model_table sheet order then extras; `_check()` fails on duplicate patients or missing required values |

All business rules (condition lists, look-back windows, age limits) are in `params.yaml`, not in code.
Tests (`tests/test_build_model_table.py`) build a 3-patient example and check every rule, plus that
scoring one patient alone gives exactly the same features as the batch run.

### Required columns (from the model_table sheet)

| Column | How it is built | Why |
|---|---|---|
| PATIENT_ID | One row per patient | Exercise requirement |
| TARGET | 1 if Drug A is recorded on or after the diagnosis date, else 0 (568 treated = 14.1%) | Same day counts (no times in the data). Drug A recorded only *before* diagnosis (63 patients) is not treatment for this episode. TARGET means a Drug A record exists under this rule, not confirmed treatment within 5 days of symptoms |
| DISEASEX_DT | Earliest DISEASE_X condition date | 12% of patients have several DISEASE_X records; the first is when the alert would fire |
| PATIENT_AGE | Diagnosis year − birth year | Only birth year is available, so age may be off by up to 1 year |
| PATIENT_GENDER | From dim_patient (all M/F in the data) | — |
| NUM_CONDITIONS | Distinct high-risk conditions on/before diagnosis, from the 6 in the data; DISEASE_X excluded | Data Dictionary defines every CONDITIONS row as a high-risk condition; the brief's list says "such as" (examples). DISEASE_X is the illness itself — counting it would make every patient look high risk |
| PHYSICIAN_TYPE / STATE | Physician on the first diagnosis record. If that record has no physician, the nearest later DISEASE_X record that has one; otherwise UNKNOWN (554 patients) | Keeps physician info for as many patients as possible without guessing |
| LOCATION_TYPE | Location of the first diagnosis record | — |

### Additional features (exercise asks for at least 2)

| Feature | Definition | Why it may predict treatment |
|---|---|---|
| INSURANCE_TYPE | Payer on the diagnosis record | Coverage affects access to a prescription drug (Medicare 22% treated vs Medicaid 9%) |
| HAS_<CONDITION> (×6) | Flag per condition | Lets the model and the UI show *which* condition matters |
| NUM_BRIEF_CONDITIONS | Count of the 4 conditions the brief names explicitly | Sensitivity check against the stricter reading of the brief |
| NUM_SYMPTOMS | Distinct symptoms in the 14 days up to diagnosis | Severity/visibility of the current illness |
| DAYS_SYMPTOM_TO_DX | Days from first symptom (in that window) to diagnosis; −1 = none recorded | Drug A must start within 5 days of symptoms — late presenters may be passed over |
| HAS_DIFFICULTY_BREATHING | Breathing difficulty in that window | Most clinically alarming symptom |
| CONTRAINDICATION_LEVEL | Highest contraindication on record up to diagnosis (0 none, 1 low, 2 medium, 3 high) | Interacting medications make doctors less likely to prescribe |
| NUM_VISITS_PRIOR_YEAR | Distinct days with any healthcare record in the prior 365 days | Patients more engaged with care may be more likely to be treated |
| IS_HIGH_RISK | Age ≥ 65 OR NUM_CONDITIONS ≥ 1 | Brief's high-risk definition (business rule) |
| IS_ELIGIBLE | Age ≥ 12 AND IS_HIGH_RISK | Brief's eligibility rule — used to decide who can be alerted |

### Data limitations
- Chronic lung disease, cancer and smoking are in the brief's high-risk list but **not in the data**, so some
  high-risk patients may be under-counted.
- "Over the age of 12" is interpreted as **age ≥ 12**.
- All diagnoses fall between Apr and Jul 2022, so the model reflects early Drug A prescribing behaviour.

### What the table already tells us
- **2,678 patients are eligible, and 2,187 of them (82%) had no Drug A recorded on or after diagnosis** — the gap the alert is meant to close.
- No patient under 12 was treated (consistent with the label).
- Treatment rises with age (14% for 12–64 vs 24% for 65+) and with number of conditions (8% with none → ~25% with 4+).

### Step 2 in plain language
We turned ~115,000 individual medical events into **one summary row per patient** — like a patient's
"profile card" at the moment the doctor diagnoses Disease X. Each row says who the patient is (age, gender),
how sick and how at-risk they are (conditions, recent symptoms), what might stop the doctor prescribing
(other medications), who diagnosed them and where, and — the thing we want to predict — whether they
actually got Drug A. We were careful to only use facts the doctor could know **at diagnosis time**: if a
patient's obesity was recorded two weeks *after* diagnosis, it does not count, because the alert could not
have known about it.

### Why 15 extra features when the exercise asks for "at least 2"?

**Short answer for reviewers:** each feature captures a *different reason* a doctor might or might not
prescribe Drug A, and each one is grounded in the brief, the Data Dictionary, or the drug's rules. They fall
into six groups — the number comes from covering those reasons, not from adding columns for their own sake.

| Group | Features | Reason a doctor may or may not prescribe | Where it comes from |
|---|---|---|---|
| Access / cost | INSURANCE_TYPE | Can the patient afford / get coverage for the drug? | fact_txn.INSURANCE_TYPE |
| Which risk factors | HAS_<CONDITION> ×6, NUM_BRIEF_CONDITIONS | Some conditions alarm doctors more than others; also tests the strict reading of the brief | Brief's high-risk list + Data Dictionary |
| How sick right now | NUM_SYMPTOMS, HAS_DIFFICULTY_BREATHING | Visible, severe illness gets more attention | fact_txn SYMPTOMS |
| Timing | DAYS_SYMPTOM_TO_DX | Drug A only works if started within 5 days of symptoms | Brief: "must be taken within 5 days" |
| Barriers | CONTRAINDICATION_LEVEL | Interacting medications make doctors hesitate | Data Dictionary: CONTRAINDICATIONS |
| Engagement | NUM_VISITS_PRIOR_YEAR | Patients with regular care get faster follow-up | fact_txn visit history |
| Business rules | IS_HIGH_RISK, IS_ELIGIBLE | Decide *who may be alerted* (not learned by the model) | Brief's eligibility definition |

**Further reasons:**
- **Explainability.** The UI must show *why* a patient was flagged. "Diabetic, 68, symptoms 4 days ago,
  not yet treated" is only possible with condition flags and timing features — a single count cannot say that.
- **Low cost, low risk.** All features are simple, transparent counts or flags, computed only from data
  available at diagnosis (no leakage). The model and feature-importance analysis in Step 3 show which ones
  actually matter; weak ones can be dropped.
- **Clinical alignment.** Timing and contraindications come directly from how Drug A is used, which
  shows the model reflects the real prescribing decision, not just whatever correlates in the data.

### Each extra feature in plain language (with examples)

1. **INSURANCE_TYPE** — how the patient pays (Commercial, Medicare, Medicaid, Unspecified).
   *Example:* a 70-year-old on Medicare. *Why:* affects affordability — 22% of Medicare patients were treated vs 9% on Medicaid.
2–7. **HAS_DIABETES, HAS_HEART_DISEASE, HAS_IMMUNOCOMPROMISED, HAS_OBESITY, HAS_HYPERTENSION,
   HAS_MENTAL_HEALTH_DISORDERS** — 1 if the patient had that condition recorded before the diagnosis date.
   *Example:* diabetic + obese → HAS_DIABETES = 1, HAS_OBESITY = 1, others 0.
   *Why:* NUM_CONDITIONS says *how many*; these say *which*. Needed to explain alerts in the UI.
8. **NUM_BRIEF_CONDITIONS** — count of only the 4 conditions the brief names (no hypertension / mental health).
   *Example:* hypertension + diabetes → NUM_CONDITIONS = 2, NUM_BRIEF_CONDITIONS = 1.
   *Why:* covers the stricter reading of the brief; the model uses whichever predicts better.
9. **NUM_SYMPTOMS** — different symptoms in the 14 days up to diagnosis.
   *Example:* fever and cough 3 days before diagnosis → 2. *Why:* a more visibly ill patient may get more attention.
10. **DAYS_SYMPTOM_TO_DX** — days from first symptom (in that window) to diagnosis; 0 = same day, −1 = no symptom recorded.
   *Example:* fever June 7, diagnosed June 10 → 3. *Why:* Drug A must start within 5 days; late presenters may miss the window.
11. **HAS_DIFFICULTY_BREATHING** — 1 if breathing difficulty recorded in that window.
   *Why:* most alarming symptom; may trigger treatment, or hospital referral instead of an oral drug.
12. **CONTRAINDICATION_LEVEL** — highest interacting-medication level on record: 0 none, 1 low, 2 medium, 3 high.
   *Example:* records of low and high → 3. *Why:* a doctor may avoid Drug A because of interactions; a high level
   may be a *valid* reason not to treat, so alerts can be suppressed for those patients.
13. **NUM_VISITS_PRIOR_YEAR** — separate days with any medical record in the prior 365 days.
   *Example:* 8 visits last year → 8. *Why:* patients in regular care tend to get faster follow-up.
14. **IS_HIGH_RISK** — 1 if age ≥ 65 OR at least one condition.
   *Example:* healthy 70-year-old → 1; healthy 30-year-old → 0.
15. **IS_ELIGIBLE** — 1 if age ≥ 12 AND high risk.
   *Example:* 40-year-old diabetic → 1; 8-year-old diabetic → 0 (too young).
   *Why:* the alert fires only when **IS_ELIGIBLE = 1 AND the model predicts a low chance of treatment**.

**Not used as model inputs:** PATIENT_ID (identifier), DISEASEX_DT (anchor date used to build features).
IS_ELIGIBLE / IS_HIGH_RISK are primarily used to decide who can be alerted (see Step 3).

## Step 3 – Model

Full details: `reports/model_report.md` (auto-generated, latest numbers) and
`docs/adr/0002-model-selection.md` (why each choice was made).

| # | Decision | Why |
|---|---|---|
| 1 | Train and evaluate on **eligible patients only** (2,678) | The alert only fires for them; including under-12s (never treated) inflates scores (0.72 vs 0.69 ROC-AUC) without helping |
| 2 | **Time-based test**: latest ~20% of diagnoses held out | Mimics production — learn from the past, predict the future |
| 3 | Compare **Logistic Regression** and **Gradient Boosting** | Simple + explainable vs flexible; standard pair for tabular data |
| 4 | **Simplicity wins ties** (challenger must win by > 0.01 training-period CV ROC-AUC) | Explainability matters in healthcare; the holdout is for reporting, never for choosing (rule amended 2026-12-17, see ADR 0002) |
| 5 | Condition **flags** as inputs, not the counts | Counts are sums of the flags (redundant); flags explain better; no accuracy loss |
| 6 | Alert threshold **0.15**, set in params.yaml | Balances alert volume vs precision; a business decision, changeable without code |
| 7 | Explanations = **what-if vs a typical patient** | Shows clinicians the top reasons in plain words; works for any model type |
| 9 | Accuracy, precision, recall, F1 and confusion matrix **reported but not used for selection**; F1 cut-off chosen on training out-of-fold predictions | With 81% untreated, "always not treated" is 81.3% accurate and useless; choosing a cut-off on the test set would inflate F1 |
| 10 | **Optuna** run as a second tuner | Matches HyperOpt within 0.002 ROC-AUC — tuning is not the bottleneck |
| 8 | **Benchmarked 6 model families with HyperOpt** (XGBoost, LightGBM, RF, MLP, GB, LR) | Best challenger (XGBoost) only +0.006 ROC-AUC over 25 splits — below the 0.01 margin and within noise; LR kept |

**Results (holdout, 514 patients):** Logistic Regression ROC-AUC 0.693, CV 0.724 (Gradient Boosting 0.710,
CV 0.725 — a tie on CV, so Logistic Regression is kept). Probabilities are well calibrated (avg 19.1% predicted
vs 18.7% actual). At threshold 0.15, 90% of alerts point at patients with no Drug A recorded (vs 81% baseline)
and the alerts reach 53% of them. Strongest drivers: place of diagnosis, age, physician state and specialty.

### Step 3 in plain language

**What the model does.** For every eligible patient, at the moment of diagnosis, it estimates the chance
(0–100%) that the doctor will prescribe Drug A. If that chance is below 15%, the alert fires.

**How we built it.** We showed the model the "summary cards" of patients diagnosed up to 25 June 2022 and
whether each got Drug A. It learned which patterns go with treatment. Then we tested it on patients
diagnosed *after* 25 June, which it had never seen — like a final exam with new questions.

**Why this model.** We tried a simple model (logistic regression — essentially a weighted checklist) and a
complex one (gradient boosting — hundreds of small decision trees). They scored the same. We chose the
simple one because a doctor can be told exactly *why* a patient was flagged, it's easy to audit, and its
percentages can be trusted.

**How good is it.** If you picked a treated and an untreated patient at random, the model ranks the treated
one higher about 68% of the time (50% would be guessing). Not perfect — doctors decide based on things not
in the data — but useful: when it fires, it is right about the patient being untreated 9 times in 10,
compared with 8 in 10 if we alerted everyone, and it concentrates on the settings where treatment gaps are
largest.

**Did we try fancier models?** Yes — XGBoost, LightGBM, Random Forest and a neural network, each
automatically tuned with HyperOpt (a smart search that tries 30 settings per model). On one test set
XGBoost looked slightly better, but when we repeated the comparison on 25 different splits of the data its
advantage shrank to half a point — no bigger than random variation. The neural network did worst (too little
data for it). So the limit is what the data can tell us, not the algorithm: to do better we need richer
information (e.g. symptom severity, the doctor's past prescribing), not a more complex model.
Details: `reports/model_benchmark.md`.

**What about accuracy?** Because 8 in 10 eligible patients weren't treated, a "model" that always answers
"not treated" is right 81% of the time while finding nobody — so accuracy flatters useless models. What
matters for the alert is: when it fires, is it right (precision **90%**), and how many untreated patients does
it reach (recall **53%**)? We report accuracy anyway, next to that do-nothing baseline, so the comparison is
honest. Details: the "Accuracy, precision, recall and F1" section of `reports/model_report.md`.

**What drives it.** Where the patient was diagnosed matters most: patients diagnosed in hospitals, ERs and
labs are much less likely to get Drug A than those seen in a doctor's office or by telehealth. Age (older →
more likely treated), the doctor's state and specialty (ER doctors treat less than family doctors) follow.

**Example alert explanation.** *"Likelihood of treatment 10%. Lowers it: diagnosed in the emergency room
(−12 points), not immunocompromised (−2 points)."*


## Step 4 – API and UI

Full details: `docs/architecture.md`, `docs/api.md`, `docs/adr/0003-application-architecture.md`.

| # | Decision | Why |
|---|---|---|
| 1 | **Monorepo, two services** (FastAPI API + React UI) | Shared feature code for training and serving, one CI; UI and model deploy and scale separately; no 3+ service overhead for a small team |
| 2 | **Eligibility computed by the API**, never accepted as input | A client bug can't alert on ineligible patients; one auditable rule |
| 3 | Patient data = cleaned case-study tables, scored at startup | Stand-in for the EMR; replaceable behind `PatientRepository` |
| 4 | Clinician actions stored with **model version and likelihood** | Feedback loop: measures alert usefulness and creates labels for retraining |
| 5 | **Degraded mode** instead of crash when model/data missing | `/health` explains, scoring returns 503 with the fix — easier operations |
| 6 | UI shows likelihood as a **lab-style reading** with threshold | Familiar to clinicians; red used only for the alert flag |
| 7 | Actual treatment outcome **not shown** in the UI | At diagnosis time it's unknown; showing it would mislead |
| 10 | **Model history + comparison in the UI**: each training run appends to `models/history.jsonl`; *About the model* shows serving-model metrics with change vs previous version and all versions; quality gate thresholds in `params.yaml` | Anyone can see whether a retrained model is better or worse, and why (e.g. a threshold change); CI, history and UI share one definition of "good enough" |
| 9 | Reviewer **signs in once** (name shown in the header, stamped on every action); API **requires** a name — no "demo.user" default | Usable and auditable: the history says who did what. Production: identity from hospital SSO, not typed |
| 11 | **Treatment-window countdown** (symptom onset → diagnosis vs 5 days, from `params.yaml`) and **interaction warning** (contraindication level ≥ 3 = high) on every patient; worklist sort "most urgent window" and a filter to hide high interaction risk | The Instructions say Drug A must start within 5 days of symptoms and that contraindicated medications matter; showing both helps the clinician act on the right patients first. Information only: they don't change who is alerted, so the rule stays the one agreed |
| 12 | **Alert threshold simulator** (precision/recall per threshold on the holdout, alert count on today's patients) | Choosing the threshold is a business decision; leads can see the trade-off themselves. It is read-only: the live value changes in `params.yaml` through a reviewed PR |
| 13 | **Outcomes dashboard** from recorded actions (latest action per flagged patient) | Measures whether alerts lead to prescriptions and why not — the feedback loop for the model and the threshold. Demo actions are clearly labelled synthetic |
| 8 | Every alert shows a **"Why this patient is flagged" checklist** (diagnosed, age ≥ 12, high risk + which condition, likelihood < 15%), built from an `eligibility` object returned by the API | Clinicians see the rule applied to *this* patient without working it out; the server owns the rule so the explanation can't drift from it |

### Step 4 in plain language

**The API** is the "engine room". Any system — our UI, or the hospital's EMR — sends it a patient's details
and gets back: the chance this patient gets Drug A, whether they qualify, whether to alert, and the main
reasons. It checks every request (a typo or impossible age gets a clear error), logs every call, and reports
its own health.

**The UI** is what a care coordinator uses. On the left: the list of flagged patients, least likely to be
treated first, filterable by status, place and doctor specialty. Click a patient and the right side shows
their likelihood like a lab result ("4% — Low", with the 15% alert line marked), *why* (e.g. "diagnosed in the
emergency room −5 points"), their key facts, and buttons to record what happened: prescribed, not appropriate,
patient declined, dismissed. Recording an action updates the counts at the top and moves the patient out of
the open list. A second tab lets anyone try a hypothetical patient; a third explains the model in plain words.

**Three more helpers.** Each patient shows how much of Drug A's 5-day window was left when they were
diagnosed ("Last day", "2 days left", "Window passed") and a warning if they take a medication that may
interact with Drug A. The *Outcomes* tab answers "are the alerts working?": of the alerts someone acted on,
how many led to a prescription, and the most common reasons they didn't (e.g. "severe renal impairment" —
something the model can't see). The *Alert threshold* tab has a slider: move it from 15% to 25% and you see
that about 560 more patients would be alerted, they'd reach 74% of untreated patients instead of 53%, but a
slightly smaller share of alerts would be right (88% instead of 90%). It only shows the effect; changing the
real threshold is a reviewed change to the settings file.

**Why two pieces instead of one.** The screen and the engine change for different reasons and at different
speeds. Keeping them separate (but in one code repository) means each can be updated or scaled on its own,
without the complexity of splitting the system into many small services.


## Step 5 – Docker

Full details: `docs/deployment.md`.

| # | Decision | Why |
|---|---|---|
| 1 | **One Python image for pipeline and API**, different commands | Training and serving run identical code and library versions |
| 2 | **Pipeline as a one-off compose service**; API waits for it to succeed | Training is separate from serving (the API never trains); the system comes up trained with one command |
| 3 | Model and data shared through **read-only volumes** | API can't modify its inputs; a retrain replaces them cleanly |
| 4 | **UI built in Node, served by nginx**, which also proxies `/api` | Small final image, one origin for the browser, no CORS in production |
| 5 | **Non-root** containers, **healthchecks**, env-var config, **.dockerignore** | Production hygiene: least privilege, orchestrator-ready, same image everywhere, small images |
| 6 | **Smoke test module inside the image** | Proves the containerised API works (`docker compose exec api ...`); reusable in CI |
| 7 | `DRUG_A_ALERT_HOME` sets the project root | An installed package (site-packages) still finds params.yaml, data and models |

### Step 5 in plain language
Docker packages each part of the system with everything it needs, so it runs the same on any computer or
server. `docker compose up --build` starts three boxes in order: one that prepares the data and trains the
model then stops, the API that serves predictions (only once training succeeded), and the website (only once
the API is healthy). A built-in check (`smoke_test`) proves the API works from inside its box.


## CI/CD

Full details: `docs/ci-cd.md`.

| # | Decision | Why |
|---|---|---|
| 1 | Four CI jobs: backend, pipeline, frontend, then containers | Fast feedback in parallel; containers only built once code is known-good |
| 2 | **Model quality gate** in CI (ROC-AUC ≥ 0.65, alert precision ≥ 85%) | A code or rule change that quietly makes the model worse fails the build, like a failing test |
| 3 | Real images built and **smoke-tested in CI** | Proves the shipped artifact works, not just the source code |
| 4 | Images tagged with the **commit SHA** | Every deployment traces to exact code; rollback = redeploy previous SHA |
| 5 | ruff lint + format enforced; formatting applied once in its own commit | Style is automatic, not a code-review topic; behaviour changes stay readable in diffs |
| 6 | Fail on `FutureWarning`, not every warning | Catches library changes that will break us (sklearn `C`→`alpha`) without noise from harmless deprecations |
| 7 | Dependabot, PR template, optional pre-commit | Dependencies stay current and tested; every PR answers the same quality questions |

### CI/CD in plain language
Every time someone proposes a change, GitHub automatically checks it: the code style, all the tests, a full
retraining of the model (which must still be at least as good as agreed), and the real Docker containers
started and tested. Only if everything passes can the change be merged. This means mistakes are caught by
machines in minutes, not by users in production.
