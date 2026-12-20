import { Control } from "./Control";
import { History } from "../components/HistoryPanel";
import { VideoPlayer } from "../components/VideoPlayer";
import { SensorCard } from "../components/SensorCard";
import {
	DeviceSummary,
	ForecastCard,
	StatusCard,
} from "../components/FarmCards";
import { metrics } from "../api/types";
import { useFarm } from "../hooks/farm";
import { EasyHome } from "./EasyHome";
import s from "../styles/app.module.css";
export function Home() {
	const { easy, desktop } = useFarm();
	if (easy) return <EasyHome />;
	return (
		<div className={s.home}>
			<div className={s.overview}>
				<VideoPlayer preview={!desktop} />
				<div className={s.stack}>
					<StatusCard />
					<div className={s.pair}>
						{metrics.map((metric) => (
							<SensorCard key={metric} metric={metric} />
						))}
					</div>
					<ForecastCard />
				</div>
			</div>
			{desktop ? (
				<div className={s.dashboard}>
					<History compact />
					<Control compact />
				</div>
			) : (
				<DeviceSummary />
			)}
		</div>
	);
}
