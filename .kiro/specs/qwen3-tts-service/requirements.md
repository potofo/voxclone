# 要件定義書

## はじめに

本ドキュメントは、Alibaba の **Qwen3-TTS-12Hz-0.6B-Base** モデルを用いた Web ベースの音声クローンサービス「Qwen3-TTS ボイスクローンサービス」の要件を定義する。

参照 CLI（`voice_cli.py`）が提供する `save` / `generate` / `clone` の 3 操作を REST API として Web 化し、ブラウザから非エンジニアでも利用できる形で提供する。インフラは Azure Container Apps の Serverless GPU（Consumption プラン）を採用し、推論実行時のみ課金される従量制サービスとして運用する。

対象ユーザーは社内ユーザーおよび PoC 利用者であり、大量同時アクセスを伴う一般公開は想定しない。

---

## 用語集

| 用語 | 定義 |
| --- | --- |
| **System** | Qwen3-TTS ボイスクローンサービス全体（バックエンド API + 推論ワーカー + フロントエンドの総称） |
| **Backend_API** | Django 5.x + DRF または Django Ninja で実装された REST API サーバー |
| **Inference_Worker** | FastAPI + PyTorch 2.4 + CUDA 12.x で実装された GPU 推論ワーカー |
| **Frontend** | React + TypeScript で実装された Web ブラウザ向け SPA |
| **Profile_Store** | Azure Blob Storage の `profiles` コンテナ（音声プロファイル `.pt` の永続保存先） |
| **Output_Store** | Azure Blob Storage の `outputs` コンテナ（合成済み WAV の一時保存先） |
| **Tmp_Store** | Azure Blob Storage の `tmp` コンテナ（参照音声等の一時保存先） |
| **Job_Queue** | Azure Service Bus Queue（推論ジョブの非同期ディスパッチ用） |
| **Database** | Azure Database for PostgreSQL Flexible Server（メタデータ・ジョブ・ユーザー情報の永続化） |
| **Voice_Profile** | 参照音声から抽出した話者特徴量を保存した PyTorch テンソルファイル（`.pt`） |
| **Reference_Audio** | クローン元となる声のサンプル音声ファイル（WAV / MP3 / FLAC / M4A / OGG） |
| **Reference_Text** | 参照音声の発話内容をテキスト化したもの |
| **ICL_Mode** | In-Context Learning モード。参照テキストを用いて高精度クローンを行うモード |
| **XVector_Only_Mode** | 話者埋め込み（speaker embedding）のみを利用するモード（参照テキスト不要、精度は低下） |
| **Job** | 推論処理の非同期実行単位。`pending` / `running` / `succeeded` / `failed` / `cancelled` の状態を持つ |
| **SAS_URL** | Azure Blob Storage の Shared Access Signature 付き一時ダウンロード URL |
| **Entra_ID** | Microsoft Entra ID（旧 Azure AD）。OIDC / OAuth2 認証プロバイダー |
| **JWT** | JSON Web Token。API 呼び出し時の認証トークン |
| **ULID** | Universally Unique Lexicographically Sortable Identifier。プロファイル ID・ジョブ ID に使用 |
| **WAF** | Web Application Firewall。Azure Front Door に組み込まれた OWASP Top 10 対応ルールセット |

---

## 要件

### 要件 1: 音声プロファイル作成・保存（F-01）

**ユーザーストーリー:** 社内ユーザーとして、参照音声ファイルと参照テキストを入力して音声プロファイルを作成・保存したい。そうすることで、後から繰り返し同じ声で音声合成を行える。

#### 受け入れ基準

