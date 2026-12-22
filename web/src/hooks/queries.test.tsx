import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, renderHook } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { useAlerts } from "./queries";

afterEach(() => {
	cleanup();
	vi.useRealTimers();
	vi.unstubAllGlobals();
});

function mount(client: QueryClient) {
	return renderHook(useAlerts, {
		wrapper: ({ children }) => (
			<QueryClientProvider client={client}>{children}</QueryClientProvider>
		),
	});
}

it("경고 이력 404는 재진입해도 조회를 멈추고 새로고침 후 다시 조회한다", async () => {
	vi.useFakeTimers();
	const fetch = vi
		.fn()
		.mockResolvedValueOnce(new Response(null, { status: 404 }))
		.mockImplementation(async () => Response.json({ alerts: [] }));
	vi.stubGlobal("fetch", fetch);
	const client = new QueryClient();
	const first = mount(client);
	const advance = (ms: number) =>
		act(async () => {
			await vi.advanceTimersByTimeAsync(ms);
		});
	await advance(61000);
	expect(first.result.current.error?.message).toBe("경고 이력 준비 중");
	first.unmount();
	await advance(360000);
	mount(client);
	await advance(31000);
	expect(fetch).toHaveBeenCalledTimes(1);
	const refreshed = mount(new QueryClient());
	await advance(31000);
	expect(refreshed.result.current.data).toEqual({ alerts: [] });
	expect(fetch).toHaveBeenCalledTimes(3);
});
