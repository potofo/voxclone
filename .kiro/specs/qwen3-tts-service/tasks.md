# 実装計画

> 並列実行可能なタスクには `(P)` マーカーを付与する。`_Boundary:_` は `(P)` タスクおよびスコープが自明でない場合に明示する。
> `_Depends:_` は、順序からは推測しづらい異なるメジャータスクグループ間の依存のみ記載する。

## 1. 基盤: モノレポと共通インフラ

- [x] 1.1 モノレポ初期化と開発ツール整備
  - `backend/`、`inference/`、`frontend/`、`infra/` のワークスペースを作成し、各 Python パッケージは `uv` で依存解決できるようにする
  - 共通リンタ／フォーマッタ（ruff、mypy、eslint、prettier、editorconfig）と Git pre-commit を整備する
  - 開発用 `.env.sample` を整備し、Azure Key Vault → Container Apps secrets → 環境変数というシークレット読み出し方針を README に記載する
  - 観測可能な完了条件: 各ワークスペースで `uv sync --frozen` / `npm install` が成功し、リンタが空状態でグリーンになる
  - _Requirements: 8.7_

- [x] 1.2 PostgreSQL スキーマとマイグレーション基盤
  - `users` / `voice_profiles` / `jobs` テーブルに対応する Django モデルを定義し、ULID プレフィックス付き ID（`vp_`、`job_`）と論理削除を扱える形にする
  - インデックスと CHECK 制約（状態列挙、論理削除部分インデックス）を含む初期マイグレーションを作成する
  - PITR・バックアップ 7 日保持の前提を `infra/` 側の設定メモとして残す
  - 観測可能な完了条件: ローカル PostgreSQL に対し `manage.py migrate` が成功し、`psql` で 3 テーブルとインデックスが作成済みであることを確認できる
  - _Requirements: 10.5, 10.6_

- [x] 1.3 ローカル開発用エミュレータ環境
  - Azurite（Blob）、Service Bus エミュレータ、PostgreSQL を起動する `docker-compose` を整備する
  - `profiles` / `outputs` / `tmp` コンテナと `tts-jobs` キューを初期化するブートストラップスクリプトを用意する
  - 観測可能な完了条件: docker-compose 起動後、Azurite と Service Bus エミュレータに対して接続テストが成功する
  - _Requirements: 8.8_

- [x] 1.4 リクエスト ID 貫通と構造化ログ基盤
  - 受信リクエストに `X-Request-Id` を必須化（未指定なら採番）し、レスポンス・アクセスログ・ジョブメッセージへ伝搬する仕組みを実装する
  - 構造化ロガーで `request_id`、`user_id`、`job_id` を共通フィールドとして出力する
  - 観測可能な完了条件: 任意の API 呼び出しで生成された `request_id` が、Backend のアクセスログとエンキューしたジョブメッセージの両方に同一値で記録される
  - _Requirements: 8.8, 10.6_

- [x] 1.5 RFC 7807 エラーレスポンス基盤
  - `type` / `title` / `status` / `code` / `detail` / `request_id` を含むエラーペイロード生成器を実装する
  - DRF（または Ninja）のグローバル例外ハンドラに統合し、設計書のエラーコード表（`INVALID_AUDIO_FORMAT` 〜 `INFERENCE_TIMEOUT`）と HTTP ステータスのマッピングを単体テストでカバーする
  - 観測可能な完了条件: 任意の検証エラーが Problem Details JSON で返却され、`request_id` がアクセスログと一致する
  - _Requirements: 8.7_

## 2. 認証・認可とレート制限

- [x] 2.1 Entra ID OIDC ログイン／コールバック
  - `/auth/oidc/login` で Entra ID 認可エンドポイントへリダイレクトし、`/auth/oidc/callback` で認可コードと `id_token` を検証する
  - 認証成功時に `users` テーブルへ upsert し、`oid` をユニークキーとして利用する
  - 失敗時は `401 UNAUTHORIZED` を Problem Details で返却する
  - 観測可能な完了条件: モック OIDC サーバーを用いた統合テストで `/callback` 完了後に DB へユーザーが作成され、エラー系で 401 が返る
  - _Requirements: 7.1, 7.2_
  - _Boundary: accounts_

