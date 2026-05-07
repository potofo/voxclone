# Backend (Django + DRF/Ninja)

Qwen3-TTS ボイスクローンサービスの REST API レイヤー。
ドメインごとに Django アプリを分割（`accounts` / `voices` / `jobs`）し、
ビジネスロジックはサービス層に集約する。

## セットアップ

```bash
uv sync
uv run python manage.py migrate
uv run python manage.py runserver
```

## 品質チェック

```bash
uv run ruff check .
uv run mypy .
uv run pytest --cov
```

## アプリ構成

- `apps/accounts/` — ユーザーモデル、Entra ID OIDC、JWT 認証
- `apps/voices/` — 音声プロファイル CRUD、合成エンドポイント
- `apps/jobs/` — 非同期ジョブ管理、SSE ストリーム

設定は `config/settings/base.py` を `dev.py` / `prod.py` で上書きする。
