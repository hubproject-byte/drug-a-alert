# Assumptions & data decisions

A running log of every judgment call. Add to it as each step is built.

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