/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_API_BASE_URL: string;
  readonly VITE_DEFAULT_LANGUAGE: 'ja' | 'en';
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