- [x] 2.2 (P) JWT 発行・検証ミドルウェア
  - Access Token（HS256/RS256、有効期限 60 分）に `sub`、`oid`、`email`、`roles`、`iat`、`exp`、`jti` を含めて発行する
  - Refresh Token（14 日）を HttpOnly Cookie として発行し、利用都度ローテーションする
  - `Authorization: Bearer` ヘッダの検証ミドルウェア（DRF 認証クラス）を実装する
  - 観測可能な完了条件: 有効な JWT で保護エンドポイントが 200 を返し、無効／期限切れトークンで `401 UNAUTHORIZED` の Problem Details が返る
  - _Requirements: 7.3, 7.4, 7.5, 7.6_
  - _Boundary: accounts_

- [x] 2.3 (P) レート制限と admin ロール権限
  - 一般 API は 60 req/min、合成系 API（`/voices/synthesize`、`/voices/clone`、`/voices/profiles` POST）は 10 req/min のスロットリングを適用する
  - 制限超過時は `429 RATE_LIMITED` と `Retry-After` ヘッダを返す
  - `admin` ロールは全ユーザーリソースを閲覧可とし、管理操作をアクセスログに記録する
  - 観測可能な完了条件: 制限超過リクエストで 429 と `Retry-After` が返り、admin 操作がアクセスログに残ることを統合テストで確認できる
  - _Requirements: 7.7, 7.8, 7.9_
  - _Boundary: accounts, jobs, voices_
  - _Depends: 2.2_

## 3. ストレージとファイル検証

- [x] 3.1 Blob Storage 抽象クライアント
  - `profiles` / `outputs` / `tmp` 各コンテナに対するアップロード・ダウンロード・削除と、Read 60 分／Write 用の SAS URL 発行を提供する
  - ネットワークエラー向けに 3 回・指数バックオフ（1s/2s/4s）のリトライポリシーを組み込む
  - 観測可能な完了条件: Azurite を用いた単体テストで put/get/delete/SAS URL 発行が成功し、リトライ動作が記録される
  - _Requirements: 1.1, 5.3, 10.1, 10.2, 10.3, 10.4_
  - _Boundary: voices/storage_

- [x] 3.2 (P) 音声ファイル検証パイプライン
  - 拡張子・MIME タイプ・マジックバイト・ファイルサイズ・音声長（30 秒以下）を検証する
  - WAV / MP3 / FLAC / M4A / OGG を受け入れ、20 MB 超や形式不正は `INVALID_AUDIO_FORMAT` / `PAYLOAD_TOO_LARGE` を返す
  - 観測可能な完了条件: 単体テストで正常系と各エラー条件が期待のエラーコードを返し、マジックバイト不整合も拒否される
  - _Requirements: 1.4, 1.5, 4.6, 8.2_
  - _Boundary: voices/validation_

- [x] 3.3 (P) `.pt` ファイル検証パイプライン
  - `torch.load(..., weights_only=True)` でロードし、必須キー（`items`、`ref_code`、`ref_spk_embedding`）の存在を検証する
  - 50 MB のサイズ上限と SHA-256 ハッシュ計算を実装し、不正構造は `INVALID_PROFILE_FORMAT`、超過は `PAYLOAD_TOO_LARGE` を返す
  - 観測可能な完了条件: 単体テストで不正構造の `.pt` が拒否され、正常な `.pt` のサイズと SHA-256 が返却される
  - _Requirements: 2.2, 2.3, 2.4, 2.5, 8.3_
  - _Boundary: voices/validation_

- [x] 3.4 (P) Blob ライフサイクル管理ポリシー
  - `tmp/` を 1 時間で削除、`outputs/` を 7 日で削除、`profiles` の Soft Delete を 30 日有効化する Bicep ポリシーを定義する
  - 論理削除（`deleted_at`）から 30 日経過したプロファイル Blob を物理削除する夜間バッチ（Container Apps Job）を用意する
  - 観測可能な完了条件: dev 環境にデプロイした後、ストレージのライフサイクル設定とバッチジョブのスケジュールが Azure ポータル／CLI で確認できる
  - _Requirements: 4.3, 5.5, 10.1, 10.2, 10.3, 10.4_
  - _Boundary: infra/storage_