1. WHEN ユーザーが有効な参照音声ファイル（WAV / MP3 / FLAC / M4A / OGG、20 MB 以下、30 秒以下）と参照テキスト（500 文字以下）を `POST /voices/profiles` に送信したとき、THE Backend_API SHALL 参照音声を Tmp_Store に保存し、Inference_Worker に処理を依頼し、生成された Voice_Profile を Profile_Store の `profiles/<user_id>/<profile_id>.pt` に保存し、メタデータを Database に登録し、`201 Created` とプロファイルメタデータ JSON および有効期限 60 分の SAS_URL を返す。
2. WHEN `x_vector_only=true` フラグが指定されたとき、THE Backend_API SHALL 参照テキストなしでプロファイル作成を受け付ける。
3. IF `x_vector_only=false`（既定値）かつ参照テキストが未指定のとき、THEN THE Backend_API SHALL `400 REF_TEXT_REQUIRED` エラーを返す。
4. IF 参照音声ファイルが WAV / MP3 / FLAC / M4A / OGG 以外のフォーマットのとき、THEN THE Backend_API SHALL `400 INVALID_AUDIO_FORMAT` エラーを返す。
5. IF 参照音声ファイルのサイズが 20 MB を超えるとき、THEN THE Backend_API SHALL `413 PAYLOAD_TOO_LARGE` エラーを返す。
6. IF GPU リソースの確保に失敗したとき、THEN THE Backend_API SHALL `503 GPU_UNAVAILABLE` エラーを返す。
7. THE Inference_Worker SHALL 参照音声を 16 kHz モノラルに正規化してから `Qwen3TTSModel.create_voice_clone_prompt()` を実行する。
8. THE Backend_API SHALL 作成した Voice_Profile のメタデータ（プロファイル ID、表示名、サイズ、作成日時、`x_vector_only` 値、参照テキスト）を Database に登録する。

---

### 要件 2: 音声プロファイルアップロード（F-02）

**ユーザーストーリー:** 社内ユーザーとして、ローカルに保存済みの `.pt` ファイルをサービスにアップロード・登録したい。そうすることで、CLI で作成したプロファイルを Web サービスから利用できる。

#### 受け入れ基準

1. WHEN ユーザーが有効な `.pt` ファイル（50 MB 以下）を `POST /voices/profiles/upload` に送信したとき、THE Backend_API SHALL `torch.load(..., weights_only=True)` でファイルを読み込み、期待されるキー（`items`、`ref_code`、`ref_spk_embedding`）の存在を検証し、検証通過後に Profile_Store の `profiles/<user_id>/<profile_id>.pt` に保存し、メタデータを Database に登録し、`201 Created` とプロファイルメタデータ JSON を返す。
2. THE Backend_API SHALL `.pt` ファイルのロード時に必ず `weights_only=True` オプションを指定し、独自クラスのデシリアライズを禁止する。
3. IF アップロードされた `.pt` ファイルが期待されるキー構造を持たないとき、THEN THE Backend_API SHALL `400 INVALID_PROFILE_FORMAT` エラーを返す。
4. IF アップロードされたファイルのサイズが 50 MB を超えるとき、THEN THE Backend_API SHALL `413 PAYLOAD_TOO_LARGE` エラーを返す。
5. THE Backend_API SHALL アップロードされた Voice_Profile の SHA-256 ハッシュを計算し、Database に保存する。

---

### 要件 3: 登録プロファイルによる音声合成（F-03）

**ユーザーストーリー:** 社内ユーザーとして、サーバーに登録済みの音声プロファイルと合成テキストを指定して音声を合成したい。そうすることで、毎回参照音声をアップロードせずに同じ声で音声を生成できる。

#### 受け入れ基準

1. WHEN ユーザーが有効なプロファイル ID と合成テキスト（2,000 文字以下）を `POST /voices/synthesize` に送信したとき、THE Backend_API SHALL プロファイルの所有権を確認し、Job を作成して `pending` 状態で Database に登録し、Job_Queue にジョブをエンキューし、`202 Accepted` とジョブ ID・ステータス URL・ストリーム URL を返す。
2. WHEN `async=false` かつ合成テキストが 200 文字以下のとき、THE Backend_API SHALL 同期的に推論を実行し、`200 OK` と合成済み WAV の SAS_URL を返す。
3. WHEN Inference_Worker がジョブを受信したとき、THE Inference_Worker SHALL Profile_Store から Voice_Profile を取得し、`torch.load(..., weights_only=True)` でロードし、`Qwen3TTSModel.generate_voice_clone()` を実行し、合成済み WAV を Output_Store の `outputs/<user_id>/<job_id>.wav` に保存し、ジョブ状態を `succeeded` に更新し、有効期限 60 分の SAS_URL を発行する。
4. IF 指定されたプロファイル ID が存在しないとき、THEN THE Backend_API SHALL `404 NOT_FOUND` エラーを返す。
5. IF ユーザーが他のユーザーのプロファイルを指定したとき、THEN THE Backend_API SHALL `403 FORBIDDEN` エラーを返す。
6. IF 合成テキストが 2,000 文字を超えるとき、THEN THE Backend_API SHALL `400 TEXT_TOO_LONG` エラーを返す。
7. IF 推論処理がタイムアウトしたとき、THEN THE Inference_Worker SHALL ジョブ状態を `failed` に更新し、THE Backend_API SHALL `504 INFERENCE_TIMEOUT` エラーを返す。
8. THE Backend_API SHALL 言語パラメーター（`Auto` / `Japanese` / `English` / `Chinese` / `Korean`）を受け付け、Inference_Worker に渡す。

