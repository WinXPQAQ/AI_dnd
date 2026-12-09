import { defineConfig, loadEnv } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), 'ADVENTURE_');
  return {
    plugins: [react()],
    server: { proxy: { '/api': { target: env.ADVENTURE_API_URL || 'http://127.0.0.1:5087', changeOrigin: true } } },
  };
});
