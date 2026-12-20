import { useEffect, useState, useRef } from "react";
import { api } from "../api/client";
export function useStream() {
  const [visible, setVisible] = useState(!document.hidden);
  const [state, setState] = useState<"loading" | "live" | "lost">("loading");
  const [key, setKey] = useState(0);
  const attempt = useRef(0);
  useEffect(() => {
    function changed() {
      setVisible(!document.hidden);
      setState("loading");
    }
    document.addEventListener("visibilitychange", changed);
    return () => document.removeEventListener("visibilitychange", changed);
  }, []);
  useEffect(() => {
    if (state !== "lost" || !visible) return;
    const id = setTimeout(
      () => {
        attempt.current++;
        setKey((k) => k + 1);
        setState("loading");
      },
      Math.min(30000, 1000 * 2 ** attempt.current),
    );
    return () => clearTimeout(id);
  }, [state, visible]);
  return {
    src: visible && state !== "lost" ? api.stream : undefined,
    state,
    key,
    live: () => {
      attempt.current = 0;
      setState("live");
    },
    fail: () => setState("lost"),
    retry: () => {
      attempt.current = 0;
      setKey((n) => n + 1);
      setState("loading");
    },
  };
}
