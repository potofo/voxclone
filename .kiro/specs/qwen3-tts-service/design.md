# 設計ドキュメント: Qwen3-TTS ボイスクローンサービス

## 概要

本ドキュメントは、Alibaba の **Qwen3-TTS-12Hz-0.6B-Base** モデルを用いた Web ベースの音声クローンサービスの技術設計を定義する。

### 目的

参照 CLI（`voice_cli.py`）が提供する `save` / `generate` / `clone` の 3 操作を REST API として Web 化し、ブラウザから非エンジニアでも利用できる形で提供する。Azure Container Apps の Serverless GPU（Consumption プラン）を採用し、推論実行時のみ課金される従量制サービスとして運用する。

### 設計方針

- **非同期ジョブアーキテクチャ**: GPU 推論は時間がかかるため、Azure Service Bus を介した非同期処理を基本とする
- **ゼロスケール GPU**: 推論ワーカーは KEDA によりアイドル時にゼロレプリカまでスケールダウンし、コストを最小化する
- **セキュリティファースト**: `.pt` ファイルは必ず `weights_only=True` でロードし、任意コード実行を防止する
- **所有者分離**: すべてのリソース（プロファイル・ジョブ）は `owner_id` で分離し、横断アクセスを禁止する
- **RFC 7807 準拠エラー**: エラーレスポンスは Problem Details 形式で統一する

---

## アーキテクチャ

### システム全体構成

```mermaid
flowchart LR
    subgraph User["利用者"]
        U[Web ブラウザ]
    end

    subgraph Edge["Azure Front Door / Application Gateway"]
        FD[Front Door + WAF]
    end

    subgraph WebTier["Web 層 (Azure Container Apps - CPU)"]
        FE[Frontend\nNext.js / Vite\nStatic SPA]
        BE[Backend API\nDjango + DRF / Ninja]
    end

    subgraph GPUTier["GPU 推論層 (Azure Container Apps - Serverless GPU)"]
        INF[Inference Worker\nFastAPI + Qwen3-TTS\nConsumption GPU]
    end

    subgraph Data["データ層"]
        DB[(Azure Database\nfor PostgreSQL)]
        BLOB[(Azure Blob Storage\nprofiles / outputs / tmp)]
        Q[(Azure Service Bus\nQueue)]
        KV[Azure Key Vault]
    end

    subgraph Auth["認証"]
        EID[Microsoft Entra ID\nOIDC / OAuth2]
    end

    U --> FD
    FD --> FE
    FE -->|JSON REST| BE
    BE <-->|OIDC| EID
    BE --> DB
    BE --> BLOB
    BE -->|enqueue| Q
    Q -->|KEDA スケーラー| INF
    INF --> BLOB
    INF -->|ステータスコールバック| BE
    BE -.->|secrets| KV
    INF -.->|secrets| KV
```

### レイヤー構成

| レイヤー | コンポーネント | 役割 |
|---|---|---|
| エッジ | Azure Front Door + WAF | TLS 終端、OWASP Top 10 防御、CDN |
| フロントエンド | React SPA（Next.js / Vite） | UI 提供、認証フロー、API 呼び出し |
| バックエンド API | Django 5.x + DRF / Ninja | REST API、認証・認可、ジョブ管理、Blob/DB 操作 |
| 推論ワーカー | FastAPI + PyTorch 2.4 | GPU 推論実行、モデル呼び出し |
| データ | PostgreSQL + Blob Storage + Service Bus | 永続化、ファイル保存、非同期キュー |
| 認証 | Microsoft Entra ID | OIDC / OAuth2 SSO |
| シークレット | Azure Key Vault | 機密情報の一元管理 |

### 非同期ジョブフロー

```mermaid
sequenceDiagram
    participant FE as Frontend
    participant BE as Backend API
    participant Q as Service Bus
    participant INF as Inference Worker
    participant BLOB as Blob Storage
    participant DB as PostgreSQL

    FE->>BE: POST /voices/synthesize
    BE->>DB: Job 作成 (status=pending)
    BE->>Q: ジョブメッセージをエンキュー
    BE-->>FE: 202 Accepted (job_id, stream_url)

    FE->>BE: GET /jobs/{id}/stream (SSE)
    BE-->>FE: SSE 接続確立

    Q->>INF: メッセージ受信
    INF->>DB: status=running に更新
    INF->>BLOB: Voice Profile をダウンロード
    INF->>INF: Qwen3TTSModel.generate_voice_clone()
    INF->>BLOB: 合成 WAV をアップロード
    INF->>DB: status=succeeded, result_json 更新
    INF->>BE: ステータスコールバック

    BE-->>FE: SSE: status=succeeded + audio_url
```

### コールドスタート対応フロー

