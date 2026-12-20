import { http, HttpResponse as R } from "msw/http";
import { devices, type Status } from "../api/types";
import { dateKey } from "../domain/format";
import { now } from "../domain/status";
import { readSession } from "../api/auth";
const day = 86400;
const image = "/assets/farm.png";
const farm: Status = {
  temperature: 20.4,
  humidity: 91,
  light: 0,
  co2: 956,
  growth_stage: "생육단계",
  system_status: "정상",
  timestamp: now(),
  fan: false,
  led: false,
  humidifier: true,
  mode: "auto",
  manual_until: null,
  humidifier_available: true,
  status_reasons: [],
  camera_image_url: image,
};
const error = (status: number, message: string) =>
  R.json({ error: message }, { status });
const params = (r: Request) => new URL(r.url).searchParams;
const check = (r: Request) => {
  const s = readSession();
  return s && r.headers.get("Authorization") === "Bearer " + s.token;
};
function setMode(auto: boolean) {
  farm.mode = auto ? "auto" : "manual";
  farm.manual_until = auto ? null : now() + 1800;
}
let attempts = 0,
  lockedUntil = 0;
function sample(t: number) {
  const hour = ((t + 32400) % day) / 3600;
  const wave = Math.sin(((hour - 8) * Math.PI) / 12);
  const cycle = Math.sin((t * Math.PI) / 1440);
  return {
    t,
    temperature: +(19 + 1.7 * wave + 0.25 * cycle).toFixed(1),
    humidity: +(90 - 2 * wave + 3 * cycle).toFixed(1),
    co2: Math.round(1050 + 180 * Math.cos(t / 1000) + 90 * wave),
    light: hour >= 7 && hour < 18 ? Math.round(380 + 80 * wave) : 0,
  };
}
export const handlers = [
  http.get("/api/status", () => {
    if (farm.manual_until && farm.manual_until <= now()) setMode(true);
    return R.json({ ...farm, timestamp: now() });
  }),
  http.get("/api/health", () =>
    R.json({
      collector: "running",
      last_sensor_t: now(),
      last_image_t: now() - 60,
      sensors: { dht11: "ok", mhz14a: "ok", cds: "ok" },
      camera: "ok",
    }),
  ),
  http.get("/api/history", ({ request }) => {
    const p = params(request),
      from = Number(p.get("from")),
      to = Number(p.get("to")),
      start = Math.max(from, now() - 7 * day),
      step =
        Number(p.get("step")) || Math.max(60, Math.ceil((to - start) / 1000));
    if (!(from < to && step >= 1)) return error(400, "조회 기간을 확인하세요");
    const points = [];
    for (let t = start; t < to && points.length < 10000; t += step)
      points.push(sample(t));
    return R.json({ from, to, step, points });
  }),
  http.get("/api/images", ({ request }) => {
    const p = params(request),
      t = Math.floor(((Number(p.get("before")) || now() + 1) - 1) / 300) * 300;
    const images = Array.from(
      { length: Number(p.get("limit")) || 50 },
      (_, i) => ({ t: t - i * 300, url: image }),
    ).filter((x) => x.t > now() - day * 7);
    return R.json({ images, next_before: images.at(-1)?.t ?? null });
  }),
  http.get(
    "/api/stream",
    async () =>
      new R(await (await fetch(image)).blob(), {
        headers: { "Content-Type": "image/png", "Cache-Control": "no-store" },
      }),
  ),
  http.get("/api/growth", () => {
    const start = now() - 6 * day;
    const area = (i: number) =>
      +(74 / (1 + Math.exp(-1.05 * (i - 3.5)))).toFixed(1);
    return R.json({
      batch: { id: 1, name: "1주기", start_t: start },
      points: Array.from({ length: 7 }, (_, i) => ({
        date: dateKey(start + i * day),
        area_ratio: area(i),
        growth_rate: i ? +(area(i) - area(i - 1)).toFixed(1) : null,
      })),
    });
  }),
  http.get("/api/forecast", () =>
    R.json({
      available: true,
      stage: farm.growth_stage,
      harvest_from: dateKey(now() + 3 * day),
      harvest_to: dateKey(now() + 5 * day),
      days_left: 3,
      basis: {
        avg_temperature: 18.9,
        avg_humidity: 89.2,
        avg_co2: 1120,
        out_of_range_minutes: 45,
      },
      updated_t: now() - 60,
    }),
  ),
  http.get("/api/alerts", ({ request }) =>
    R.json({
      alerts: [
        ["humidity_low", "습도 낮음 · 82%", "가습기 물을 확인하세요"],
        ["co2_high", "CO₂ 높음 · 1,620 ppm", "환기팬을 확인하세요"],
        ["temperature_high", "온도 높음 · 22°C", "재배기 주변을 확인하세요"],
      ]
        .map(([type, message, action], i) => ({
          id: i + 1,
          t: now() - 3600 * (i + 1),
          level: "주의",
          type,
          message,
          action,
          resolved_t: now() - 1800 * (i + 1),
        }))
        .slice(0, Number(params(request).get("limit")) || 50),
    }),
  ),
  http.post("/api/auth/login", async ({ request }) => {
    if (now() < lockedUntil) return error(429, "잠시 후 다시 시도하세요");
    if (((await request.json()) as { password: string }).password !== "demo") {
      if (++attempts >= 5) {
        attempts = 0;
        lockedUntil = now() + 300;
        return error(429, "잠시 후 다시 시도하세요");
      }
      return error(401, "비밀번호가 맞지 않아요");
    }
    attempts = 0;
    return R.json({ token: crypto.randomUUID(), expires_t: now() + 43200 });
  }),
  http.post("/api/control", async ({ request }) => {
    if (!check(request)) return error(401, "로그인이 필요해요");
    const { device, value } = (await request.json()) as {
      device: (typeof devices)[number];
      value: boolean;
    };
    if (!devices.includes(device) || typeof value !== "boolean")
      return error(400, "잘못된 장치 요청");
    setTimeout(() => {
      setMode(false);
      farm[device] = value;
    }, 1250);
    return R.json({
      result: "ok",
      manual_mode: true,
      device,
      value,
      applied: true,
    });
  }),
  http.post("/api/settings", async ({ request }) => {
    if (!check(request)) return error(401, "로그인이 필요해요");
    const { auto_mode } = (await request.json()) as { auto_mode: boolean };
    if (typeof auto_mode !== "boolean") return error(400, "잘못된 모드 요청");
    setTimeout(() => setMode(auto_mode), 1250);
    return R.json({
      result: "ok",
      manual_mode: !auto_mode,
      request: { auto_mode },
    });
  }),
];
