import { Fan, Lightbulb, Droplets, LockKeyhole } from "lucide-react";
import { devices, type Device } from "../api/types";
import { useFarm } from "../hooks/farm";
import { labels } from "../domain/format";
import { modeText } from "../domain/status";
import ui from "../styles/app.module.css";
import s from "../styles/control.module.css";
const icons = { fan: Fan, led: Lightbulb, humidifier: Droplets };
function DeviceToggle({ device }: { device: Device }) {
	const { status, open, auth, control, offline } = useFarm();
	const Glyph = icons[device],
		on = status[device],
		missing = device === "humidifier" && !status.humidifier_available;
	const selected = control.variables?.device === device,
		pending = selected && control.isPending;
	const failed = selected && control.isError;
	return (
		<button
			type="button"
			className={s.device}
			aria-label={
				labels[device] +
				(missing
					? " 연결 안 됨"
					: pending
						? " 적용 중"
						: on
							? " 끄기"
							: " 켜기") +
				(!auth.admin ? " · 잠김" : "")
			}
			aria-pressed={on}
			disabled={missing || offline || control.isPending}
			onClick={() =>
				auth.admin ? control.mutate({ device, value: !on }) : open("access")
			}
		>
			<span className={s.glyph}>
				<Glyph size={24} strokeWidth={1.8} />
			</span>
			<span className={s.details}>
				<b>{labels[device]}</b>
				{missing ? (
					<small data-tone="caution">
						⚠ 가습기 연결 안 됨 · 플러그를 확인하세요
					</small>
				) : (
					<small data-tone={failed ? "danger" : undefined}>
						{pending
							? "적용 중…"
							: failed
								? "적용 실패 · 다시 시도"
								: on
									? "켜짐"
									: "꺼짐"}
					</small>
				)}
			</span>
			{!auth.admin && <LockKeyhole size={24} strokeWidth={1.8} />}
			<span className={ui.switch} data-on={on} />
		</button>
	);
}
export function Control({ compact = false }: { compact?: boolean }) {
	const { status, open, auth, control, offline, at } = useFarm();
	const modePending = control.isPending && control.variables?.device === "mode";
	return (
		<section className={s.controls} data-compact={compact}>
			<div className={s.top}>
				<b>{compact ? "장치 조작" : "운영 모드"}</b>
				{compact && !auth.admin ? (
					<button
						type="button"
						className={ui.primary}
						onClick={() => open("login")}
					>
						조작하려면 관리자 로그인
					</button>
				) : (
					<div className={s.modes}>
						{(["auto", "manual"] as const).map((m, i) => (
							<button
								type="button"
								key={m}
								aria-pressed={status.mode === m}
								disabled={offline || control.isPending}
								onClick={() => {
									if (!auth.admin) open("access");
									else if (status.mode !== m)
										control.mutate({ device: "mode", value: m === "auto" });
								}}
							>
								{i ? "수동" : "자동"}
								{!auth.admin && <LockKeyhole size={24} strokeWidth={1.8} />}
							</button>
						))}
					</div>
				)}
			</div>
			{!auth.admin && !compact ? (
				<div className={s.access}>
					<p>조작하려면 관리자 로그인이 필요해요</p>
					<button
						type="button"
						className={ui.primary}
						onClick={() => open("login")}
					>
						로그인
					</button>
				</div>
			) : (
				<p className={s.note}>
					{offline
						? "재배기 연결이 끊겨 조작할 수 없어요"
						: modePending
							? "운영 모드 적용 중…"
							: status.mode === "auto" && auth.admin
								? "재배 환경에 맞춰 자동으로 조절해요 · 장치를 누르면 수동 모드로 바뀌어요"
								: modeText(status, at)}
				</p>
			)}
			{devices.map((device) => (
				<DeviceToggle key={device} device={device} />
			))}
		</section>
	);
}
export function ControlToast() {
	const { control } = useFarm(),
		cmd = control.variables;
	if (!cmd || control.isPending || control.isIdle) return null;
	const text =
		cmd.device === "mode"
			? (cmd.value ? "자동" : "수동") + " 모드로 바꿨어요"
			: labels[cmd.device] +
				(cmd.device === "fan" ? "을" : "를") +
				(cmd.value ? " 켰어요" : " 껐어요");
	return (
		<div className={s.toast} role="status">
			{control.isError ? "! 적용에 실패했어요" : "✓ " + text}
		</div>
	);
}
