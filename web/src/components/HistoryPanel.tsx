import { lazy, Suspense } from "react";
const Charts = lazy(() => import("../pages/History"));
export function History({ compact = false }: { compact?: boolean }) {
	return (
		<Suspense fallback={<p role="status">그래프를 불러오는 중…</p>}>
			<Charts compact={compact} />
		</Suspense>
	);
}
