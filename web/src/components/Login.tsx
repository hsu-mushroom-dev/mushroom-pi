import { useState, type FormEvent } from "react";
import { useAuth } from "../hooks/useAuth";
import { ApiError, mock } from "../api/client";
import s from "../styles/app.module.css";
import c from "../styles/control.module.css";
export function Login({
	close,
	logout,
}: {
	close: () => void;
	logout: boolean;
}) {
	const auth = useAuth();
	const [pending, setPending] = useState(false),
		[error, setError] = useState<Error>();
	const locked = error instanceof ApiError && error.code === 429;
	async function submit(e: FormEvent<HTMLFormElement>) {
		e.preventDefault();
		if (pending || locked) return;
		const form = e.currentTarget,
			password = String(new FormData(form).get("password"));
		form.reset();
		setPending(true);
		setError(undefined);
		try {
			await auth.login(password);
			close();
		} catch (e) {
			setError(e instanceof Error ? e : new Error("로그인하지 못했어요"));
		} finally {
			setPending(false);
		}
	}
	return logout ? (
		<>
			<p>로그아웃하면 관람자로 전환돼요.</p>
			<button
				type="button"
				className={s.primary}
				onClick={() => {
					auth.logout();
					close();
				}}
			>
				로그아웃
			</button>
			<button type="button" onClick={close}>
				취소
			</button>
		</>
	) : (
		<form onSubmit={submit} className={s.stack}>
			{error ? (
				<p role="alert" data-tone="danger">
					{error.message}
				</p>
			) : (
				<p>장치를 조작하려면 비밀번호를 입력하세요.</p>
			)}
			{mock && <p id="demo-password">체험용 비밀번호: demo</p>}
			<input
				className={c.password}
				aria-label="비밀번호"
				aria-describedby={mock ? "demo-password" : undefined}
				aria-invalid={!!error}
				type="password"
				name="password"
				placeholder="비밀번호"
				autoComplete="off"
				disabled={pending || locked}
				required
			/>
			<button className={s.primary} disabled={pending || locked} type="submit">
				{pending ? "로그인 중…" : "로그인"}
			</button>
		</form>
	);
}
