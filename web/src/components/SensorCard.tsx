import type { Metric } from "../api/types";
import { valueText, labels, units, time } from "../domain/format";
import { target, assess } from "../domain/ranges";
import { useFarm } from "../hooks/farm";
import { useHistory } from "../hooks/queries";
import { Thermometer, Droplet, Wind, Sun } from "lucide-react";
export const symbols = {
	temperature: Thermometer,
	humidity: Droplet,
	co2: Wind,
	light: Sun,
};
import s from "../styles/app.module.css";
function Spark({ values }: { values: (number | null)[] }) {
	const clean = values.filter((v) => v !== null);
	if (clean.length < 2) return null;
	const min = Math.min(...clean),
		max = Math.max(...clean);
	const path = values
		.map((v, i) =>
			v === null
				? ""
				: (values[i - 1] == null ? "M" : "L") +
					(i * 46) / (values.length - 1) +
					" " +
					(max === min ? 9 : 16 - (14 * (v - min)) / (max - min)),
		)
		.join(" ");
	return (
		<svg
			role="img"
			aria-label="최근 1시간 추이"
			width="48"
			height="18"
			viewBox="0 0 48 18"
		>
			<path d={path} stroke="currentColor" strokeWidth="1.8" fill="none" />
		</svg>
	);
}
export function SensorCard({
	metric,
	large = false,
}: {
	metric: Metric;
	large?: boolean;
}) {
	const { status: snap, offline } = useFarm();
	const SymbolIcon = symbols[metric];
	const history = useHistory(3600);
	const n = snap[metric],
		severity = offline ? "stale" : assess(snap.growth_stage, metric, n);
	const flag =
		severity === "danger" ? "! 위험" : severity === "caution" ? "! 주의" : null;
	return (
		<article
			className={s.sensor}
			data-size={large ? "large" : "regular"}
			data-metric={metric}
			data-tone={severity}
		>
			<div className={s.sensorHead}>
				<SymbolIcon size={24} strokeWidth={1.8} />
				{labels[metric]}
				{!large &&
					(flag ? (
						<b>{flag}</b>
					) : history.data && n !== null ? (
						<Spark values={history.data.points.map((p) => p[metric])} />
					) : null)}
			</div>
			<div className={s.value}>
				{valueText(metric, n)}
				{n !== null && <small>{units[metric]}</small>}
			</div>
			<span>
				{offline
					? snap.timestamp > 0
						? `${time(snap.timestamp)} 기준`
						: "측정 기록 없음"
					: n === null
						? "센서 확인 필요"
						: large && flag
							? `${flag} · 범위 확인`
							: target(snap.growth_stage, metric)}
			</span>
		</article>
	);
}
