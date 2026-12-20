import { createContext, useContext } from "react";
import type { Status } from "../api/types";
import type { useAuth } from "./useAuth";
import type { useControl } from "./useControl";
export type Sheet =
	| "menu"
	| "login"
	| "logout"
	| "targets"
	| "forecast"
	| "alerts"
	| "install"
	| "access"
	| null;
export interface Farm {
	status: Status;
	offline: boolean;
	at: number;
	easy: boolean;
	desktop: boolean;
	toggleEasy: () => void;
	open: (sheet: Sheet) => void;
	auth: ReturnType<typeof useAuth>;
	control: ReturnType<typeof useControl>;
}
export const Context = createContext<Farm | null>(null);
export function useFarm() {
	const farm = useContext(Context);
	if (!farm) throw Error("재배기 정보 없음");
	return farm;
}
