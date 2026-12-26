import { useInstall } from "./hooks/useInstall";
import { useRegisterSW } from "virtual:pwa-register/react";
import { mock } from "./api/client";
import { Control, ControlToast } from "./pages/Control";
import { Login } from "./components/Login";
import { DemoNotice } from "./components/DemoNotice";
import { useEffect, useState, useRef } from "react";
import {
	NavLink,
	Routes,
	Route,
	useLocation,
	Navigate,
	useNavigate,
} from "react-router";
import { Home } from "./pages/Home";
import { History } from "./components/HistoryPanel";
import { Live } from "./pages/Live";
import { House, Menu, Video, ChartLine, SlidersHorizontal } from "lucide-react";
import { Context, type Sheet } from "./hooks/farm";
import { useStatus, useAlerts, useForecast, useHealth } from "./hooks/queries";
import { useAuth } from "./hooks/useAuth";
import { useControl } from "./hooks/useControl";
import { now, stale } from "./domain/status";
import { time, elapsed, day, dateKey } from "./domain/format";
import { ranges, target } from "./domain/ranges";
import { stages } from "./api/types";
import s from "./styles/app.module.css";

const navIcons: Record<string, typeof House> = {
	home: House,
	video: Video,
	history: ChartLine,
	control: SlidersHorizontal,
};
const nav = [
	["/", "홈", "home"],
	["/video", "영상", "video"],
	["/history", "기록", "history"],
	["/control", "조작", "control"],
];
function Updates() {
	const {
		needRefresh: [ready],
		updateServiceWorker,
	} = useRegisterSW();
	return ready ? (
		<button
			type="button"
			className={s.primary}
			onClick={() => updateServiceWorker(true)}
		>
			새 버전이 있어요 · 새로고침
		</button>
	) : null;
}
function Overlay({
	pwa,
	sheet,
	close,
	show,
	toggle,
	easy,
	admin,
}: {
	pwa: ReturnType<typeof useInstall>;
	sheet: NonNullable<Sheet>;
	close: () => void;
	show: (v: Sheet) => void;
	toggle: () => void;
	easy: boolean;
	admin: boolean;
}) {
	const ref = useRef<HTMLDialogElement>(null);
	const alerts = useAlerts(),
		forecast = useForecast(),
		{ data } = useStatus();
	useEffect(() => {
		const el = ref.current;
		el?.showModal();
		return () => el?.close();
	}, []);
	const f = forecast.data;
	return (
		<dialog
			ref={ref}
			className={sheet === "menu" ? s.menu : s.sheet}
			onCancel={close}
			aria-labelledby="dialog-title"
			onPointerDown={(e) => {
				if (e.target === e.currentTarget) close();
			}}
		>
			{mock && <DemoNotice />}
			<div className={s.stack}>
				<div className={s.between}>
					<h2 id="dialog-title">
						{
							{
								menu: "메뉴",
								alerts: "경고 이력",
								forecast: "수확 예측",
								targets: "단계별 목표",
								install: "아이폰에 설치하기",
								login: "관리자 로그인",
								logout: "로그아웃할까요?",
								access: "장치 조작",
							}[sheet]
						}
					</h2>
					<button type="button" aria-label="닫기" onClick={close}>
						×
					</button>
				</div>
				{sheet === "menu" && (
					<>
						<button
							type="button"
							aria-pressed={easy}
							className={s.menuItem}
							onClick={toggle}
						>
							<b>가</b>
							<span>
								손쉬운 사용
								<small>
									{easy ? "기본 화면으로 전환" : "큰 글자와 큰 버튼"}
								</small>
							</span>
							<span className={s.switch} data-on={easy} />
						</button>
						{!pwa.hidden &&
							(pwa.ios ? (
								<button
									type="button"
									className={s.primary}
									onClick={() => show("install")}
								>
									아이폰에서 설치하는 방법
								</button>
							) : (
								<>
									<button
										type="button"
										className={s.primary}
										disabled={!pwa.ready}
										onClick={() => pwa.install()}
									>
										앱 설치하기
									</button>
									{!pwa.ready && (
										<small>
											설치 버튼이 비활성화되면 브라우저 메뉴에서 홈 화면에
											추가를 확인하세요.
										</small>
									)}
								</>
							))}
						<button
							type="button"
							className={s.secondary}
							onClick={() => show(admin ? "logout" : "login")}
						>
							관리자 {admin ? "로그아웃" : "로그인"}
						</button>
					</>
				)}
				{sheet === "install" && (
					<>
						<p>1. 사파리에서 이 페이지를 열고 공유 버튼을 눌러요.</p>
						<p>2. 아래로 내려 ‘홈 화면에 추가’를 선택해요.</p>
						<p>3. 오른쪽 위 ‘추가’를 누르면 설치돼요.</p>
						<button type="button" className={s.primary} onClick={close}>
							확인
						</button>
					</>
				)}
				{sheet === "targets" &&
					stages.map((stage) => (
						<div className={s.panel} key={stage}>
							<b>
								{stage}
								{stage === data?.growth_stage ? " · 현재 단계" : ""}
							</b>
							<p>
								{target(stage, "temperature")} ·{" "}
								{ranges[stage].humidity.join("~")}% · CO₂{" "}
								{ranges[stage].co2[0].toLocaleString("ko-KR")} ppm 이하
							</p>
						</div>
					))}
				{sheet === "alerts" &&
					(alerts.data?.alerts.length ? (
						alerts.data.alerts.map((a) => (
							<div className={s.panel} key={a.id}>
								<b data-tone={a.level === "위험" ? "danger" : "caution"}>
									! {a.level} · {a.message}
								</b>
								<p>
									{day(dateKey(a.t))} {time(a.t)}{" "}
									{a.resolved_t ? "· 해제됨" : ""}
								</p>
								{a.action}
							</div>
						))
					) : (
						<p>
							{alerts.error?.message ??
								(alerts.isPending ? "불러오는 중…" : "경고 이력이 없어요")}
						</p>
					))}
				{sheet === "forecast" &&
					(f?.available ? (
						<>
							<div className={s.panel}>
								<p>약 {f.days_left}일 남음</p>
								<h2>
									{day(f.harvest_from)}~{day(f.harvest_to)}
								</h2>
							</div>
							<div className={s.panel}>
								예측 기간 평균
								<p>
									{f.basis.avg_temperature}°C · {f.basis.avg_humidity}% · CO₂{" "}
									{f.basis.avg_co2.toLocaleString("ko-KR")} ppm
								</p>
								<p>목표 범위 이탈 {f.basis.out_of_range_minutes}분</p>
								<small>
									{day(dateKey(f.updated_t))} {time(f.updated_t)} 갱신
								</small>
								<small>생육 면적 추세로 계산한 추정치예요</small>
							</div>
						</>
					) : (
						<p>
							{forecast.error?.message ??
								f?.reason ??
								"수확 예측을 불러오는 중…"}
						</p>
					))}
				{(sheet === "login" || sheet === "logout") && (
					<Login close={close} logout={sheet === "logout"} />
				)}
				{sheet === "access" && (
					<>
						<p>조작하려면 관리자 로그인이 필요해요</p>
						<button
							type="button"
							className={s.primary}
							onClick={() => show("login")}
						>
							로그인
						</button>
					</>
				)}
				{["targets", "alerts", "forecast"].includes(sheet) && (
					<button type="button" className={s.primary} onClick={close}>
						확인
					</button>
				)}
			</div>
		</dialog>
	);
}

