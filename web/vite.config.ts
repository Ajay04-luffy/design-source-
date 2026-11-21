import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

// dev server proxies to the compose services published by `docker compose` (web on 8080 already proxies both)
export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: { proxy: { "/api": "http://127.0.0.1:8080", "/mcp": "http://127.0.0.1:8080" } },
});