## 4. 推論ワーカー（GPU）

- [x] 4.1 Qwen3-TTS モデルラッパー
  - 参照 CLI から `tts.py` にロジックを移植し、`create_voice_clone_prompt()` と `generate_voice_clone()` を提供する
  - 参照音声を 16 kHz モノラルへ正規化する前処理を組み込み、非 Ampere GPU では `attn_implementation` で `flash-attn` を無効化する
  - 言語パラメータ（Auto / Japanese / English / Chinese / Korean）を受け取って推論に渡す
  - 観測可能な完了条件: ローカル GPU（または CPU フォールバック）で短い参照音声から WAV バイト列が生成できる
  - _Requirements: 1.7, 3.3, 3.8, 4.2_
  - _Boundary: inference/tts_

- [x] 4.2 Service Bus ワーカーループとジョブ状態管理
  - `tts-jobs` キューからメッセージを受信し、`create_profile` / `synthesize` / `clone` の種別ごとに `tts.py` を呼び出すディスパッチャを実装する
  - 受信時に DB の状態を `running` に、成功時に `succeeded`、例外時に `failed` に遷移させ、Backend API へステータスコールバックを送る
  - 推論タイムアウトを `INFERENCE_TIMEOUT` として伝播し、3 回の指数バックオフリトライを適用する
  - 観測可能な完了条件: モック Service Bus・モック DB を用いた統合テストで、エンキュー → 受信 → ステータス更新 → コールバックの一連が再現できる
  - _Requirements: 1.6, 3.7, 4.2, 6.7_
  - _Boundary: inference/worker_

- [x] 4.3 (P) 推論ワーカーの Blob 入出力アダプタ
  - `profiles` および `tmp` から入力 Blob を取得し、推論結果を `outputs/<user_id>/<job_id>.wav` にアップロードする
  - `try/finally` でローカル一時ファイルを必ず削除する
  - 観測可能な完了条件: モックワーカーで `.pt` と参照音声を取得して `outputs` に WAV を保存でき、ローカル一時ファイルが残らないことを確認できる
  - _Requirements: 1.1, 3.3, 4.2_
  - _Boundary: inference/storage_
  - _Depends: 3.1_

- [x] 4.4 (P) 推論ワーカーの FastAPI ヘルスチェック
  - `GET /health` でモデルロード状況・GPU 確保状況・キュー接続状況を返す
  - GPU 確保失敗時は Backend API が `503 GPU_UNAVAILABLE` を返せるよう、明示的な `gpu_available=false` を返却する
  - 観測可能な完了条件: モデル未ロード時／ロード済み時で `GET /health` の応答が区別され、Backend からの GPU 利用可否判定に使える
  - _Requirements: 1.6_
  - _Boundary: inference/main_

## 5. 音声プロファイル管理 API

- [x] 5.1 プロファイル作成（参照音声から）F-01
  - `POST /voices/profiles` で参照音声＋参照テキスト＋ `x_vector_only` を受領し、`tmp` に保存後 `create_profile` ジョブを起動する
  - `x_vector_only=false` かつ参照テキスト未指定の場合は `400 REF_TEXT_REQUIRED`、不正フォーマットは `INVALID_AUDIO_FORMAT`、20 MB 超過は `PAYLOAD_TOO_LARGE`、GPU 確保失敗は `503 GPU_UNAVAILABLE` を返す
  - ジョブ完了時に Voice Profile を `profiles/<user_id>/<profile_id>.pt` に保存し、メタデータ（ID、表示名、サイズ、`x_vector_only`、参照テキスト、作成日時）を DB に登録する
  - レスポンスは `201 Created` とプロファイルメタデータ JSON、60 分有効な SAS URL を返す
  - 観測可能な完了条件: 統合テストで参照音声を送信すると Job + VoiceProfile が作成され、レスポンスの SAS URL から `.pt` がダウンロードできる
  - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.8_
  - _Boundary: voices_
  - _Depends: 3.1, 3.2, 4.2_

