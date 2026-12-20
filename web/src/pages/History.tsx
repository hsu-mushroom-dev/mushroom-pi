import { useState } from "react";
import {
	LineChart,
	Line,
	CartesianGrid,
	ReferenceArea,
	ResponsiveContainer,
	Tooltip,
	XAxis,
	YAxis,
} from "recharts";
import {
	useHistory,
	useGrowth,
	useForecast,
	useAlerts,
} from "../hooks/queries";
import { metrics, type Metric } from "../api/types";
import { labels, units, time, dateKey, valueText, day } from "../domain/format";
import { ranges, target } from "../domain/ranges";
import { useFarm } from "../hooks/farm";
import { symbols } from "../components/SensorCard";
import s from "../styles/history.module.css";

const periods = [86400, 604800, 0];
const shortDate = (t: number) => dateKey(t).slice(5).replace("-", ".");
const epoch = (date: string) => Date.parse(`${date}T00:00:00+09:00`) / 1000;
const ticks = {
	fill: "var(--color-text-secondary)",
	fontSize: "var(--size-12)",
};
const tooltip = {
	background: "var(--color-surface)",
	border: "1px solid var(--color-line)",
	borderRadius: "var(--radius-12)",
	color: "var(--color-text-primary)",
};
function GraphCard({ metric, period }: { metric: Metric; period: number }) {
	const { status } = useFarm();
	const q = useHistory(period);
	const data = q.data?.points ?? [];
	const values = data.map((p) => p[metric]).filter((n) => n !== null);
	const stage = status.growth_stage;
	const band =
		metric === "light"
			? undefined
			: metric === "co2"
				? [0, ranges[stage].co2[0]]
				: ranges[stage][metric];
	const SymbolIcon = symbols[metric];
	return (
		<section className={s.graph} data-metric={metric}>
			<div className={s.head}>
				<b>
					<SymbolIcon size={24} strokeWidth={1.8} />
					{labels[metric]} {units[metric]}
				</b>
				<span>
					{metric === "light"
						? ["최근 24시간", "최근 7일", "전체 기록"][periods.indexOf(period)]
						: target(stage, metric)}
				</span>
			</div>
			{!values.length || q.isError ? (
				<p>
					{q.error?.message ??
						(q.isPending ? "기록을 불러오는 중…" : "수집된 기록이 없어요")}
				</p>
			) : (
				<>
					<div className={s.stats}>
						<b>현재 {valueText(metric, status[metric])}</b>
						<span>최저 {valueText(metric, Math.min(...values))}</span>
						<span>최고 {valueText(metric, Math.max(...values))}</span>
					</div>
					<div className={s.plot}>
						<ResponsiveContainer width="100%" height="100%">
							<LineChart
								data={data}
								margin={{ top: 8, right: 12, bottom: 0, left: 0 }}
							>
								<CartesianGrid vertical={false} stroke="var(--color-line)" />
								<XAxis
									dataKey="t"
									type="number"
									domain={["dataMin", "dataMax"]}
									tickFormatter={period === 86400 ? time : shortDate}
									tick={ticks}
									axisLine={false}
									tickLine={false}
									minTickGap={16}
								/>
								<YAxis
									tick={ticks}
									axisLine={false}
									tickLine={false}
									width={44}
									domain={["auto", "auto"]}
								/>
								{band && (
									<ReferenceArea
										y1={band[0]}
										y2={band[1]}
										ifOverflow="extendDomain"
										fill="var(--band)"
										fillOpacity={0.85}
									/>
								)}
								<Tooltip
									contentStyle={tooltip}
									labelFormatter={(v) =>
										`${day(dateKey(Number(v)))} ${time(Number(v))}`
									}
									formatter={(v) => [
										valueText(metric, Number(v)) + units[metric],
										labels[metric],
									]}
									itemStyle={{ color: "var(--color-text-primary)" }}
								/>
								<Line
									dataKey={metric}
									stroke="var(--series)"
									strokeWidth={2}
									dot={false}
									isAnimationActive={false}
								/>
							</LineChart>
						</ResponsiveContainer>
					</div>
				</>
			)}
		</section>
	);
}
function Growth() {
	const q = useGrowth(),
		{ data: f } = useForecast();
	const data = q.data?.points.map((p) => ({ ...p, t: epoch(p.date) })) ?? [];
	const rate = data.at(-1)?.growth_rate;
	return (
		<section className={s.graph}>
			<div className={s.head}>
				<b>생육 면적 %</b>
				<span>
					성장률 {rate == null ? "—" : `${(rate > 0 ? "+" : "") + rate}%p/일`}
				</span>
			</div>
			{!data.length || q.isError ? (
				<p>
					{q.error?.message ??
						(q.isPending
							? "생육 기록을 불러오는 중…"
							: "생육 데이터를 모으고 있어요")}
				</p>
			) : (
				<div className={s.growth}>
					<ResponsiveContainer width="100%" height="100%">
						<LineChart
							data={data}
							margin={{ top: 12, right: 12, bottom: 0, left: 0 }}
						>
							<CartesianGrid vertical={false} stroke="var(--color-line)" />
							<XAxis
								dataKey="t"
								type="number"
								domain={["dataMin", "dataMax"]}
								tickFormatter={shortDate}
								tick={ticks}
								axisLine={false}
								tickLine={false}
							/>
							<YAxis
								width={38}
								domain={[0, 100]}
								tick={ticks}
								axisLine={false}
								tickLine={false}
							/>
							{f?.available && (
								<ReferenceArea
									x1={epoch(f.harvest_from)}
									x2={epoch(f.harvest_to)}
									ifOverflow="extendDomain"
									fill="var(--color-band-growth)"
									fillOpacity={1}
									label={{
										value: "수확 예상",
										position: "insideTop",
										...ticks,
									}}
								/>
							)}
							<Tooltip
								contentStyle={tooltip}
								labelFormatter={(v) => day(dateKey(Number(v)))}
								formatter={(v) => [`${String(v)}%`, "면적"]}
							/>
							<Line
								dataKey="area_ratio"
								dot={{ r: 3 }}
								stroke="var(--color-text-primary)"
								label={data.length <= 8 ? { ...ticks, position: "top" } : false}
								strokeWidth={2}
								isAnimationActive={false}
							/>
						</LineChart>
					</ResponsiveContainer>
				</div>
			)}
		</section>
	);
}
export default function History({ compact = false }: { compact?: boolean }) {
	const [metric, setMetric] = useState<Metric>("temperature");
	const [period, setPeriod] = useState(86400);
	const alerts = useAlerts();
	return (
		<div className={s.history} data-compact={compact}>
			{!compact && (
				<div className={s.period}>
					{periods.map((p, i) => (
						<button
							type="button"
							key={p}
							aria-pressed={period === p}
							onClick={() => setPeriod(p)}
						>
							{["24시간", "7일", "전체"][i]}
						</button>
					))}
				</div>
			)}
			<div className={s.filters}>
				{metrics.map((k) => {
					const SymbolIcon = symbols[k];
					return (
						<button
							type="button"
							key={k}
							data-metric={k}
							aria-pressed={metric === k}
							onClick={() => setMetric(k)}
						>
							<SymbolIcon size={24} strokeWidth={1.8} />
							{labels[k]}
						</button>
					);
				})}
			</div>
			<GraphCard metric={metric} period={period} />
			<Growth />
			{!compact && (
				<section className={s.alerts}>
					<b>경고 이력</b>
					{alerts.data?.alerts.length ? (
						alerts.data.alerts.map((a) => (
							<article key={a.id}>
								<strong data-tone={a.level === "위험" ? "danger" : "caution"}>
									! {a.message} · {day(dateKey(a.t))} {time(a.t)}
								</strong>
								<small>{a.action}</small>
							</article>
						))
					) : (
						<p>
							{alerts.error?.message ??
								(alerts.isPending ? "불러오는 중…" : "경고 이력이 없어요")}
						</p>
					)}
				</section>
			)}
		</div>
	);
}
