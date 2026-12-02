import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react()],
  build: { outDir: '../src/vz/serve/static', emptyOutDir: true },
  server: {
    // VZ_API picks the backend: `vz serve` (the default port) or `vz edit` (8766)
    proxy: {
      '/api': process.env.VZ_API ?? 'http://127.0.0.1:8765',
      '/ws': { target: process.env.VZ_API ?? 'http://127.0.0.1:8765', ws: true },
    },
  },
})