---

### 要件 4: 参照音声からの直接合成（F-04）

**ユーザーストーリー:** 社内ユーザーとして、プロファイルを事前に保存せずに参照音声と合成テキストを指定してワンショットで音声を合成したい。そうすることで、一度限りの音声クローンを手軽に試せる。

#### 受け入れ基準

1. WHEN ユーザーが有効な参照音声ファイルと合成テキスト（2,000 文字以下）を `POST /voices/clone` に送信したとき、THE Backend_API SHALL 参照音声を Tmp_Store に一時保存し、Job を作成し、Inference_Worker に処理を依頼し、`202 Accepted` とジョブ ID を返す。
2. WHEN Inference_Worker がジョブを受信したとき、THE Inference_Worker SHALL `Qwen3TTSModel.generate_voice_clone()` をワンショット実行し、合成済み WAV を Output_Store に保存し、ジョブ状態を `succeeded` に更新する。
3. THE Backend_API SHALL 処理完了後 1 時間以内に Tmp_Store の一時参照音声を削除する。
4. WHEN `x_vector_only=true` フラグが指定されたとき、THE Backend_API SHALL 参照テキストなしで直接合成を受け付ける。
5. IF `x_vector_only=false`（既定値）かつ参照テキストが未指定のとき、THEN THE Backend_API SHALL `400 REF_TEXT_REQUIRED` エラーを返す。
6. IF 参照音声ファイルが無効なフォーマットのとき、THEN THE Backend_API SHALL `400 INVALID_AUDIO_FORMAT` エラーを返す。

---

### 要件 5: プロファイル一覧・削除（F-05）

**ユーザーストーリー:** 社内ユーザーとして、自分が作成またはアップロードした音声プロファイルの一覧を確認し、不要なプロファイルを削除したい。そうすることで、プロファイルを整理して管理できる。

#### 受け入れ基準

1. WHEN ユーザーが `GET /voices/profiles` にリクエストを送信したとき、THE Backend_API SHALL 認証済みユーザーが所有するプロファイルの一覧（ID、表示名、サイズ、作成日時、`x_vector_only` 値、`source` 区分）を返す。
2. WHEN ユーザーが `GET /voices/profiles/{id}` にリクエストを送信したとき、THE Backend_API SHALL 指定されたプロファイルの詳細情報を返す。
3. WHEN ユーザーが `GET /voices/profiles/{id}/download` にリクエストを送信したとき、THE Backend_API SHALL 有効期限 60 分の SAS_URL を返す。
4. WHEN ユーザーが `DELETE /voices/profiles/{id}` にリクエストを送信したとき、THE Backend_API SHALL 対象プロファイルの `deleted_at` を現在日時に設定して論理削除し、`204 No Content` を返す。
5. THE Backend_API SHALL 論理削除されたプロファイルの Blob 実体を夜間バッチ処理で物理削除する。
6. IF ユーザーが他のユーザーのプロファイルを削除しようとしたとき、THEN THE Backend_API SHALL `403 FORBIDDEN` エラーを返す。
7. IF 指定されたプロファイル ID が存在しないとき、THEN THE Backend_API SHALL `404 NOT_FOUND` エラーを返す。

---

### 要件 6: ジョブ管理（F-06）

**ユーザーストーリー:** 社内ユーザーとして、音声合成ジョブの状態をリアルタイムで確認し、不要なジョブをキャンセルしたい。そうすることで、長時間の推論処理の進捗を把握し、誤って送信したジョブを中断できる。

#### 受け入れ基準

