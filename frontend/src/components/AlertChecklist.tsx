import { formatDate, formatLikelihood, pct } from "../lib/format";
import type { Prediction } from "../lib/types";

interface Props {
  prediction: Prediction;
  diagnosisDate?: string; // omitted on the Score-a-patient page
}

interface Check {
  label: string;
  passed: boolean;
  detail: string;
}

/**
 * The alert rule, spelled out for this patient: each condition, whether it is met,
 * and the value that decides it. Everything comes from the API so the explanation
 * always matches the rule actually applied (params.yaml).
 */
export function AlertChecklist({ prediction, diagnosisDate }: Props) {
  const e = prediction.eligibility;
  const highRiskReasons = [
    e.high_risk_by_age ? `Age ${e.high_risk_age} or older` : null,
    ...e.high_risk_conditions,
  ].filter(Boolean) as string[];

  const checks: Check[] = [
    ...(diagnosisDate
      ? [{ label: "Diagnosed with Disease X", passed: true, detail: formatDate(diagnosisDate) }]
      : []),
    { label: `Age ${e.min_age} or older`, passed: e.meets_min_age, detail: `${e.age}` },
    {
      label: "High risk",
      passed: e.is_high_risk,
      detail: e.is_high_risk ? highRiskReasons.join(", ") : `Under ${e.high_risk_age} and no high-risk condition`,
    },
    {
      label: `Likelihood of treatment below ${pct(prediction.threshold)}`,
      passed: prediction.likelihood_of_treatment < prediction.threshold,
      detail: formatLikelihood(prediction.likelihood_of_treatment),
    },
  ];

  const title = prediction.alert ? "Why this patient is flagged" : "Why there is no alert";
  const conclusion = prediction.alert
    ? "Alert: eligible for Drug A but unlikely to be treated. Review whether Drug A is appropriate."
    : !e.is_eligible
      ? "No alert: not eligible for Drug A."
      : "No alert: eligible, and likely enough to be treated.";

  return (
    <section className="checklist" aria-labelledby="checklist-title">
      <h3 id="checklist-title">{title}</h3>
      <ul>
        {checks.map((c) => (
          <li key={c.label} className={c.passed ? "is-met" : "is-unmet"}>
            <span className="check-mark" aria-hidden="true">{c.passed ? "✓" : "✗"}</span>
            <span className="check-label">
              {c.label}
              <span className="sr-only">{c.passed ? ": met" : ": not met"}</span>
            </span>
            <span className="check-detail">{c.detail}</span>
          </li>
        ))}
      </ul>
      <p className={prediction.alert ? "check-conclusion is-alert" : "check-conclusion"}>{conclusion}</p>
    </section>
  );
}
