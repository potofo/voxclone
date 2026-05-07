# Local dev scripts

| スクリプト | 用途 |
| --- | --- |
| `bootstrap_storage.py` | Azurite に `profiles` / `outputs` / `tmp` コンテナを冪等に作成。`docker compose -f docker-compose.dev.yml up bootstrap` から呼ばれる。 |

## ローカル起動シーケンス

```bash
# 1) スタック起動
docker compose -f docker-compose.dev.yml up -d

# 2) ブートストラップ完了待ち
docker compose -f docker-compose.dev.yml logs -f bootstrap
# => "Bootstrap complete: created=['profiles', 'outputs', 'tmp'], ..."

# 3) Backend 接続確認
cd backend
DATABASE_URL=postgresql://qwen3:qwen3@localhost:5432/qwen3 \
  uv run python manage.py migrate
```
