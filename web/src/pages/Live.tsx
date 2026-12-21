import { useEffect, useRef, useState } from "react";
import { VideoPlayer } from "../components/VideoPlayer";
import { useImages } from "../hooks/queries";
import { mock, photoUrl } from "../api/client";
import { DemoNotice } from "../components/DemoNotice";
import { day, time, dateKey } from "../domain/format";
import s from "../styles/live.module.css";
export function Live() {
	const q = useImages(),
		photos = q.data?.pages.flatMap((page) => page.images) ?? [];
	const end = useRef<HTMLDivElement>(null),
		dialog = useRef<HTMLDialogElement>(null);
	const [photo, setPhoto] = useState<{ t: number; url: string }>();
	const { hasNextPage, isFetchingNextPage, fetchNextPage, isError } = q;
	useEffect(() => {
		if (!end.current || !hasNextPage || isFetchingNextPage || isError) return;
		const observer = new IntersectionObserver(
			(entries) => {
				if (entries.some((e) => e.isIntersecting)) void fetchNextPage();
			},
			{ rootMargin: "100px" },
		);
		observer.observe(end.current);
		return () => observer.disconnect();
	}, [hasNextPage, isFetchingNextPage, fetchNextPage, isError]);
	return (
		<div className={s.live}>
			<VideoPlayer />
			<p>1~2초 늦게 보일 수 있어요</p>
			<div className={s.heading}>
				<h2>촬영 기록</h2>5분 간격
			</div>
			{q.isPending
				? "사진을 불러오는 중…"
				: !photos.length && !isError
					? "촬영한 사진이 없어요"
					: null}
			<div className={s.timeline}>
				{photos.map((item) => (
					<button
						type="button"
						key={item.t}
						onClick={() => {
							setPhoto(item);
							dialog.current?.showModal();
						}}
					>
						<img loading="lazy" src={photoUrl(item.url)} alt="촬영 사진" />
						{day(dateKey(item.t))} · {time(item.t)}
					</button>
				))}
				<div ref={end} />
			</div>
			{isFetchingNextPage && "사진 불러오는 중…"}
			{q.error && (
				<button type="button" onClick={() => q.refetch()}>
					{q.error.message} · 다시 시도
				</button>
			)}
			<dialog ref={dialog} className={s.photo}>
				{mock && <DemoNotice />}
				{photo && (
					<>
						<img src={photoUrl(photo.url)} alt="촬영 사진 확대" />
						<p>
							{day(dateKey(photo.t))} {time(photo.t)}
						</p>
					</>
				)}
				<button type="button" onClick={() => dialog.current?.close()}>
					닫기
				</button>
			</dialog>
		</div>
	);
}
