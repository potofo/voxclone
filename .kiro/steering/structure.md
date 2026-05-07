# プロジェクト構成

4つのトップレベルワークスペースを持つモノレポ構成。

```
qwen3-tts-service/
├── backend/                  # Django API サーバー
│   ├── pyproject.toml        # uv 管理の依存関係
│   ├── uv.lock
│   ├── manage.py
│   ├── config/
│   │   ├── settings/
│   │   │   ├── base.py       # 共通設定
│   │   │   ├── dev.py
│   │   │   └── prod.py
│   │   └── urls.py
│   └── apps/
│       ├── accounts/         # ユーザーモデル、OIDC/JWT 認証
│       ├── voices/           # 音声プロファイル・合成 API
│       └── jobs/             # 非同期ジョブ管理
│
├── inference/                # GPU 推論ワーカー
│   ├── pyproject.toml        # uv 管理の依存関係
│   ├── uv.lock
│   ├── Dockerfile.gpu
│   └── app/
│       ├── main.py           # FastAPI アプリエントリーポイント
│       └── tts.py            # Qwen3-TTS モデルラッパー（CLI から移植）
│
├── frontend/                 # React SPA
│   ├── package.json
│   ├── tsconfig.json
│   ├── app/                  # Next.js App Router（または Vite の場合は src/）
│   └── components/           # shadcn/ui ベースのカスタムコンポーネント
│
├── infra/                    # Infrastructure as Code
│   ├── main.bicep
│   └── modules/              # リソース種別ごとの Bicep モジュール
│
└── docs/
    └── spec.md               # 外部仕様書
```

## 規約

### バックエンド（`backend/`）
- ドメインごとに Django アプリを分割: `accounts`、`voices`、`jobs`
- 設定は環境ごとに分離: `base.py` → `dev.py` / `prod.py`
- ビジネスロジックはサービス層モジュールに集約し、ビュー/シリアライザには書かない
- API 層はサービス層への薄いアダプタ（DRF シリアライザまたは Ninja スキーマ）
- GraphQL（`strawberry`）を追加する場合も同じサービス層を再利用する

### 推論ワーカー（`inference/`）
- `tts.py` に参照 CLI（`voice_cli.py`）から移植したモデルロジックをすべて集約
- `main.py` は薄い FastAPI ラッパー — ビジネスロジックは書かない
- `.pt` ファイルのロードは必ず `torch.load(..., weights_only=True)` を使用
- 非 Ampere GPU では `attn_implementation` オーバーライドで `flash-attn` を無効化

### フロントエンド（`frontend/`）
- コンポーネントスタイルはコンポーネントと同じ場所に配置（Tailwind ユーティリティクラス）
- API クライアントは OpenAPI スペックから生成 — fetch 呼び出しを手書きしない
- Zod スキーマでフォームバリデーション（可能な範囲でサーバーと共有）
- レスポンシブ対応: 1280 / 768 / 375 px の3ブレイクポイント
- アクセシビリティ目標: WCAG 2.1 AA

### インフラ（`infra/`）
- シークレットはすべて Azure Key Vault に格納し、Container Apps `secrets` 経由で環境変数として注入
- GPU ワーカー: `minReplicas=0`（ゼロスケール）、KEDA Service Bus スケーラー
- API/Frontend: `minReplicas=1`、HTTP スケーラー

## Azure Blob Storage レイアウト

| コンテナ   | 内容                              | 保持期間           |
|------------|-----------------------------------|--------------------|
| `profiles` | `profiles/<user_id>/<id>.pt`      | ユーザーが削除するまで |
| `outputs`  | `outputs/<user_id>/<job_id>.wav`  | 7日間              |
| `tmp`      | 一時参照音声                      | 1時間              |

## ID 命名規則

- 音声プロファイル ID: `vp_` プレフィックス付き ULID
- ジョブ ID: `job_` プレフィックス付き ULID
- ユーザー ID: UUID（Entra ID の `objectId` / `oid` クレームから取得）