- [x] 5.2 (P) プロファイルアップロード F-02
  - `POST /voices/profiles/upload` で `.pt` を受領し、`weights_only=True` ロード・必須キー検証・SHA-256 計算を行う
  - 50 MB 超過は `PAYLOAD_TOO_LARGE`、不正構造は `INVALID_PROFILE_FORMAT` を返す
  - 検証通過後 `profiles/<user_id>/<profile_id>.pt` に保存し、`source=uploaded`、SHA-256、サイズ、参照テキスト（任意）をメタデータとして DB 登録する
  - 観測可能な完了条件: 統合テストで正常な `.pt` が `201 Created` で保存され、不正キー・サイズ超過がそれぞれ規定エラーで拒否される
  - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5_
  - _Boundary: voices_
  - _Depends: 3.1, 3.3_

- [x] 5.3 (P) プロファイル一覧・詳細・SAS ダウンロード
  - `GET /voices/profiles` で認証ユーザーの所有プロファイル一覧（ID、表示名、サイズ、作成日時、`x_vector_only`、`source`）を返す
  - `GET /voices/profiles/{id}` で詳細を返し、所有権 NG は `403 FORBIDDEN`、未存在は `404 NOT_FOUND` を返す
  - `GET /voices/profiles/{id}/download` で 60 分有効な SAS URL を発行する
  - 観測可能な完了条件: 統合テストで他ユーザーのプロファイル取得が 403、不在 ID が 404、自分のものは詳細と SAS URL が返る
  - _Requirements: 5.1, 5.2, 5.3, 5.6, 5.7_
  - _Boundary: voices_
  - _Depends: 3.1_

- [x] 5.4 (P) プロファイル論理削除と物理削除バッチ
  - `DELETE /voices/profiles/{id}` で `deleted_at` を現在日時に更新し、`204 No Content` を返す
  - 他ユーザーのプロファイル削除は `403 FORBIDDEN`、不在は `404 NOT_FOUND` を返す
  - `deleted_at` から 30 日経過した Blob を物理削除する夜間バッチ（Container Apps Job）を実装する
  - 観測可能な完了条件: 削除後に `GET /voices/profiles` から消失し、夜間バッチがドライランで対象 Blob を列挙できる
  - _Requirements: 5.4, 5.5, 5.6, 5.7, 10.3, 10.4_
  - _Boundary: voices_
  - _Depends: 3.1, 3.4_

## 6. 合成 API

- [x] 6.1 登録プロファイルによる合成 F-03
  - `POST /voices/synthesize` でプロファイル ID・テキスト・言語・`async` フラグを受領する
  - `async=false` かつテキストが 200 文字以下の場合は同期実行し、`200 OK` と SAS URL を返す
  - それ以外は Job を `pending` で登録 → `tts-jobs` にエンキュー → `202 Accepted` とジョブ ID／ステータス URL／ストリーム URL を返す
  - 完了後は `outputs/<user_id>/<job_id>.wav` に保存し、状態を `succeeded` に更新、SAS URL（60 分）を発行する
  - 2,000 文字超は `400 TEXT_TOO_LONG`、所有権 NG は `403 FORBIDDEN`、不在は `404 NOT_FOUND`、推論タイムアウトは `504 INFERENCE_TIMEOUT` を返す
  - 観測可能な完了条件: 統合テストで同期 200 と非同期 202 の双方を再現でき、最終的に `outputs` に WAV が保存されダウンロードできる
  - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7, 3.8_
  - _Boundary: voices, jobs_
  - _Depends: 4.2, 5.1_

