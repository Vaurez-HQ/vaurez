import react from '@vitejs/plugin-react'
import { configDefaults, defineConfig } from 'vitest/config'

export default defineConfig({
  plugins: [react()],
  test: { exclude: [...configDefaults.exclude, 'e2e/**'] }, // the browser tests run under Playwright
  build: { outDir: '../src/vz/serve/static', emptyOutDir: true },
  server: {
    // VZ_API picks the backend: `vz serve` (the default port) or `vz edit` (8766)
    proxy: {
      '/api': process.env.VZ_API ?? 'http://127.0.0.1:8765',
      '/ws': { target: process.env.VZ_API ?? 'http://127.0.0.1:8765', ws: true },
    },
  },
})
