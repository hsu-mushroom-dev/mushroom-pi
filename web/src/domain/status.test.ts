import { expect, it } from "vitest";
import { status } from "../api/types";
import { normalize, modeText, stale } from "./status";
import { time, elapsed, valueText } from "./format";
import { assess } from "./ranges";
const data = normalize(
	status.parse({
		temperature: 0,
		humidity: null,
		co2: 0,
		light: 0,
		growth_stage: "생육단계",
		system_status: "주의",
		fan: false,
		led: false,
		humidifier: true,
		camera_image_url: null,
		timestamp: 100,
	}),
);
it("구형 측정 실패는 결측으로 처리하되 조도 0은 유지한다", () => {
	expect(data).toMatchObject({
		temperature: null,
		humidity: null,
		co2: null,
		light: 0,
		status_reasons: [],
		humidifier_available: true,
	});
	expect(data.mode).toBeUndefined();
	expect(valueText("temperature", null)).toBe("—");
	expect(valueText("co2", 1234)).toBe("1,234");
});
it("단계별 목표 경계와 주의, 위험을 구분한다", () => {
	expect(assess("발생단계", "temperature", 21)).toBe("normal");
	expect(assess("수확단계", "humidity", 74)).toBe("caution");
	expect(assess("생육단계", "co2", 1501)).toBe("caution");
	expect(assess("생육단계", "co2", 2500)).toBe("danger");
	expect(assess("생육단계", "humidity", null)).toBe("missing");
});
it("한국 시각과 갱신 시간, 30초 경계와 자동 복귀를 표시한다", () => {
	expect(time(0)).toBe("09:00");
	expect(elapsed(100.1, 106)).toBe("5초 전 갱신");
	expect(stale(data, 130)).toBe(false);
	expect(stale(data, 131)).toBe(true);
	expect(modeText({ ...data, mode: "manual", manual_until: 1900 }, 100)).toBe(
		"자동 복귀까지 30분",
	);
});
