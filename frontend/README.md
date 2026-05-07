# Frontend (React + TypeScript + Vite)

Qwen3-TTS ボイスクローンサービスの SPA。

## セットアップ

```bash
npm install
npm run dev
```

## 品質チェック

```bash
npm run lint
npm run typecheck
npm test
```

## スタック

- React 18 + TypeScript + Vite
- Tailwind CSS + shadcn/ui
- TanStack Query / TanStack Router
- React Hook Form + Zod
- Zustand（クライアント状態）
- i18next（日本語デフォルト、英語切替）

## ブレイクポイント

1280 / 768 / 375 px の 3 ブレイクポイントでレスポンシブ対応。
WCAG 2.1 AA 準拠を目標とする。
