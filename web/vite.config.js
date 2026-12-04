import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    // el bind mount de Docker en Mac no avisa de cambios
    watch: { usePolling: true },
    proxy: { "/api": "http://api:8000" },
  },
});
