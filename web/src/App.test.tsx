import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
	cleanup,
	fireEvent,
	render,
	screen,
	within,
} from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, expect, it, vi } from "vitest";
import App from "./App";

const mode = vi.hoisted(() => ({ mock: false }));
vi.mock("./api/client", async (original) => ({
	...(await original<typeof import("./api/client")>()),
	get mock() {
		return mode.mock;
	},
}));
vi.mock("virtual:pwa-register/react", () => ({
	useRegisterSW: () => ({ needRefresh: [false] }),
}));
vi.mock("./hooks/queries", () => ({
	useStatus: () => ({ error: new Error("연결 실패") }),
	useHealth: () => ({}),
	useAlerts: () => ({}),
	useForecast: () => ({}),
}));

afterEach(() => {
	cleanup();
	localStorage.clear();
});

function renderApp(path: string) {
	render(
		<MemoryRouter initialEntries={[path]}>
			<QueryClientProvider client={new QueryClient()}>
				<App />
			</QueryClientProvider>
		</MemoryRouter>,
	);
}

const notice = "시연용 예시 데이터예요";
const hint = "체험용 비밀번호: demo";

it.each(["/", "/video", "/history", "/control"])(
	"%s에서 목업 안내와 연결 경고를 따로 표시한다",
	(path) => {
		mode.mock = true;
		localStorage.setItem("easy", "true");
		renderApp(path);
		expect(screen.getByText(notice).closest('[role="alert"]')).toBeNull();
		expect(screen.getByRole("alert").textContent).toContain("재배기 연결 끊김");
		expect(screen.queryByText(hint)).toBeNull();
	},
);

it.each([true, false])("목업 여부에 따라 안내를 표시한다 (mock=%s)", (mock) => {
	mode.mock = mock;
	renderApp("/control");
	expect(!!screen.queryByText(notice)).toBe(mock);
	fireEvent.click(screen.getByRole("button", { name: "관람자" }));
	const dialog = within(screen.getByRole("dialog"));
	expect(!!dialog.queryByText(notice)).toBe(mock);
	expect(!!dialog.queryByText(hint)).toBe(mock);
});
