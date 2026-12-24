import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react()],
  server: {
    // The API runs separately, so the browser sees one origin and needs no CORS.
    proxy: { "/api": "http://127.0.0.1:8000" },
  },
  test: { environment: "jsdom", restoreMocks: true, unstubGlobals: true },
});
