/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_API_BASE_URL?: string;
  readonly VITE_WS_BASE_URL?: string;
  readonly VITE_PORTAL_MODE?: 'passenger' | 'staff';
  readonly VITE_PASSENGER_PORTAL_URL?: string;
  readonly VITE_STAFF_PORTAL_URL?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
