import { humanize, points } from "../lib/format";
import type { Driver } from "../lib/types";

function DriverList({ title, items, kind }: { title: string; items: Driver[]; kind: "lower" | "raise" }) {
  const max = Math.max(0.01, ...items.map((d) => Math.abs(d.effect)));
  return (
    <div className="drivers-col">
      <h4>{title}</h4>
      {items.length === 0 ? (
        <p className="muted">Nothing notable.</p>
      ) : (
        <ul>
          {items.map((d) => (
            <li key={d.feature}>
              <span className="driver-text">
                {d.label}: <strong>{humanize(d.value)}</strong>
              </span>
              <span className={`driver-effect ${kind}`}>{points(d.effect)}</span>
              <span className="driver-bar" aria-hidden="true">
                <span className={kind} style={{ width: `${(Math.abs(d.effect) / max) * 100}%` }} />
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/** Top factors moving this patient's likelihood, compared with a typical eligible patient. */
export function Drivers({ lowers, raises }: { lowers: Driver[]; raises: Driver[] }) {
  return (
    <section className="drivers" aria-labelledby="drivers-title">
      <h3 id="drivers-title">What drives the likelihood</h3>
      <p className="muted small">Compared with a typical eligible patient, in percentage points.</p>
      <div className="drivers-grid">
        <DriverList title="Lowers it" items={lowers} kind="lower" />
        <DriverList title="Raises it" items={raises} kind="raise" />
      </div>
    </section>
  );
}
