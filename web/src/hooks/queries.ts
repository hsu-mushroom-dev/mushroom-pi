import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { api, ApiError } from "../api/client";
import { now } from "../domain/status";

export function useStatus() {
	return useQuery({
		queryKey: ["status"],
		queryFn: ({ signal }) =>
			api.status(AbortSignal.any([signal, AbortSignal.timeout(7000)])),
		refetchInterval: 5000,
		retry: false,
	});
}
export function useHealth() {
	return useQuery({
		queryKey: ["health"],
		queryFn: api.health,
		refetchInterval: 30000,
		retry: false,
	});
}
export function useHistory(period: number) {
	return useQuery({
		queryKey: ["history", period],
		queryFn: () => {
			const to = now();
			return api.history(
				period ? to - period : 0,
				to,
				period === 3600 ? 60 : period === 86400 ? 300 : undefined,
			);
		},
		refetchInterval: 60000,
	});
}
export function useGrowth() {
	return useQuery({
		queryKey: ["growth"],
		queryFn: api.growth,
		refetchInterval: 300000,
	});
}
export function useForecast() {
	return useQuery({
		queryKey: ["forecast"],
		queryFn: api.forecast,
		refetchInterval: 300000,
	});
}
export function useAlerts() {
	return useQuery({
		queryKey: ["alerts"],
		queryFn: api.alerts,
		// 화면을 다시 열어도 새로고침 전까지 미지원 상태를 유지한다.
		gcTime: Infinity,
		enabled: ({ state: { error } }) =>
			!(error instanceof ApiError && error.code === 404),
		retry,
		refetchInterval: 30000,
	});
}
export function useImages() {
	return useInfiniteQuery({
		queryKey: ["images"],
		initialPageParam: undefined as number | undefined,
		queryFn: ({ pageParam }) => api.images(pageParam),
		getNextPageParam: (last, _all, prev) =>
			last.images.length &&
			last.next_before &&
			(!prev || last.next_before < prev)
				? last.next_before
				: undefined,
		refetchInterval: 300000,
	});
}
export const retry = (count: number, error: Error) =>
	count < 1 &&
	(!(error instanceof ApiError) || error.code === 0 || error.code >= 500);
