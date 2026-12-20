import { useState, useEffect } from "react";
import { readSession, saveSession } from "../api/auth";
import { api } from "../api/client";
export function useAuth() {
  const [session, set] = useState(readSession);
  useEffect(() => {
    const sync = () => set(readSession());
    window.addEventListener("farm-session", sync);
    window.addEventListener("storage", sync);
    const timer = session
      ? setTimeout(
          sync,
          Math.max(0, session.expires_t * 1000 - Date.now()) + 20,
        )
      : undefined;
    return () => {
      clearTimeout(timer);
      window.removeEventListener("farm-session", sync);
      window.removeEventListener("storage", sync);
    };
  }, [session]);
  return {
    admin: Boolean(session),
    login: async (password: string) => saveSession(await api.login(password)),
    logout: () => saveSession(null),
  };
}
