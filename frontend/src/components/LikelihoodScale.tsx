import { pct } from "../lib/format";

interface Props {
  likelihood: number;
  threshold: number;
  eligible: boolean;
  alert: boolean;
}

// Predictions rarely exceed ~55%, so the scale runs 0–60% (values above sit at the end).
const SCALE_MAX = 0.6;
const at = (x: number) => `${(Math.min(Math.max(x, 0), SCALE_MAX) / SCALE_MAX) * 100}%`;

/**
 * Likelihood of treatment shown the way clinicians read a lab result:
 * the value, a flag, and its position on a scale with the alert threshold
 * marked as the reference line.
 */
export function LikelihoodScale({ likelihood, threshold, eligible, alert }: Props) {
  const flag = !eligible ? "Not eligible" : alert ? "Low" : "Expected";
  const flagClass = !eligible ? "flag flag-muted" : alert ? "flag flag-low" : "flag flag-ok";

  return (
    <div className="scale" aria-label={`Likelihood of treatment ${pct(likelihood)}, ${flag}`}>
      <div className="scale-reading">
        <span className="scale-name">Likelihood of treatment</span>
        <span className="scale-value">{pct(likelihood)}</span>
        <span className={flagClass}>{flag}</span>
      </div>
      <div className="scale-track" aria-hidden="true">
        <div className="scale-zone" style={{ width: at(threshold) }} />
        <div className="scale-threshold" style={{ left: at(threshold) }} />
        <div className={`scale-marker ${alert ? "is-alert" : ""}`} style={{ left: at(likelihood) }} />
      </div>
      <div className="scale-ticks" aria-hidden="true">
        <span style={{ left: "0%" }}>0</span>
        <span style={{ left: at(threshold) }}>Alert below {pct(threshold)}</span>
        <span style={{ left: "100%" }}>{pct(SCALE_MAX)}+</span>
      </div>
      <p className="scale-note">
        {!eligible
          ? "Not eligible for Drug A (must be 12 or older and high risk), so no alert is raised."
          : alert
            ? "Eligible, and less likely to be treated than the alert threshold. Review whether Drug A is appropriate."
            : "Eligible, and likely enough to be treated that no alert is raised."}
      </p>
    </div>
  );
}
