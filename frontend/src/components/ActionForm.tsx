import { useState } from "react";
import { api, ApiError } from "../lib/api";
import { ACTION_LABELS, formatDateTime, pct } from "../lib/format";
import type { Action, ActionType } from "../lib/types";

const CHOICES: ActionType[] = ["prescribed", "acknowledged", "not_appropriate", "patient_declined", "dismissed"];
const NEEDS_REASON: ActionType[] = ["not_appropriate", "dismissed"];

interface Props {
  patientId: number;
  history: Action[];
  reviewer: string | null;
  onRecorded: () => void;
}

/** Record what happened with the alert. Feeds the feedback loop for the next model. */
export function ActionForm({ patientId, history, reviewer, onRecorded }: Props) {
  const [choice, setChoice] = useState<ActionType | null>(null);
  const [reason, setReason] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState<string | null>(null);

  const reasonRequired = choice !== null && NEEDS_REASON.includes(choice);
  const canSave = choice !== null && reviewer !== null && (!reasonRequired || reason.trim() !== "");

  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!choice || !canSave || !reviewer) return;
    setSaving(true);
    setError(null);
    try {
      await api.recordAction(patientId, choice, reason.trim(), reviewer);
      setSaved(ACTION_LABELS[choice]);
      setChoice(null);
      setReason("");
      onRecorded();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't save the action. Try again.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <section aria-labelledby="action-title">
      <h3 id="action-title">Record action</h3>
      <form onSubmit={save} className="action-form">
        <fieldset>
          <legend className="sr-only">Outcome</legend>
          <div className="choices">
            {CHOICES.map((c) => (
              <label key={c} className={`choice ${choice === c ? "is-on" : ""}`}>
                <input
                  type="radio"
                  name="action"
                  value={c}
                  checked={choice === c}
                  onChange={() => {
                    setChoice(c);
                    setSaved(null);
                  }}
                />
                {ACTION_LABELS[c]}
              </label>
            ))}
          </div>
        </fieldset>
        <div className="action-fields">
          <label>
            <span>
              Reason {reasonRequired ? <span className="req">(required)</span> : <span className="muted">(optional)</span>}
            </span>
            <textarea
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              rows={2}
              maxLength={500}
              placeholder={reasonRequired ? "Why isn't Drug A right for this patient?" : "Add a note"}
            />
          </label>
        </div>
        <div className="action-submit">
          <button type="submit" className="primary" disabled={!canSave || saving}>
            {saving ? "Recording…" : "Record action"}
          </button>
          {reviewer ? (
            <span className="muted small">Recorded as {reviewer}</span>
          ) : (
            <span className="error-text">Sign in at the top of the page to record actions.</span>
          )}
          {saved && <span className="ok-text" role="status">Recorded: {saved}</span>}
          {error && <span className="error-text" role="alert">{error}</span>}
        </div>
      </form>

      {history.length > 0 && (
        <div className="history">
          <h4>History</h4>
          <ol>
            {history.map((a) => (
              <li key={a.id}>
                <strong>{ACTION_LABELS[a.action]}</strong> by {a.user}, {formatDateTime(a.created_at)}
                {a.likelihood !== null && <span className="muted"> (likelihood then {pct(a.likelihood)})</span>}
                {a.reason && <div className="history-reason">{a.reason}</div>}
              </li>
            ))}
          </ol>
        </div>
      )}
    </section>
  );
}