- [x] 6.2 (P) 参照音声からのワンショット合成 F-04
  - `POST /voices/clone` で参照音声＋テキスト＋（任意の）参照テキスト＋ `x_vector_only` を受領する
  - 参照音声を `tmp` に保存し、`clone` ジョブを起動して `202 Accepted` とジョブ ID を返す
  - `x_vector_only=false` かつ参照テキスト未指定は `400 REF_TEXT_REQUIRED`、不正フォーマットは `INVALID_AUDIO_FORMAT` を返す
  - 処理完了から 1 時間以内に `tmp` の参照音声を削除する
  - 観測可能な完了条件: 統合テストで Job が作成され、Worker 経由で `outputs` に WAV が保存され、`tmp` 内の参照音声が一定時間後に消える
  - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.5, 4.6_
  - _Boundary: voices, jobs_
  - _Depends: 3.2, 4.2_

## 7. ジョブ管理 API

- [x] 7.1 ジョブ一覧・詳細
  - `GET /jobs` で認証ユーザーが所有するジョブ一覧（ID、種別、状態、作成日時）を返す
  - `GET /jobs/{id}` で詳細（ID、種別、状態、進捗率、作成日時、開始日時、完了日時、結果、エラー）を返し、他人のジョブは `403`、未存在は `404` を返す
  - 観測可能な完了条件: 統合テストで自分のジョブのみが一覧に現れ、詳細取得で全フィールドが返る
  - _Requirements: 6.1, 6.2, 6.6_
  - _Boundary: jobs_

- [x] 7.2 (P) SSE ストリームエンドポイント
  - `GET /jobs/{id}/stream` で `text/event-stream` を開き、状態変化ごとに `status` イベント、完了時に `done`、失敗時に `error` イベントを送る
  - 状態変化検知のための DB ポーリングまたは内部 Pub/Sub を実装し、Worker からのコールバックでイベントを発火させる
  - 接続所有権チェック（他人の Job ストリームには接続不可）を行う
  - 観測可能な完了条件: 統合テストで 1 件のジョブの `pending → running → succeeded` がクライアントで順序通り受信できる
  - _Requirements: 6.3_
  - _Boundary: jobs_
  - _Depends: 4.2_

- [x] 7.3 (P) ジョブキャンセル
  - `POST /jobs/{id}/cancel` で `pending` または `running` ジョブを `cancelled` に更新し、`200 OK` を返す
  - 終了済みジョブは `409 JOB_ALREADY_FINISHED`、他人のジョブは `403 FORBIDDEN` を返す
  - Worker 側ではメッセージ受信時にジョブ状態を確認し、`cancelled` であれば処理をスキップする
  - 観測可能な完了条件: 統合テストで `pending → cancelled` が 200 で成立し、`succeeded → 409` が再現できる
  - _Requirements: 6.4, 6.5, 6.6, 6.7_
  - _Boundary: jobs_
  - _Depends: 4.2_

## 8. フロントエンド

- [x] 8.1 フロントエンド基盤・サインイン・i18n
  - React + TypeScript + Tailwind + shadcn/ui を初期化し、TanStack Query / Zustand / React Hook Form + Zod を組み込む
  - サインイン画面（SC-01）を実装し、Entra ID OIDC ログイン → コールバック → Access Token をメモリ保持、Refresh Token Cookie 連携を行う
  - i18next を導入して日本語をデフォルト、英語切替を提供する
  - OpenAPI スキーマから API クライアントを生成する仕組みを整備する
  - 観測可能な完了条件: ローカルでサインイン後にダッシュボードへ遷移でき、言語切替が UI 上で反映される
  - _Requirements: 7.1, 7.2, 7.5, 11.1, 11.8_

- [x] 8.2 (P) ダッシュボードとプロファイル一覧
  - SC-02 ダッシュボード（プロファイル数・最近のジョブ・統計）を実装する
  - SC-03 プロファイル一覧（検索・論理削除・SAS ダウンロード）を実装する
  - 1280 / 768 / 375 px の 3 ブレイクポイントでレスポンシブ動作するレイアウトを提供する
  - 観測可能な完了条件: モック API で一覧表示・検索・削除・SAS リンク取得が動作し、各ブレイクポイントで主要 UI が破綻しない
  - _Requirements: 5.1, 5.3, 5.4, 11.1, 11.7_
  - _Boundary: frontend/profiles_

