// Workbox가 함수 자체를 서비스 워커에 복사하므로 외부 값에 의존하지 않는다.
export const isFontAsset = ({
	sameOrigin,
	url,
	request,
}: {
	sameOrigin: boolean;
	url: URL;
	request: Pick<Request, "destination">;
}) =>
	sameOrigin &&
	request.destination === "font" &&
	url.pathname.startsWith("/assets/") &&
	url.pathname.endsWith(".woff2");
