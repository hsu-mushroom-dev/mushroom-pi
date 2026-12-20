import type { ZodType } from "zod";
import * as schema from "./types";
import { normalize } from "../domain/status";
import { readSession, saveSession } from "./auth";
export const mock = import.meta.env.VITE_USE_MOCK === "true";
const base = mock
  ? ""
  : (import.meta.env.VITE_API_BASE_URL ?? "").replace(/\/$/, "");
export const endpoint = (path: string) => base + "/api/" + path;
export function photoUrl(url: string | null) {
  if (!url) return undefined;
  try {
    const u = new URL(url, base || location.origin);
    if (!["http:", "https:"].includes(u.protocol)) return;
    if (base && u.pathname.startsWith("/api/camera/"))
      return base + u.pathname + u.search;
    return u.href;
  } catch {
    return;
  }
}
export class ApiError extends Error {
  code: number;
  constructor(message: string, code: number) {
    super(message);
    this.code = code;
  }
}
async function request<T>(
  path: string,
  shape: ZodType<T>,
  body?: unknown,
  signal?: AbortSignal,
) {
  const secured = path === "control" || path === "settings";
  const token = secured ? readSession()?.token : null;
  const authError = () => {
    saveSession(null);
    window.dispatchEvent(new Event("farm-login"));
    return new ApiError("다시 로그인해 주세요", 401);
  };
  if (secured && !token) throw authError();
  let res: Response;
  try {
    res = await fetch(endpoint(path), {
      method: body ? "POST" : "GET",
      cache: "no-store",
      headers: {
        ...(body ? { "Content-Type": "application/json" } : {}),
        ...(token ? { Authorization: "Bearer " + token } : {}),
      },
      body: body ? JSON.stringify(body) : undefined,
      signal: signal ?? AbortSignal.timeout(8000),
    });
  } catch {
    throw new ApiError("재배기에 연결할 수 없어요", 0);
  }
  if (res.status === 401 && secured) throw authError();
  if (path === "auth/login") {
    if ([404, 405, 501].includes(res.status))
      throw new ApiError("관리자 로그인 준비 중", res.status);
    if (res.status === 401) throw new ApiError("비밀번호가 맞지 않아요", 401);
    if (res.status === 429)
      throw new ApiError("5분 후 다시 시도해 주세요", 429);
  }
  if (!res.ok)
    throw new ApiError(
      res.status === 404 ? "데이터 수집 준비 중" : "요청에 실패했어요",
      res.status,
    );
  const data = shape.safeParse(await res.json().catch(() => undefined));
  if (!data.success) throw new ApiError("데이터 형식 오류", 422);
  return data.data;
}
export const api = {
  status: async (signal?: AbortSignal) =>
    normalize(await request("status", schema.status, undefined, signal)),
  health: () => request("health", schema.health),
  history: (from: number, to: number, step?: number) =>
    request(
      "history?from=" + from + "&to=" + to + (step ? "&step=" + step : ""),
      schema.history,
    ),
  images: (before?: number) =>
    request(
      "images?limit=12" + (before ? "&before=" + before : ""),
      schema.images,
    ),
  growth: () => request("growth", schema.growth),
  forecast: () => request("forecast", schema.forecast),
  alerts: () => request("alerts?limit=50", schema.alerts),
  login: (password: string) =>
    request("auth/login", schema.session, { password }),
  control: (device: schema.Device, value: boolean, signal: AbortSignal) =>
    request("control", schema.control, { device, value }, signal),
  settings: (auto_mode: boolean, signal: AbortSignal) =>
    request("settings", schema.settings, { auto_mode }, signal),
  stream: endpoint("stream"),
};
