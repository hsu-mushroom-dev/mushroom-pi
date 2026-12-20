import { expect, it } from "vitest";
import { isFontAsset } from "./fontCache";

it("같은 출처의 WOFF2 폰트만 저장하고 API와 다른 형식은 제외한다", () => {
	const asset = {
		sameOrigin: true,
		request: { destination: "font" as const },
		url: new URL("https://example.org/assets/subset.1.woff2?v=2"),
	};
	expect(isFontAsset(asset)).toBe(true);
	expect(isFontAsset({ ...asset, sameOrigin: false })).toBe(false);
	expect(isFontAsset({ ...asset, request: { destination: "image" } })).toBe(
		false,
	);
	for (const path of ["/api/stream", "/api/font.woff2", "/assets/font.woff"]) {
		expect(isFontAsset({ ...asset, url: new URL(path, asset.url) })).toBe(
			false,
		);
	}
});
