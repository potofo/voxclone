# Inference Worker (FastAPI + PyTorch)

Qwen3-TTS-12Hz-0.6B-Base モデルによる GPU 推論ワーカー。
Azure Service Bus 経由でジョブメッセージを受信し、`tts.py` で推論を実行する。

## セットアップ

GPU マシン（Ampere 以降、CUDA 12.x）推奨。

```bash
uv sync
uv run uvicorn app.main:app --host 0.0.0.0 --port 8080 --reload
```

非 Ampere GPU では `flash-attn` を無効化する（`attn_implementation` で制御）。

## モジュール

- `app/main.py` — FastAPI エントリーポイント、ヘルスチェック
- `app/tts.py` — Qwen3-TTS モデルラッパー（CLI から移植）
- `app/worker.py` — Service Bus メッセージ処理ループ
- `app/storage.py` — Blob Storage クライアント
- `app/schemas.py` — Pydantic スキーマ

## 重要な制約

- `.pt` ファイルロードは必ず `torch.load(..., weights_only=True)` を使用
- 一時ファイルは `try/finally` でクリーンアップ
