// @ts-check
import { defineConfig } from 'astro/config';
import vue from '@astrojs/vue';
import tailwindcss from '@tailwindcss/vite';

// Static build (frontend/dist) that FastAPI serves. In `npm run dev` the API
// calls go to a local backend: RECLIP_API (default http://127.0.0.1:8899).
export default defineConfig({
  output: 'static',
  integrations: [vue()],
  vite: {
    plugins: [tailwindcss()],
    server: {
      proxy: {
        '/api': process.env.RECLIP_API || 'http://127.0.0.1:8899',
      },
    },
  },
});
