import { defineConfig } from "vite";

// In development the API runs on :8000; in production it serves the built files itself.
const api = "http://127.0.0.1:8000";

export default defineConfig({
  server: {
    proxy: { "/answer": api, "/search": api, "/demo": api, "/health": api },
  },
});
