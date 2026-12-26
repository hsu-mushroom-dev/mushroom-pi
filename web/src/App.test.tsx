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
const queries = vi.hoisted(() => ({
	status: vi.fn<
		() => {
			data?: { system_status: string; timestamp: number };
			error?: Error;
			refetch?: () => void;
		}
	>(() => ({ error: new Error("연결 실패") })),
	health: vi.fn(() => ({ data: { camera: "ok" } })),
}));
vi.mock("./hooks/queries", () => ({
	useStatus: queries.status,
	useHealth: queries.health,
	useAlerts: () => ({}),
	useForecast: () => ({}),
}));

afterEach(() => {
	cleanup();
	queries.status.mockReset();
	queries.health.mockReset();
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

const waiting = { system_status: "대기", timestamp: 0 };
it("첫 측정 전에는 연결 경고와 갱신 시각 없이 대기를 표시한다", () => {
	queries.status.mockReturnValue({ data: waiting });
	renderApp("/");
	expect(screen.getByText("측정 대기")).toBeTruthy();
	expect(screen.getByRole("status").textContent).toContain("첫 측정");
	expect(screen.queryByRole("alert")).toBeNull();
	expect(screen.queryByText(/갱신|09:00|오프라인/)).toBeNull();
});

it.each([undefined, waiting])(
	"통신 실패 시 유효한 시각 없이도 재시도할 수 있다 (%j)",
	(data) => {
		const refetch = vi.fn();
		queries.status.mockReturnValue({
			data,
			error: new Error("연결 실패"),
			refetch,
		});
		renderApp("/");
		expect(screen.getByRole("alert").textContent).toBe("! 재배기 연결 끊김");
		expect(screen.queryByText(/갱신|09:00/)).toBeNull();
		fireEvent.click(screen.getByRole("button", { name: "다시 시도" }));
		expect(refetch).toHaveBeenCalledOnce();
	},
);

it.each([
	["/video", "fail", true],
	["/", "fail", false],
	["/video", "ok", false],
] as const)(
	"%s에서 카메라 상태 %s에 맞게 안내한다",
	(path, camera, visible) => {
		queries.status.mockReturnValue({ data: waiting });
		queries.health.mockReturnValue({ data: { camera } });
		renderApp(path);
		expect(!!screen.queryByText("카메라 연결을 확인하세요")).toBe(visible);
	},
);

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
