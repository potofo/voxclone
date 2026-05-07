# End-to-end tests (Task 10.3)

Playwright suite that exercises the three acceptance scenarios from
requirements.md / tasks.md against the live frontend.

| Scenario | File | Requirements |
| --- | --- | --- |
| Sign-in → profile create → synthesize → download | `tests/golden-path.spec.ts` | 1.1, 3.1, 11.5 |
| `.pt` upload → synthesize → SSE progress → cancel | `tests/upload-and-cancel.spec.ts` | 2.1, 6.3, 6.4 |
| Terms-of-use modal blocks audio submission | `tests/terms-modal.spec.ts` | 8.6 |

## Run

```bash
cd e2e
npm install
npx playwright install chromium

# Against the local Vite dev server with mocked API:
E2E_BASE_URL=http://localhost:5173 npm test

# Against a deployed environment with real backend:
E2E_BASE_URL=https://app.qwen3-tts.example.com \
E2E_USE_MOCK=false \
PLAYWRIGHT_TEST_TENANT_USER=ci@example.com \
npm test
```

## Devices

- Chromium 1280×720 (desktop)
- 768×1024 (tablet)
- iPhone 12 (mobile)

The three projects exercise the responsive breakpoints declared in
Requirement 11.7 (1280 / 768 / 375).
