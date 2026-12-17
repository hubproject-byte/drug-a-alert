// Typed client for the Drug A Treatment - Review API. All network calls go through here, so
// error handling and the base URL live in one place.
import type {
  Action,
  ActionType,
  ModelHistory,
  Outcomes,
  ModelInfo,
  Options,
  PatientDetail,
  PatientFeatures,
  PatientList,
  Prediction,
  Stats,
  ThresholdSimulation,
  WorklistQuery,
} from "./types";

const BASE = "/api/v1";

export class ApiError extends Error {
  constructor(public status: number, message: string, public requestId?: string) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${BASE}${path}`, {
      ...init,
      headers: { "Content-Type": "application/json", ...init?.headers },
    });
  } catch {
    throw new ApiError(0, "Can't reach the API. Check that it is running on port 8000.");
  }
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    const detail = Array.isArray(body.detail)
      ? body.detail.map((d: { loc: string[]; msg: string }) => `${d.loc.at(-1)}: ${d.msg}`).join("; ")
      : body.detail ?? res.statusText;
    throw new ApiError(res.status, detail, body.request_id);
  }
  return res.json() as Promise<T>;
}

function query(params: Record<string, unknown>): string {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== "" && v !== null) q.set(k, String(v));
  }
  const s = q.toString();
  return s ? `?${s}` : "";
}

export const api = {
  stats: () => request<Stats>("/stats"),
  options: () => request<Options>("/options"),
  model: () => request<ModelInfo>("/model"),
  modelHistory: () => request<ModelHistory>("/model/history"),
  thresholdSimulation: () => request<ThresholdSimulation>("/model/threshold-simulation"),
  outcomes: () => request<Outcomes>("/outcomes"),
  patients: (q: WorklistQuery) => request<PatientList>(`/patients${query({ ...q })}`),
  patient: (id: number) => request<PatientDetail>(`/patients/${id}`),
  predict: (features: PatientFeatures) =>
    request<Prediction>("/predict", { method: "POST", body: JSON.stringify(features) }),
  recordAction: (id: number, action: ActionType, reason: string, user: string) =>
    request<Action>(`/patients/${id}/actions`, {
      method: "POST",
      body: JSON.stringify({ action, reason: reason || null, user }),
    }),
};
