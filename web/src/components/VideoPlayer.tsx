import { Link } from "react-router";
import { useState, useRef } from "react";
import { mock, photoUrl } from "../api/client";
import { DemoNotice } from "./DemoNotice";
import { useStream } from "../hooks/useStream";
import { useFarm } from "../hooks/farm";
import { Maximize } from "lucide-react";
import s from "../styles/app.module.css";
function bindStream(el: HTMLImageElement | null) {
	if (el) return () => el.removeAttribute("src");
}
export function VideoPlayer({ preview = false }: { preview?: boolean }) {
	const stream = useStream(),
		{ status } = useFarm();
	const [full, setFull] = useState(false);
	const ref = useRef<HTMLDivElement>(null);
	const fallback = photoUrl(status.camera_image_url);
	function expand() {
		if (document.fullscreenElement) void document.exitFullscreen();
		else if (full) setFull(false);
		else if (ref.current?.requestFullscreen)
			ref.current.requestFullscreen().catch(() => setFull(true));
		else setFull(true);
	}
	return (
		<div className={s.camera} ref={ref} data-full={full}>
			{mock && <DemoNotice />}
			{fallback && stream.state !== "live" && (
				<img alt="마지막 촬영 사진" src={fallback} />
			)}
			{stream.src && (
				<img
					ref={bindStream}
					key={stream.key}
					src={stream.src}
					alt="재배기 실시간 영상"
					onLoad={stream.live}
					onError={stream.fail}
				/>
			)}
			{stream.state === "lost" ? (
				<div className={s.lost}>
					<b>영상 연결이 끊겼어요</b>
					<button type="button" className={s.primary} onClick={stream.retry}>
						다시 연결
					</button>
				</div>
			) : (
				<>
					<strong>
						{stream.state === "live" ? "●  LIVE" : "영상 연결 중…"}
					</strong>
					{preview && !full && (
						<Link
							className={s.cover}
							aria-label="실시간 영상 보기"
							to="/video"
						/>
					)}
				</>
			)}
			<button type="button" aria-label="전체 화면 전환" onClick={expand}>
				<Maximize size={24} strokeWidth={1.8} />
			</button>
		</div>
	);
}