1. WHEN ユーザーが `GET /jobs` にリクエストを送信したとき、THE Backend_API SHALL 認証済みユーザーが所有するジョブの一覧（ID、種別、状態、作成日時）を返す。
2. WHEN ユーザーが `GET /jobs/{id}` にリクエストを送信したとき、THE Backend_API SHALL 指定されたジョブの詳細情報（ID、種別、状態、進捗率、作成日時、開始日時、完了日時、結果、エラー）を返す。
3. WHEN ユーザーが `GET /jobs/{id}/stream` に接続したとき、THE Backend_API SHALL `text/event-stream` 形式の SSE ストリームを開き、ジョブ状態が変化するたびに `status` イベントを送信し、完了時に `done` イベントを送信し、失敗時に `error` イベントを送信する。
4. WHEN ユーザーが `POST /jobs/{id}/cancel` にリクエストを送信したとき、THE Backend_API SHALL ジョブ状態が `pending` または `running` の場合にジョブを `cancelled` 状態に更新し、`200 OK` を返す。
5. IF ジョブが既に `succeeded` または `failed` または `cancelled` 状態のとき、THEN THE Backend_API SHALL `409 JOB_ALREADY_FINISHED` エラーを返す。
6. IF ユーザーが他のユーザーのジョブにアクセスしようとしたとき、THEN THE Backend_API SHALL `403 FORBIDDEN` エラーを返す。
7. THE Backend_API SHALL ジョブの状態遷移を `pending` → `running` → `succeeded` または `failed` の順序で管理する。

---

### 要件 7: 認証・認可

**ユーザーストーリー:** 社内ユーザーとして、Microsoft Entra ID のシングルサインオンでサービスにログインしたい。そうすることで、別途アカウントを作成せずに社内認証基盤を使って安全にサービスを利用できる。

#### 受け入れ基準

1. WHEN ユーザーが `GET /auth/oidc/login` にアクセスしたとき、THE Backend_API SHALL Entra_ID の OIDC 認可エンドポイントへリダイレクトする。
2. WHEN Entra_ID が `GET /auth/oidc/callback` にコールバックしたとき、THE Backend_API SHALL 認可コードを検証し、ユーザー情報を Database に登録または更新し、Access Token（有効期限 60 分）と Refresh Token（有効期限 14 日）を発行する。
3. THE Backend_API SHALL Access Token を JWT 形式（HS256 または RS256）で発行し、`sub`、`oid`、`email`、`roles`、`iat`、`exp`、`jti` クレームを含める。
4. THE Backend_API SHALL Refresh Token を HTTP Only Cookie として発行し、Refresh Token Rotation を実施する。
5. WHILE ユーザーが有効な JWT を `Authorization: Bearer` ヘッダに付与しているとき、THE Backend_API SHALL リクエストを認証済みとして処理する。
6. IF JWT が無効または期限切れのとき、THEN THE Backend_API SHALL `401 UNAUTHORIZED` エラーを返す。
7. THE Backend_API SHALL ユーザー単位でレート制限を適用し、一般 API は 60 リクエスト/分、合成系 API（`/voices/synthesize`、`/voices/clone`、`/voices/profiles`）は 10 リクエスト/分に制限する。
8. IF レート制限を超過したとき、THEN THE Backend_API SHALL `429 RATE_LIMITED` エラーを返す。
9. WHERE `admin` ロールが付与されているとき、THE Backend_API SHALL 全ユーザーのリソースを閲覧可能とし、管理操作をアクセスログに記録する。

---

### 要件 8: セキュリティ

**ユーザーストーリー:** サービス管理者として、音声データや個人情報が適切に保護され、不正アクセスや悪意あるファイルによる攻撃を防止したい。そうすることで、社内ユーザーが安心してサービスを利用できる環境を維持できる。

#### 受け入れ基準

1. THE System SHALL すべての通信を TLS 1.2 以上で暗号化し、Azure Front Door / Application Gateway で終端する。
2. THE Backend_API SHALL ファイルアップロード時に拡張子・MIME タイプ・マジックバイト・ファイルサイズ・テキスト長を検証する。
3. THE Inference_Worker SHALL `.pt` ファイルのロード時に必ず `torch.load(..., weights_only=True)` を使用し、独自クラスのデシリアライズを禁止する。
4. THE Backend_API SHALL 外部 URL の取り込みを原則禁止とし、許可リストに登録された URL のみを受け付ける。
5. THE System SHALL アクセスログを 90 日以上保管する。
6. THE Frontend SHALL 参照音声のアップロード前に、本人または許諾済み音声のみアップロード可能である旨を利用規約として表示し、ユーザーの同意を取得する。
7. THE Backend_API SHALL エラーレスポンスを RFC 7807 Problem Details 形式（`type`、`title`、`status`、`code`、`detail`、`request_id` フィールドを含む）で返す。
8. THE System SHALL すべてのリクエストに `X-Request-Id` ヘッダを付与し、Backend_API から Inference_Worker まで同一のリクエスト ID でログを貫通させる。

