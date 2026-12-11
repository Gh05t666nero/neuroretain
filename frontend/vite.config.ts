import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// Hasil build masuk ke paket Python supaya `uv run fastapi dev` cukup tanpa Node.
export default defineConfig({
  plugins: [react(), tailwindcss()],
  build: {
    outDir: '../src/neuroretain/web',
    emptyOutDir: true,
    assetsInlineLimit: 0, // fon dan ikon tetap berkas sendiri, tidak disisipkan sebagai data URL
  },
  server: {
    proxy: { '/v1': 'http://127.0.0.1:8000' }, // `npm run dev` memakai API yang sedang berjalan
  },
})
