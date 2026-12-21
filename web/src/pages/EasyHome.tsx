import { Link } from "react-router";
import { SensorCard } from "../components/SensorCard";
import { ForecastCard } from "../components/FarmCards";
import { metrics } from "../api/types";
import { useFarm } from "../hooks/farm";
import { elapsed } from "../domain/format";
import s from "../styles/app.module.css";
export function EasyHome() {
	const { status, at, offline, open } = useFarm();
	const level = offline
		? "오프라인"
		: metrics.some((k) => status[k] === null) && status.system_status === "정상"
			? "주의"
			: status.system_status;
	return (
		<div className={s.easy}>
			<small>다음에 열어도 손쉬운 사용이 유지돼요.</small>
			<div className={s.between}>
				<button
					type="button"
					data-tone={
						level === "정상" ? "ok" : level === "위험" ? "danger" : "caution"
					}
					onClick={() => open("alerts")}
				>
					{level === "정상" ? "✓ " : "! "}
					{level}
				</button>
				<button type="button" onClick={() => open("targets")}>
					{status.growth_stage}
					{status.timestamp > 0 && ` · ${elapsed(status.timestamp, at)}`}
				</button>
			</div>
			{metrics.map((metric) => (
				<SensorCard key={metric} metric={metric} large />
			))}
			<ForecastCard />
			<div className={s.pair}>
				<Link to="/video">영상 보기</Link>
				<Link to="/history">기록 보기</Link>
			</div>
			<Link className={s.primary} to="/control">
				장치 조작하기　›
			</Link>
		</div>
	);
}
