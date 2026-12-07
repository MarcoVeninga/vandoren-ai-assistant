import { defineConfig, loadEnv } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, '.', '');
  const target = env.VITE_BACKEND_ORIGIN || 'http://127.0.0.1:8000';

  return {
    base: './',
    plugins: [react()],
    server: {
      port: 5173,
      proxy: {
        '/graphql': {
          target,
          changeOrigin: true,
          ws: true,
        },
      },
    },
  };
});