GPU コンテナがゼロスケール状態の場合、最大 60 秒のコールドスタートが発生する。フロントエンドは SSE ストリームで進捗を受信し、コールドスタート中であることをユーザーに明示する。

---

## コンポーネントとインターフェース

### バックエンド API（Django）

#### アプリ構成

```
backend/apps/
├── accounts/          # ユーザーモデル、OIDC/JWT 認証
│   ├── models.py      # User モデル
│   ├── views.py       # OIDC コールバック、トークン発行
│   ├── serializers.py
│   └── services.py    # 認証ビジネスロジック
├── voices/            # 音声プロファイル・合成 API
│   ├── models.py      # VoiceProfile モデル
│   ├── views.py       # プロファイル CRUD、合成エンドポイント
│   ├── serializers.py
│   └── services.py    # プロファイル作成・検証ロジック
└── jobs/              # 非同期ジョブ管理
    ├── models.py      # Job モデル
    ├── views.py       # ジョブ一覧・詳細・キャンセル・SSE
    ├── serializers.py
    └── services.py    # ジョブ状態管理、SSE ブロードキャスト
```

#### サービス層インターフェース

```python
# voices/services.py

class VoiceProfileService:
    def create_from_audio(
        self,
        owner: User,
        ref_audio: UploadedFile,
        ref_text: str | None,
        x_vector_only: bool,
        name: str | None,
    ) -> tuple[VoiceProfile, Job]:
        """参照音声からプロファイル作成ジョブを起動する"""

    def upload_pt_file(
        self,
        owner: User,
        pt_file: UploadedFile,
        name: str | None,
    ) -> VoiceProfile:
        """アップロードされた .pt ファイルを検証・保存する"""

    def validate_pt_structure(self, pt_bytes: bytes) -> dict:
        """torch.load(weights_only=True) で構造を検証する"""

    def generate_sas_url(
        self,
        profile: VoiceProfile,
        expiry_minutes: int = 60,
    ) -> str:
        """プロファイル Blob の SAS URL を発行する"""


class SynthesisService:
    def synthesize(
        self,
        owner: User,
        profile_id: str,
        text: str,
        language: str,
        async_mode: bool,
    ) -> Job:
        """登録プロファイルで音声合成ジョブを作成する"""

    def clone(
        self,
        owner: User,
        ref_audio: UploadedFile,
        ref_text: str | None,
        text: str,
        language: str,
        x_vector_only: bool,
        async_mode: bool,
    ) -> Job:
        """参照音声からワンショット合成ジョブを作成する"""
```

```python
# jobs/services.py

class JobService:
    def get_job(self, job_id: str, owner: User) -> Job:
        """ジョブを取得する（所有権チェック付き）"""

    def cancel_job(self, job_id: str, owner: User) -> Job:
        """pending/running ジョブをキャンセルする"""

    def stream_job_events(
        self,
        job_id: str,
        owner: User,
    ) -> AsyncGenerator[str, None]:
        """SSE イベントストリームを生成する"""
```

#### REST API エンドポイント

| メソッド | パス | 説明 |
|---|---|---|
| GET | `/auth/oidc/login` | OIDC 認可開始 |
| GET | `/auth/oidc/callback` | OIDC コールバック |
| POST | `/auth/token` | JWT 発行 |
| POST | `/auth/refresh` | リフレッシュトークン更新 |
| GET | `/voices/profiles` | プロファイル一覧 |
| POST | `/voices/profiles` | プロファイル作成（F-01） |
| POST | `/voices/profiles/upload` | プロファイルアップロード（F-02） |
| GET | `/voices/profiles/{id}` | プロファイル詳細 |
| GET | `/voices/profiles/{id}/download` | SAS URL 取得 |
| DELETE | `/voices/profiles/{id}` | プロファイル論理削除 |
| POST | `/voices/synthesize` | 登録プロファイルで合成（F-03） |
| POST | `/voices/clone` | 参照音声から直接合成（F-04） |
| GET | `/jobs` | ジョブ一覧 |
| GET | `/jobs/{id}` | ジョブ詳細 |
| POST | `/jobs/{id}/cancel` | ジョブキャンセル |
| GET | `/jobs/{id}/stream` | SSE ストリーム |

#### ファイルバリデーションパイプライン

```mermaid
flowchart TD
    A[ファイル受信] --> B{拡張子チェック}
    B -->|NG| E1[400 INVALID_AUDIO_FORMAT]
    B -->|OK| C{MIME タイプチェック}
    C -->|NG| E1
    C -->|OK| D{マジックバイトチェック}
    D -->|NG| E1
    D -->|OK| F{サイズチェック}
    F -->|超過| E2[413 PAYLOAD_TOO_LARGE]
    F -->|OK| G[Tmp_Store に保存]
```

