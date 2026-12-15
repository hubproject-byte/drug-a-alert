import { useEffect, useState } from "react";
import { api, ApiError } from "../lib/api";
import { ACTION_LABELS, formatDateTime, humanize, pct } from "../lib/format";
import type { ActionType, Outcomes } from "../lib/types";

const ORDER: ActionType[] = ["prescribed", "acknowledged", "not_appropriate", "patient_declined", "dismissed"];
const REASON_TITLES: Partial<Record<ActionType, string>> = {
  not_appropriate: "Why not clinically appropriate",
  patient_declined: "Why patients declined",
  dismissed: "Why alerts were dismissed",
};

/** What clinicians did with the alerts: acceptance, outcomes, where, and why not. */
export function OutcomesView({ refreshKey }: { refreshKey: number }) {
  const [data, setData] = useState<Outcomes | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.outcomes().then(setData).catch((e) => setError(e instanceof ApiError ? e.message : "Couldn't load outcomes."));
  }, [refreshKey]);

  if (error) return <p className="error-text" role="alert">{error}</p>;
  if (!data) return <p className="muted">Loading outcomes…</p>;

  if (data.actioned === 0) {
    return (
      <section className="panel-plain empty-state">
        <h2>No outcomes recorded yet</h2>
        <p>
          Open the worklist, review a flagged patient and record what happened. Outcomes appear here as they are recorded:
          how often alerts lead to a prescription, and the reasons when they don’t.
        </p>
        <p className="muted small">
          For a demo, record synthetic actions with <code>python -m drug_a_alert.api.demo_seed</code>. They are labelled as
          demo data.
        </p>
      </section>
    );
  }

  const max = Math.max(...ORDER.map((o) => data.by_outcome[o] ?? 0), 1);

  return (
    <div className="outcomes">
      {data.demo_actions > 0 && (
        <p className="perf-note">
          Includes {data.demo_actions.toLocaleString()} synthetic demo outcomes (recorded as user “demo-seed”). These are not real
          clinical outcomes.
        </p>
      )}

      <div className="tiles tiles-4">
        <div className="tile">
          <p className="tile-label">Alerts actioned</p>
          <p className="tile-value">{data.actioned.toLocaleString()}</p>
          <p className="tile-help">{pct(data.actioned_rate, 1)} of {data.flagged.toLocaleString()} flagged patients</p>
        </div>
        <div className="tile">
          <p className="tile-label">Alert acceptance</p>
          <p className="tile-value">{data.acceptance_rate == null ? "n/a" : pct(data.acceptance_rate, 1)}</p>
          <p className="tile-help">Prescribed Drug A, of alerts actioned ({data.prescribed.toLocaleString()} patients)</p>
        </div>
        <div className="tile">
          <p className="tile-label">Not clinically appropriate</p>
          <p className="tile-value">{(data.by_outcome.not_appropriate ?? 0).toLocaleString()}</p>
          <p className="tile-help">Reasons below show what the model can’t see</p>
        </div>
        <div className="tile">
          <p className="tile-label">Still open</p>
          <p className="tile-value">{(data.flagged - data.actioned).toLocaleString()}</p>
          <p className="tile-help">Flagged patients with no action yet</p>
        </div>
      </div>

      <div className="outcomes-grid">
        <section className="panel-plain">
          <h3>Outcome of actioned alerts</h3>
          <div className="obars">
            {ORDER.map((o) => {
              const n = data.by_outcome[o] ?? 0;
              return (
                <div className="obar" key={o}>
                  <span className="obar-label">{ACTION_LABELS[o]}</span>
                  <span className="obar-track">
                    <span className={`obar-fill fill-${o}`} style={{ width: `${(n / max) * 100}%` }} />
                  </span>
                  <span className="obar-n">
                    {n.toLocaleString()} <span className="muted">({pct(n / data.actioned, 0)})</span>
                  </span>
                </div>
              );
            })}
          </div>
        </section>

        <section className="panel-plain">
          <h3>Reasons for not prescribing</h3>
          {ORDER.filter((o) => REASON_TITLES[o]).map((o) => {
            const rows = data.top_reasons[o] ?? [];
            return (
              <div key={o} className="reasons">
                <h4>{REASON_TITLES[o]}</h4>
                {rows.length === 0 ? (
                  <p className="muted small">None recorded.</p>
                ) : (
                  <ol>
                    {rows.map((r) => (
                      <li key={r.reason}>
                        {r.reason} <span className="muted">({r.count})</span>
                      </li>
                    ))}
                  </ol>
                )}
              </div>
            );
          })}
        </section>
      </div>

      <section className="panel-plain">
        <h3>By place of diagnosis</h3>
        <div className="table-wrap">
          <table className="list">
            <thead>
              <tr>
                <th scope="col">Place of diagnosis</th>
                <th scope="col" className="num">Actioned</th>
                <th scope="col" className="num">Prescribed</th>
                <th scope="col" className="num">Acceptance</th>
                <th scope="col" className="num">Not appropriate</th>
              </tr>
            </thead>
            <tbody>
              {data.by_place.map((g) => (
                <tr key={g.group}>
                  <td>{humanize(g.group)}</td>
                  <td className="num">{g.actioned}</td>
                  <td className="num">{g.prescribed}</td>
                  <td className="num">{pct(g.prescribed_rate, 0)}</td>
                  <td className="num">{g.not_appropriate}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="panel-plain">
        <h3>Recent actions</h3>
        <ol className="recent">
          {data.recent.map((a) => (
            <li key={a.id}>
              <strong>{ACTION_LABELS[a.action]}</strong> for patient {a.patient_id} by {a.user},{" "}
              {formatDateTime(a.created_at)}
              {a.reason && <span className="muted">: {a.reason}</span>}
            </li>
          ))}
        </ol>
      </section>
    </div>
  );
}
