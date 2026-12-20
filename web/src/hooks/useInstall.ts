import { useState, useEffect } from "react";
interface InstallEvent extends Event {
	prompt: () => Promise<unknown>;
}
let promptEvent: InstallEvent | undefined;
const changed = () => window.dispatchEvent(new Event("install-change"));
window.addEventListener("beforeinstallprompt", (e) => {
	e.preventDefault();
	promptEvent = e as InstallEvent;
	changed();
});
let installed = false;
window.addEventListener("appinstalled", () => {
	installed = true;
	promptEvent = undefined;
	changed();
});
export function platform(ua: string, points: number) {
	const ios =
		/iPhone|iPad|iPod/.test(ua) || (/Macintosh/.test(ua) && points > 1);
	return {
		ios,
		safari:
			ios &&
			/Version\/.+Safari\//.test(ua) &&
			!/CriOS|FxiOS|EdgiOS|OPiOS/.test(ua),
	};
}
function state() {
	return {
		hidden:
			installed ||
			matchMedia("(display-mode: standalone)").matches ||
			!!(navigator as Navigator & { standalone?: boolean }).standalone,
		ready: !!promptEvent,
	};
}
export function useInstall() {
	const [info, setInfo] = useState(state);
	const [dismissed, setDismissed] = useState(
		() => !!localStorage.getItem("hide-install"),
	);
	const { ios, safari } = platform(
		navigator.userAgent,
		navigator.maxTouchPoints,
	);
	useEffect(() => {
		const media = matchMedia("(display-mode: standalone)");
		const refresh = () => setInfo(state());
		window.addEventListener("install-change", refresh);
		media.addEventListener("change", refresh);
		refresh();
		return () => {
			window.removeEventListener("install-change", refresh);
			media.removeEventListener("change", refresh);
		};
	}, []);
	return {
		...info,
		ios,
		banner: safari && !dismissed && !info.hidden,
		dismiss() {
			localStorage.setItem("hide-install", "1");
			setDismissed(true);
		},
		async install() {
			const event = promptEvent;
			promptEvent = undefined;
			changed();
			await event?.prompt();
		},
	};
}