- [x] 8.3 (P) プロファイル作成・アップロード画面
  - SC-04 プロファイル作成（ドラッグ＆ドロップ、波形プレビュー、再生、参照テキスト入力）を実装する
  - SC-05 `.pt` アップロード画面を実装する
  - 参照テキスト欄に文字数カウンター（500 文字、上限近接で警告）を表示する
  - 参照音声アップロード前に「本人または許諾済み音声のみ」の利用規約同意モーダルを表示し、同意取得後にアップロードを許可する
  - 観測可能な完了条件: ローカルで参照音声・参照テキスト・`.pt` 送信に成功し、API レスポンスから SAS URL とプロファイル ID が表示される
  - _Requirements: 1.1, 2.1, 8.6, 11.1, 11.2, 11.3_
  - _Boundary: frontend/profiles_

- [x] 8.4 (P) 合成・直接合成画面
  - SC-06 登録プロファイルでの合成画面と SC-07 ワンショット合成画面を実装する
  - 合成テキスト欄に文字数カウンター（2,000 文字、上限近接で警告）と言語セレクタを設置する
  - 合成完了後にインライン音声プレイヤーとダウンロードボタンを表示する
  - 観測可能な完了条件: モック API・モック SSE でジョブ作成 → 完了 → 音声再生・ダウンロードまでが UI で確認できる
  - _Requirements: 3.1, 4.1, 11.1, 11.3, 11.5_
  - _Boundary: frontend/synthesis_

- [x] 8.5 (P) ジョブ一覧・詳細・SSE 進捗・キャンセル
  - SC-08 ジョブ一覧・詳細画面を実装し、SSE 経由で `status` / `done` / `error` を受信する `useJobStream` フックを提供する
  - リアルタイム進捗バーとコールドスタート中の進捗表示を実装する
  - キャンセルボタンを実装し、確認ダイアログ後に `POST /jobs/{id}/cancel` を呼び出す
  - 観測可能な完了条件: モック SSE で進捗が更新され、キャンセル操作が API 呼び出しと UI 状態の両方に反映される
  - _Requirements: 6.1, 6.2, 6.3, 6.4, 9.5, 11.1, 11.4_
  - _Boundary: frontend/jobs_

- [x] 8.6 (P) 設定画面・アクセシビリティ・エラー表示
  - SC-09 設定画面（ユーザー情報・API トークン管理）を実装する
  - WCAG 2.1 AA を目標としたコントラスト比、キーボード操作、ARIA 属性、スクリーンリーダー対応を実装する
  - エラーをインライン表示とトースト通知の二段構成で表示する共通エラーハンドリングを実装する
  - 観測可能な完了条件: axe-core 検査で重大違反 0 件、Problem Details レスポンスがインライン＋トーストで適切に表示される
  - _Requirements: 11.1, 11.6, 11.9_
  - _Boundary: frontend/common_

## 9. インフラ・運用基盤

- [x] 9.1 Bicep による Azure リソース構築
  - `main.bicep` と modules（acr / aca / postgres / storage / servicebus / keyvault / frontdoor）を整備する
  - dev / stg / prod のパラメータファイルを分離し、TLS 1.2 終端と Azure Front Door + WAF（OWASP Top 10）を組み込む
  - 観測可能な完了条件: dev 環境で `az deployment` が成功し、Front Door / Container Apps 環境 / PostgreSQL / Storage / Service Bus / Key Vault がすべて作成される
  - _Requirements: 8.1_

- [x] 9.2 Container Apps スケーリングと Key Vault 連携
  - Backend API: HTTP スケーラー `min=1` / `max=10`、Frontend: `min=1` / `max=5` を設定する
  - Inference Worker: KEDA Service Bus キュー長スケーラー `min=0` / `max=N`（コスト上限から逆算）を設定する
  - Key Vault からのシークレット注入（`secrets` 経由の環境変数）を構成する
  - 観測可能な完了条件: メッセージ投入で Worker が 0 → 1 にスケールし、空転後に再度 0 までスケールダウンすることを確認できる
  - _Requirements: 9.5, 9.6, 9.7, 9.8_
  - _Depends: 9.1_

