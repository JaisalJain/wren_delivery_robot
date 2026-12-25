import { defineConfig } from 'vite';

// While developing, calls go to the mock server, or to a real gateway if GATEWAY is set.
const gateway = process.env.GATEWAY ?? 'http://localhost:8090';

export default defineConfig({
  build: {
    target: ['es2022', 'safari16'],
    assetsInlineLimit: 0,
  },
  server: {
    proxy: {
      '/api': gateway,
      '/ws': { target: gateway, ws: true },
    },
  },
});
