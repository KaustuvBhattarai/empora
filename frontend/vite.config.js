import { readdirSync, readFileSync, statSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { brotliCompressSync, constants, gzipSync } from 'node:zlib';
import { defineConfig, loadEnv } from 'vite';
import react from '@vitejs/plugin-react';

/**
 * Brotli and gzip copies of the build's text files (UX-010): WhiteNoise sends `x.js.br` or `x.js.gz` instead of `x.js`
 * to a browser that accepts it, a third of the bytes or less on every first load. Node's own zlib, no extra package.
 * The copies are not committed (.gitignore); where the build is not run (an install on the committed build), the
 * server compresses the files as it sends them (empora.web.middleware.CompressionMiddleware).
 */
function precompress() {
  const TEXT = /\.(js|mjs|css|html|svg|json|webmanifest|txt)$/;
  let outDir = '';
  const walk = (dir) =>
    readdirSync(dir).flatMap((name) => {
      const p = join(dir, name);
      return statSync(p).isDirectory() ? walk(p) : [p];
    });
  return {
    name: 'empora-precompress',
    apply: 'build',
    configResolved(config) {
      outDir = config.build.outDir;
    },
    closeBundle() {
      for (const file of walk(outDir)) {
        if (!TEXT.test(file) || file.endsWith('index.html')) continue;
        const raw = readFileSync(file);
        if (raw.length < 1024) continue;
        writeFileSync(`${file}.br`, brotliCompressSync(raw, { params: { [constants.BROTLI_PARAM_QUALITY]: 11 } }));
        writeFileSync(`${file}.gz`, gzipSync(raw, { level: 9 }));
      }
    },
  };
}

// Where the dev server sends /api and /health: API_URL from the shell, else from frontend/.env (or .env.local).
const api =
  process.env.API_URL ?? loadEnv('development', fileURLToPath(new URL('.', import.meta.url)), '').API_URL ?? 'http://localhost:3000';

// The production build goes straight into the folder Django serves (server/frontend_build/, committed to git so an
// install needs only Python). Django answers index.html for every page address and WhiteNoise serves the rest of the
// folder at the site root: /assets/* (content-hashed, cached for a year), sw.js, the manifest and the icons.
export default defineConfig({
  plugins: [react(), precompress()],
  resolve: { alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) } },
  server: {
    port: 5173,
    // Keep the browser's Host header: Django refuses cookie writes whose Origin does not match the host it sees.
    proxy: {
      '/api': { target: api, changeOrigin: false },
      '/health': { target: api, changeOrigin: false },
    },
  },
  build: {
    outDir: fileURLToPath(new URL('../server/frontend_build', import.meta.url)),
    emptyOutDir: true,
    sourcemap: false,
    assetsDir: 'assets',
    chunkSizeWarningLimit: 800,
  },
});
