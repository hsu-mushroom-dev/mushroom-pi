import { z } from "zod";
export const metrics = ["temperature", "humidity", "co2", "light"] as const;
export type Metric = (typeof metrics)[number];
export const devices = ["fan", "led", "humidifier"] as const;
export type Device = (typeof devices)[number];
export const stages = ["발생단계", "생육단계", "수확단계"] as const;
export type Stage = (typeof stages)[number];
const n = z.number(),
	b = z.boolean(),
	str = z.string(),
	nullable = n.nullable(),
	stage = z.enum(stages);
const sensor = z.object({
	temperature: nullable,
	humidity: nullable,
	co2: nullable,
	light: nullable,
});
export const status = sensor.extend({
	growth_stage: stage,
	system_status: z.enum(["정상", "주의", "위험", "대기"]),
	humidifier: b,
	fan: b,
	led: b,
	camera_image_url: str.nullable(),
	timestamp: n,
	mode: z.enum(["auto", "manual"]).optional(),
	manual_until: nullable.optional(),
	humidifier_available: b.default(true),
	status_reasons: z.array(str).default([]),
});
export type Status = z.infer<typeof status>;
export const health = z.object({
	collector: str,
	last_sensor_t: nullable,
	last_image_t: nullable,
	sensors: z.object({ dht11: str, mhz14a: str, cds: str }),
	camera: str,
});
export const history = z.object({
	from: n,
	to: n,
	step: n.positive(),
	points: z.array(sensor.extend({ t: n })),
});
export const images = z.object({
	images: z.array(z.object({ t: n, url: str })),
	next_before: nullable,
});
export const growth = z.object({
	batch: z.object({ id: n, name: str, start_t: n }),
	points: z.array(
		z.object({
			date: z.iso.date(),
			area_ratio: nullable,
			growth_rate: nullable,
		}),
	),
});
export const forecast = z.discriminatedUnion("available", [
	z.object({ available: z.literal(false), reason: str }),
	z.object({
		available: z.literal(true),
		stage,
		harvest_from: z.iso.date(),
		harvest_to: z.iso.date(),
		days_left: n,
		basis: z.object({
			avg_temperature: n,
			avg_humidity: n,
			avg_co2: n,
			out_of_range_minutes: n,
		}),
		updated_t: n,
	}),
]);
export const alerts = z.object({
	alerts: z.array(
		z.object({
			id: n,
			t: n,
			level: z.enum(["주의", "위험"]),
			type: str,
			message: str,
			action: str,
			resolved_t: nullable,
		}),
	),
});
export const session = z.object({ token: str.min(1), expires_t: n });
export type Session = z.infer<typeof session>;
export const control = z.union([
	z.object({
		result: z.literal("ok"),
		applied: z.literal(false),
		request: z.unknown(),
	}),
	z.object({
		result: z.literal("ok"),
		manual_mode: b,
		device: z.enum(devices),
		value: b,
		applied: z.literal(true),
	}),
]);
export const settings = z.object({
	result: z.literal("ok"),
	manual_mode: b,
	request: z.object({ auto_mode: b }),
});