### 推論ワーカー（FastAPI）

#### モジュール構成

```
inference/app/
├── main.py        # FastAPI エントリーポイント、ヘルスチェック
├── tts.py         # Qwen3-TTS モデルラッパー
├── worker.py      # Service Bus メッセージ処理ループ
├── storage.py     # Blob Storage クライアント
└── schemas.py     # Pydantic スキーマ
```

#### 推論インターフェース

```python
# inference/app/tts.py

class Qwen3TTSWrapper:
    def __init__(self, model_path: str, device: str = "cuda"):
        """モデルをロードする。非 Ampere GPU では flash-attn を無効化する"""

    def create_voice_clone_prompt(
        self,
        ref_audio_path: str,
        ref_text: str | None,
        x_vector_only: bool,
    ) -> dict:
        """
        参照音声から Voice Profile を作成する。
        出力は torch.save() で .pt として保存可能な dict。
        """

    def generate_voice_clone(
        self,
        text: str,
        voice_clone_prompt: dict | None = None,
        ref_audio_path: str | None = None,
        ref_text: str | None = None,
        x_vector_only: bool = False,
        language: str = "Auto",
    ) -> bytes:
        """音声を合成し WAV バイト列を返す"""
```

#### ジョブメッセージスキーマ

```python
# inference/app/schemas.py

class JobMessage(BaseModel):
    job_id: str
    job_type: Literal["create_profile", "synthesize", "clone"]
    owner_id: str
    request_id: str  # X-Request-Id の貫通

    # create_profile / clone 共通
    ref_audio_blob_path: str | None = None
    ref_text: str | None = None
    x_vector_only: bool = False

    # synthesize / clone 共通
    text: str | None = None
    language: str = "Auto"

    # synthesize のみ
    profile_blob_path: str | None = None

    # 出力先
    output_blob_path: str
```

#### ワーカー処理フロー

```python
# inference/app/worker.py

async def process_job(message: JobMessage) -> None:
    """
    1. DB のジョブ状態を running に更新
    2. ジョブ種別に応じて tts.py の関数を呼び出す
    3. 結果を Blob Storage に保存
    4. DB のジョブ状態を succeeded に更新
    5. Backend API にコールバック
    """
```

### フロントエンド（React）

#### 画面構成

| 画面 ID | コンポーネント | 主な機能 |
|---|---|---|
| SC-01 | `SignInPage` | Entra ID OIDC ログイン |
| SC-02 | `DashboardPage` | プロファイル数・最近のジョブ・統計 |
| SC-03 | `ProfileListPage` | プロファイル一覧・検索・削除・DL |
| SC-04 | `ProfileCreatePage` | 参照音声アップロード・プロファイル作成 |
| SC-05 | `ProfileUploadPage` | .pt ファイルアップロード |
| SC-06 | `SynthesizePage` | 登録プロファイルで合成 |
| SC-07 | `ClonePage` | 参照音声からワンショット合成 |
| SC-08 | `JobListPage` / `JobDetailPage` | ジョブ一覧・詳細・SSE 進捗 |
| SC-09 | `SettingsPage` | API トークン管理・ユーザー情報 |

#### 状態管理

```typescript
// Zustand ストア構成
interface AppStore {
  // 認証
  user: User | null;
  accessToken: string | null;

  // UI 状態
  activeJobIds: string[];  // SSE 監視中のジョブ
}

// TanStack Query キー
const queryKeys = {
  profiles: ['profiles'] as const,
  profile: (id: string) => ['profiles', id] as const,
  jobs: ['jobs'] as const,
  job: (id: string) => ['jobs', id] as const,
};
```

#### SSE クライアント

```typescript
// hooks/useJobStream.ts
function useJobStream(jobId: string): JobStatus {
  // EventSource で /jobs/{id}/stream に接続
  // status / done / error イベントを処理
  // TanStack Query のキャッシュを更新
}
```

#### ファイルアップロードコンポーネント

```typescript
// components/AudioDropzone.tsx
interface AudioDropzoneProps {
  onFileAccepted: (file: File) => void;
  maxSizeBytes: number;  // 20MB
  maxDurationSeconds: number;  // 30s
}
// - ドラッグ＆ドロップ対応
// - Web Audio API で波形プレビュー表示
// - 音声再生機能
```

---

## データモデル

### PostgreSQL テーブル定義

#### `users` テーブル

```sql
CREATE TABLE users (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email       VARCHAR(254) NOT NULL UNIQUE,
    display_name VARCHAR(128),
    oid         VARCHAR(128) NOT NULL UNIQUE,  -- Entra ID objectId
    roles       TEXT[] NOT NULL DEFAULT '{}',
    is_active   BOOLEAN NOT NULL DEFAULT TRUE,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_users_oid ON users(oid);
CREATE INDEX idx_users_email ON users(email);
```

