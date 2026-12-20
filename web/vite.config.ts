import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";
import { VitePWA } from "vite-plugin-pwa";
import { isFontAsset } from "./src/styles/fontCache";
export default defineConfig({
	plugins: [
		react(),
		VitePWA({
			registerType: "prompt",
			injectRegister: false,
			manifest: {
				name: "느타리 스마트팜",
				short_name: "스마트팜",
				lang: "ko",
				start_url: "/",
				display: "standalone",
				theme_color: "#ffda17",
				background_color: "#f7f7f4",
				icons: [
					{ src: "/icon-192.png", sizes: "192x192", type: "image/png" },
					{ src: "/icon-512.png", sizes: "512x512", type: "image/png" },
					{
						src: "/icon-maskable.png",
						sizes: "512x512",
						type: "image/png",
						purpose: "maskable",
					},
				],
			},
			workbox: {
				globPatterns: ["index.html", "assets/*.{js,css}", "icon-180.png"],
				globIgnores: [
					"**/mockServiceWorker.js",
					"**/farm.webp",
					"assets/browser-*.js",
					"**/api/**",
				],
				navigateFallback: "/index.html",
				navigateFallbackDenylist: [/^\/api(?:\/|$)/],
				runtimeCaching: [
					{
						urlPattern: isFontAsset,
						handler: "CacheFirst",
						options: {
							cacheName: "pretendard-woff2",
							expiration: {
								maxEntries: 100,
								maxAgeSeconds: 365 * 24 * 60 * 60,
							},
						},
					},
				],
			},
		}),
	],
	test: { environment: "happy-dom" },
});
