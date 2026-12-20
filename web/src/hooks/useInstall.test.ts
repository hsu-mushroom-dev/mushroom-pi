import { expect, it } from "vitest";
import { platform } from "./useInstall";
it("아이폰 사파리와 다른 브라우저를 구분한다", () => {
	expect(platform("iPhone Version/19.1 Mobile Safari/605", 1).safari).toBe(
		true,
	);
	expect(platform("iPhone CriOS/153 Mobile Safari/605", 1)).toEqual({
		ios: true,
		safari: false,
	});
	expect(platform("Android Chrome Mobile Safari/500", 5).ios).toBe(false);
});
