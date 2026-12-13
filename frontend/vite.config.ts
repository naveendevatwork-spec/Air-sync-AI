import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig(({ mode }) => {
  const envPortal = (process.env.VITE_PORTAL_MODE || '').toLowerCase();
  const portalMode =
    envPortal === 'staff' || mode === 'staff'
      ? 'staff'
      : envPortal === 'passenger' || mode === 'passenger'
        ? 'passenger'
        : '';
  const port = portalMode === 'staff' ? 5174 : 5173;

  return {
    plugins: [react()],
    define: portalMode
      ? { 'import.meta.env.VITE_PORTAL_MODE': JSON.stringify(portalMode) }
      : undefined,
    server: {
      port,
      strictPort: true,
      host: true,
    },
    preview: {
      port,
      strictPort: true,
      host: true,
    },
  };
});
