import { session, type Session } from "./types";
import { now } from "../domain/status";
export const authKey =
  "farm-session-" +
  (import.meta.env.VITE_USE_MOCK === "true"
    ? "mock"
    : import.meta.env.VITE_API_BASE_URL);
export function readSession() {
  const raw = localStorage.getItem(authKey);
  if (raw) {
    try {
      const s = session.parse(JSON.parse(raw));
      if (s.expires_t > now()) return s;
    } catch {
      /* 잘못된 세션은 폐기한다. */
    }
    localStorage.removeItem(authKey);
  }
  return null;
}
export function saveSession(s: Session | null) {
  if (s) localStorage.setItem(authKey, JSON.stringify(s));
  else localStorage.removeItem(authKey);
  window.dispatchEvent(new Event("farm-session"));
}