#### `voice_profiles` テーブル

```sql
CREATE TABLE voice_profiles (
    id          VARCHAR(32) PRIMARY KEY,  -- vp_ + ULID
    owner_id    UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name        VARCHAR(128),
    source      VARCHAR(16) NOT NULL CHECK (source IN ('generated', 'uploaded')),
    x_vector_only BOOLEAN NOT NULL DEFAULT FALSE,
    ref_text    TEXT,
    blob_path   VARCHAR(512) NOT NULL,  -- profiles/<user_id>/<id>.pt
    size_bytes  BIGINT NOT NULL,
    sha256      CHAR(64) NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at  TIMESTAMPTZ  -- 論理削除
);

CREATE INDEX idx_voice_profiles_owner ON voice_profiles(owner_id)
    WHERE deleted_at IS NULL;
CREATE INDEX idx_voice_profiles_deleted ON voice_profiles(deleted_at)
    WHERE deleted_at IS NOT NULL;
```

#### `jobs` テーブル

```sql
CREATE TABLE jobs (
    id          VARCHAR(36) PRIMARY KEY,  -- job_ + ULID
    owner_id    UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    type        VARCHAR(32) NOT NULL
                    CHECK (type IN ('synthesize', 'clone', 'create_profile')),
    status      VARCHAR(16) NOT NULL DEFAULT 'pending'
                    CHECK (status IN ('pending', 'running', 'succeeded', 'failed', 'cancelled')),
    params_json JSONB NOT NULL DEFAULT '{}',
    result_json JSONB,
    error_json  JSONB,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    started_at  TIMESTAMPTZ,
    finished_at TIMESTAMPTZ
);

CREATE INDEX idx_jobs_owner ON jobs(owner_id);
CREATE INDEX idx_jobs_status ON jobs(status) WHERE status IN ('pending', 'running');
CREATE INDEX idx_jobs_created ON jobs(created_at DESC);
```

### Django モデル定義

```python
# accounts/models.py
class User(AbstractBaseUser, PermissionsMixin):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4)
    email = models.EmailField(unique=True)
    display_name = models.CharField(max_length=128, blank=True)
    oid = models.CharField(max_length=128, unique=True)  # Entra ID objectId
    roles = ArrayField(models.CharField(max_length=32), default=list)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["oid"]


# voices/models.py
class VoiceProfile(models.Model):
    class Source(models.TextChoices):
        GENERATED = "generated"
        UPLOADED = "uploaded"

    id = models.CharField(max_length=32, primary_key=True)  # vp_ + ULID
    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name="profiles")
    name = models.CharField(max_length=128, blank=True)
    source = models.CharField(max_length=16, choices=Source.choices)
    x_vector_only = models.BooleanField(default=False)
    ref_text = models.TextField(null=True, blank=True)
    blob_path = models.CharField(max_length=512)
    size_bytes = models.BigIntegerField()
    sha256 = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [
            models.Index(
                fields=["owner"],
                condition=models.Q(deleted_at__isnull=True),
                name="idx_profiles_owner_active",
            )
        ]


# jobs/models.py
class Job(models.Model):
    class Type(models.TextChoices):
        SYNTHESIZE = "synthesize"
        CLONE = "clone"
        CREATE_PROFILE = "create_profile"

    class Status(models.TextChoices):
        PENDING = "pending"
        RUNNING = "running"
        SUCCEEDED = "succeeded"
        FAILED = "failed"
        CANCELLED = "cancelled"

    id = models.CharField(max_length=36, primary_key=True)  # job_ + ULID
    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name="jobs")
    type = models.CharField(max_length=32, choices=Type.choices)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING)
    params_json = models.JSONField(default=dict)
    result_json = models.JSONField(null=True, blank=True)
    error_json = models.JSONField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
```

### Voice Profile `.pt` スキーマ

```python
# 保存形式（torch.save() で書き込み、torch.load(weights_only=True) で読み込み）
{
    "items": [
        {
            "ref_code": Tensor,              # 参照音声コード
            "ref_spk_embedding": Tensor,     # 話者埋め込み（x-vector）
            "x_vector_only_mode": bool,
            "icl_mode": bool,
            "ref_text": str | None,
        }
    ]
}

# 必須キー（バリデーション対象）
REQUIRED_KEYS = {"items", "ref_code", "ref_spk_embedding"}
```

### Blob Storage レイアウト

| コンテナ | パスパターン | 保持期間 | アクセス |
|---|---|---|---|
| `profiles` | `profiles/<user_id>/<profile_id>.pt` | ユーザー削除まで | Private + SAS |
| `outputs` | `outputs/<user_id>/<job_id>.wav` | 7 日 | Private + SAS |
| `tmp` | `tmp/<user_id>/<uuid>.<ext>` | 1 時間 | Private |

