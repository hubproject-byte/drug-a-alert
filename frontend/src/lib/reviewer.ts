// Who is using the worklist. Demo only: the name is entered once and remembered
// in this browser. In production the identity comes from hospital single sign-on
// and the API takes it from the authentication token, not from the browser.
const KEY = "drug-a-alert.reviewer";

export function loadReviewer(): string | null {
  try {
    const v = window.localStorage.getItem(KEY);
    return v && v.trim().length >= 2 ? v.trim() : null;
  } catch {
    return null; // storage blocked (private mode, sandbox) — just ask again
  }
}

export function saveReviewer(name: string | null): void {
  try {
    if (name) window.localStorage.setItem(KEY, name.trim());
    else window.localStorage.removeItem(KEY);
  } catch {
    /* not persisted; the name still works for this session */
  }
}
