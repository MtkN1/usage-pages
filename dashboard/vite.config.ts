import react from "@vitejs/plugin-react";
import { defineConfig, type Plugin } from "vite";
import { sampleData } from "./dev/sample.ts";

/** Sample data, so the dashboard can be worked on without an account. */
const sample: Plugin = {
  name: "sample-data",
  configureServer(server) {
    server.middlewares.use((request, response, next) => {
      const name = /^\/data\/(usage|history)\.json$/.exec(request.url ?? "")?.[1];
      if (!name) return next();
      response.setHeader("Content-Type", "application/json");
      response.end(JSON.stringify(sampleData(Date.now())[name as "usage" | "history"]));
    });
  },
};

export default defineConfig({
  plugins: [react(), sample],
  // Pages serves the site from a subdirectory.
  base: "./",
  build: {
    outDir: "../src/usage_pages/dashboard",
    emptyOutDir: true,
    assetsDir: "assets",
  },
});