### ジョブ状態遷移

```mermaid
stateDiagram-v2
    [*] --> pending: ジョブ作成
    pending --> running: Worker が受信
    pending --> cancelled: ユーザーがキャンセル
    running --> succeeded: 推論完了
    running --> failed: エラー / タイムアウト
    running --> cancelled: ユーザーがキャンセル
    succeeded --> [*]
    failed --> [*]
    cancelled --> [*]
```

### ID 生成規則

```python
import ulid

def generate_profile_id() -> str:
    return f"vp_{ulid.new()}"

def generate_job_id() -> str:
    return f"job_{ulid.new()}"
```

---

## 認証・認可フロー

### OIDC 認証フロー

```mermaid
sequenceDiagram
    participant U as ブラウザ
    participant FE as Frontend
    participant BE as Backend API
    participant EID as Entra ID

    U->>FE: サービスにアクセス
    FE->>BE: GET /auth/oidc/login
    BE-->>U: 302 Redirect → Entra ID 認可エンドポイント
    U->>EID: 認証（SSO）
    EID-->>U: 302 Redirect → /auth/oidc/callback?code=...
    U->>BE: GET /auth/oidc/callback?code=...
    BE->>EID: 認可コードを検証・トークン交換
    EID-->>BE: id_token + access_token
    BE->>BE: ユーザー情報を DB に登録/更新
    BE->>BE: JWT (Access Token) + Refresh Token を発行
    BE-->>U: Set-Cookie: refresh_token (HttpOnly)
    BE-->>FE: { access_token, expires_in }
    FE->>FE: access_token をメモリに保持
```

### JWT 構造

```json
{
  "sub": "uuid-of-user",
  "oid": "entra-id-object-id",
  "email": "user@example.com",
  "roles": ["user"],
  "iat": 1746500000,
  "exp": 1746503600,
  "jti": "unique-token-id"
}
```

### 認可ルール

| リソース | 操作 | 条件 |
|---|---|---|
| VoiceProfile | 読み取り・更新・削除 | `owner_id == request.user.id` または `admin` ロール |
| Job | 読み取り・キャンセル | `owner_id == request.user.id` または `admin` ロール |
| 全リソース | 管理操作 | `admin` ロール（操作はアクセスログに記録） |

### レート制限

```python
# Django ミドルウェアまたは DRF スロットリングで実装
RATE_LIMITS = {
    "default": "60/min",       # 一般 API
    "synthesis": "10/min",     # /voices/synthesize, /voices/clone, /voices/profiles (POST)
}
```

---

## ストレージ設計

### Azure Blob Storage コンテナ構成

```mermaid
graph TD
    subgraph Blob["Azure Blob Storage"]
        P["profiles コンテナ\nprofiles/<user_id>/<profile_id>.pt\n保持: ユーザー削除まで\nSoft Delete: 30日"]
        O["outputs コンテナ\noutputs/<user_id>/<job_id>.wav\n保持: 7日（ライフサイクル管理）"]
        T["tmp コンテナ\ntmp/<user_id>/<uuid>.<ext>\n保持: 1時間（ライフサイクル管理）"]
    end
```

### SAS URL 発行ポリシー

| 用途 | 有効期限 | 権限 |
|---|---|---|
| プロファイルダウンロード | 60 分 | Read |
| 合成済み WAV ダウンロード | 60 分 | Read |
| 一時アップロード | 処理完了まで | Write（Backend API 経由） |

### Blob ライフサイクル管理ルール（Bicep）

```bicep
// infra/modules/storage.bicep
resource lifecyclePolicy 'Microsoft.Storage/storageAccounts/managementPolicies@2023-01-01' = {
  name: 'default'
  parent: storageAccount
  properties: {
    policy: {
      rules: [
        {
          name: 'delete-tmp-after-1h'
          type: 'Lifecycle'
          definition: {
            filters: { prefixMatch: ['tmp/'], blobTypes: ['blockBlob'] }
            actions: { baseBlob: { delete: { daysAfterCreationGreaterThan: 0.042 } } }
          }
        }
        {
          name: 'delete-outputs-after-7d'
          type: 'Lifecycle'
          definition: {
            filters: { prefixMatch: ['outputs/'], blobTypes: ['blockBlob'] }
            actions: { baseBlob: { delete: { daysAfterCreationGreaterThan: 7 } } }
          }
        }
      ]
    }
  }
}
```

---

## デプロイ構成

### Azure Container Apps 構成

