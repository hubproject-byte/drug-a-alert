import type React from "react";
import { useEffect, useMemo, useState } from "react";
import { api, ApiError } from "../lib/api";
import type { ThresholdPoint, ThresholdSimulation } from "../lib/types";

// Chart geometry (viewBox units)
const W = 760, H = 340, L = 56, R = 120, T = 20, B = 44;
const X0 = 0.05, X1 = 0.4;
const x = (t: number) => L + ((t - X0) / (X1 - X0)) * (W - L - R);
const y = (v: number) => T + (1 - v) * (H - T - B);
const PRECISION = "#257de0", RECALL = "#f47230";

const pctText = (v: number | null | undefined, digits = 0) => (v == null ? "n/a" : `${(v * 100).toFixed(digits)}%`);

function signed(d: number, unit: string) {
  if (Math.abs(d) < 1e-9) return "same as now";
  return `${d > 0 ? "+" : "−"}${Math.abs(d).toLocaleString()}${unit} vs now`;
}

/** Explore the alert threshold: alert volume today vs precision and recall on unseen patients. */
export function ThresholdSimulator() {
  const [sim, setSim] = useState<ThresholdSimulation | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pick, setPick] = useState<number | null>(null);

  useEffect(() => {
    api
      .thresholdSimulation()
      .then((s) => {
        setSim(s);
        setPick(Math.round(s.current_threshold * 100));
      })
      .catch((e) => setError(e instanceof ApiError ? e.message : "Couldn't load the threshold simulation."));
  }, []);

  const byPct = useMemo(() => {
    const m = new Map<number, ThresholdPoint>();
    sim?.points.forEach((p) => m.set(Math.round(p.threshold * 100), p));
    return m;
  }, [sim]);

  if (error) return <p className="error-text" role="alert">{error}</p>;
  if (!sim || pick === null) return <p className="muted">Loading…</p>;

  const current = byPct.get(Math.round(sim.current_threshold * 100));
  const chosen = byPct.get(pick);
  if (!current || !chosen) return <p className="muted">No simulation data for this threshold.</p>;

  const path = (key: "precision" | "recall") =>
    sim.points
      .filter((p) => p[key] != null)
      .map((p, i) => `${i ? "L" : "M"}${x(p.threshold).toFixed(1)},${y(p[key] as number).toFixed(1)}`)
      .join(" ");
  const last = sim.points[sim.points.length - 1]!;
  const isCurrent = pick === Math.round(sim.current_threshold * 100);

  return (
    <div className="sim">
      <section className="sim-panel">
        <h2>Alert threshold</h2>
        <p className="muted">
          An eligible patient is alerted when their likelihood of treatment is below the threshold. Move the slider to see the
          trade-off: a higher threshold alerts more patients and reaches more of the untreated, but a smaller share of the
          alerts point at a patient who truly wasn’t treated.
        </p>

        <div className="sim-control">
          <label htmlFor="threshold">
            Alert if likelihood is below <strong className="sim-value">{pick}%</strong>
          </label>
          <input
            id="threshold"
            type="range"
            min={5}
            max={40}
            step={1}
            value={pick}
            onChange={(e) => setPick(Number(e.target.value))}
            aria-valuetext={`${pick} percent`}
          />
          <div className="sim-scale" aria-hidden="true">
            <span>5%</span>
            <span>40%</span>
          </div>
          {!isCurrent && (
            <button type="button" onClick={() => setPick(Math.round(sim.current_threshold * 100))}>
              Back to the current {pctText(sim.current_threshold)}
            </button>
          )}
        </div>

        <div className="sim-readouts" aria-live="polite">
          <div className="tile">
            <p className="tile-label">Patients alerted now</p>
            <p className="tile-value">{chosen.alerts_now.toLocaleString()}</p>
            <p className="delta delta-same">{signed(chosen.alerts_now - current.alerts_now, "")}</p>
            <p className="tile-help">
              {pctText(chosen.alert_rate_now)} of {sim.eligible_patients.toLocaleString()} eligible patients
            </p>
          </div>
          <div className="tile">
            <p className="tile-label">Precision</p>
            <p className="tile-value">{pctText(chosen.precision, 1)}</p>
            <p className="delta delta-same">
              {chosen.precision != null && current.precision != null
                ? signed(Math.round((chosen.precision - current.precision) * 1000) / 10, " pts")
                : "n/a"}
            </p>
            <p className="tile-help">Share of alerts whose patient was truly not treated</p>
          </div>
          <div className="tile">
            <p className="tile-label">Recall</p>
            <p className="tile-value">{pctText(chosen.recall, 1)}</p>
            <p className="delta delta-same">{signed(Math.round((chosen.recall - current.recall) * 1000) / 10, " pts")}</p>
            <p className="tile-help">Share of untreated eligible patients the alerts reach</p>
          </div>
        </div>
        <p className="small muted">
          Precision and recall are measured on {sim.holdout_patients ?? "held-out"} patients the model never saw. This page only
          explores: the live threshold is changed in <code>params.yaml</code> after product and clinical review, and ships like
          any other change.
        </p>
      </section>

      <section className="sim-panel">
        <h3>Precision and recall by threshold</h3>
        <svg viewBox={`0 0 ${W} ${H}`} className="sim-chart" role="img"
          onPointerMove={(e) => {
            if (e.pointerType === "mouse" && e.buttons === 0 && e.type === "pointermove") setPick(thresholdAt(e));
          }}
          onPointerDown={(e) => setPick(thresholdAt(e))}
          aria-label={`Line chart: as the threshold rises from 5% to 40%, precision falls and recall rises. At ${pick}%, precision ${pctText(chosen.precision)} and recall ${pctText(chosen.recall)}.`}>
          {[0, 0.25, 0.5, 0.75, 1].map((v) => (
            <g key={v}>
              <line x1={L} x2={W - R} y1={y(v)} y2={y(v)} stroke="#e6e6e6" strokeWidth="1" />
              <text x={L - 10} y={y(v) + 5} textAnchor="end" fontSize="13" fill="#666666">{v * 100}%</text>
            </g>
          ))}
          {[0.05, 0.1, 0.15, 0.2, 0.25, 0.3, 0.35, 0.4].map((t) => (
            <text key={t} x={x(t)} y={H - B + 22} textAnchor="middle" fontSize="13" fill="#666666">{Math.round(t * 100)}%</text>
          ))}
          <rect x={L} y={T} width={W - L - R} height={H - T - B} fill="transparent" />
          <text x={(L + W - R) / 2} y={H - 4} textAnchor="middle" fontSize="13" fill="#666666">Alert threshold</text>

          {/* current threshold */}
          <line x1={x(sim.current_threshold)} x2={x(sim.current_threshold)} y1={T} y2={H - B} stroke="#5b6b7b" strokeDasharray="4 4" />
          <text x={x(sim.current_threshold) + 6} y={T + 12} fontSize="12" fill="#5b6b7b">current</text>

          <path d={path("precision")} fill="none" stroke={PRECISION} strokeWidth="2.5" />
          <path d={path("recall")} fill="none" stroke={RECALL} strokeWidth="2.5" />
          <text x={x(last.threshold) + 8} y={y(last.precision ?? 0) + 4} fontSize="13" fill="#191919">Precision</text>
          <text x={x(last.threshold) + 8} y={y(last.recall) + 4} fontSize="13" fill="#191919">Recall</text>

          {/* selected threshold */}
          <line x1={x(chosen.threshold)} x2={x(chosen.threshold)} y1={T} y2={H - B} stroke="#17324d" strokeWidth="2" />
          {chosen.precision != null && (
            <circle cx={x(chosen.threshold)} cy={y(chosen.precision)} r="6" fill={PRECISION} stroke="#fff" strokeWidth="2" />
          )}
          <circle cx={x(chosen.threshold)} cy={y(chosen.recall)} r="6" fill={RECALL} stroke="#fff" strokeWidth="2" />
        </svg>
        <p className="small muted">Point at the chart to move the threshold.</p>
        <div className="sim-legend">
          <span><i style={{ background: PRECISION }} /> Precision: alerts that are right</span>
          <span><i style={{ background: RECALL }} /> Recall: untreated patients reached</span>
        </div>
      </section>
    </div>
  );
}

/** Map a pointer position on the chart to a whole-percent threshold between 5 and 40. */
function thresholdAt(e: React.PointerEvent<SVGSVGElement>): number {
  const box = e.currentTarget.getBoundingClientRect();
  const vx = ((e.clientX - box.left) / box.width) * W;
  const t = X0 + ((vx - L) / (W - L - R)) * (X1 - X0);
  return Math.min(40, Math.max(5, Math.round(t * 100)));
}