export default function App() {
	const pwa = useInstall();
	const location = useLocation(),
		navigate = useNavigate();
	const [at, setAt] = useState(now),
		[easy, setEasy] = useState(() => localStorage.getItem("easy") === "true");
	const [sheet, open] = useState<Sheet>(null);
	const [desktop, setDesktop] = useState(
		() => matchMedia("(min-width:1100px)").matches,
	);
	const { data: status, error, isPending, refetch } = useStatus(),
		auth = useAuth(),
		control = useControl();
	const health = useHealth();
	useEffect(() => {
		const id = setInterval(() => setAt(now()), 1000);
		const media = matchMedia("(min-width:1100px)");
		const change = () => setDesktop(media.matches);
		const login = () => open("login");
		media.addEventListener("change", change);
		window.addEventListener("farm-login", login);
		return () => {
			clearInterval(id);
			media.removeEventListener("change", change);
			window.removeEventListener("farm-login", login);
		};
	}, []);
	const { isSuccess, isError, reset } = control;
	useEffect(() => {
		if (isSuccess || isError) {
			const id = setTimeout(reset, 4000);
			return () => clearTimeout(id);
		}
	}, [isSuccess, isError, reset]);
	const toggleEasy = () => {
		localStorage.setItem("easy", String(!easy));
		setEasy(!easy);
		open(null);
		navigate("/");
	};
	const waiting = status?.system_status === "대기" && status.timestamp === 0,
		offline = Boolean(error || (status && !waiting && stale(status, at))),
		path = location.pathname;
	const simple = easy && path === "/",
		wide = desktop && path === "/" && !easy;
	const title = simple
		? "손쉬운 사용"
		: (
				{
					"/": "느타리버섯 재배기",
					"/video": "실시간 영상",
					"/control": "장치 조작",
					"/history": "환경 기록",
				} as Record<string, string>
			)[path];
	return (
		<div className={s.page} data-wide={wide} data-video={path === "/video"}>
			{mock && <DemoNotice />}
			<div className={s.container}>
				{offline && (
					<div className={s.warning} role="alert">
						! 재배기 연결 끊김
						{status && status.timestamp > 0
							? ` · 마지막 갱신 ${time(status.timestamp)}`
							: ""}
					</div>
				)}
				{!mock && <Updates />}
				{pwa.banner && path === "/" && (
					<div className={s.between}>
						<button type="button" onClick={() => open("install")}>
							아이폰 홈 화면에 추가
						</button>
						<button
							type="button"
							aria-label="설치 안내 닫기"
							onClick={pwa.dismiss}
						>
							×
						</button>
					</div>
				)}
				<header className={s.header}>
					<h1>{title}</h1>
					{simple ? (
						<button type="button" className={s.secondary} onClick={toggleEasy}>
							← 기본 화면으로
						</button>
					) : path === "/control" ? (
						<button
							type="button"
							onClick={() => open(auth.admin ? "logout" : "login")}
						>
							{auth.admin ? "로그아웃" : "관람자"}
						</button>
					) : path === "/history" ? (
						<span>{day(dateKey(at))}</span>
					) : (
						<div className={s.connection}>
							<strong data-tone={offline ? "caution" : "ok"}>
								{isPending
									? "연결 중…"
									: offline
										? "● 오프라인"
										: waiting
											? "측정 대기"
											: "● 온라인"}
							</strong>
							{status && status.timestamp > 0 && (
								<small>{elapsed(status.timestamp, at)}</small>
							)}
						</div>
					)}
					{wide && (
						<button
							type="button"
							className={s.secondary}
							onClick={() => open(auth.admin ? "logout" : "login")}
						>
							{auth.admin ? "로그아웃" : "관람자"}
						</button>
					)}
					<button
						type="button"
						className={s.menuButton}
						aria-label="메뉴"
						onClick={() => open("menu")}
					>
						<Menu size={24} strokeWidth={1.8} />
					</button>
				</header>
				<main>
					{path === "/video" && health.data?.camera === "fail" && (
						<p className={s.warning} role="alert">
							카메라 연결을 확인하세요
						</p>
					)}
					{isPending ? (
						<div className={s.skeleton} role="status">
							재배기 상태를 불러오는 중…
						</div>
					) : !status ||
						(waiting && error) ||
						error?.message === "데이터 형식 오류" ? (
						<div className={`${s.panel} ${s.stack}`}>
							<span>{error?.message ?? "데이터가 없어요"}</span>
							<button
								className={s.primary}
								type="button"
								onClick={() => refetch()}
							>
								다시 시도
							</button>
						</div>
					) : status.system_status === "대기" ? (
						<div className={`${s.panel} ${s.stack}`} role="status">
							<strong>첫 측정을 기다리고 있어요</strong>
							<span>측정이 끝나면 자동으로 표시돼요.</span>
						</div>
					) : (
						<Context.Provider
							value={{
								status,
								offline,
								at,
								easy,
								desktop,
								open,
								auth,
								control,
								toggleEasy,
							}}
						>
							{health.data?.collector === "stopped" && (
								<p className={s.warning}>수집기가 멈췄어요</p>
							)}
							<ControlToast />
							<Routes>
								<Route path="/control" element={<Control />} />
								<Route path="/" element={<Home />} />
								<Route path="/history" element={<History />} />
								<Route path="/video" element={<Live />} />
								<Route path="*" element={<Navigate to="/" replace />} />
							</Routes>
						</Context.Provider>
					)}
				</main>
				{!simple && !wide && (
					<nav className={s.tabs}>
						{nav.map(([to, label, icon]) => {
							const NavIcon = navIcons[icon];
							return (
								<NavLink key={to} to={to}>
									<NavIcon size={24} strokeWidth={1.8} />
									{label}
								</NavLink>
							);
						})}
					</nav>
				)}
				{sheet && (
					<Overlay
						pwa={pwa}
						sheet={sheet}
						close={() => open(null)}
						show={open}
						toggle={toggleEasy}
						easy={easy}
						admin={auth.admin}
					/>
				)}
			</div>
		</div>
	);
}