```mermaid
graph TB
    subgraph ACA["Azure Container Apps 環境"]
        subgraph CPU["CPU ワークロードプロファイル"]
            FE_APP["frontend\nNext.js SPA\nmin=1, max=5"]
            BE_APP["backend-api\nDjango + Gunicorn/Uvicorn\nmin=1, max=10"]
        end
        subgraph GPU["Serverless GPU ワークロードプロファイル\n(Consumption-GPU)"]
            INF_APP["inference-worker\nFastAPI + PyTorch\nmin=0, max=N\nKEDA スケーラー"]
        end
    end

    ACR["Azure Container Registry"] -->|イメージ pull| ACA
    KV["Azure Key Vault"] -->|secrets| ACA
    SB["Azure Service Bus"] -->|KEDA スケーラー| INF_APP
```

### スケーリング設定

#### Backend API（HTTP スケーラー）

```bicep
scale: {
  minReplicas: 1
  maxReplicas: 10
  rules: [
    {
      name: 'http-scaler'
      http: { metadata: { concurrentRequests: '50' } }
    }
  ]
}
```

#### Inference Worker（KEDA Service Bus スケーラー）

```bicep
scale: {
  minReplicas: 0
  maxReplicas: 5  // コスト上限から逆算
  rules: [
    {
      name: 'servicebus-queue'
      custom: {
        type: 'azure-servicebus'
        metadata: {
          queueName: 'tts-jobs'
          messageCount: '1'  // メッセージ 1 件 = 1 レプリカ
        }
        auth: [
          {
            secretRef: 'servicebus-connection'
            triggerParameter: 'connection'
          }
        ]
      }
    }
  ]
}
```

### CI/CD パイプライン（GitHub Actions）

```yaml
# .github/workflows/deploy.yml（概略）
jobs:
  test:
    steps:
      - uv run ruff check .
      - uv run mypy .
      - uv run pytest --cov
      - npm test -- --run

  build-push:
    needs: test
    steps:
      - docker build -t backend ./backend
      - docker build -t inference -f inference/Dockerfile.gpu ./inference
      - docker build -t frontend ./frontend
      - az acr push ...

  deploy:
    needs: build-push
    steps:
      - az containerapp update --name backend-api --image ...
      - az containerapp update --name inference-worker --image ...
      - az staticwebapp deploy ...  # または containerapp update
```

### 環境分離

| 環境 | Backend min | GPU min/max | 用途 |
|---|---|---|---|
| dev | 0 | 0 / 1 | 開発・結合テスト |
| stg | 0 | 0 / 2 | 受入テスト |
| prod | 1 | 0 / N | 本番 |

---

## エラーハンドリング

### エラーレスポンス形式（RFC 7807 Problem Details）

```json
{
  "type": "https://api.qwen3-tts.example.com/errors/REF_TEXT_REQUIRED",
  "title": "Reference text is required",
  "status": 400,
  "code": "REF_TEXT_REQUIRED",
  "detail": "x_vector_only=false の場合、ref_text は必須です。",
  "request_id": "5e8d-abc123"
}
```

### エラーコードと HTTP ステータスの対応

| HTTP | コード | 発生条件 | 対処 |
|---|---|---|---|
| 400 | `INVALID_AUDIO_FORMAT` | 参照音声フォーマット不正 | 対応フォーマットを案内 |
| 400 | `REF_TEXT_REQUIRED` | `x_vector_only=false` かつ参照テキスト未指定 | 参照テキストの入力を促す |
| 400 | `INVALID_PROFILE_FORMAT` | `.pt` の構造不正 | 正しい形式を案内 |
| 400 | `TEXT_TOO_LONG` | 合成テキスト 2,000 文字超過 | 文字数制限を案内 |
| 401 | `UNAUTHORIZED` | JWT 未提供または無効 | 再ログインを促す |
| 403 | `FORBIDDEN` | 他ユーザーのリソースへのアクセス | アクセス権限なしを通知 |
| 404 | `NOT_FOUND` | プロファイル / ジョブ不在 | リソース不在を通知 |
| 409 | `JOB_ALREADY_FINISHED` | 完了済みジョブのキャンセル試行 | 状態を案内 |
| 413 | `PAYLOAD_TOO_LARGE` | ファイルサイズ超過 | サイズ制限を案内 |
| 429 | `RATE_LIMITED` | レート制限超過 | `Retry-After` ヘッダで待機時間を通知 |
| 500 | `INTERNAL_ERROR` | サーバー内部エラー | `request_id` でサポートに問い合わせを案内 |
| 503 | `GPU_UNAVAILABLE` | GPU リソース確保失敗 | 時間をおいて再試行を案内 |
| 504 | `INFERENCE_TIMEOUT` | 推論タイムアウト | 短いテキストで再試行を案内 |

### エラーハンドリング戦略

#### バックエンド API

