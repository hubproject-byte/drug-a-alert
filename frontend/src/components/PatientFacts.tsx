import { formatDate, humanize } from "../lib/format";
import type { PatientDetail } from "../lib/types";

const CONDITIONS: [keyof PatientDetail["features"], string][] = [
  ["has_diabetes", "Diabetes"],
  ["has_heart_disease", "Heart disease"],
  ["has_immunocompromised", "Immunocompromised"],
  ["has_obesity", "Obesity"],
  ["has_hypertension", "Hypertension"],
  ["has_mental_health_disorders", "Mental health disorder"],
];
const CONTRA = ["None", "Low", "Medium", "High"];

/** Patient facts at diagnosis, laid out like a lab report: label, value, note. */
export function PatientFacts({ patient }: { patient: PatientDetail }) {
  const f = patient.features;
  const conditions = CONDITIONS.filter(([k]) => f[k]).map(([, label]) => label);
  const riskReason = [f.age >= 65 ? "age 65+" : null, conditions.length ? "high-risk condition" : null]
    .filter(Boolean)
    .join(" and ");

  const rows: [string, string, string?][] = [
    ["Diagnosed", formatDate(patient.diagnosis_date), humanize(f.location_type)],
    ["Age", `${f.age}`, f.gender === "F" ? "Female" : f.gender === "M" ? "Male" : "Gender unknown"],
    ["Diagnosing physician", humanize(f.physician_type), f.physician_state],
    ["Insurance", humanize(f.insurance_type)],
    ["High-risk conditions", conditions.length ? conditions.join(", ") : "None recorded"],
    ["High risk", patient.is_high_risk ? "Yes" : "No", riskReason || undefined],
    [
      "Symptoms, last 14 days",
      `${f.num_symptoms}`,
      f.days_symptom_to_dx > 0
        ? `first ${f.days_symptom_to_dx} day${f.days_symptom_to_dx === 1 ? "" : "s"} before diagnosis`
        : f.days_symptom_to_dx === 0
          ? "first on the day of diagnosis"
          : "none recorded",
    ],
    ["Difficulty breathing", f.has_difficulty_breathing ? "Yes" : "No"],
    ["Contraindicated medication", CONTRA[f.contraindication_level] ?? "Unknown"],
    ["Healthcare visits, prior year", `${f.num_visits_prior_year}`],
  ];

  return (
    <section aria-labelledby="facts-title">
      <h3 id="facts-title">At diagnosis</h3>
      <table className="facts">
        <tbody>
          {rows.map(([label, value, note]) => (
            <tr key={label}>
              <th scope="row">{label}</th>
              <td>{value}</td>
              <td className="muted">{note ?? ""}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
