import { Link } from "react-router";
import { devices } from "../api/types";
import { labels, day } from "../domain/format";
import { modeText } from "../domain/status";
import { useFarm } from "../hooks/farm";
import { useForecast } from "../hooks/queries";
import { Calendar, ChevronRight } from "lucide-react";
import s from "../styles/app.module.css";
export function StatusCard() {
	const { status, open, offline } = useFarm();
	const missing = (["temperature", "humidity", "co2", "light"] as const).find(
		(k) => status[k] === null,
	);
	const level = offline
		? "오프라인"
		: missing && status.system_status === "정상"
			? "주의"
			: status.system_status;
	const reason = offline
		? "마지막 수신 정보"
		: level === "정상"
			? "재배 환경이 좋아요"
			: (status.status_reasons[0] ??
				(missing
					? `${labels[missing]} 센서 확인 필요`
					: "재배 환경을 확인하세요"));
	return (
		<section className={s.environment}>
			<button type="button" onClick={() => open("targets")}>
				<span className={s.chip}>AI　{status.growth_stage}</span>
			</button>
			<button
				type="button"
				className={s.summary}
				onClick={() => open("alerts")}
				aria-label="종합 상태와 경고 이력"
			>
				<b
					data-tone={
						level === "정상" ? "ok" : level === "위험" ? "danger" : "caution"
					}
				>
					{level === "정상" ? "✓ " : "! "}
					{level}
				</b>
				<span>{reason}</span>
			</button>
		</section>
	);
}
export function ForecastCard() {
	const { data, error } = useForecast(),
		{ open } = useFarm();
	return (
		<button
			type="button"
			className={s.forecast}
			onClick={() => open("forecast")}
		>
			<Calendar size={24} strokeWidth={1.8} />
			{data?.available ? (
				<>
					<span>예상 수확일</span>
					<b>약 {data.days_left}일 남음</b>
					<span>
						· {day(data.harvest_from)}~
						{data.harvest_from.slice(0, 7) === data.harvest_to.slice(0, 7)
							? `${Number(data.harvest_to.slice(-2))}일`
							: day(data.harvest_to)}
					</span>
				</>
			) : (
				<span>
					{error?.message ??
						(data
							? "수확 예측 준비 중 · 생육 데이터를 모으고 있어요"
							: "수확 예측 불러오는 중…")}
				</span>
			)}
		</button>
	);
}
export function DeviceSummary() {
	const { status, at } = useFarm();
	return (
		<div className={s.deviceSummary}>
			<div>
				<b>장치 조작</b> <span className={s.chip}>{modeText(status, at)}</span>
				<div>
					{devices.map((d) => (
						<span key={d}>
							{d === "fan" ? "팬" : d === "led" ? "LED" : labels[d]}{" "}
							{d === "humidifier" && !status.humidifier_available
								? "미연결"
								: status[d]
									? "켜짐"
									: "꺼짐"}
						</span>
					))}
				</div>
			</div>
			<Link className={s.primary} to="/control">
				조작하기 <ChevronRight size={24} strokeWidth={1.8} />
			</Link>
		</div>
	);
}
