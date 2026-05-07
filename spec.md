# Qwen3-TTS Voice Cloning Service 外部仕様書

| 項目 | 内容 |
| --- | --- |
| 文書名 | Qwen3-TTS Voice Cloning Service 外部仕様書 |
| バージョン | 1.0 |
| 作成日 | 2026-05-06 |
| 対象システム | Qwen3-TTS をバックエンドエンジンとする音声クローン Web サービス |
| インフラ | Azure Container Apps（Serverless GPU、利用時のみ課金） |
| 想定利用者 | 社内ユーザ／PoC 利用者 |

---

## 目次

1. [システム概要](#1-システム概要)
2. [機能要件](#2-機能要件)
3. [システム構成](#3-システム構成)
4. [外部 API 仕様](#4-外部-api-仕様)
5. [データ仕様](#5-データ仕様)
6. [画面仕様（フロントエンド）](#6-画面仕様フロントエンド)
7. [認証・認可](#7-認証認可)
8. [非機能要件](#8-非機能要件)
9. [運用・監視・コスト](#9-運用監視コスト)
10. [セキュリティ](#10-セキュリティ)
11. [制約事項・前提](#11-制約事項前提)
12. [付録](#12-付録)

---

## 1. システム概要

### 1.1 目的

本サービスは、Alibaba Cloud が公開する音声合成モデル **Qwen3-TTS-12Hz-0.6B-Base** を用いたボイスクローン機能を、Web ブラウザから利用可能な形で提供する。Azure Container Apps の **Serverless GPU**（Consumption プラン）上にコンテナとしてデプロイすることで、推論実行時のみ課金される従量制サービスとして運用する。

### 1.2 背景

参考 CLI（`voice_cli.py`）が提供する 3 つの操作（`save` / `generate` / `clone`）を Web API 化し、フロントエンドからも利用可能とする。これにより、CLI ユーザだけでなく非エンジニアでも音声クローンを利用できるようにする。

### 1.3 用語定義

| 用語 | 説明 |
| --- | --- |
| 参照音声（Reference Audio） | クローン元となる声のサンプル音声ファイル（WAV / MP3 / FLAC など） |
| 参照テキスト（Reference Text） | 参照音声の発話内容をテキスト化したもの |
| 音声プロファイル（Voice Profile） | 参照音声から抽出した特徴量を保存した PyTorch テンソルファイル（`.pt`） |
| ICL モード | In-Context Learning モード。参照テキストを用いて高精度クローンを行うモード |
| x-vector only モード | 話者埋め込み（speaker embedding）のみを利用するモード（参照テキスト不要、精度は低下） |
| Serverless GPU | Azure Container Apps の Consumption ワークロードプロファイルで提供される、リクエスト単位の従量課金 GPU 環境 |

---

## 2. 機能要件

### 2.1 機能一覧

| ID | 機能名 | 概要 | 対応 CLI コマンド |
| --- | --- | --- | --- |
| F-01 | 音声プロファイル作成・保存 | 参照音声と参照テキストから音声プロファイル（`.pt`）を作成しダウンロード | `save` |
| F-02 | 音声プロファイルアップロード | ローカル保存済みの `.pt` ファイルをサーバへアップロード・登録 | （新規） |
| F-03 | 登録プロファイルによる音声合成 | サーバ管理下の音声プロファイルとテキストから音声を合成しダウンロード | `generate` |
| F-04 | 参照音声からの直接合成 | 参照音声＋参照テキスト＋合成テキストから直接音声を合成（プロファイル保存なし） | `clone` |
| F-05 | プロファイル一覧・削除 | 自身がアップロードまたは作成したプロファイルの一覧表示と削除 | （新規） |
| F-06 | ジョブ管理 | 推論ジョブの状態（pending/running/succeeded/failed）の参照 | （新規） |

### 2.2 機能詳細

#### F-01 音声プロファイル作成・保存

- 入力
  - 参照音声ファイル（WAV / MP3 / FLAC、最大 30 秒、20 MB 以下）
  - 参照テキスト（最大 500 文字、`x_vector_only=true` の場合は省略可）
  - `x_vector_only` フラグ（boolean、既定 `false`）
- 処理
  1. 入力ファイルを Blob Storage の `tmp/` コンテナへ保存
  2. GPU コンテナで `Qwen3TTSModel.create_voice_clone_prompt()` を実行
  3. 結果を `.pt` 形式でシリアライズし、`profiles/<user_id>/<profile_id>.pt` として Blob Storage に保存
  4. 同時にメタデータ（名前、サイズ、作成日時、`x_vector_only` 値、参照テキスト）を DB に登録
- 出力
  - プロファイルのメタデータ（JSON）
  - ダウンロード用署名付き URL（SAS URL、有効期限 60 分）
- エラー条件
  - 参照音声が無効フォーマット → `400 INVALID_AUDIO_FORMAT`
  - `x_vector_only=false` かつ参照テキスト未指定 → `400 REF_TEXT_REQUIRED`
  - GPU リソース確保失敗 → `503 GPU_UNAVAILABLE`

#### F-02 音声プロファイルアップロード

- 入力
  - `.pt` ファイル（最大 50 MB）
  - プロファイル表示名（任意、最大 64 文字）
- 処理
  1. `.pt` を一時受領後、`torch.load(weights_only=True)` で形式検証
  2. 期待されるキー（`items`、`ref_code`、`ref_spk_embedding` など）の存在を確認
  3. 検証通過後、`profiles/<user_id>/<profile_id>.pt` として保存し DB 登録
- 出力
  - プロファイルのメタデータ（JSON）
- エラー条件
  - 形式不正 → `400 INVALID_PROFILE_FORMAT`
  - サイズ超過 → `413 PAYLOAD_TOO_LARGE`

> **セキュリティ注意**：`torch.load` は本来コード実行リスクがあるが、本サービスでは必ず `weights_only=True` で読み込むこととし、独自クラスのデシリアライズは禁止する。

#### F-03 登録プロファイルによる音声合成

- 入力
  - プロファイル ID（必須）
  - 合成テキスト（必須、最大 2,000 文字）
  - 言語（`Auto` / `Japanese` / `English` / `Chinese` 等、既定 `Auto`）
- 処理
  1. プロファイル所有権チェック
  2. ジョブを作成し `pending` 状態で DB 登録
  3. GPU コンテナへ非同期ディスパッチ
  4. `Qwen3TTSModel.generate_voice_clone()` を実行し WAV を出力
  5. `outputs/<user_id>/<job_id>.wav` として Blob Storage に保存
  6. ジョブ状態を `succeeded` に更新し SAS URL を発行
- 出力
  - ジョブ ID（即時応答）
  - 完了後は SAS URL で WAV をダウンロード
- 同期／非同期
  - 短文（≦ 200 文字）は同期応答も可、それ以外は非同期（ポーリング or SSE / WebSocket）

#### F-04 参照音声からの直接合成

- 入力
  - 参照音声ファイル（F-01 と同条件）
  - 参照テキスト（`x_vector_only=true` の場合は省略可）
  - 合成テキスト（必須、最大 2,000 文字）
  - 言語、`x_vector_only` フラグ
- 処理
  1. 参照音声を一時保存
  2. GPU コンテナで `generate_voice_clone()` をワンショット実行
  3. WAV を出力ストレージに保存し SAS URL を発行
  4. 一時参照音声は処理完了後 1 時間以内に自動削除
- 出力
  - 合成済み WAV のダウンロード URL

#### F-05 プロファイル一覧・削除

- 一覧：自分がアクセス可能なプロファイル（自作・アップロード・共有）を返す
- 削除：論理削除（`deleted_at` を設定）。Blob 実体は夜間バッチで物理削除

#### F-06 ジョブ管理

- ジョブ状態：`pending` / `running` / `succeeded` / `failed` / `cancelled`
- 一覧／詳細／キャンセル API を提供

### 2.3 入出力ファイル仕様

| 種別 | 拡張子 | サイズ上限 | 備考 |
| --- | --- | --- | --- |
| 参照音声 | `.wav` `.mp3` `.flac` `.m4a` `.ogg` | 20 MB / 30 秒 | サーバ側で 16 kHz mono に正規化 |
| 音声プロファイル | `.pt` | 50 MB | PyTorch シリアライズ形式 |
| 合成出力音声 | `.wav` | — | 24 kHz / 16 bit / mono（モデルに依存） |
| 合成テキスト | `.txt`（UTF-8）または JSON フィールド | 2,000 文字 | 改行可 |

---

## 3. システム構成

### 3.1 全体構成図

```mermaid
flowchart LR
    subgraph User["利用者"]
        U[Web ブラウザ]
    end

    subgraph Edge["Azure Front Door / Application Gateway"]
        FD[Front Door + WAF]
    end

    subgraph WebTier["Web 層 (Azure Container Apps - CPU)"]
        FE[Frontend<br/>Next.js / Vite<br/>Static SPA]
        BE[Backend API<br/>Django + DRF / Ninja]
    end

    subgraph GPUTier["GPU 推論層 (Azure Container Apps - Serverless GPU)"]
        INF[Inference Worker<br/>FastAPI + Qwen3-TTS<br/>Consumption GPU]
    end

    subgraph Data["データ層"]
        DB[(Azure Database<br/>for PostgreSQL)]
        BLOB[(Azure Blob Storage<br/>profiles / outputs / tmp)]
        Q[(Azure Service Bus<br/>または Storage Queue)]
        KV[Azure Key Vault]
    end

    subgraph Auth["認証"]
        EID[Microsoft Entra ID<br/>OIDC / OAuth2]
    end

    U --> FD
    FD --> FE
    FE -->|JSON / GraphQL| BE
    BE <-->|EntraID OIDC| EID
    BE --> DB
    BE --> BLOB
    BE -->|enqueue| Q
    Q -->|HTTP scaler / KEDA| INF
    INF --> BLOB
    INF -->|status callback| BE
    BE -.->|secrets| KV
    INF -.->|secrets| KV
```

### 3.2 主要コンポーネント

| コンポーネント | 技術スタック | 役割 |
| --- | --- | --- |
| Frontend | React + Next.js (App Router) または Vite + React、TypeScript、Tailwind CSS、shadcn/ui、Anthropic 公式 `frontend-design` skill 準拠 | UI 提供、認証フロー、API 呼び出し |
| Backend API | Django 5.x + Django REST Framework または Django Ninja、Python 3.12、`uv` でパッケージ管理 | REST/GraphQL API、認証、ジョブ管理、Blob/DB 操作 |
| Inference Worker | Python 3.12、FastAPI、PyTorch 2.4 + CUDA 12.x、`flash-attn`、`qwen_tts`、`uv` 構成 | GPU 推論実行 |
| Container Platform | Azure Container Apps（環境を 2 つ：CPU 用と Serverless GPU 用に分離可） | コンテナ実行基盤 |
| GPU Workload Profile | Consumption-GPU（NVIDIA T4 / A100 など、リージョン依存） | リクエスト時のみ課金される GPU 実行環境 |
| Storage | Azure Blob Storage（`profiles`, `outputs`, `tmp` の 3 コンテナ） | 音声・プロファイル・成果物保存 |
| Database | Azure Database for PostgreSQL Flexible Server | メタデータ・ジョブ・ユーザ情報 |
| Queue | Azure Service Bus Queue（推奨）または Storage Queue | 非同期ジョブのディスパッチ |
| Identity | Microsoft Entra ID（旧 Azure AD） | OIDC / OAuth2 認証 |
| Secret 管理 | Azure Key Vault + Container Apps `secrets` 連携 | API キー、DB 接続文字列 |
| Observability | Azure Monitor + Application Insights + Log Analytics | ログ・メトリクス・トレース |

### 3.3 環境分離

| 環境 | 用途 | スケール |
| --- | --- | --- |
| dev | 開発・結合テスト | min=0、GPU 0–1 |
| stg | 受入テスト | min=0、GPU 0–2 |
| prod | 本番 | API: min=1、GPU: min=0 max=N（同時実行数で制御） |

### 3.4 ディレクトリ構成（モノレポ想定）

```
qwen3-tts-service/
├── backend/                  # Django プロジェクト
│   ├── pyproject.toml        # uv 管理
│   ├── uv.lock
│   ├── manage.py
│   ├── config/
│   │   ├── settings/         # base.py / dev.py / prod.py
│   │   └── urls.py
│   └── apps/
│       ├── accounts/
│       ├── voices/           # プロファイル・合成 API
│       └── jobs/
├── inference/                # GPU Worker
│   ├── pyproject.toml        # uv 管理
│   ├── Dockerfile.gpu
│   └── app/
│       ├── main.py           # FastAPI
│       └── tts.py            # 参考 CLI のロジックを移植
├── frontend/                 # Next.js / Vite（別プロジェクト）
│   ├── package.json
│   ├── tsconfig.json
│   ├── app/ または src/
│   └── components/
├── infra/                    # Bicep / Terraform
│   ├── main.bicep
│   └── modules/
└── docs/
    └── spec.md               # 本仕様書
```

### 3.5 Python 環境（uv 構成）

`pyproject.toml`（バックエンド側）の例：

```toml
[project]
name = "qwen3-tts-backend"
version = "0.1.0"
requires-python = ">=3.12"
dependencies = [
  "django>=5.1,<6.0",
  "djangorestframework>=3.15",
  "django-ninja>=1.3",          # Ninja 採用時
  "strawberry-graphql[django]>=0.240",  # GraphQL 採用時
  "psycopg[binary]>=3.2",
  "azure-storage-blob>=12.22",
  "azure-identity>=1.18",
  "azure-servicebus>=7.12",
  "django-storages[azure]>=1.14",
  "djangorestframework-simplejwt>=5.3",
  "social-auth-app-django>=5.4",
  "gunicorn>=23.0",
  "uvicorn[standard]>=0.32",
]

[tool.uv]
dev-dependencies = [
  "pytest>=8.3",
  "pytest-django>=4.9",
  "ruff>=0.7",
  "mypy>=1.13",
]
```

`inference` 側 `pyproject.toml` の例：

```toml
[project]
name = "qwen3-tts-inference"
version = "0.1.0"
requires-python = ">=3.12"
dependencies = [
  "fastapi>=0.115",
  "uvicorn[standard]>=0.32",
  "torch==2.4.*",
  "soundfile>=0.12",
  "azure-storage-blob>=12.22",
  "azure-identity>=1.18",
  "qwen-tts",                 # 公式パッケージ（必要に応じ git 直接指定）
  # flash-attn は CUDA ビルド済み wheel を別途指定
]
```

uv による依存ロック例：

```bash
uv sync --frozen
uv run python manage.py runserver
```

---

## 4. 外部 API 仕様

### 4.1 共通仕様

- ベース URL：`https://api.<env>.qwen3-tts.example.com/api/v1`
- 形式：JSON over HTTPS（GraphQL は `/graphql` エンドポイントとして併設）
- 文字コード：UTF-8
- 認証：`Authorization: Bearer <JWT>`（4 章 7 節参照）
- 共通レスポンスヘッダ：`X-Request-Id`、`X-RateLimit-Remaining`
- エラー形式（RFC 7807 Problem Details 準拠）：

```json
{
  "type": "https://api.../errors/REF_TEXT_REQUIRED",
  "title": "Reference text is required",
  "status": 400,
  "code": "REF_TEXT_REQUIRED",
  "detail": "x_vector_only=false の場合、ref_text は必須です。",
  "request_id": "5e8d-..."
}
```

### 4.2 エンドポイント一覧

| メソッド | パス | 概要 | 対応機能 |
| --- | --- | --- | --- |
| POST | `/auth/token` | JWT 発行（資格情報→トークン） | — |
| POST | `/auth/refresh` | リフレッシュトークン更新 | — |
| GET | `/auth/oidc/login` | OIDC 認可開始（Entra ID） | — |
| GET | `/auth/oidc/callback` | OIDC コールバック | — |
| GET | `/voices/profiles` | プロファイル一覧 | F-05 |
| POST | `/voices/profiles` | 参照音声からプロファイル作成（F-01） | F-01 |
| POST | `/voices/profiles/upload` | プロファイル `.pt` のアップロード | F-02 |
| GET | `/voices/profiles/{id}` | プロファイル詳細 | F-05 |
| GET | `/voices/profiles/{id}/download` | プロファイル `.pt` ダウンロード（SAS URL） | F-01 / F-02 |
| DELETE | `/voices/profiles/{id}` | プロファイル削除 | F-05 |
| POST | `/voices/synthesize` | 登録プロファイルで合成 | F-03 |
| POST | `/voices/clone` | 参照音声から直接合成 | F-04 |
| GET | `/jobs` | ジョブ一覧 | F-06 |
| GET | `/jobs/{id}` | ジョブ詳細 | F-06 |
| POST | `/jobs/{id}/cancel` | ジョブキャンセル | F-06 |
| GET | `/jobs/{id}/stream` | SSE による状態通知 | F-06 |

### 4.3 主要エンドポイント詳細

#### 4.3.1 `POST /voices/profiles`（プロファイル作成）

- リクエスト：`multipart/form-data`

| フィールド | 型 | 必須 | 説明 |
| --- | --- | --- | --- |
| `ref_audio` | file | ○ | 参照音声 |
| `ref_text` | string | △ | `x_vector_only=false` のとき必須 |
| `x_vector_only` | boolean | — | 既定 `false` |
| `name` | string | — | 表示名（任意） |

- 成功レスポンス（`201 Created`）：

```json
{
  "id": "vp_01HZX9Q0K5JD4YH...",
  "name": "山田太郎の声",
  "x_vector_only": false,
  "ref_text": "これは参照音声のサンプルです。",
  "size_bytes": 1843200,
  "created_at": "2026-05-06T03:14:25Z",
  "download_url": "https://...sas...",
  "download_url_expires_at": "2026-05-06T04:14:25Z"
}
```

- 主なエラー：`400 INVALID_AUDIO_FORMAT` / `400 REF_TEXT_REQUIRED` / `413 PAYLOAD_TOO_LARGE` / `503 GPU_UNAVAILABLE`

#### 4.3.2 `POST /voices/profiles/upload`（プロファイルアップロード）

- リクエスト：`multipart/form-data`

| フィールド | 型 | 必須 | 説明 |
| --- | --- | --- | --- |
| `file` | file | ○ | `.pt` ファイル |
| `name` | string | — | 表示名 |

- 成功時：`201 Created`、レスポンスは 4.3.1 と同形式

#### 4.3.3 `POST /voices/synthesize`（登録プロファイルで合成）

- リクエスト：`application/json`

```json
{
  "profile_id": "vp_01HZX9Q0K5JD4YH...",
  "text": "今日はいい天気ですね。",
  "language": "Auto",
  "async": true
}
```

- 同期応答（`async=false` かつ短文）：`200 OK`、本文に `audio_url` を含む
- 非同期応答（`async=true`）：`202 Accepted`、本文にジョブ ID を含む

```json
{
  "job_id": "job_01HZX9...",
  "status": "pending",
  "status_url": "/jobs/job_01HZX9...",
  "stream_url": "/jobs/job_01HZX9.../stream"
}
```

#### 4.3.4 `POST /voices/clone`（参照音声から直接合成）

- リクエスト：`multipart/form-data`

| フィールド | 型 | 必須 | 説明 |
| --- | --- | --- | --- |
| `ref_audio` | file | ○ | 参照音声 |
| `ref_text` | string | △ | `x_vector_only=false` 時必須 |
| `x_vector_only` | boolean | — | 既定 `false` |
| `text` | string | ○ | 合成テキスト |
| `language` | string | — | 既定 `Auto` |
| `async` | boolean | — | 既定 `true` |

- レスポンスは F-03 と同様

#### 4.3.5 `GET /jobs/{id}`（ジョブ詳細）

```json
{
  "id": "job_01HZX9...",
  "type": "synthesize",
  "status": "succeeded",
  "progress": 1.0,
  "created_at": "2026-05-06T03:20:00Z",
  "started_at": "2026-05-06T03:20:02Z",
  "finished_at": "2026-05-06T03:20:08Z",
  "result": {
    "audio_url": "https://...sas...",
    "audio_url_expires_at": "2026-05-06T04:20:08Z",
    "duration_seconds": 4.2,
    "sample_rate": 24000
  },
  "error": null
}
```

#### 4.3.6 `GET /jobs/{id}/stream`（SSE）

- `Content-Type: text/event-stream`
- イベント：`status`（状態変化のたび送信）、`done`（完了時）、`error`（失敗時）
- ペイロードは 4.3.5 のジョブオブジェクト

### 4.4 GraphQL（任意採用）

Strawberry または Graphene を用いて以下のスキーマを提供する（採用時のみ）：

```graphql
type VoiceProfile {
  id: ID!
  name: String
  xVectorOnly: Boolean!
  refText: String
  sizeBytes: Int!
  createdAt: DateTime!
}

type Job {
  id: ID!
  type: String!
  status: JobStatus!
  progress: Float!
  result: JobResult
  error: String
}

type Query {
  profiles: [VoiceProfile!]!
  profile(id: ID!): VoiceProfile
  job(id: ID!): Job
}

type Mutation {
  uploadProfile(file: Upload!, name: String): VoiceProfile!
  synthesize(profileId: ID!, text: String!, language: String): Job!
}
```

REST と GraphQL の両方を提供する場合は、ビジネスロジックをサービス層に集約し、薄いアダプタとして API 層を実装する。

### 4.5 エラーコード一覧

| HTTP | code | 意味 |
| --- | --- | --- |
| 400 | `INVALID_AUDIO_FORMAT` | 参照音声フォーマット不正 |
| 400 | `REF_TEXT_REQUIRED` | 参照テキスト未指定 |
| 400 | `INVALID_PROFILE_FORMAT` | `.pt` の中身が不正 |
| 400 | `TEXT_TOO_LONG` | 合成テキスト長超過 |
| 401 | `UNAUTHORIZED` | 未認証 |
| 403 | `FORBIDDEN` | 所有者以外のアクセス |
| 404 | `NOT_FOUND` | プロファイル／ジョブ不在 |
| 409 | `JOB_ALREADY_FINISHED` | キャンセル不可 |
| 413 | `PAYLOAD_TOO_LARGE` | サイズ超過 |
| 415 | `UNSUPPORTED_MEDIA_TYPE` | サポート外メディアタイプ |
| 429 | `RATE_LIMITED` | レート制限超過 |
| 500 | `INTERNAL_ERROR` | サーバ内部エラー |
| 503 | `GPU_UNAVAILABLE` | GPU リソース確保失敗 |
| 504 | `INFERENCE_TIMEOUT` | 推論タイムアウト |

---

## 5. データ仕様

### 5.1 主要テーブル

#### `users`

| カラム | 型 | 説明 |
| --- | --- | --- |
| `id` | UUID PK | ユーザ ID |
| `email` | string | メールアドレス |
| `display_name` | string | 表示名 |
| `oid` | string | Entra ID の objectId |
| `is_active` | boolean | |
| `created_at` | timestamptz | |

#### `voice_profiles`

| カラム | 型 | 説明 |
| --- | --- | --- |
| `id` | string PK（ULID） | プロファイル ID |
| `owner_id` | UUID FK→users | 所有者 |
| `name` | string | 表示名 |
| `source` | enum(`generated`, `uploaded`) | 生成元区分 |
| `x_vector_only` | boolean | |
| `ref_text` | text NULLABLE | 参照テキスト |
| `blob_path` | string | Blob 上のパス |
| `size_bytes` | bigint | |
| `sha256` | string(64) | 改ざん検知用 |
| `created_at` | timestamptz | |
| `deleted_at` | timestamptz NULLABLE | 論理削除 |

#### `jobs`

| カラム | 型 | 説明 |
| --- | --- | --- |
| `id` | string PK（ULID） | ジョブ ID |
| `owner_id` | UUID FK→users | |
| `type` | enum(`synthesize`, `clone`, `create_profile`) | |
| `status` | enum(`pending`, `running`, `succeeded`, `failed`, `cancelled`) | |
| `params_json` | jsonb | 入力パラメータ |
| `result_json` | jsonb | 結果（音声 URL、duration 等） |
| `error_json` | jsonb NULLABLE | エラー詳細 |
| `created_at` | timestamptz | |
| `started_at` | timestamptz NULLABLE | |
| `finished_at` | timestamptz NULLABLE | |

### 5.2 Blob Storage コンテナ

| コンテナ | 用途 | アクセス | 寿命 |
| --- | --- | --- | --- |
| `profiles` | 永続プロファイル `.pt` | private、SAS でのみ DL | ユーザ削除まで保持 |
| `outputs` | 合成済み WAV | private、SAS でのみ DL | 7 日（ライフサイクル管理） |
| `tmp` | 一時アップロード（参照音声等） | private | 1 時間（ライフサイクル管理） |

### 5.3 音声プロファイル `.pt` のスキーマ

参考 CLI に準拠：

```python
{
  "items": [
    {
      "ref_code": Tensor | list,           # 参照音声コード
      "ref_spk_embedding": Tensor | list,  # 話者埋め込み
      "x_vector_only_mode": bool,
      "icl_mode": bool,
      "ref_text": str | None,
    },
    ...
  ]
}
```

ロード時は必ず `torch.load(..., weights_only=True)` を使用する。

---

## 6. 画面仕様（フロントエンド）

### 6.1 デザイン方針

- Anthropic 公式 **`frontend-design` skill** に準拠した、distinctive かつ production-grade な UI を構築する。
- 汎用 AI 風の没個性的なデザインを避け、明確なビジュアルコンセプト（カラー、タイポグラフィ、余白設計、マイクロインタラクション）を持つ。
- ベース：React + TypeScript、ルーティングは Next.js App Router か Vite + TanStack Router、スタイルは Tailwind CSS、コンポーネントは shadcn/ui を起点に独自カスタム。
- アクセシビリティは WCAG 2.1 AA を目標とする（コントラスト、キーボード操作、スクリーンリーダー対応）。
- レスポンシブ：1280 / 768 / 375 px の 3 ブレイクポイント。
- 多言語：日本語をデフォルト、英語を切替可（i18next）。

### 6.2 画面一覧

| 画面 ID | 画面名 | 概要 |
| --- | --- | --- |
| SC-01 | サインイン | Entra ID OIDC ログイン、もしくは ID/Password |
| SC-02 | ダッシュボード | プロファイル数、最近のジョブ、簡易統計 |
| SC-03 | プロファイル一覧 | 自分のプロファイル一覧、検索、削除、ダウンロード |
| SC-04 | プロファイル作成（参照音声から） | F-01 |
| SC-05 | プロファイルアップロード | F-02 |
| SC-06 | 合成（登録プロファイル使用） | F-03 |
| SC-07 | 直接合成（参照音声からワンショット） | F-04 |
| SC-08 | ジョブ一覧 / 詳細 | F-06、リアルタイム進捗（SSE） |
| SC-09 | 設定 | API トークン管理、ユーザ情報 |

### 6.3 画面遷移図

```mermaid
flowchart LR
    SC01[サインイン] --> SC02[ダッシュボード]
    SC02 --> SC03[プロファイル一覧]
    SC02 --> SC06[合成]
    SC02 --> SC07[直接合成]
    SC02 --> SC08[ジョブ一覧]
    SC03 --> SC04[プロファイル作成]
    SC03 --> SC05[プロファイルUL]
    SC03 --> SC06
    SC06 --> SC08
    SC07 --> SC08
    SC02 --> SC09[設定]
```

### 6.4 主要 UI 要素

#### SC-04 プロファイル作成

- 参照音声ドロップゾーン（ドラッグ＆ドロップ、波形プレビュー、再生）
- 参照テキスト入力（textarea、500 字カウンタ）
- `x_vector_only` トグル（オン時は参照テキスト欄を無効化）
- プロファイル名入力
- 「作成して保存」ボタン → ジョブ作成・進捗表示・完了後にダウンロードボタン表示
- エラーは inline + toast の二段構成

#### SC-06 合成

- プロファイル選択（コンボボックス、検索可）
- 合成テキスト（textarea、2,000 字カウンタ、改行ヒント）
- 言語選択（select：Auto / 日本語 / 英語 / 中国語 / その他）
- 「合成」ボタン → ジョブ生成、進捗バー、完了後インライン再生プレイヤー＆ダウンロード

#### SC-07 直接合成

- SC-04 + SC-06 の合成 UI を 1 画面で表現
- 参照音声・参照テキスト・合成テキストをセクション分けして提示

### 6.5 状態管理 / API クライアント

- データフェッチ：TanStack Query
- 状態：軽量に Zustand または React Context + useReducer
- API クライアント：OpenAPI から生成（`openapi-typescript-codegen` 等）
- フォーム：React Hook Form + Zod スキーマバリデーション

---

## 7. 認証・認可

### 7.1 認証方式（複数併用可）

| 方式 | 主な用途 |
| --- | --- |
| **OIDC / OAuth2（Entra ID）** | 社内ユーザのシングルサインオン（推奨デフォルト） |
| **JWT（access / refresh）** | フロントエンドからのステートレス API 呼び出し、CLI / SDK 利用 |
| **Session（Cookie）** | Django Admin、ブラウザ直アクセス用 |

OIDC ログイン後、バックエンドが JWT を発行しフロントへ返す。フロントは `Authorization: Bearer` ヘッダで API 呼び出し。

### 7.2 トークン

- Access Token：JWT（HS256 または RS256）、有効期限 60 分
- Refresh Token：HTTP Only Cookie、有効期限 14 日、ローテーション必須
- スコープ／クレーム：`sub`、`oid`、`email`、`roles`、`iat`、`exp`、`jti`

### 7.3 認可

- ロール：`admin` / `user`
- リソースは所有者単位（`owner_id` で分離）。`admin` は全リソース閲覧可（操作はログ記録）。
- レート制限：ユーザ単位、`60 req/min`、合成系は `10 req/min` 別枠（Redis ベース）。

### 7.4 CSRF / CORS

- フロントとバックエンドが別オリジンのため、`Authorization` ヘッダ方式を基本とする。
- Cookie セッション利用箇所は SameSite=Lax + CSRF トークン必須。
- CORS 許可オリジンは環境変数で限定。

---

## 8. 非機能要件

### 8.1 性能

| 項目 | 目標 |
| --- | --- |
| API 応答（メタ系 GET） | p95 < 300 ms |
| 合成（200 字以内、同期） | p95 < 8 s（GPU ウォーム時） |
| 合成（1,000 字、非同期） | p95 < 25 s |
| プロファイル作成 | p95 < 12 s |
| GPU コールドスタート | ≤ 60 s（許容、UI で進捗明示） |

### 8.2 可用性

- 稼働目標：99.5%（業務日帯）／ベストエフォート（夜間）
- フェイルオーバ：単一リージョン構成。BCP 要件があればマルチリージョンを別途検討。

### 8.3 スケーラビリティ

- API：Container Apps の HTTP スケーラ（`min=1`、`max=10`、`concurrentRequests=50`）
- GPU Worker：KEDA キュー長スケーラ（Service Bus メッセージ数）
  - `minReplicas=0`、`maxReplicas=N`（コスト上限から逆算）
  - メッセージ 1 件 = 1 レプリカ目安、`maxConcurrentSessions=1`

### 8.4 GPU 利用とコスト

- ワークロードプロファイル：`Consumption-GPU-NC*` 系（東日本リージョンで利用可能なものを採用）
- 課金：実行秒単位（コンテナが active な時間のみ）
- アイドル時：`minReplicas=0` によりゼロ課金
- 同時実行制限：ユーザ単位／全体で別途設定

### 8.5 ロギング・監視

- 構造化ログ（JSON）、`request_id` で API → Worker を貫通
- メトリクス：API 応答時間、GPU 利用時間、ジョブ成功率、キュー長
- アラート：GPU エラー率 > 5%、キュー滞留 > 100、5xx 急増

### 8.6 バックアップ

- DB：PITR（ポイントインタイム復元）有効、保持 7 日
- Blob：`profiles` のみ Soft Delete 30 日有効化、`outputs` `tmp` は適用外

---

## 9. 運用・監視・コスト

### 9.1 デプロイ

- IaC：Bicep（推奨）または Terraform で一括構築
- アプリ CI/CD：GitHub Actions または Azure DevOps Pipelines
  1. `ruff` / `mypy` / `pytest` / `npm test`
  2. Docker イメージビルド（`backend`、`inference-gpu`、`frontend`）
  3. Azure Container Registry へ push
  4. Container Apps の Revision 更新（Blue/Green）

### 9.2 シークレット管理

- すべての機密値は Key Vault に格納し、Container Apps の `secrets` 経由で環境変数注入
- 例：`POSTGRES_PASSWORD`、`SERVICE_BUS_CONNECTION_STRING`、`JWT_SIGNING_KEY`、`ENTRA_CLIENT_SECRET`

### 9.3 コスト試算（概算）

| 項目 | 単位 | 月額目安 |
| --- | --- | --- |
| GPU Worker（Consumption-GPU、月 30h 利用） | 秒課金 | 利用量に依存（数千～数万円規模） |
| API + Frontend（CPU、min=1） | 常時 | 数千円 |
| PostgreSQL Flexible Server（B1ms） | 常時 | 数千円 |
| Blob Storage（数 GB + Egress） | 従量 | 数百円 |
| Key Vault / Service Bus / Monitor | 従量 | 数百円 |

> **ポイント**：GPU は `minReplicas=0` でゼロアイドル化することで、未使用時間のコストを発生させない。

### 9.4 ライフサイクル管理ルール

| コンテナ | ルール |
| --- | --- |
| `tmp` | 1 時間で削除 |
| `outputs` | 7 日で削除（または Cool 階層へ） |
| `profiles` | 削除フラグ後 30 日でハード削除 |

---

## 10. セキュリティ

- **通信**：すべて TLS 1.2 以上、Front Door / Application Gateway で終端
- **WAF**：OWASP Top 10 対応ルールセット適用
- **認証**：OIDC / JWT、Refresh Token Rotation、HttpOnly Cookie
- **入力検証**：DRF / Ninja のシリアライザ + Zod（フロント）
- **ファイルアップロード**：拡張子・MIME・マジックバイト・サイズ・長さを検査
- **音声プロファイルの `.pt`**：必ず `weights_only=True` でロード（任意コード実行を遮断）
- **SSRF / SSRF対策**：外部 URL 取り込みは原則禁止。許可リスト制
- **個人情報**：参照音声には個人の声が含まれるため、本人または許諾済み音声のみアップロード可能とする旨を UI に明示し、利用規約で同意を取得
- **声紋なりすまし対策**：本サービス利用時は出力音声へ電子透かし（任意）を埋め込む実装オプションを将来追加検討
- **アクセスログ保管**：90 日以上保管、監査用に WORM 化を検討

---

## 11. 制約事項・前提

- Qwen3-TTS-12Hz-0.6B-Base のライセンス・利用規約に従って利用すること（商用利用条件、再配布条件等を確認）
- Azure Container Apps の Serverless GPU は提供リージョンに制限がある。利用前に対象リージョンでの提供状況を確認すること
- FlashAttention 2 を有効化する場合、対応 GPU SKU（Ampere 以降など）を選択すること。非対応環境では `attn_implementation` を外して起動する
- 同時 GPU 実行数は Azure サブスクリプションの GPU クォータに依存する
- 入力音声は 30 秒以内、UTF-8 テキストは 2,000 文字以内に制限する
- 本サービスはあくまで PoC / 社内利用前提。一般公開・大量同時アクセスは別途設計を要する

---

## 12. 付録

### 12.1 推論コンテナ Dockerfile（抜粋イメージ）

```dockerfile
# inference/Dockerfile.gpu
FROM nvidia/cuda:12.4.1-cudnn-runtime-ubuntu22.04

ENV PYTHONUNBUFFERED=1 \
    UV_LINK_MODE=copy \
    PATH="/root/.local/bin:${PATH}"

RUN apt-get update && apt-get install -y --no-install-recommends \
        python3.12 python3.12-venv python3-pip libsndfile1 ffmpeg curl ca-certificates && \
    rm -rf /var/lib/apt/lists/*

# uv インストール
RUN curl -LsSf https://astral.sh/uv/install.sh | sh

WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

COPY app ./app
EXPOSE 8080
CMD ["uv", "run", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080"]
```

### 12.2 Container Apps 設定（Bicep 抜粋イメージ）

```bicep
resource gpuApp 'Microsoft.App/containerApps@2024-03-01' = {
  name: 'qwen3-tts-inference'
  location: location
  properties: {
    managedEnvironmentId: env.id
    workloadProfileName: 'gpu-consumption'   // Serverless GPU プロファイル
    configuration: {
      ingress: { external: false, targetPort: 8080 }
      secrets: [ /* Key Vault 参照 */ ]
    }
    template: {
      containers: [
        {
          name: 'inference'
          image: '${acr}/qwen3-tts-inference:${tag}'
          resources: { cpu: json('4.0'), memory: '16Gi' }
        }
      ]
      scale: {
        minReplicas: 0
        maxReplicas: 5
        rules: [
          {
            name: 'servicebus-queue'
            custom: {
              type: 'azure-servicebus'
              metadata: {
                queueName: 'tts-jobs'
                messageCount: '1'
              }
              auth: [ /* managedIdentity */ ]
            }
          }
        ]
      }
    }
  }
}
```

### 12.3 推論 Worker と CLI ロジックの対応関係

| CLI コマンド | API エンドポイント | Worker 内部呼び出し |
| --- | --- | --- |
| `save` | `POST /voices/profiles` | `Qwen3TTSModel.create_voice_clone_prompt()` → `torch.save()` |
| `generate` | `POST /voices/synthesize` | `torch.load(weights_only=True)` → `generate_voice_clone(text=..., voice_clone_prompt=items)` |
| `clone` | `POST /voices/clone` | `generate_voice_clone(text=..., ref_audio=..., ref_text=..., x_vector_only_mode=...)` |

### 12.4 用語の言語コード

| 値 | 説明 |
| --- | --- |
| `Auto` | モデルが自動判定（既定） |
| `Japanese` | 日本語 |
| `English` | 英語 |
| `Chinese` | 中国語 |
| `Korean` | 韓国語 |
| その他 | モデル仕様に従う |

---

**改訂履歴**

| 版 | 日付 | 変更内容 | 作成 |
| --- | --- | --- | --- |
| 1.0 | 2026-05-06 | 初版作成 | — |