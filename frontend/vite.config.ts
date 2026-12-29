import fs from "node:fs";
import path from "node:path";
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

/** Strip heavy desktop 8K globe & tile assets from mobile APK builds. */
function stripHeavyAssetsForMobile(enabled: boolean) {
  let outDir = "dist";
  return {
    name: "strip-heavy-assets-for-mobile",
    configResolved(config: { build: { outDir: string } }) {
      outDir = config.build.outDir;
    },
    closeBundle() {
      if (!enabled) return;
      for (const dir of ["cosmos", "ap_tiles", "earth"]) {
        fs.rmSync(path.resolve(outDir, "assets", dir), {
          recursive: true,
          force: true,
        });
      }
    },
  };
}

export default defineConfig(({ mode }) => ({
  plugins: [react(), stripHeavyAssetsForMobile(mode === "mobile")],
  server: {
    port: 5173,
    proxy: {
      "/api": {
        target: "http://127.0.0.1:8010",
        changeOrigin: true,
      },
      "/ws": {
        target: "ws://127.0.0.1:8010",
        ws: true,
      },
    },
  },
}));
