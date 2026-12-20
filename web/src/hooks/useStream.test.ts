import { it, expect, vi } from "vitest";
import { act, renderHook } from "@testing-library/react";
import { useStream } from "./useStream";
it("연결 실패 후 1초, 2초 간격으로 재연결하고 보이지 않을 때 중단한다", () => {
	vi.useFakeTimers();
	const { result, unmount } = renderHook(useStream);
	try {
		for (const delay of [1000, 2000]) {
			act(() => result.current.fail());
			act(() => vi.advanceTimersByTime(delay - 1));
			expect(result.current.src).toBeUndefined();
			act(() => vi.advanceTimersByTime(1));
			expect(result.current.src).toContain("/api/stream");
		}
		vi.spyOn(document, "hidden", "get").mockReturnValue(true);
		act(() => {
			document.dispatchEvent(new Event("visibilitychange"));
		});
		expect(result.current.src).toBeUndefined();
	} finally {
		unmount();
		vi.restoreAllMocks();
		vi.useRealTimers();
	}
});
