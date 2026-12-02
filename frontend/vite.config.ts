import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import { resolve } from "node:path";
import { execFileSync } from 'node:child_process';
import { readFileSync } from 'node:fs';

const root = resolve(import.meta.dirname, '..');
function git(...args: string[]) {
  try { return execFileSync('git', args, { cwd: root, encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'] }).trim(); }
  catch { return ''; }
}
const version = JSON.parse(readFileSync(resolve(import.meta.dirname, 'package.json'), 'utf8')).version as string;
const dirty = git('status', '--porcelain', '--untracked-files=no') !== '';
const buildInfo = { version, commit: git('rev-parse', '--short=8', 'HEAD') || 'unknown', dirty,
  release: !dirty && git('tag', '--points-at', 'HEAD').split('\n').includes(`v${version}`) };

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), "VITE_");
  return {
    define: { __BUILD_INFO__: JSON.stringify(buildInfo) },
    plugins: [react(), tailwindcss()],
    resolve: { alias: { "@": resolve(import.meta.dirname, "src") } },
    server: {
      proxy: {
        "/api": {
          target: env.VITE_API_PROXY_TARGET || "http://127.0.0.1:8016",
          changeOrigin: true,
        },
      },
    },
    build: {
      chunkSizeWarningLimit: 650,
      rolldownOptions: {
        output: {
          // ECharts modules register models and renderers during evaluation.
          // Preserve their initialization order when size groups split cycles.
          strictExecutionOrder: true,
          codeSplitting: {
            groups: [
              {
                name: "echarts-vendor",
                test: /node_modules[\\/](echarts|zrender)[\\/]/,
                priority: 30,
                maxSize: 500_000,
              },
              {
                name: "react-vendor",
                test: /node_modules[\\/](react|react-dom|scheduler|react-router)[\\/]/,
                priority: 20,
              },
            ],
          },
        },
      },
    },
  };
});
