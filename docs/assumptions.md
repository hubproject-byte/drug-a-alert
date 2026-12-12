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