```python
# config/exception_handlers.py

from django.http import JsonResponse
from rest_framework.views import exception_handler

def custom_exception_handler(exc, context):
    response = exception_handler(exc, context)
    if response is not None:
        request_id = context["request"].META.get("HTTP_X_REQUEST_ID", "")
        response.data = {
            "type": f"https://api.../errors/{response.data.get('code', 'UNKNOWN')}",
            "title": str(exc),
            "status": response.status_code,
            "code": response.data.get("code", "UNKNOWN"),
            "detail": response.data.get("detail", ""),
            "request_id": request_id,
        }
    return response
```

#### 推論ワーカー

```python
# inference/app/worker.py

async def process_job_with_error_handling(message: JobMessage) -> None:
    try:
        await process_job(message)
    except InferenceTimeoutError:
        await update_job_status(
            message.job_id,
            status="failed",
            error={"code": "INFERENCE_TIMEOUT", "detail": "推論がタイムアウトしました"}
        )
    except Exception as e:
        await update_job_status(
            message.job_id,
            status="failed",
            error={"code": "INTERNAL_ERROR", "detail": str(e)}
        )
    finally:
        # 一時ファイルのクリーンアップ
        await cleanup_tmp_files(message)
```

#### フロントエンド

```typescript
// lib/api-client.ts

async function handleApiError(response: Response): Promise<never> {
  const problem = await response.json() as ProblemDetails;
  // インライン表示 + トースト通知の二段構成
  showInlineError(problem.detail);
  showToast({ type: 'error', message: problem.title });
  throw new ApiError(problem);
}
```

### リトライ戦略

| 操作 | リトライ | 待機 | 条件 |
|---|---|---|---|
| Service Bus メッセージ受信 | 3 回 | 指数バックオフ | 一時的エラー |
| Blob Storage アップロード | 3 回 | 1s / 2s / 4s | ネットワークエラー |
| DB 接続 | 5 回 | 500ms | 接続エラー |
| GPU 推論 | リトライなし | — | タイムアウトは即失敗 |

---

## テスト戦略

### PBT 適用可否の判定

本サービスは以下の理由から **プロパティベーステスト（PBT）の適用対象外** とする：

1. **インフラ統合が主体**: Azure Blob Storage、Service Bus、PostgreSQL、Entra ID など外部サービスとの統合が中心であり、純粋関数的なロジックが少ない
2. **副作用が支配的**: ファイルアップロード、ジョブキュー操作、DB 書き込みなど副作用が主体であり、「入力 → 出力」の普遍的プロパティを定義しにくい
3. **外部サービスの動作検証**: GPU 推論の正確性は Qwen3-TTS モデル自体の品質に依存し、100 回繰り返しても追加の価値が得られない
4. **高コスト操作**: GPU 推論は 1 回あたり数秒〜数十秒かかり、100 回繰り返すことは非現実的

代わりに、**モックベースの単体テスト + 統合テスト** を採用する。

### テスト構成

#### 単体テスト（`uv run pytest`）

```
backend/tests/
├── unit/
│   ├── test_voice_profile_service.py   # VoiceProfileService のロジック
│   ├── test_synthesis_service.py       # SynthesisService のロジック
│   ├── test_job_service.py             # JobService の状態遷移
│   ├── test_file_validation.py         # ファイルバリデーションパイプライン
│   ├── test_auth_service.py            # JWT 発行・検証
│   └── test_error_handlers.py         # RFC 7807 エラー形式
├── integration/
│   ├── test_profile_api.py             # プロファイル CRUD エンドポイント
│   ├── test_synthesis_api.py           # 合成エンドポイント
│   ├── test_job_api.py                 # ジョブ管理エンドポイント
│   └── test_sse_stream.py              # SSE ストリーム
└── smoke/
    └── test_health.py                  # ヘルスチェック・起動確認

inference/tests/
├── unit/
│   ├── test_tts_wrapper.py             # Qwen3TTSWrapper（モック使用）
│   ├── test_job_message_schema.py      # Pydantic スキーマ検証
│   └── test_worker.py                 # ワーカー処理フロー（モック使用）
└── integration/
    └── test_inference_api.py           # FastAPI エンドポイント
```

#### フロントエンドテスト（`npm test -- --run`）

```
frontend/
├── __tests__/
│   ├── components/
│   │   ├── AudioDropzone.test.tsx      # ファイルアップロード UI
│   │   ├── JobProgressBar.test.tsx     # 進捗バー
│   │   └── ProfileList.test.tsx        # プロファイル一覧
│   ├── hooks/
│   │   └── useJobStream.test.ts        # SSE フック
│   └── pages/
│       ├── SynthesizePage.test.tsx
│       └── ProfileCreatePage.test.tsx
```

### テスト優先事項

