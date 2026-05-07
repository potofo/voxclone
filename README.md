# qwen3-tts-service

Web-based voice cloning service powered by Alibaba's **Qwen3-TTS-12Hz-0.6B-Base**
model. The reference CLI (`voice_cli.py`)'s three operations — `save` /
`generate` / `clone` — are exposed as REST APIs and run on Azure Container
Apps (CPU + Serverless GPU) with pay-per-inference pricing.

> Japanese version: [README.ja-JP.md](README.ja-JP.md)

## Repository layout

```
voxclone/
├── backend/      # Django + DRF/Ninja REST API (managed by uv)
├── inference/    # FastAPI + PyTorch GPU inference worker (managed by uv)
├── frontend/     # React + TypeScript SPA (managed by npm)
├── infra/        # Bicep IaC (Azure Container Apps / Storage / Service Bus, ...)
└── .kiro/        # Kiro spec (requirements / design / tasks / steering)
```

## Required tooling

| Tool | Recommended version | Purpose |
| --- | --- | --- |
| Python | 3.12 | backend / inference |
| `uv` | 0.11 or newer | Python package & virtualenv management |
| Node.js | 20 or newer (verified on 24) | frontend |
| npm | 10 or newer | frontend |
| Docker / Compose | 24 or newer | Local dev (Azurite / Service Bus / PostgreSQL) |
| Azure CLI | 2.60 or newer | Deployment & role management |
| Bicep CLI | 0.27 or newer | IaC build |

## Local setup

```bash
# 1) Create a local .env at the repository root.
cp .env.sample .env

# 2) Resolve dependencies for each workspace.
cd backend && uv sync --frozen && cd ..
cd inference && uv sync --frozen && cd ..   # run on a GPU host where possible
cd frontend && npm install && cd ..

# 3) Start the local external services stack.
docker compose -f docker-compose.dev.yml up -d
```

## Secret-handling policy

| Environment | Source |
| --- | --- |
| Local | A `.env` file at the repository root (copy of `.env.sample`). Not tracked in Git. |
| dev / stg / prod | Azure Key Vault → Container Apps `secrets` → environment variables.<br>Application code reads `os.environ` only and never calls the Key Vault client directly. |

Secret principles:

- **No plaintext in commits**: secret values live only in `.env`. `.env.sample` ships
  with key names and inline help, never values.
- **Key Vault references via Bicep**: `secretRef` maps Key Vault entries onto
  Container Apps `secrets`.
- **Access control**: Key Vault uses Managed-Identity-based RBAC. The
  user-assigned Managed Identity attached to each Container App is granted
  the `Key Vault Secrets User` role.

## Development workflow & quality gates

| Check | Command |
| --- | --- |
| Python lint (backend) | `cd backend && uv run ruff check .` |
| Python lint (inference) | `cd inference && uv run ruff check .` |
| Python type-check | `cd <ws> && uv run mypy .` |
| Python tests | `cd <ws> && uv run pytest` |
| TS / TSX lint | `cd frontend && npm run lint` |
| TS formatter | `cd frontend && npm run format` |
| TS tests | `cd frontend && npm test -- --run` |

All gates also run in CI (GitHub Actions); pull requests cannot merge until
the pipeline is green.

## Specification (Kiro)

- Requirements: [.kiro/specs/qwen3-tts-service/requirements.md](.kiro/specs/qwen3-tts-service/requirements.md)
- Design: [.kiro/specs/qwen3-tts-service/design.md](.kiro/specs/qwen3-tts-service/design.md)
- Tasks: [.kiro/specs/qwen3-tts-service/tasks.md](.kiro/specs/qwen3-tts-service/tasks.md)
- Steering: [.kiro/steering/](.kiro/steering/)

## License

This project is licensed under the **MIT License** — see the [LICENSE.txt](LICENSE.txt)
file for the full text. Copyright (c) 2026 potofo.

### Terms of use for reference audio

Reference audio you upload must be your own voice or audio you have explicit
permission to use. The full terms-of-use modal in the frontend (Requirement
8.6) blocks uploads until consent is recorded.
