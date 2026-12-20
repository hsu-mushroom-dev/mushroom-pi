import { expect, it } from "vitest";
import { dateKey, day } from "./format";
it("자정에 한국 기준 날짜로 넘어간다", () => {
	expect(day(dateKey(15 * 3600))).toBe("1월 2일");
});
