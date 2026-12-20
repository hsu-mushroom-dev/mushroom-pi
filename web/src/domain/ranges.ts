import type { Metric, Stage } from "../api/types";
type Targets = {
  temperature: [number, number];
  humidity: [number, number];
  co2: [number, number];
};
export const ranges: Record<Stage, Targets> = {
  발생단계: { temperature: [21, 23], humidity: [90, 95], co2: [1200, 2000] },
  생육단계: { temperature: [16, 21], humidity: [85, 95], co2: [1500, 2500] },
  수확단계: { temperature: [14, 16], humidity: [65, 73], co2: [1100, 1100] },
};
export function assess(stage: Stage, key: Metric, value: number | null) {
  if (value === null) return "missing";
  if (key === "light") return "normal";
  const [lo, hi] = ranges[stage][key];
  if (key === "co2")
    return value >= hi ? "danger" : value > lo ? "caution" : "normal";
  return value < lo || value > hi ? "caution" : "normal";
}
export function target(stage: Stage, key: Metric) {
  if (key === "light") return "최근 1시간";
  const [a, b] = ranges[stage][key];
  return key === "co2"
    ? "목표 " + a.toLocaleString("ko-KR") + " ppm 이하"
    : "목표 " + a + "~" + b + (key === "humidity" ? "%" : "°C");
}