- [x] 9.3 (P) Azure Monitor アクセスログ集約と保管
  - Front Door / Backend / Inference のアクセスログを Log Analytics に集約し、保管期間を 90 日以上に設定する
  - `X-Request-Id` を Front Door から Worker まで貫通させ、ログクエリで横断検索できるようにする
  - 観測可能な完了条件: 1 件のリクエストが Front Door / Backend / Inference の 3 ログテーブルで同一 `request_id` で追跡できる
  - _Requirements: 8.5, 8.8_
  - _Boundary: infra/observability_
  - _Depends: 9.1_

- [x] 9.4 (P) CI/CD パイプライン
  - GitHub Actions に `test → build-push → deploy` の 3 段ジョブを定義する
  - test 段で `uv run ruff check`、`uv run mypy`、`uv run pytest --cov`、`npm test -- --run` を必須化する
  - build-push 段で Backend / Inference（GPU Dockerfile）/ Frontend のイメージをビルドし ACR に push する
  - deploy 段で Container Apps を更新し、Frontend を Static Web App または Container Apps にデプロイする
  - 観測可能な完了条件: PR で全テストがグリーンになり、main マージで dev 環境への自動デプロイが完了する
  - _Requirements: 8.1, 8.7_
  - _Boundary: infra/cicd_
  - _Depends: 9.1_

## 10. 性能・統合検証

- [x] 10.1 性能 SLO 検証
  - メタデータ系 GET の p95 ≤ 300 ms、同期合成（200 文字）p95 ≤ 8 秒（GPU ウォーム）、非同期合成（1,000 文字）p95 ≤ 25 秒、プロファイル作成 p95 ≤ 12 秒、コールドスタート ≤ 60 秒のロードテストを実施する
  - 結果から SLO 達成可否と改善箇所を特定するレポートを生成する
  - 観測可能な完了条件: ロードテストレポートで各 SLO の到達／未達が判定でき、未達項目に対する次アクションが明記される
  - _Requirements: 9.1, 9.2, 9.3, 9.4, 9.5_

- [x] 10.2 (P) スモークテストスイート
  - `GET /health`、DB マイグレーション適用、Blob コンテナ存在、Service Bus キュー存在、Inference Worker `GET /health` を確認する自動スモークスイートを実装する
  - dev / stg のデプロイ後に CI から自動実行できるようにする
  - 観測可能な完了条件: dev / stg デプロイ後にスモークスイートが全項目グリーンで終了する
  - _Requirements: 9.6, 9.8_
  - _Boundary: infra/cicd_

- [x] 10.3 (P) E2E 受け入れシナリオ
  - サインイン → プロファイル作成（参照音声）→ 合成 → ダウンロードのゴールデンパス
  - `.pt` アップロード → 合成 → SSE 進捗確認 → キャンセルのフロー
  - 利用規約同意モーダル表示・同意なしのアップロード拒否
  - 観測可能な完了条件: Playwright などで上記 3 シナリオが自動化され、CI 上で全パスする
  - _Requirements: 1.1, 2.1, 3.1, 4.1, 6.3, 6.4, 8.6, 11.4, 11.5_
  - _Boundary: e2e_

- [x] 10.4 (P) セキュリティ検証スイート
  - 拡張子・MIME・マジックバイト不一致、ファイルサイズ超過、`weights_only=True` 検証回避試行、外部 URL 取り込み（許可リスト外）の拒否を確認する
  - レート制限超過、JWT 期限切れ、所有権越境（他人のプロファイル／ジョブアクセス）の拒否を確認する
  - Front Door の TLS 1.2 終端と WAF ルールが有効であることを HTTP レイヤから確認する
  - 観測可能な完了条件: セキュリティスイートが各拒否ケースで期待ステータスとエラーコードを返し、TLS / WAF が有効であるレポートが出力される
  - _Requirements: 7.6, 7.7, 7.8, 8.1, 8.2, 8.3, 8.4_
  - _Boundary: security_
