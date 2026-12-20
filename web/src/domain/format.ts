import type { Metric } from "../api/types";
export const labels = {
  temperature: "온도",
  humidity: "습도",
  co2: "CO₂",
  light: "조도",
  fan: "환기팬",
  led: "LED 조명",
  humidifier: "가습기",
};
export const units = {
  temperature: "°C",
  humidity: "%",
  co2: "ppm",
  light: "lux",
};
export function valueText(key: Metric, n: number | null) {
  if (n === null) return "—";
  return key === "temperature"
    ? n.toFixed(1)
    : n.toLocaleString("ko-KR", {
        maximumFractionDigits: key === "humidity" ? 1 : 0,
      });
}
const clock = new Intl.DateTimeFormat("ko-KR", {
  timeZone: "Asia/Seoul",
  hour: "2-digit",
  minute: "2-digit",
  hourCycle: "h23",
});
export const time = (t: number) => clock.format(t * 1000);
export const dateKey = (t: number) =>
  new Date((t + 32400) * 1000).toISOString().slice(0, 10);
export function day(date: string) {
  return Number(date.slice(5, 7)) + "월 " + Number(date.slice(-2)) + "일";
}
export function elapsed(t: number, at: number) {
  return Math.max(0, Math.floor(at - t)) + "초 전 갱신";
}
