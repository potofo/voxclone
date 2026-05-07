# 技術スタック

## バックエンド API

- **言語**: Python 3.12
- **フレームワーク**: Django 5.x + Django REST Framework または Django Ninja
- **パッケージ管理**: `uv`（ロックファイル: `uv.lock`、設定: `pyproject.toml`）
- **データベース**: Azure Database for PostgreSQL（Flexible Server）、`psycopg[binary]>=3.2` で接続
- **ストレージ**: Azure Blob Storage（`azure-storage-blob` + `django-storages[azure]`）
- **キュー**: Azure Service Bus（`azure-servicebus`）
- **認証**: Microsoft Entra ID（OIDC/OAuth2）+ JWT（`djangorestframework-simplejwt`、`social-auth-app-django`）
- **ASGI サーバー**: `gunicorn` 配下の `uvicorn[standard]`

## 推論ワーカー

- **言語**: Python 3.12
- **フレームワーク**: FastAPI
- **ML**: PyTorch 2.4 + CUDA 12.x、`flash-attn`、`qwen-tts`
- **パッケージ管理**: `uv`
- **コンテナベースイメージ**: `nvidia/cuda:12.4.1-cudnn-runtime-ubuntu22.04`

## フロントエンド

- **言語**: TypeScript
- **フレームワーク**: React + Next.js（App Router）または Vite + TanStack Router
- **スタイリング**: Tailwind CSS + shadcn/ui
- **データフェッチ**: TanStack Query
- **状態管理**: Zustand または React Context + useReducer
- **フォーム**: React Hook Form + Zod
- **API クライアント**: OpenAPI スペックから生成（`openapi-typescript-codegen` 等）
- **i18n**: i18next（日本語デフォルト、英語切替可）

## インフラ / IaC

- **プラットフォーム**: Azure Container Apps（API/Frontend は CPU ティア、推論は Serverless GPU Consumption ティア）
- **IaC**: Bicep（推奨）または Terraform
- **レジストリ**: Azure Container Registry
- **シークレット管理**: Azure Key Vault → Container Apps `secrets` → 環境変数
- **オブザーバビリティ**: Azure Monitor + Application Insights + Log Analytics
- **CI/CD**: GitHub Actions または Azure DevOps Pipelines

## よく使うコマンド

```bash
# 依存関係のインストール（バックエンド・推論共通）
uv sync --frozen

# Django 開発サーバー起動
uv run python manage.py runserver

# データベースマイグレーション
uv run python manage.py migrate

# バックエンドテスト実行
uv run pytest

# リント / フォーマット（バックエンド）
uv run ruff check .
uv run ruff format .

# 型チェック（バックエンド）
uv run mypy .

# 推論ワーカーのローカル起動
uv run uvicorn app.main:app --host 0.0.0.0 --port 8080 --reload

# フロントエンド: 依存関係インストール
npm install

# フロントエンド: 開発サーバー起動
npm run dev

# フロントエンド: ビルド
npm run build

# フロントエンド: テスト
npm test
```

## 重要な制約

- `.pt` ファイルは必ず `torch.load(..., weights_only=True)` でロードすること（任意コード実行を防止）
- 依存バージョンはすべて固定すること。`uv.lock` / `package-lock.json` で再現性を担保
- GPU ワーカーは CUDA 対応 SKU が必要。非 Ampere GPU では `flash-attn` を無効化すること
