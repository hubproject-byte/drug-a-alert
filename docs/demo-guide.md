# Demo guide: Drug A Treatment - Review

A presenter's guide for walking stakeholders through the whole solution: the deck first, then a live demo,
then everything the deck does not cover, then the "why" behind every major decision.

**How to use it.** Each deck slide has *what to say* (a short script in plain language), *terms to explain*
and *likely questions*. Part D is a glossary you can point back to, Part E answers the "why did you…?"
questions, and Part G is a one-page cheat sheet of every number.

| Part | Content | Time |
|---|---|---|
| [Before the demo](#before-the-demo) | Setup checklist | 10 min before |
| [A. The deck, slide by slide](#part-a--the-deck-slide-by-slide) | 17 slides | ~20 min |
| [B. Live demo](#part-b--live-demo-click-by-click) | The app, tab by tab | ~10 min |
| [C. What the deck doesn't cover](#part-c--what-the-deck-doesnt-cover) | Cleaning, features, API, versioning, CI, Docker, monitoring, new UX | for Q&A / deep dives |
| [D. Glossary](#part-d--glossary-the-terms-in-plain-language) | AUC, precision, recall, F1 and more | reference |
| [E. All the whys](#part-e--all-the-whys) | Every decision and its reason | reference |
| [F. Tough questions](#part-f--tough-questions-and-honest-answers) | Limitations, answered honestly | reference |
| [G. Numbers cheat sheet](#part-g--numbers-cheat-sheet) | Every number on one page | keep open |

> **One-sentence pitch.** "Eight in ten patients who qualify for Drug A have no Drug A recorded; this system
> prompts a care-team review at the moment of diagnosis for those likely to be missed, shows why, and learns
> from what the reviewer decides."

> **Opening line (from Murugan's review notes).** "I approached this as a clinical workflow and data quality
> problem first, then as a modelling problem."
>
> **Closing line.** "My main design decision was to be precise about what the data supports. I built a working
> path from prepared data to model scoring and human review, and made the assumptions and limits visible."

---

## Before the demo

**Start the app (pick one).**

```powershell
# Option 1: Docker (one command) - UI on http://localhost:8080, API docs on http://localhost:8000/docs
docker compose up --build

# Option 2: without Docker - UI on http://localhost:5173
.venv\Scripts\Activate.ps1
python -m drug_a_alert.pipeline all                    # clean -> features -> train (~15 s)
uvicorn drug_a_alert.api.app:app --reload              # terminal 1
cd frontend; npm run dev                               # terminal 2
```

**Prepare the Outcomes tab (optional).** With the API running:

```powershell
python -m drug_a_alert.api.demo_seed     # records 150 synthetic actions as user "demo-seed"
```

The app labels them as synthetic. Say so out loud too. To reset afterwards, stop the API and delete
`data/app/actions.db`.

**Have these open in tabs:**

1. The deck.
2. The UI, signed in with your name.
3. `http://localhost:8000/docs`, the interactive API.
4. `reports/model_report.md` on GitHub.
5. The GitHub Actions page showing a green PR.

**Patients worth showing**

| Patient | Why |
|---|---|
| **2540** | Age 15, immunocompromised, seen in the ER by a physician assistant, **1%** likelihood. The textbook case the alert is for: eligible, high risk, easy to overlook |
| **3609** | Age 78, five high-risk conditions, independent lab, **1%**, **last day** of the treatment window. Shows urgency sorting |
| Score-a-patient example | Age 78, female, immunocompromised + heart disease, internal medicine, Texas, Medicare, 2 symptoms, 3 days from first symptom, no interacting medication, 4 visits. Change the place: telehealth at home **30%**, office **21%**, ER **7%** (alerted). Shows the place effect live |

**Deck vs app.** The deck predates the Outcomes tab, the Alert threshold tab and the treatment-window and
interaction warnings, so show those live (Part B).

**Credit the review.** The label and history rules were tightened after Murugan's review of the design:
TARGET counts Drug A only on or after the diagnosis date, and model history stops the day before diagnosis.
The model improved slightly with them. Say so when you reach slide 6.

---

## Part A — The deck, slide by slide

### Slide 1 — Cover: "Drug A Treatment - Review"

**Say:** "I approached this as a clinical workflow and data quality problem first, then as a modelling problem.
The goal is to help a care team review patients with Disease X who appear eligible for Drug A but have a low
likelihood of recorded treatment. The model does not decide eligibility or recommend treatment. I'll walk
through the data and what it can and can't support, the features, model choice and evaluation, the product,
sizing and how I'd run it safely in production, and how I'd lead the team."

**Framing to land early:** the model doesn't decide anything. It helps a clinician *prioritise* attention.
The clinician always decides.

### Slide 2 — The problem: "8 in 10 eligible patients had no Drug A recorded"

**On the slide:** 2,678 eligible Disease X patients; 2,187 (82%) had no Drug A after diagnosis; Drug A only works if
started within 5 days of symptoms.

**Say:** "Drug A is a treatment with a short window: it has to start within five days of the first symptoms.
In this data, 2,678 patients qualified, and 82% of them had no Drug A recorded after their diagnosis. Every one of those is a missed
chance, and the window closes fast. So the alert has to fire at the moment of diagnosis, inside the EMR,
while there's still time."

**Terms:** *EMR*, the electronic medical record, the system doctors use. *Eligible*, which the next slide defines.

**Likely questions:**
- *"Is 82% untreated necessarily bad?"* Not every one is a mistake. Some have valid reasons, such as
  interacting medications or kidney problems. That's why the alert asks the clinician to *review*, records
  their reason, and the Outcomes tab tracks those reasons.

### Slide 3 — The alert: "A review alert fires only when all three are true"

**On the slide:** diagnosed with Disease X **and** eligible (age 12+ and high risk: 65+ or a high-risk
condition) **and** likelihood of treatment below 15%. The 4-row patient-group table.

**Say:** "Three conditions, all required. First, a Disease X diagnosis: that's the moment we can act.
Second, eligibility from the brief: 12 or older and high risk, where high risk means 65 or older, or at least
one high-risk condition. Third, the model says this patient is unlikely to be treated, below 15%. Eligible
patients who are already likely to be treated don't need an alert. That's how we avoid alert fatigue. And
the line under the table matters: the alert asks a person to review. The model doesn't diagnose, decide
eligibility, prescribe, or prove that treatment was missed. Eligibility is a clinical rule kept separate
from the model."

**Walk the table:**

| Patient | Eligible? | Alert? |
|---|---|---|
| Under 12, any conditions | No, too young | Never |
| 12–64, no high-risk condition | No, not high risk | Never |
| 12–64 with a high-risk condition | Yes | Yes, if likelihood < 15% |
| 65+ | Yes, on age alone | Yes, if likelihood < 15% |

**Likely questions:**
- *"Does a 40-year-old diabetic without Disease X get an alert?"* No. Without a Disease X diagnosis there's
  nothing to treat.
- *"Are all 65+ patients alerted?"* No. They're eligible on age alone, but only alerted if they're also
  unlikely to be treated.
- *"Why 'age ≥ 12' when the brief says 'over 12'?"* It's a stated assumption (documented). Age is computed as
  diagnosis year minus birth year, so a "12" may already be 12 or 13. Easy to change in `params.yaml`.

### Slide 4 — Data: "From 115,041 events to 1,328 alerts"

**On the slide:** the funnel, 115,041 events → 4,020 Disease X patients → 2,678 eligible → 1,328 flagged.
53 spellings → 25 values; 233 duplicates removed; validation on every run.

**Say:** "The raw data is a log of medical events: conditions, symptoms, medications, treatments. After
cleaning, 115 thousand events. 4,020 patients have Disease X, 2,678 are eligible, and 1,328 of those are
flagged today. Two cleaning fixes mattered most. The same thing was spelled differently ('cough' and
'COUGH'), so 53 spellings collapse to 25 real values. And 233 duplicate rows would have made patients look
sicker than they were. Every run validates the data, and the pipeline stops instead of training on bad data."

**Likely questions:**
- *"Why does spelling matter?"* To a computer, "cough" and "COUGH" are different. Counts and features would
  split in two.
- *"What does validation check?"* Event and insurance types are from the allowed list, every patient and
  doctor ID exists, and no event is dated in the future.

### Slide 5 — Requirements vs data: "What the brief asks, and what this data can support"

**On the slide:** a table of five gaps between the brief or the label and the data, each with how it's
handled. The 5-day rule is highlighted.

**Say:** "Before modelling I checked what the data can actually support. The brief says Drug A must start
within 5 days of symptom onset, but the data has no onset date, only dated symptom records. So the 5-day
rule can't be verified. I kept it as an estimate for the clinician: the earliest recorded symptom in the
14 days before diagnosis, labelled as an estimate, and it doesn't change who is alerted or what counts as
treated. There are no episode IDs, so the first Disease X record is the index. There are no times, so
history stops the day before diagnosis and same-day Drug A counts. The label only means a Drug A record
exists. And eligibility uses what's recorded: birth year and six conditions. So the results measure
agreement with recorded treatment, not the rate of clinically missed treatment."

**Likely questions:**
- *"Should you keep the 5-day rule at all?"* Yes, as context, not as a rule. It's the most important timing
  fact in the brief and helps a reviewer prioritise ("last day" vs "window passed"). Dropping it would hide
  the rule; putting it in the label would claim precision the data doesn't have. With real onset dates the
  same field becomes exact.
- *"What would fix these gaps?"* Event timestamps, episode identifiers, a recorded symptom-onset date,
  medication order and administration status, and structured eligibility factors.

### Slide 6 — Features: "One row per patient, as it stood at diagnosis"

**On the slide:** anchored on diagnosis; nothing from the future (only records before the diagnosis date);
all 6 conditions count; target = Drug A on or after diagnosis; feature groups: access, risk factors, how sick
now, timing, barriers, engagement.

**Say:** "The model needs one row per patient: the model table. Each row describes the patient *as they
were at the moment of diagnosis*, because that's when the alert fires. Nothing after that moment is allowed
in, or the model would be cheating. In fact we stop at the day *before* diagnosis: the data has dates but
no times, so we can't tell what happened first on the diagnosis day. And a patient counts as treated only if
Drug A is recorded on or after the diagnosis. Murugan's review suggested both rules; the model got slightly
better with them. I grouped the features by the question each answers: can they access the
drug (insurance), which risk factors they have, how sick they are now (symptoms in the 14 days before diagnosis,
breathing difficulty), timing (days since first symptom, against the 5-day window), barriers (interacting
medications), and engagement (healthcare visits last year)."

**Terms:**
- *Feature*: one input column, such as age.
- *Target*: what we predict. Here it's "was Drug A recorded on or after the diagnosis date?"
- *Leakage*: using future information. See Part D.

**Likely questions:**
- *"Why count all 6 conditions as high risk?"* The Data Dictionary defines every condition in the data as
  high risk. The brief names 4 and mentions others. Disease X itself is excluded, because everyone in scope
  has it, so it would make everyone "high risk". A stricter 4-condition count is also built, as a sensitivity
  check.
- *"The exercise asked for 2 extra features; why 15?"* See Part C.2.

### Slide 7 — Model choice: "Six model families tested; the simplest kept"

**On the slide:**
- Trained on eligible patients only (0.72 vs 0.69).
- Tested on the future: trained up to 25 Jun 2022, tested on the 514 patients after.
- Simplicity wins ties: a margin of 0.01 on training-period cross-validation.
- The benchmark table. XGBoost led by only +0.006 across 25 splits.

**Say:** "Three choices protect the honesty of the result. One: train only on eligible patients. Including
children, who are never treated, makes the score look better (0.72) without helping the decision we make.
Two: test on the future. We train on older diagnoses and test on the newest 514, exactly like production.
Three: keep the simpler model unless a challenger beats it by more than 0.01 on cross-validation in the
training period. The test set is only for reporting. Then we tried six model families, each tuned
automatically. LightGBM, Random Forest and XGBoost came out a little ahead on one test, but across 25
different splits the best, XGBoost, led by only 0.006, which is within noise. So we kept
logistic regression: equally accurate, and fully explainable to clinicians. Every model hits about 0.70. The
limit is the information in the data, not the algorithm."

**Terms:** ROC-AUC, holdout, cross-validation, HyperOpt/Optuna, hyperparameters. All in Part D.

**Likely questions:**
- *"Why not use XGBoost anyway, if it's a bit better?"* +0.006 is noise (it beat LR in 18 of 25
  splits). In exchange we'd lose simple explanations, calibration out of the box and a tiny,
  millisecond-fast model. The benchmark re-runs in minutes; if richer data opens a real gap, we switch.
- *"What's a 'single test' vs 'average over 25 splits'?"* See Part D: *cross-validation*.
- *"Did the rule change?"* Yes, and say so. It used to compare models on the single test set. After the
  stricter rules, Gradient Boosting led there by 0.017 while 25 splits showed a tie, so the rule now uses
  training-period cross-validation, which is the honest choice. ADR 0002 records the change and its date.

### Slide 8 — Results: "In 9 of 10 alerts, no Drug A was recorded"

**On the slide:** 90% vs 81%; ROC-AUC 0.69; average prediction 19.1% vs actual 18.7%; at 15%, 48% of
eligible patients alerted, reaching 53% of the untreated.

**Say:** "On patients the model never saw: 90% of alerts point at someone who truly wasn't treated. If we
alerted every eligible patient, that would be 81%, so the model adds about 9 points of precision. ROC-AUC
0.69 means that if you pick a random treated and a random untreated patient, the model ranks them correctly
69% of the time. And the percentages are trustworthy: it predicts 19.1% on average, and 18.7% actually were
treated. At the 15% line, 48% of eligible patients are alerted, and those alerts reach 53% of all
untreated patients. That threshold is a business setting, not a code change."

**Likely questions:**
- *"0.69 sounds low."* It's moderate, and honest. Prescribing depends on things the data doesn't record
  (patient preference, the doctor's judgement). The model is a prioritisation aid: it raises alert precision
  from 81% to 90% and puts attention where gaps are biggest. See Part F.
- *"Why only half of the untreated reached?"* That's the threshold trade-off: reaching more means more
  alerts and lower precision. Show the Alert threshold tab (Part B).

### Slide 9 — Accuracy, precision, recall, F1: "Accuracy hides the gap"

**On the slide:** baseline "always not treated" 81.3% accuracy, 0% recall; default 0.50 cut-off 79.6%
accuracy, 2.1% recall; F1-optimal 0.19 cut-off: 63.2% accuracy, 64.6% recall, F1 0.40. The alert view:
precision 89.5%, recall 53.1%, F1 0.67. The confusion matrix: 222 / 26 / 196 / 70.

**Say:** "Here's why we don't lead with accuracy. 81% of patients aren't treated, so a model that always
says 'not treated' is 81.3% accurate and is useless: it finds nobody. Accuracy rewards doing nothing. So we
measure ranking with ROC-AUC, and measure the alert with precision and recall. From the alert's point of
view, of the 248 alerts on the test set, 222 were right and 26 were patients who did get treated. We missed
196 untreated patients, and stayed correctly quiet for 70."

**Walk the confusion matrix:**

| | Not treated (truth) | Treated (truth) |
|---|---|---|
| **Alert** | 222 correct alerts | 26 unnecessary alerts |
| **No alert** | 196 missed | 70 correctly quiet |

Precision = 222 ÷ (222 + 26) = 89.5%. Recall = 222 ÷ (222 + 196) = 53.1%.

**Likely questions:**
- *"Why is the F1-optimal cut-off chosen on training data?"* Choosing it on the test set would tune to the
  answer key and inflate the score.
- *"Why two different 'positive classes'?"* The model predicts *treated*; the alert targets *not treated*.
  Both views are reported so nothing is hidden.

### Slide 10 — Drivers: "Where a patient is diagnosed matters most"

**On the slide:** share treated by place: telehealth at home 37.9%, … inpatient hospital 1.4%. Same patient
in three places: 30% / 21% / 7% (alerted in the ER). ER doctors 12% vs family/internal medicine 27%.

**Say:** "The strongest signal is *where* the diagnosis happens. Telehealth and office patients get Drug A
far more often than ER, lab or hospital patients. The same 78-year-old with the same conditions: 30% via
telehealth at home, 21% at an office, 7% in the ER, which puts her below the alert line. That's actionable for the brand and clinical teams:
the gap is concentrated in acute settings."

**Terms:** *permutation importance* (Part D). Place of diagnosis drops ROC-AUC by 0.099 when shuffled, about
5× the next feature (age).

**Likely questions:**
- *"Does the ER cause lower treatment?"* Not necessarily. These are associations. ER patients may be sicker,
  referred elsewhere, or treated outside this data. See Part F.

### Slide 11 — The product: "Every alert explains itself"

**On the slide:** patient 2540 at 1%; read like a lab result; worklist most urgent first; clinicians record
the outcome.

**Say:** "Clinicians won't act on a black box. Each patient shows the likelihood the way a lab result is
shown: a value, a flag, and the 15% line. Then a checklist of the exact rule applied to *this* patient:
diagnosed, age 12+, high risk and why, likelihood below 15%. Then the main drivers in plain words. The
worklist puts the least likely to be treated first. The clinician records what happened (prescribed, not
appropriate, patient declined, dismissed), signed by name and stored with the model version."
→ Switch to the live demo here (Part B), or at the end.

### Slide 12 — Architecture: "One repository, two services, one source of truth"

**On the slide:** monorepo, API + UI; same feature code everywhere; rules live on the server; fails safe and
visible.

**Say:** "One repository with two services: the API that scores and explains, and the web app clinicians
use. They deploy and scale separately, without the overhead of microservices. Training and real-time scoring
use the same feature function, and a test proves they give identical results. The rules (eligibility,
threshold) live on the server, read from one settings file. A caller can't send 'eligible = true'. And it
fails visibly: if the model is missing, the API starts in a degraded mode that says what to fix, instead of
crashing."

**Terms:** *monorepo*, *microservices*, *training/serving skew*, *degraded mode* (Part D).

### Slide 13 — Sizing: "Small to run, even for a large health system"

**On the slide:** a worked load calculation and a starting footprint (API, database, training, storage).

**Say:** "A quick sizing before production. The case data has about 44 Disease X diagnoses a day, which gives
about 15 review alerts a day at the 15% threshold. That's the care team's workload, and the real threshold
should be agreed against review capacity. For infrastructure, assume a large health system with 10,000
diagnoses a day: about 0.12 requests a second, or 1.2 at a tenfold peak. One API worker measured about 25
milliseconds a prediction, around 39 a second, so one worker has about thirty times the headroom. Two small
containers in two zones are for availability, not load. Postgres for actions grows by about a gigabyte a year,
and training is an offline batch job: ten seconds today, under an hour for a million patients."

**The arithmetic, if asked:**

| Item | Calculation | Result |
|---|---|---|
| Review alerts a day (case data) | 1,328 flagged ÷ 91 days | ≈ 15 |
| Average load (large system) | 10,000 ÷ 86,400 s | ≈ 0.12 requests/s |
| Peak load | × 10 | ≈ 1.2 requests/s |
| One worker | 1 ÷ 25 ms (measured p50; p95 29 ms) | ≈ 39 requests/s |
| Headroom | 39 ÷ 1.2 | ≈ 30× |
| API memory | measured per process | ≈ 390 MB (allow 1 GB) |
| Action storage | ~3,300 alerts/day × 365 × ~1 KB | ≈ 1.2 GB/year |
| Training | ~10 s for 2,700 eligible patients, roughly linear | < 1 hour for 1M patients (estimate) |

**Likely questions:**
- *"Why two containers if one is enough?"* Availability: one per zone, so a restart or zone outage doesn't
  stop alerts. Normal care continues anyway if the service is down (the UI shows "unavailable", never a low
  score).
- *"Cloud?"* The same plan maps to AWS managed services (API Gateway, Lambda, SageMaker endpoint) or to
  portable containers on Kubernetes; keep the logic in the app so the platform stays a choice.
- *"Costs?"* Smallest standard tiers; the real cost driver is EMR integration and people, not compute.

### Slide 14 — Delivery: "Every change is tested end to end before it merges"

**On the slide:** `docker compose up`; four CI gates; everything versioned; path to production.

**Say:** "One command starts everything: a container trains the model, then the API starts, then the UI.
Every pull request passes four automatic gates:
1. Lint and format.
2. All tests with coverage of at least 75%.
3. A full retrain that must still reach ROC-AUC 0.65 and 85% alert precision.
4. The real containers started and smoke-tested.

We version the data snapshot, feature logic, model, eligibility rules, threshold and software release, so
every result can be traced. Every prediction and every clinician action carries the model version. Retraining
creates a candidate, never a release: it goes through approval, then shadow scoring or a limited rollout,
with a tested rollback to the prior approved model."

### Slide 15 — Leading the team: "A small team that owns the alert end to end"

**On the slide:** roles (tech lead, ML ×1–2, backend, frontend, shared MLOps, partners); standards enforced
by machines; review rules; ship in week one; grow people deliberately.

**Say:** "Five or six people, small enough that everyone understands the whole system. Clinicians and the
brand team are partners in every sprint demo, not just stakeholders. Machines enforce style, tests, model
quality and containers, so human review focuses on correctness and clinical sense. PRs are small and
reviewed within a day. Rule changes need two approvals plus clinical sign-off. A new engineer ships a
change in week one, and people grow through 1:1s, pairing across ML and software, and rotating ownership."

**Optional, if asked about tools (it's in the speaker notes):** "I used Claude, an AI assistant, to help
implement and explain parts of the prototype. I own the design choices and assumptions, and I can walk
through or change any of the code." Murugan's own notes include the same kind of statement; keep it or drop
it as you prefer.

### Slide 16 — Next steps: "The first 90 days, and what to watch"

**Say:** "First month: agree success metrics, the threshold and review capacity with clinical and operations
partners, and add sign-on, Postgres and staging. Second month: integrate at one pilot site, with dashboards for service, drift and outcomes.
Third month: go live at a conservative threshold and review outcomes weekly. Three honest risks:
- Moderate accuracy: the model prioritises, the clinician decides.
- Only three months of data, for a new drug whose prescribing changes fast: monitor and retrain monthly.
- The label is not the truth: a Drug A record isn't proof of care. Onset dates and episode IDs would help most."

### Slide 17 — Summary

**Say:** "My main design decision was to be precise about what the data supports, and to put a person in the
loop for every alert. 1,328 flagged for review;
9 in 10 alerts point at someone with no Drug A recorded; four automated gates on every change. Code, docs and the
model report are on GitHub. Questions?"

---

## Part B — Live demo, click by click

Five tabs: **Worklist · Outcomes · Alert threshold · Score a patient · About the model**.

### 1. Sign in and header (30 s)
- Enter your name once. "Every action is stamped with who did it. In production this comes from hospital
  single sign-on."
- Header: **open alerts**, flagged of eligible, actioned. "This is the team's to-do count."

### 2. Worklist (3 min)
- "Flagged patients, least likely to be treated first."
- Filters: status, place of diagnosis, physician specialty.
- **Sort by → Most urgent treatment window.** "Patients diagnosed on the last day of Drug A's 5-day window
  come first."
- **Window column:** *Last day*, *2 days left*, *Window passed*, *Onset unknown*.
- **Hide high interaction risk:** "Patients on a high-level interacting medication are often valid
  'not appropriate' cases; a coordinator can focus on the rest."

### 3. Patient panel (3 min): open patient 3609, then 2540
1. **Likelihood like a lab result:** "1%, Low, with the 15% alert line marked."
2. **Treatment-window notice (estimate):** "Diagnosed on day 5 after the first recorded symptom, the last day
   Drug A can start. It's labelled an estimate because the data has no onset date (slide 5)."
3. **Interaction warning** (if present): "High-level contraindicated medication on record: check
   interactions."
4. **Why this patient is flagged:** the four ticks. "The exact rule, applied to this patient."
5. **What drives the likelihood:** "Compared with a typical eligible patient: independent lab −3 points,
   unknown specialty −1." The points look small because she's already near 0%; the curve flattens there.
6. **Record action:** choose *Not clinically appropriate*, type a reason, *Record action*. "Saved with my
   name, the model version and the likelihood at that moment. The open count drops by one." The panel then
   shows "Alert closed" with an **Update outcome** button: outcomes can change, and every change is kept.

### 4. Outcomes (2 min)
- "Are the alerts working?"
- Tiles: alerts actioned, **alert acceptance** (prescribed ÷ actioned), not appropriate, still open.
- Outcome bars; **reasons for not prescribing**. "These reasons are gold: 'severe renal impairment' is
  something the model can't see. They tell us which data to add next."
- By place of diagnosis; recent actions.
- **Say clearly:** "These 150 actions are synthetic demo data. The banner says so."

### 5. Alert threshold (2 min)
- "The threshold is a business decision, so leads should see the trade-off themselves."
- Move the slider from 15% to **25%**:
  - **1,892** patients alerted (+564);
  - precision **88.0%** (−1.5 points);
  - recall **73.7%** (+20.6 points).
- Move it to 10%: fewer, more precise alerts that reach fewer untreated patients.
- "This page only explores. Changing the real threshold is a reviewed change to `params.yaml`."

### 6. Score a patient (1 min)
- Enter age 78, female, immunocompromised + heart disease, internal medicine, Texas, Medicare, 2 symptoms,
  3 days from first symptom, no interacting medication, 4 visits. Switch the place between telehealth at
  home / office / ER: **30% / 21% / 7%**. In the ER she drops below 15% and the result says she'd be alerted.
- "This is what the EMR would send the API at diagnosis, in real time."

### 7. About the model (1 min)
- The serving model's test metrics, **change vs the previous version**, and every trained version with its
  quality-gate result.
- "If someone retrains and the model gets worse, it's visible here and CI blocks it."

### 8. API docs (optional, 1 min): `http://localhost:8000/docs`
- Run `POST /api/v1/predict` with **Try it out**. "Self-documenting contract for the EMR integration team."

---

## Part C — What the deck doesn't cover

### C.1 Data cleaning (Step 1), in full

| Issue | Decision | Why |
|---|---|---|
| Mixed case (`cough`/`COUGH`): 53 values → 25 | Trim + upper-case all text | One concept = one value |
| 233 duplicates (152 exact + 81 after case fix) | Drop | Duplicates inflate counts |
| ~9.6k rows with no doctor (mostly labs) | Keep | They still record real conditions |
| ~15.8k blank + ~6.9k `UNASSIGNED` locations | Both → `UNKNOWN` | Same meaning; one clear category |
| Double spaces in place names | Collapse | Avoid near-duplicate categories |
| Physician gender/birth year mostly empty | Dropped | Too sparse, not required |
| Physician state missing for 2 doctors | `UNKNOWN` | Keep their patients |
| Patients born 2020–2022 | Kept | The eligibility rule excludes them from alerts |

The 25 clean values are 7 conditions, 14 symptoms, 3 contraindication levels, and Drug A.

### C.2 The model table and the 15 extra features (Step 2)

**Why a model table at all?** Models learn from one row per example. The raw data is many events per
patient; the model table turns each patient's history into one row describing them *at diagnosis*. It's
also the hand-off point between data and modelling, and a readable deliverable (`deliverables/model_table.csv`).

**How it's built:**
1. Take the earliest Disease X record as the diagnosis date.
2. Keep only events before that date (the data has no times, so same-day order is unknown); symptoms from the 14 days before.
3. Compute each feature per patient.
4. TARGET = 1 if Drug A is recorded on or after the diagnosis date (same day counts).

**Why 15 extra features when 2 were asked for?** Each answers a different question about *why* someone might
not be treated (access, risk, severity, timing, barriers, engagement). Several are needed by the UI to
*explain* alerts. And the model ignores features that don't help. More candidates cost little, and an
unexplained alert costs trust.

| Feature | Plain meaning | Why it may matter |
|---|---|---|
| INSURANCE_TYPE | How the patient pays | Eligible patients: Medicare 19.8% treated vs Medicaid 15.8% |
| HAS_DIABETES … (×6) | Which conditions | Explains *which* risk factor, not just how many |
| NUM_BRIEF_CONDITIONS | Count of the 4 conditions the brief names | Stricter reading of the brief, as a check |
| NUM_SYMPTOMS | Different symptoms in last 14 days | Visibly sicker patients may get more attention |
| DAYS_SYMPTOM_TO_DX | Days from first symptom to diagnosis | Drug A's 5-day window |
| HAS_DIFFICULTY_BREATHING | Most alarming symptom | May trigger treatment, or a hospital referral instead |
| CONTRAINDICATION_LEVEL | Highest interacting medication (0–3) | A valid reason a doctor may avoid Drug A |
| NUM_VISITS_PRIOR_YEAR | Days with care in the past year | Engaged patients get faster follow-up |
| IS_HIGH_RISK / IS_ELIGIBLE | The brief's rules | Decide who *can* be alerted (rules, not model inputs) |

**Production thinking:**
- **Stages** (clean → features → train) hand off through Parquet, so a rule change re-runs features in
  0.2 s instead of re-cleaning everything.
- **Pure functions** keep logic separate from file reading.
- **One feature function** serves both training and real-time scoring.
- **Scaling path:** pandas → DuckDB/Polars → dbt/Spark in the warehouse → a feature store for real-time
  reads. No rewrite needed.

### C.3 Explanations: "what-if against a typical patient"
For each feature, swap the patient's value for the typical eligible patient's value and see how the
likelihood changes. "Diagnosed in an independent lab: −6 points" means that if this patient had been
diagnosed where most patients are, their likelihood would be 6 points higher. It works with any model and
needs no heavy library. With a linear model it agrees closely with SHAP.

### C.4 The API (FastAPI)

| Endpoint | What for |
|---|---|
| `POST /api/v1/predict` (and `/predict/batch`) | Score one patient (or up to 1,000): likelihood, eligibility, alert, reasons, treatment window, interaction risk |
| `GET /api/v1/patients`, `/patients/{id}` | Worklist with filters/sorting; one patient with history |
| `POST /api/v1/patients/{id}/actions` | Record what the clinician did |
| `GET /api/v1/outcomes` | Acceptance rate, outcomes, reasons |
| `GET /api/v1/model`, `/model/history`, `/model/threshold-simulation` | Model card, version comparison, threshold trade-off |
| `GET /health`, `/api/v1/metrics` | Health for the orchestrator; request counts, latency, alert rate |

**Error handling:**

| Situation | What the API does |
|---|---|
| Bad input | 422 listing each wrong field |
| Unknown patient | 404 |
| Batch too big | 413 |
| Model missing | Degraded mode: 503 with the fix |
| Unexpected error | 500 with a request ID; the stack trace goes to the logs, never to the client |
| A category it has never seen | Scored as "infrequent", not crashed |

**Production integration:** the EMR calls `/predict` at diagnosis (for example via a CDS Hooks service) and
shows the alert in the doctor's workflow. Identity comes from hospital SSO, not a typed name.

### C.5 Versioning: code, data, models (Step 6)

| What | Tool | Identifier |
|---|---|---|
| Code, rules, docs | Git | commit SHA, release tags `vX.Y.Z` |
| Data and model files | DVC | content hash in `dvc.lock` |
| Model | Version stamp | `<trained-at>-<model>-<data hash>`, returned with every prediction and stored with every action |
| Containers | ghcr.io | commit SHA tag |
| API contract | URL | `/api/v1` |

**Model history:** each training run appends one line to `models/history.jsonl`; the *About the model* tab
compares versions.

**Branching:** short-lived `feature/`, `fix/`, `docs/` branches off a protected `main`, merged by PR after
review and green CI (trunk-based, not GitFlow).

**Merge conflicts:**
- *Prevent them:* small PRs, merge `main` daily, an auto-formatter, clear ownership, and generated files are
  never hand-edited.
- *Resolve them:* merge `main` into your branch, fix each conflict marker by understanding both changes,
  re-run the tests, and ask the other author when unsure.

### C.6 CI/CD

**Four GitHub Actions jobs on every PR:**
1. **Backend:** ruff lint/format, 80 tests, coverage ≥ 75%, fail on `FutureWarning`.
2. **Pipeline:** a full retrain plus the model quality gate (ROC-AUC ≥ 0.65, alert precision ≥ 85%, read
   from `params.yaml`).
3. **Frontend:** typecheck, 22 tests, production build.
4. **Containers:** build the real images, start the stack, smoke-test, and push SHA-tagged images to ghcr.io
   from `main`.

**Supporting automation:** Dependabot updates dependencies weekly, a PR template, CODEOWNERS for automatic
reviewer requests, and an optional pre-commit hook.

### C.7 Docker (Step 5)
- One Python image for both pipeline and API: same code and library versions for training and serving.
- The pipeline runs once and exits. The API waits for it, and the UI waits for a healthy API.
- The UI is built with Node and served by nginx, which also proxies `/api`: one origin, so no CORS issues.
- Non-root containers, healthchecks, read-only model/data volumes, config via environment variables, and a
  smoke test inside the image.

### C.8 Monitoring and operations

| Layer | What we watch | Alert when |
|---|---|---|
| Service | Availability, error rate, p95 latency | Error rate > 2% for 10 min; p95 > 300 ms |
| Data | Input distributions vs training (PSI), missing rates, new categories | PSI > 0.2 |
| Model | Alert rate, average likelihood, calibration once outcomes arrive | Alert rate moves > 10 points |
| Business | Alert acceptance, "not appropriate" reasons, prescriptions per eligible patient | Monthly review |

Retrain monthly at first; every retrain goes through the same gates as code.

### C.9 Security and privacy (production)
Patient data is PHI:
- TLS everywhere.
- Hospital SSO with roles.
- An audit log of every view and action (actions already store user and model version).
- No PHI in logs (patient ID only).
- Data kept in-region.
- No secrets in code.

### C.10 UX features added after the deck
- **Treatment-window countdown:** symptom onset → diagnosis vs the 5-day window, from `params.yaml`.
- **Interaction warning:** contraindication level 3 = warning, level 2 = notice.
- **Worklist:** sort by most urgent window; hide high interaction risk.
- **Outcomes dashboard:** the feedback loop made visible.
- **Alert threshold simulator:** the business trade-off made visible; read-only.
- **Reviewer sign-in:** every action is attributable.
- **Model history:** is the new model better or worse?

None of these change *who* is alerted. They help the clinician act on the right patients first.

---

## Part D — Glossary: the terms in plain language

Running example: the **test set** of 514 eligible patients, 96 treated (18.7%) and 418 not treated.

### Model performance

**Accuracy.** Share of all predictions that are right. *Trap here:* 81% aren't treated, so always guessing
"not treated" is 81.3% accurate and finds no one. Accuracy rewards doing nothing when one outcome dominates.

**Baseline.** The score of a trivial strategy (always guess the majority, or alert everyone). A model must
beat the baseline to be worth anything. Alert precision: 90% (model) vs 81% (alert everyone).

**Confusion matrix.** A 2×2 table of prediction vs truth. For the alert: 222 correct alerts (true
positives), 26 unnecessary alerts (false positives), 196 missed (false negatives), 70 correctly quiet (true
negatives).

**Precision.** *Of the alerts we raised, how many were right?* 222 ÷ 248 = **89.5%**. High precision = little
alert fatigue. Analogy: of the emails your spam filter blocked, how many really were spam?

**Recall (sensitivity).** *Of everyone we should have caught, how many did we catch?* 222 ÷ 418 = **53.1%**.
Analogy: of all the spam you received, how much did the filter block?

**Precision–recall trade-off.** Raise the threshold and you catch more (recall up) but more alerts are
wrong (precision down). Lower it and the reverse. The Alert threshold tab shows this live.

**F1 score.** One number balancing precision and recall (their harmonic mean). It's high only if *both* are
high. Alert F1 = **0.67**. It's 0 if you catch no one, however "accurate" you are.

**Balanced accuracy.** Average of recall on each class, so the majority can't dominate. Always-"not
treated" scores 50%, the same as a coin.

**Threshold (cut-off).** The line that turns a likelihood into a yes/no. Our alert: likelihood < **15%**.
A business choice, set in `params.yaml`.

**ROC curve and ROC-AUC.** The ROC curve plots catching treated patients against false alarms at every
possible threshold. **AUC** is the area under it, between 0.5 (a coin flip) and 1.0 (perfect).
*Plain meaning:* pick one random treated and one random untreated patient; AUC is the chance the model gives
the treated one a higher score. Ours: **0.69**. It measures *ranking*, independent of any threshold, which
is why it's our main metric for choosing a model.

| AUC | Rough reading |
|---|---|
| 0.5 | No better than chance |
| 0.6–0.7 | Modest, useful for prioritising |
| 0.7–0.8 | Good |
| 0.8+ | Strong (rare when behaviour depends on unrecorded human choices) |

**PR-AUC (average precision).** Area under the precision–recall curve. More honest than ROC-AUC when the
positive class is rare. Its baseline equals the positive rate (0.19); ours is **0.30**, about 1.6× random.

**Calibration.** Do the percentages mean what they say? If the model says 20% for 100 patients, about 20
should be treated. Ours: 19.1% predicted vs 18.7% actual. This matters because we *show* the percentage
to clinicians.

**Brier score.** Average squared gap between the predicted probability and what happened (0 = perfect;
lower is better). Ours is 0.145. It checks accuracy and calibration of the probabilities together.

### How we test

**Training set / test set (holdout).** The model learns from one part and is judged on another part it
never saw, like studying past papers and then sitting a new exam.

**Temporal (time-based) split.** The test set is the *newest* 20% of diagnoses (after 25 Jun 2022), which
mimics real life: learn from the past, predict the future. A random split could let the model "see the
future".

**Cross-validation (CV).** Split the training data into 5 parts; train on 4, test on 1, rotate, average.
"25 splits" = 5-fold CV repeated 5 times with different shuffles. One test on 514 patients can be lucky or
unlucky by ±0.02. Averaging 25 tests shows whether a difference is real.

**"Single test" vs "average over 25 splits".** The first is one exam, the second is 25 exams. XGBoost beat
logistic regression on the single exam by 0.008; across 25 it led by only 0.006 and won 18 of 25. That's not
a reliable win.

**Hyperparameters.** Settings chosen *before* training, such as tree depth or learning rate. Not learned
from data.

**HyperOpt / Optuna.** Tools that search hyperparameters smartly, trying promising settings instead of
every combination. We used both; they agreed within 0.002, which shows the search method isn't the
bottleneck.

**Champion / challenger.** The current model (champion) is replaced only if a new one (challenger) wins by a
set margin (0.01 ROC-AUC) on training-period cross-validation. The test set is never used to choose, which
prevents cherry-picking.

**Quality gate.** An automatic minimum standard in CI: ROC-AUC ≥ 0.65 and alert precision ≥ 85%, or the
change can't merge.

### Data and ML engineering

**Feature.** An input column, such as age or place of diagnosis.

**Target / label.** What we predict: Drug A recorded on or after diagnosis (1) or not (0).

**Data leakage.** Using information that wouldn't exist at prediction time, such as symptoms recorded
*after* diagnosis. It makes test scores look great and production scores collapse. We prevent it by using only
history from before the diagnosis date, and tests check this.

**Training/serving skew.** When the features in production are computed differently from training. That's
the most common silent failure in ML. We use one feature function for both, and a test proves they match.

**Permutation importance.** Shuffle one feature and measure how much the score drops. A big drop means the
model relies on it. Place of diagnosis: −0.099 AUC, far ahead of the rest.

**Drift / PSI.** Drift is when today's patients or prescribing habits differ from the training data. The
population stability index (PSI) measures it; above 0.2 is a warning.

**Logistic regression.** A model that adds up weighted evidence ("+ points for telehealth, − points for
ER") and turns the total into a probability. Simple, fast, explainable, naturally calibrated.

**Gradient boosting / XGBoost / LightGBM.** Many small decision trees, each fixing the previous ones'
mistakes. Often the strongest on tables, but harder to explain. **Random forest:** many independent trees,
averaged. **Neural network (MLP):** a flexible model that needs lots of data; it was weakest here (2.7k
rows).

### Software and delivery

**API / REST.** A way for systems to talk over HTTP: the EMR sends patient details, the API returns the
prediction.

**FastAPI / Pydantic.** A Python web framework; Pydantic checks every request against a schema and produces
the `/docs` page automatically.

**React / TypeScript / Vite.** React builds the screens; TypeScript adds types, so mistakes surface before
running; Vite builds and serves it quickly.

**Monorepo.** One Git repository for all parts. **Microservices** split a system into many small
independently deployed services.

**Docker / container / docker compose.** A container packages an app with everything it needs, so it runs
the same anywhere. Compose starts several containers together.

**nginx.** A web server that serves the UI files and forwards `/api` calls to the API.

**CI/CD.** Continuous integration: automatic checks on every change. Continuous delivery: automatic,
safe releases.

**DVC.** Data Version Control. It versions large data and model files the way Git versions code.

**ADR.** Architecture Decision Record: a short document recording a decision, the options and the reason.

**Degraded mode.** The service stays up and reports what's wrong (for example, "model missing: run
`pipeline all`") instead of crashing.

**Smoke test.** A quick end-to-end check that the running system basically works.

**Coverage.** The share of code lines exercised by tests (ours ≥ 75%).

---

## Part E — All the whys

### Business rules

| Why… | Because… |
|---|---|
| …alert only at Disease X diagnosis? | That's the moment the decision is made and Drug A's 5-day window is still open |
| …age ≥ 12 for "over 12"? | Stated assumption; age is year-based, so 12 may already be 12–13. One setting to change |
| …all 6 conditions count as high risk? | The Data Dictionary defines every condition as high risk; a 4-condition count is kept as a check |
| …exclude Disease X from NUM_CONDITIONS? | Everyone in scope has it, so it would make every patient "high risk" and empty the rule |
| …a 15% threshold? | Balances fewer, more precise alerts (alert fatigue) against reaching the untreated: 90% precision, 53% reach. It's a business setting to tune in the pilot |
| …not alert eligible patients who are likely to be treated? | They don't need a nudge; alerting them adds noise and erodes trust |
| …keep the 5-day rule only as an estimate? | The data has no onset date, so the rule can't be verified; showing a labelled estimate helps reviewers without overclaiming |
| …don't the window and interaction warnings change who is alerted? | The agreed rule stays the single, auditable definition; these are context for the clinician's judgement |

### Data and model

| Why… | Because… |
|---|---|
| …a model table? | Models need one row per patient; it freezes each patient "as at diagnosis" and is the hand-off between data and modelling |
| …15 features, not 2? | Each covers a different reason for non-treatment, several power the UI explanations, and unhelpful ones cost almost nothing |
| …train on eligible patients only? | The alert only fires for them; including children (never treated) inflates scores without improving the decision |
| …a time-based test split? | It mimics production: learn from the past, predict new patients |
| …logistic regression? | Statistically tied with the best (+0.006 is noise), explainable to clinicians, calibrated percentages, tiny and millisecond-fast, easy to audit and retrain |
| …not XGBoost? | Its lead disappeared on repeated splits; we'd trade explainability for nothing measurable |
| …try 6 models and 2 tuners at all? | To prove the ceiling is the data, not our choices. Now we know where to invest: richer data |
| …choose the champion on cross-validation, not the test set? | Choosing on one test split rewards luck and uses the answer key; the rule was changed to this, openly, and recorded in ADR 0002 |
| …count Drug A only on or after diagnosis? | Drug A recorded before the diagnosis isn't treatment for this episode (Murugan's review) |
| …stop history the day before diagnosis? | The data has no times, so same-day order is unknown; it rules out leaking events from after the diagnosis (Murugan's review) |
| …ROC-AUC as the main metric, not accuracy? | Accuracy rewards "nobody is treated" (81.3%); AUC measures ranking, which is what prioritisation needs |
| …report precision and recall too? | They translate the model into the alert's real behaviour: how often it's right, and how many it reaches |
| …choose the F1 cut-off on training data? | Choosing on the test set is tuning to the answer key: inflated, dishonest numbers |
| …care about calibration? | We show percentages to clinicians, so "15%" must mean 15% |
| …"what-if" explanations, not SHAP? | Model-agnostic, light (no heavy dependency), real-time, and close to SHAP for a linear model |
| …condition flags instead of counts? | Counts are sums of flags (redundant), and flags explain *which* condition |

### Engineering

| Why… | Because… |
|---|---|
| …FastAPI? | Same language as the ML code (no translation), automatic validation and clear errors, free interactive docs (`/docs`) for EMR integrators, fast enough (milliseconds). Flask lacks built-in validation; Django is heavier than needed; a model server is overkill for one model |
| …React + TypeScript? | Most widely known front-end stack (hiring, onboarding); types mirror the API so contract mistakes fail at build time. Streamlit was rejected: it looks like an internal notebook and is hard to embed in an EMR |
| …Vite? | Instant reloads in development, a small static build served by nginx or a CDN |
| …no UI component library? | Few screens, and the clinical design (lab-style reading, restrained colour, accessible type) is easier to control directly |
| …Atkinson Hyperlegible font? | Designed for legibility, so digits and letters (1/l/I, 0/O) can't be confused, which matters for clinical numbers |
| …a monorepo with two services? | Shared feature code for training and serving, atomic changes, one CI; UI and API still deploy and scale separately |
| …not a monolith? | UI and model releases would block each other and scale together |
| …not microservices? | Network hops, distributed failures and on-call load for a small team, with no scaling need yet. Splitting later is easy, because the seams already exist |
| …eligibility computed on the server? | A client bug can never alert an ineligible patient; one auditable rule |
| …`params.yaml` for rules? | Rule changes become reviewed, versioned PRs, not code edits; DVC re-runs only what changed |
| …Parquet between stages? | Types survive, files are compressed, and it's native to every warehouse tool. CSV only for humans |
| …separate pipeline stages? | Re-run one stage alone; production-scale cleaning is too expensive to repeat |
| …DVC? | Data and models need versioning and audit like code; any model traces to its exact data |
| …SQLite for actions? | A self-contained demo. It sits behind an interface, so Postgres in production is a one-class swap |
| …one Docker image for pipeline and API? | Identical code and library versions in training and serving |
| …nginx in front of the UI? | Serves static files efficiently and proxies `/api` from the same origin, so no CORS |
| …non-root containers and healthchecks? | Least privilege; orchestrators restart unhealthy containers automatically |
| …a model quality gate in CI? | A change that quietly makes the model worse fails like a broken test |
| …fail on `FutureWarning`? | It catches library changes that *will* break us (it caught scikit-learn's `C`→`alpha`) without noise |
| …trunk-based branching, not GitFlow? | One deployable product, small team; long-lived branches only add merge pain |
| …images tagged by commit? | Every deployment traces to exact code; rollback = redeploy the previous tag |
| …store the model version with every action? | Outcomes can be attributed to the model that produced the alert; it's the audit trail and future training labels |
| …reviewer sign-in instead of "demo.user"? | An audit trail needs a real name; production uses SSO |
| …hide the actual treatment outcome in the UI? | At diagnosis it's unknown; showing it would mislead |
| …a threshold simulator that can't change the threshold? | Changing who gets alerted is a clinical and business decision that needs review, not a slider |

---

## Part F — Tough questions and honest answers

**"0.69 AUC isn't very accurate. Why should we trust it?"**
It's honest and it's useful. It's measured on future patients the model never saw. Six model
families and two tuners all hit the same ~0.70 ceiling, so the limit is what the data records. Prescribing
depends on things like patient preference and the doctor's judgement, which aren't in the data. Used as a
prioritisation aid, it lifts alert precision from 81% to 90% and points at the settings with the biggest
gaps. The clinician always decides.

**"The brief has a 5-day rule. Why isn't it in your alert?"**
Because the data can't verify it: there's no symptom-onset date, only dated symptom records. Using it in the
label or the rule would claim a precision the data doesn't have. So it's shown as a labelled estimate (first
recorded symptom in the 14 days before diagnosis) to help the reviewer prioritise, and it becomes exact the
day onset dates are recorded. Slide 5 lists this and the other data gaps.

**"Half of the untreated patients get no alert."**
That's the 15% threshold. At 25% the alerts reach 74%, at 88% precision, with about 560 more alerts. The pilot
should start conservative to protect trust, then move the threshold using real acceptance data. The tool to
see that trade-off is built.

**"Isn't this just telling ER doctors to prescribe more?"**
No. It shows where eligible patients are most often missed. ER patients may be referred onward or treated
elsewhere; these are associations, not causes. The recorded "not appropriate" reasons will tell us which.

**"Three months of data is not much."**
Agreed. Prescribing for a new drug changes fast. Hence drift monitoring, monthly retraining through the same
gates, and model history to compare versions.

**"What about alert fatigue?"**
Three defences:
- Only eligible patients who are *unlikely* to be treated get an alert.
- The threshold is tunable.
- The Outcomes tab measures acceptance and dismissal reasons, so we can see fatigue and act on it.

**"What if the model or data breaks in production?"**
- Bad data stops the pipeline.
- A worse model fails CI.
- A missing model puts the API in degraded mode with a clear message.
- Every request has an ID.
- Monitoring watches error rate, latency and alert-rate drift.
- Rollback = redeploy the previous image tag.

**"Is patient data safe?"**
In the demo, it's case-study data. In production: TLS, SSO with roles, an audit trail, no PHI in logs, and
in-region storage.

**"What would improve the model most?"**
Richer data, not a fancier algorithm:
- symptom severity
- prior antiviral use
- pharmacy access
- the physician's past Drug A prescribing (powerful, but needs care to avoid leakage)

Then measure real impact with a stepped rollout.

---

## Part G — Numbers cheat sheet

| Topic | Number |
|---|---|
| Events after cleaning | 115,041 |
| Raw spellings → clean values | 53 → 25 |
| Duplicates removed | 233 (152 exact + 81 case) |
| Disease X patients | 4,020 |
| Eligible | 2,678 |
| Eligible with no Drug A after diagnosis | 2,187 (82%); 18.3% treated |
| Flagged now (threshold 15%) | 1,328 (50% of eligible) |
| Treatment window | 5 days from first symptom |
| Training / test split | ≤ 25 Jun 2022: 2,164 patients / after: 514 patients (18.7% treated) |
| ROC-AUC (test) | 0.693 (LR) · CV 0.724 |
| PR-AUC | 0.296 (baseline 0.187) |
| Brier | 0.145 |
| Calibration | 19.1% predicted vs 18.7% actual |
| Alert precision / recall / F1 @ 15% | 89.5% / 53.1% / 0.67 |
| Confusion (alert) | 222 correct · 26 unnecessary · 196 missed · 70 quiet |
| Precision if alerting everyone | 81% |
| Baseline accuracy ("never treated") | 81.3% |
| Model at 0.50 cut-off | 79.6% accuracy, 2.1% recall |
| F1-optimal cut-off (training) | 0.19 → accuracy 63.2%, recall 64.6%, F1 0.40 |
| Benchmark (single test / 25 splits) | LightGBM 0.703 / 0.722; RF 0.702 / 0.716; XGBoost 0.701 / 0.723; MLP 0.699; **LR 0.693 / 0.717**; GB 0.681 |
| XGBoost vs LR over 25 splits | +0.006, won 18/25 (champion margin 0.01) |
| HyperOpt vs Optuna | within 0.002 |
| All patients vs eligible-only AUC | 0.72 vs 0.69 |
| Top driver | Place of diagnosis (−0.099 AUC when shuffled) |
| Treated by place | Telehealth home 37.9% · office 26.9% · ER 9.7% · lab 3.2% · inpatient 1.4% |
| Same patient, 3 places | 30% / 21% / 7% (inputs in Before the demo) |
| Threshold 10% / 15% / 25% (test) | 34% / 48% / 68% of eligible alerted · precision 94% / 90% / 88% · reach 40% / 53% / 74% |
| Simulator at 25% (today's patients) | 1,892 alerted (+564), precision 88.0%, recall 73.7% |
| Review workload (case data) | ≈ 15 review alerts a day (1,328 ÷ 91 days) |
| Sizing (10,000 diagnoses/day) | ≈ 0.12 req/s avg, ≈ 1.2 req/s peak; one worker ≈ 39 req/s (25 ms) → ≈ 30× headroom |
| Footprint | 2 × (1 vCPU, 1 GB) API containers; small Postgres (≈ 1.2 GB/year); monthly batch training |
| Quality gate | ROC-AUC ≥ 0.65, alert precision ≥ 85% |
| Tests | 84 backend (coverage 79%, gate 75%) + 25 UI |
| CI jobs | 4: backend, pipeline, frontend, containers |
| Team | 5–6 people + partners (product, clinical, EMR, privacy, QA) |
