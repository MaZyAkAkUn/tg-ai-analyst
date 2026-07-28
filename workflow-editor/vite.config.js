import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { resolve } from "node:path";

export default defineConfig({
  plugins: [react()],
  base: "/workflow-editor/",
  build: {
    outDir: resolve(import.meta.dirname, "../app/static/workflow-editor"),
    emptyOutDir: true,
  },
});
