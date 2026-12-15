import { useCallback, useEffect, useState } from "react";
import { ModelPage } from "./components/ModelPage";
import { OutcomesView } from "./components/OutcomesView";
import { PatientPanel } from "./components/PatientPanel";
import { ReviewerBadge } from "./components/ReviewerBadge";
import { ScorePatient } from "./components/ScorePatient";
import { ThresholdSimulator } from "./components/ThresholdSimulator";
import { Worklist } from "./components/Worklist";
import { api, ApiError } from "./lib/api";
import { loadReviewer, saveReviewer } from "./lib/reviewer";
import type { Options, Stats } from "./lib/types";

type Tab = "worklist" | "outcomes" | "threshold" | "score" | "model";
const TABS: [Tab, string][] = [
  ["worklist", "Worklist"],
  ["outcomes", "Outcomes"],
  ["threshold", "Alert threshold"],
  ["score", "Score a patient"],
  ["model", "About the model"],
];

export default function App() {
  const [tab, setTab] = useState<Tab>("worklist");
  const [stats, setStats] = useState<Stats | null>(null);
  const [options, setOptions] = useState<Options | null>(null);
  const [selected, setSelected] = useState<number | null>(null);
  const [refreshKey, setRefreshKey] = useState(0);
  const [find, setFind] = useState("");
  const [findError, setFindError] = useState<string | null>(null);
  const [apiDown, setApiDown] = useState<string | null>(null);
  const [reviewer, setReviewer] = useState<string | null>(() => loadReviewer());

  const changeReviewer = (name: string | null) => {
    saveReviewer(name);
    setReviewer(name);
  };

  const loadStats = useCallback(() => {
    api.stats().then((s) => { setStats(s); setApiDown(null); })
      .catch((e) => setApiDown(e instanceof ApiError ? e.message : "The API is not responding."));
  }, []);

  useEffect(() => {
    loadStats();
    api.options().then(setOptions).catch(() => undefined);
  }, [loadStats]);

  async function findPatient(e: React.FormEvent) {
    e.preventDefault();
    const id = Number(find.trim());
    if (!Number.isInteger(id) || id <= 0) {
      setFindError("Enter a patient ID, e.g. 2978.");
      return;
    }
    try {
      await api.patient(id);
      setFindError(null);
      setSelected(id);
      setTab("worklist");
    } catch (err) {
      setFindError(err instanceof ApiError && err.status === 404 ? `No patient with ID ${id}.` : "Couldn't look up the patient.");
    }
  }

  const open = stats?.by_status.open ?? 0;

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">
          <h1>Drug A treatment-gap alerts</h1>
          <p className="counts">
            {stats ? (
              <>
                <strong>{open.toLocaleString()}</strong> open alerts
                <span className="sep" aria-hidden="true" />
                {stats.flagged.toLocaleString()} flagged of {stats.eligible.toLocaleString()} eligible patients
                <span className="sep" aria-hidden="true" />
                {stats.actioned.toLocaleString()} actioned
              </>
            ) : apiDown ? "" : "Loading…"}
          </p>
        </div>
        <div className="topbar-right">
        <ReviewerBadge reviewer={reviewer} onChange={changeReviewer} />
        <form className="find" onSubmit={findPatient} role="search">
          <label htmlFor="find-id">Find patient</label>
          <input id="find-id" inputMode="numeric" placeholder="Patient ID" value={find}
            onChange={(e) => setFind(e.target.value)} aria-describedby={findError ? "find-error" : undefined} />
          <button type="submit">Open</button>
          {findError && <span id="find-error" className="error-text">{findError}</span>}
        </form>
        </div>
      </header>

      <nav className="tabs" aria-label="Sections">
        {TABS.map(([id, label]) => (
          <button key={id} className={tab === id ? "tab is-on" : "tab"} aria-current={tab === id ? "page" : undefined}
            onClick={() => setTab(id)}>
            {label}
          </button>
        ))}
      </nav>

      {apiDown && (
        <div className="banner" role="alert">
          {apiDown} Start it with <code>uvicorn drug_a_alert.api.app:app</code>.
        </div>
      )}

      <main>
        {tab === "worklist" && (
          <div className="split">
            <Worklist options={options} selectedId={selected} onSelect={setSelected} refreshKey={refreshKey} />
            <PatientPanel patientId={selected} reviewer={reviewer} onChanged={() => { setRefreshKey((k) => k + 1); loadStats(); }} />
          </div>
        )}
        {tab === "outcomes" && <OutcomesView refreshKey={refreshKey} />}
        {tab === "threshold" && <ThresholdSimulator />}
        {tab === "score" && <ScorePatient options={options} />}
        {tab === "model" && <ModelPage />}
      </main>
    </div>
  );
}
