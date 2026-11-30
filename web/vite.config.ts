import { fileURLToPath } from "node:url";

import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// In development `npm run dev` starts the Python service and this server with one shared token.
const devToken = process.env.QUANHENG_TOKEN ?? "";
const apiPort = process.env.QUANHENG_API_PORT ?? "8765";

export default defineConfig({
  plugins: [
    react(),
    {
      name: "quanheng-dev-token",
      apply: "serve",
      transformIndexHtml: (html) => html.replace("__QUANHENG_TOKEN__", devToken),
    },
  ],
  build: {
    // Shipped inside the Python package; the service injects the real token at request time.
    outDir: fileURLToPath(new URL("../src/quanheng/server/static", import.meta.url)),
    emptyOutDir: true,
  },
  server: {
    host: "localhost",
    port: 5173,
    strictPort: true,
    proxy: { "/api": { target: `http://127.0.0.1:${apiPort}` } },
  },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["./src/test-setup.ts"],
    css: false,
  },
});