---

### 要件 9: 非機能要件（性能・可用性）

**ユーザーストーリー:** 社内ユーザーとして、音声合成サービスが許容できる応答時間で動作し、業務時間帯に安定して利用できることを期待する。そうすることで、PoC や業務での利用に支障が生じない。

#### 受け入れ基準

1. THE Backend_API SHALL メタデータ取得系 GET リクエストの p95 応答時間を 300 ms 以内に維持する。
2. THE System SHALL 200 文字以内の同期合成リクエストの p95 応答時間を GPU ウォーム時に 8 秒以内に維持する。
3. THE System SHALL 1,000 文字の非同期合成リクエストの p95 完了時間を 25 秒以内に維持する。
4. THE System SHALL プロファイル作成リクエストの p95 完了時間を 12 秒以内に維持する。
5. IF GPU コンテナがコールドスタート状態のとき、THEN THE System SHALL 最大 60 秒のコールドスタート時間を許容し、THE Frontend SHALL コールドスタート中であることを進捗表示でユーザーに明示する。
6. THE System SHALL 業務日帯の稼働率 99.5% を目標とする。
7. THE Backend_API SHALL HTTP スケーラーにより最小 1 レプリカ・最大 10 レプリカの範囲でオートスケールする。
8. THE Inference_Worker SHALL KEDA の Service Bus キュー長スケーラーにより最小 0 レプリカ・最大 N レプリカの範囲でオートスケールし、アイドル時はゼロスケールする。

---

### 要件 10: データ管理・ストレージライフサイクル

**ユーザーストーリー:** サービス管理者として、ストレージコストを適切に管理し、不要なデータが自動的に削除されることを期待する。そうすることで、運用コストを抑制しながらサービスを継続できる。

#### 受け入れ基準

1. THE System SHALL Output_Store の合成済み WAV ファイルを作成から 7 日後に自動削除する。
2. THE System SHALL Tmp_Store の一時参照音声ファイルを作成から 1 時間後に自動削除する。
3. THE System SHALL Profile_Store の論理削除済みプロファイルを `deleted_at` から 30 日後に物理削除する。
4. THE System SHALL Profile_Store に対して Soft Delete を 30 日間有効化する。
5. THE Database SHALL ポイントインタイム復元（PITR）を有効化し、バックアップを 7 日間保持する。
6. THE System SHALL 音声プロファイル ID に `vp_` プレフィックス付き ULID を使用し、ジョブ ID に `job_` プレフィックス付き ULID を使用する。

---

### 要件 11: フロントエンド UI

**ユーザーストーリー:** 社内ユーザーとして、直感的で使いやすい Web UI から音声クローン機能を利用したい。そうすることで、CLI の知識がなくても音声プロファイルの作成・管理・合成を行える。

#### 受け入れ基準

1. THE Frontend SHALL サインイン画面（SC-01）、ダッシュボード（SC-02）、プロファイル一覧（SC-03）、プロファイル作成（SC-04）、プロファイルアップロード（SC-05）、合成（SC-06）、直接合成（SC-07）、ジョブ一覧/詳細（SC-08）、設定（SC-09）の 9 画面を提供する。
2. THE Frontend SHALL 参照音声のドラッグ＆ドロップアップロード、波形プレビュー、再生機能を提供する。
3. THE Frontend SHALL 合成テキスト入力欄に文字数カウンターを表示し、上限（500 文字または 2,000 文字）に近づいた際に視覚的に警告する。
4. THE Frontend SHALL ジョブ進捗を SSE ストリームで受信し、リアルタイムに進捗バーとして表示する。
5. THE Frontend SHALL 合成完了後にインライン音声プレイヤーとダウンロードボタンを表示する。
6. THE Frontend SHALL WCAG 2.1 AA 準拠を目標とし、コントラスト比・キーボード操作・スクリーンリーダー対応を実装する。
7. THE Frontend SHALL 1280 px / 768 px / 375 px の 3 ブレイクポイントでレスポンシブレイアウトを提供する。
8. THE Frontend SHALL 日本語をデフォルト言語とし、i18next による英語切替機能を提供する。
9. THE Frontend SHALL エラーをインライン表示とトースト通知の二段構成で表示する。
