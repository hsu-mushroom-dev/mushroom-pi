import { expect, it, vi, afterEach } from "vitest";
import { render, screen, fireEvent, cleanup } from "@testing-library/react";
import { Login } from "./Login";
import { api, ApiError } from "../api/client";
import { readSession } from "../api/auth";
afterEach(() => {
	cleanup();
	vi.restoreAllMocks();
	localStorage.clear();
});
it("비밀번호가 틀리면 입력값을 지우고 다시 시도하게 한다", async () => {
	vi.spyOn(api, "login").mockRejectedValue(
		new ApiError("비밀번호가 맞지 않아요", 401),
	);
	const close = vi.fn();
	render(<Login close={close} logout={false} />);
	const input = screen.getByLabelText("비밀번호") as HTMLInputElement;
	fireEvent.change(input, { target: { value: "wrong" } });
	fireEvent.click(screen.getByRole("button", { name: "로그인" }));
	expect((await screen.findByRole("alert")).textContent).toContain(
		"맞지 않아요",
	);
	expect(input.value).toBe("");
	expect(close).not.toHaveBeenCalled();
	expect(readSession()).toBeNull();
});
it("로그인 성공 시 토큰과 만료 시각만 저장한다", async () => {
	const session = {
		token: crypto.randomUUID(),
		expires_t: Math.floor(Date.now() / 1000) + 60,
	};
	vi.spyOn(api, "login").mockResolvedValue(session);
	const close = vi.fn();
	render(<Login close={close} logout={false} />);
	fireEvent.change(screen.getByLabelText("비밀번호"), {
		target: { value: "demo" },
	});
	fireEvent.click(screen.getByRole("button", { name: "로그인" }));
	await vi.waitFor(() => expect(close).toHaveBeenCalledOnce());
	expect(readSession()).toEqual(session);
	expect(JSON.stringify(localStorage)).not.toContain("demo");
});
