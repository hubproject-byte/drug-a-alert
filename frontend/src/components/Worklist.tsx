import { useEffect, useState } from "react";
import { api, ApiError } from "../lib/api";
import { formatDate, humanize, formatLikelihood, STATUS_LABELS } from "../lib/format";
import type { Options, PatientList, Status, WorklistQuery } from "../lib/types";

const PAGE = 25;
type Scope = "flagged" | "eligible" | "all";

interface Props {
  options: Options | null;
  selectedId: number | null;
  onSelect: (id: number) => void;
  refreshKey: number;
}

export function Worklist({ options, selectedId, onSelect, refreshKey }: Props) {
  const [scope, setScope] = useState<Scope>("flagged");
  const [status, setStatus] = useState<Status | "">("open");
  const [place, setPlace] = useState("");
  const [specialty, setSpecialty] = useState("");
  const [sort, setSort] = useState<"likelihood" | "window">("likelihood");
  const [hideHigh, setHideHigh] = useState(false);
  const [offset, setOffset] = useState(0);
  const [data, setData] = useState<PatientList | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => setOffset(0), [scope, status, place, specialty, sort, hideHigh]);

  useEffect(() => {
    let cancelled = false;
    const q: WorklistQuery = {
      flagged: scope === "flagged" ? true : undefined,
      eligible: scope === "eligible" ? true : undefined,
      status,
      location_type: place,
      physician_type: specialty,
      sort,
      hide_high_interaction: hideHigh || undefined,
      limit: PAGE,
      offset,
    };
    api
      .patients(q)
      .then((d) => {
        if (!cancelled) {
          setData(d);
          setError(null);
        }
      })
      .catch((e) => !cancelled && setError(e instanceof ApiError ? e.message : "Couldn't load the worklist."));
    return () => {
      cancelled = true;
    };
  }, [scope, status, place, specialty, sort, hideHigh, offset, refreshKey]);

  const from = data && data.total ? offset + 1 : 0;
  const to = data ? Math.min(offset + PAGE, data.total) : 0;

  return (
    <section className="worklist" aria-labelledby="worklist-title">
      <h2 id="worklist-title" className="sr-only">Worklist</h2>
      <div className="filters">
        <label>
          Show
          <select value={scope} onChange={(e) => setScope(e.target.value as Scope)}>
            <option value="flagged">Flagged patients</option>
            <option value="eligible">All eligible patients</option>
            <option value="all">All diagnosed patients</option>
          </select>
        </label>
        <label>
          Status
          <select value={status} onChange={(e) => setStatus(e.target.value as Status | "")}>
            <option value="">Any</option>
            {(Object.keys(STATUS_LABELS) as Status[]).map((s) => (
              <option key={s} value={s}>{STATUS_LABELS[s]}</option>
            ))}
          </select>
        </label>
        <label>
          Place of diagnosis
          <select value={place} onChange={(e) => setPlace(e.target.value)}>
            <option value="">Any</option>
            {options?.location_type.map((o) => <option key={o} value={o}>{humanize(o)}</option>)}
          </select>
        </label>
        <label>
          Physician specialty
          <select value={specialty} onChange={(e) => setSpecialty(e.target.value)}>
            <option value="">Any</option>
            {options?.physician_type.map((o) => <option key={o} value={o}>{humanize(o)}</option>)}
          </select>
        </label>
        <label>
          Sort by
          <select value={sort} onChange={(e) => setSort(e.target.value as "likelihood" | "window")}>
            <option value="likelihood">Lowest likelihood first</option>
            <option value="window">Most urgent treatment window</option>
          </select>
        </label>
        <label className="check filter-check">
          <input type="checkbox" checked={hideHigh} onChange={(e) => setHideHigh(e.target.checked)} />
          Hide high interaction risk
        </label>
      </div>

      {error && <p className="error-text" role="alert">{error}</p>}

      <div className="table-wrap">
        <table className="list">
          <thead>
            <tr>
              <th scope="col">Patient</th>
              <th scope="col" className="hide-sm">Diagnosed</th>
              <th scope="col" className="num">Age</th>
              <th scope="col">Place of diagnosis</th>
              <th scope="col">Window</th>
              <th scope="col" className="num">Likelihood</th>
              <th scope="col">Status</th>
            </tr>
          </thead>
          <tbody>
            {data?.items.map((p) => (
              <tr
                key={p.patient_id}
                className={p.patient_id === selectedId ? "is-selected" : ""}
                onClick={() => onSelect(p.patient_id)}
              >
                <td>
                  <button className="row-link" onClick={() => onSelect(p.patient_id)}
                    aria-current={p.patient_id === selectedId ? "true" : undefined}>
                    {p.patient_id}
                  </button>
                  {p.top_reason && !p.top_reason.startsWith("Place of diagnosis") && (
                    <div className="row-sub">Main factor: {humanize(p.top_reason)}</div>
                  )}
                  {p.interaction_level >= 3 && <div className="row-sub risk-text">High interaction risk</div>}
                </td>
                <td className="nowrap hide-sm">{formatDate(p.diagnosis_date)}</td>
                <td className="num">{p.age}</td>
                <td>{humanize(p.location_type)}</td>
                <td className="nowrap">
                  <span className={`win win-${p.window_status}`}>{shortWindow(p.window_status, p.window_days_left)}</span>
                </td>
                <td className="num">
                  <span className={p.alert ? "lik lik-low" : "lik"}>{formatLikelihood(p.likelihood_of_treatment)}</span>
                </td>
                <td><span className={`status status-${p.status}`}>{STATUS_LABELS[p.status]}</span></td>
              </tr>
            ))}
          </tbody>
        </table>
        {data && data.items.length === 0 && (
          <p className="empty">No patients match these filters. Clear a filter to see more.</p>
        )}
      </div>

      <div className="pager">
        <span className="muted">{data ? `${from}–${to} of ${data.total.toLocaleString()}` : "Loading…"}</span>
        <button onClick={() => setOffset(Math.max(0, offset - PAGE))} disabled={offset === 0}>Previous</button>
        <button onClick={() => setOffset(offset + PAGE)} disabled={!data || offset + PAGE >= data.total}>Next</button>
      </div>
    </section>
  );
}

function shortWindow(status: string, daysLeft: number | null): string {
  if (status === "last_day") return "Last day";
  if (status === "open") return `${daysLeft} day${daysLeft === 1 ? "" : "s"} left`;
  if (status === "closed") return "Window passed";
  return "Onset unknown";
}
