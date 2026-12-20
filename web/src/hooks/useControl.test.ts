import { it, expect, vi, afterEach } from "vitest";
import { applyCommand } from "./useControl";
import { api } from "../api/client";
import { saveSession, readSession } from "../api/auth";
import { now } from "../domain/status";
import { status } from "../api/types";

const command = { device: "fan", value: true } as const;
function setup() {
	vi.useFakeTimers();
	vi.spyOn(api, "control").mockResolvedValue({
		...command,
		result: "ok",
		applied: true,
		manual_mode: true,
	});
	const data = status.parse({
		temperature: 20.4,
		humidity: 91,
		co2: 956,
		light: 0,
		growth_stage: "생육단계",
		system_status: "정상",
		fan: false,
		led: false,
		humidifier: true,
		camera_image_url: null,
		timestamp: now(),
	});
	const poll = vi.spyOn(api, "status").mockResolvedValue(data);
	return { data, poll };
}
afterEach(() => {
	vi.useRealTimers();
	vi.restoreAllMocks();
	vi.unstubAllGlobals();
	localStorage.clear();
});
it("요청 성공 후에도 상태가 반영될 때까지 2초마다 기다린다", async () => {
	const { data, poll } = setup();
	const task = applyCommand(command);
	let complete = false;
	task.then(() => {
		complete = true;
	});
	await vi.advanceTimersByTimeAsync(2000);
	expect(poll).toHaveBeenCalledTimes(1);
	expect(complete).toBe(false);
	poll.mockResolvedValue({ ...data, fan: true });
	await vi.advanceTimersByTimeAsync(2000);
	expect((await task).fan).toBe(true);
	expect(poll).toHaveBeenCalledTimes(2);
});
it("10초 동안 값이 그대로면 적용에 실패한다", async () => {
	setup();
	const result = expect(applyCommand(command)).rejects.toThrow("적용에 실패");
	await vi.advanceTimersByTimeAsync(10000);
	await result;
});
it("401이면 저장된 세션을 지우고 로그인을 요청한다", async () => {
	saveSession({ token: crypto.randomUUID(), expires_t: now() + 120 });
	const listener = vi.fn();
	window.addEventListener("farm-login", listener, { once: true });
	vi.stubGlobal(
		"fetch",
		vi.fn().mockResolvedValue(new Response(null, { status: 401 })),
	);
	await expect(applyCommand(command)).rejects.toMatchObject({ code: 401 });
	expect(readSession()).toBeNull();
	expect(listener).toHaveBeenCalledOnce();
});
it("Pi에 로그인이 없으면 준비 중으로 표시한다", async () => {
	vi.stubGlobal(
		"fetch",
		vi.fn().mockResolvedValue(new Response(null, { status: 404 })),
	);
	await expect(api.login("")).rejects.toThrow("관리자 로그인 준비 중");
});
it("HTTP 200이라도 applied가 false이면 완료로 표시하지 않는다", async () => {
	saveSession({ token: crypto.randomUUID(), expires_t: now() + 120 });
	vi.stubGlobal(
		"fetch",
		vi
			.fn()
			.mockResolvedValue(
				Response.json({ result: "ok", applied: false, request: command }),
			),
	);
	await expect(applyCommand(command)).rejects.toThrow("적용에 실패");
});