#### 高優先度（単体テスト）

| テスト対象 | テスト内容 | 理由 |
|---|---|---|
| ファイルバリデーション | 拡張子・MIME・マジックバイト・サイズ検証 | セキュリティ上重要 |
| `.pt` 構造検証 | `weights_only=True` ロード、必須キー確認 | 任意コード実行防止 |
| JWT 発行・検証 | クレーム内容、有効期限、署名検証 | 認証の正確性 |
| ジョブ状態遷移 | 有効・無効な状態遷移のテスト | ビジネスロジックの正確性 |
| エラーレスポンス形式 | RFC 7807 準拠の確認 | API 契約の遵守 |
| レート制限 | 制限超過時の `429` 応答 | DoS 防止 |

#### 中優先度（統合テスト）

| テスト対象 | テスト内容 |
|---|---|
| プロファイル CRUD | 作成・一覧・詳細・削除の E2E フロー |
| 合成ジョブフロー | ジョブ作成 → キュー → 完了の非同期フロー（モック） |
| SSE ストリーム | 状態変化イベントの正確な送信 |
| 認証フロー | OIDC コールバック → JWT 発行 |

#### スモークテスト（デプロイ後確認）

| テスト対象 | 確認内容 |
|---|---|
| ヘルスチェック | `GET /health` が `200 OK` を返す |
| DB 接続 | マイグレーション適用済み確認 |
| Blob Storage 接続 | コンテナ存在確認 |
| Service Bus 接続 | キュー存在確認 |
| GPU ワーカー起動 | `GET /health` が `200 OK` を返す |

### テスト設定例

```python
# backend/tests/conftest.py
import pytest
from unittest.mock import MagicMock, patch

@pytest.fixture
def mock_blob_service():
    with patch("apps.voices.services.BlobServiceClient") as mock:
        yield mock

@pytest.fixture
def mock_service_bus():
    with patch("apps.jobs.services.ServiceBusClient") as mock:
        yield mock

@pytest.fixture
def mock_inference_worker():
    """推論ワーカーへのコールバックをモック化"""
    with patch("apps.jobs.services.dispatch_job") as mock:
        mock.return_value = None
        yield mock
```

```python
# backend/tests/unit/test_file_validation.py

def test_valid_wav_file_passes_validation(valid_wav_bytes):
    result = validate_audio_file(valid_wav_bytes, filename="test.wav")
    assert result.is_valid

def test_invalid_extension_rejected():
    result = validate_audio_file(b"...", filename="test.exe")
    assert not result.is_valid
    assert result.error_code == "INVALID_AUDIO_FORMAT"

def test_magic_bytes_mismatch_rejected():
    # 拡張子は .wav だがマジックバイトが不一致
    result = validate_audio_file(b"PK\x03\x04...", filename="test.wav")
    assert not result.is_valid
    assert result.error_code == "INVALID_AUDIO_FORMAT"

def test_oversized_file_rejected():
    large_bytes = b"0" * (20 * 1024 * 1024 + 1)
    result = validate_audio_file(large_bytes, filename="test.wav")
    assert not result.is_valid
    assert result.error_code == "PAYLOAD_TOO_LARGE"

def test_pt_file_valid_structure_passes():
    import torch, io
    data = {"items": [{"ref_code": torch.zeros(1), "ref_spk_embedding": torch.zeros(1)}]}
    buf = io.BytesIO()
    torch.save(data, buf)
    result = validate_pt_structure(buf.getvalue())
    assert result.is_valid

def test_pt_file_missing_keys_rejected():
    import torch, io
    data = {"items": [{"ref_code": torch.zeros(1)}]}  # ref_spk_embedding が欠落
    buf = io.BytesIO()
    torch.save(data, buf)
    result = validate_pt_structure(buf.getvalue())
    assert not result.is_valid
    assert result.error_code == "INVALID_PROFILE_FORMAT"
```

```python
# backend/tests/unit/test_job_service.py

def test_job_state_transition_pending_to_running(job_factory):
    job = job_factory(status="pending")
    updated = JobService().transition_to_running(job)
    assert updated.status == "running"
    assert updated.started_at is not None

def test_cancel_pending_job_succeeds(job_factory):
    job = job_factory(status="pending")
    cancelled = JobService().cancel_job(job.id, job.owner)
    assert cancelled.status == "cancelled"

def test_cancel_succeeded_job_raises_conflict(job_factory):
    job = job_factory(status="succeeded")
    with pytest.raises(JobAlreadyFinishedError):
        JobService().cancel_job(job.id, job.owner)

def test_access_other_users_job_raises_forbidden(job_factory, other_user):
    job = job_factory(status="pending")
    with pytest.raises(PermissionDeniedError):
        JobService().get_job(job.id, other_user)
```

