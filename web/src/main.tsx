import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

import { retry } from "./hooks/queries";
import App from "./App";
import "pretendard/dist/web/variable/pretendardvariable-dynamic-subset.css";
import "./styles/tokens.css";
const client = new QueryClient({
	defaultOptions: { queries: { retry, staleTime: 4000 } },
});
async function start() {
	if (import.meta.env.VITE_USE_MOCK === "true")
		await (await import("./mocks/browser")).startMocks();
	const root = document.getElementById("root");
	if (root)
		createRoot(root).render(
			<BrowserRouter>
				<QueryClientProvider client={client}>
					<App />
				</QueryClientProvider>
			</BrowserRouter>,
		);
}
start().catch(() => {
	document.body.textContent =
		"앱을 불러오지 못했어요. 브라우저 설정을 확인하고 새로고침해 주세요.";
});
