import type { ActionType, Status } from "./types";

export const pct = (x: number, digits = 0) => `${(x * 100).toFixed(digits)}%`;

/** A likelihood as a whole percent. A model never predicts exactly 0, so values that would round
 * to 0% (or 100%) are shown as "<1%" (">99%") rather than suggesting certainty. */
export const formatLikelihood = (x: number) => {
  if (x > 0 && x < 0.005) return "<1%";
  if (x < 1 && x >= 0.995) return ">99%";
  return pct(x);
};

/** Effect on likelihood in percentage points, e.g. −0.123 -> "−12 pts". */
export const points = (effect: number) => {
  const p = Math.round(effect * 100);
  if (p === 0) return effect < 0 ? "−<1 pt" : "+<1 pt";
  return `${p > 0 ? "+" : "−"}${Math.abs(p)} pt${Math.abs(p) === 1 ? "" : "s"}`;
};

/** Title-case the upper-case EMR values for display: "EMERGENCY ROOM - HOSPITAL" -> "Emergency room - hospital". */
export const humanize = (s: string) => {
  if (!s) return s;
  if (s.length <= 3) return s; // state codes, M/F
  const lower = s.toLowerCase();
  return lower.charAt(0).toUpperCase() + lower.slice(1);
};

export const ACTION_LABELS: Record<ActionType, string> = {
  acknowledged: "Acknowledged",
  prescribed: "Prescribed Drug A",
  not_appropriate: "Not clinically appropriate",
  patient_declined: "Patient declined",
  dismissed: "Dismissed",
};

export const STATUS_LABELS: Record<Status, string> = { open: "Open", ...ACTION_LABELS };

export const formatDate = (iso: string) =>
  new Date(iso.length === 10 ? `${iso}T00:00:00` : iso).toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
  });

export const formatDateTimeSeconds = (iso: string) =>
  new Date(iso).toLocaleString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });

export const formatDateTime = (iso: string) =>
  new Date(iso).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
