import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// X-Forwarded-For is passed through untouched: the tunnel already appended the real address as the last hop
const api = { "/api": { target: "http://localhost:8000", xfwd: false } };

export default defineConfig({
  plugins: [react()],
  server: {
    port: 3000,
    proxy: { "/api": "http://localhost:8000" },
  },
  // `npm run build && npm run preview`: the built app, e.g. shared for a trial through a tunnel
  preview: {
    port: 4173,
    strictPort: true,
    proxy: api,
    allowedHosts: [".trycloudflare.com"],
    headers: {
      "X-Frame-Options": "DENY",
      "X-Content-Type-Options": "nosniff",
      "Referrer-Policy": "no-referrer",
    },
  },
});
