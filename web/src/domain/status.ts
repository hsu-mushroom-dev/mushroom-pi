import type { Status } from "../api/types";
export const now = () => Math.floor(Date.now() / 1000);
export function normalize(s: Status): Status {
  return {
    ...s,
    temperature: s.temperature || null,
    humidity: s.humidity || null,
    co2: s.co2 || null,
  };
}
export const stale = (s: Status, at = now()) => at - s.timestamp > 30;
export function modeText(s: Status, at = now()) {
  if (s.mode === "auto") return "자동 모드";
  if (!s.mode) return "모드 확인 중";
  return s.manual_until == null
    ? "수동 모드"
    : "자동 복귀까지 " +
        Math.max(0, Math.ceil((s.manual_until - at) / 60)) +
        "분";
}
