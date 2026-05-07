# qwen3-tts-service

Alibaba **Qwen3-TTS-12Hz-0.6B-Base** をバックエンドに据えた、Web ベースの音声クローン
サービス。参照 CLI（`voice_cli.py`）が提供する `save` / `generate` / `clone`
の 3 操作を REST API として Web 化し、Azure Container Apps（CPU + Serverless GPU）
で従量課金運用する。

## モノレポ構成

```
voxclone/
├── backend/      # Django + DRF/Ninja REST API（uv 管理）
├── inference/    # FastAPI + PyTorch GPU 推論ワーカー（uv 管理）
├── frontend/     # React + TypeScript SPA（npm 管理）
├── infra/        # Bicep IaC（Azure Container Apps / Storage / Service Bus 他）
└── .kiro/        # Kiro 仕様（requirements / design / tasks / steering）
```

## 必須ツール

| ツール | 推奨バージョン | 用途 |
| --- | --- | --- |
| Python | 3.12 | backend / inference |
| `uv` | 0.11 以上 | Python パッケージ・仮想環境管理 |
| Node.js | 20 以上 (24 で動作確認) | frontend |
| npm | 10 以上 | frontend |
| Docker / Compose | 24 以上 | ローカル開発（Azurite / Service Bus / PostgreSQL） |
| Azure CLI | 2.60 以上 | デプロイ・ロール権限管理 |
| Bicep CLI | 0.27 以上 | IaC ビルド |

## ローカルセットアップ

```bash
# 1) リポジトリ直下で .env を作成
cp .env.sample .env

# 2) 各ワークスペースの依存解決
cd backend && uv sync --frozen && cd ..
cd inference && uv sync --frozen && cd ..   # GPU マシンで実施推奨
cd frontend && npm install && cd ..

# 3) ローカル外部サービスを起動（Task 1.3 で導入）
docker compose -f docker-compose.dev.yml up -d
```

## シークレット読み出し方針

| 環境 | 経路 |
| --- | --- |
| ローカル | リポジトリ直下の `.env`（`.env.sample` をコピー）。Git 追跡対象外。 |
| dev / stg / prod | Azure Key Vault → Container Apps `secrets` → 環境変数として注入。<br>アプリ側のコードは `os.environ` のみを参照し、Key Vault クライアントを直接呼ばない。 |

シークレット原則:

- **平文コミット禁止**: 値を `.env` 以外に書かない。`.env.sample` はキー名と説明のみ。
- **Bicep 経由で Key Vault 参照**: `secretRef` で Container Apps `secrets` にマップする。
- **アクセス制御**: Key Vault は Managed Identity ベースの RBAC で、Container Apps の
  ユーザー割り当て Managed Identity に `Key Vault Secrets User` を付与する。

## 開発フロー / 品質ゲート

| チェック | コマンド |
| --- | --- |
| Python lint（backend） | `cd backend && uv run ruff check .` |
| Python lint（inference） | `cd inference && uv run ruff check .` |
| Python 型チェック | `cd <ws> && uv run mypy .` |
| Python テスト | `cd <ws> && uv run pytest` |
| TS / TSX lint | `cd frontend && npm run lint` |
| TS フォーマット | `cd frontend && npm run format` |
| TS テスト | `cd frontend && npm test -- --run` |

すべての必須チェックが CI（GitHub Actions）でも実行され、PR は緑にならないと
マージできない。

## 仕様（Kiro）

- 要件: [.kiro/specs/qwen3-tts-service/requirements.md](.kiro/specs/qwen3-tts-service/requirements.md)
- 設計: [.kiro/specs/qwen3-tts-service/design.md](.kiro/specs/qwen3-tts-service/design.md)
- タスク: [.kiro/specs/qwen3-tts-service/tasks.md](.kiro/specs/qwen3-tts-service/tasks.md)
- ステアリング: [.kiro/steering/](.kiro/steering/)

## ライセンス

本プロジェクトは **MIT License** のもとで公開されています。全文は
[LICENSE.txt](LICENSE.txt) を参照してください。Copyright (c) 2026 potofo。

### 参照音声の利用規約

参照音声は本人または許諾済みの音声のみアップロード可能。詳細は Frontend の
利用規約モーダル（要件 8.6）を参照。
