import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig(({ command }) => ({
  plugins: [react()],
  // Pages serves the site from a subdirectory.
  base: "./",
  // Sample data, so the dashboard can be worked on without an account.
  publicDir: command === "serve" ? "dev" : false,
  build: {
    outDir: "../src/usage_pages/dashboard",
    emptyOutDir: true,
    assetsDir: "assets",
  },
}));
