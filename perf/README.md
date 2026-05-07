# Performance / SLO verification (Task 10.1)

Locust-based load test that exercises the 5 SLO targets declared in
design.md / requirements.md:

| SLO | Target | Endpoint |
| --- | --- | --- |
| Metadata GET p95 | ≤ 300 ms | `GET /voices/profiles`, `GET /jobs` |
| Sync synth ≤ 200 chars | ≤ 8 s | `POST /voices/synthesize` |
| Async synth 1,000 chars | ≤ 25 s | `POST /voices/synthesize` (async) |
| Profile create | ≤ 12 s | `POST /voices/profiles` |
| Cold start | ≤ 60 s | First request after `min=0` Worker idle |

## Run locally / against staging

```bash
export PERF_ACCESS_TOKEN="<JWT>"
export PERF_PROFILE_ID="vp_..."

locust -f perf/locustfile.py \
    --host=https://api.qwen3-tts.example.com \
    --headless \
    --users 20 \
    --spawn-rate 2 \
    --run-time 5m \
    --csv perf/reports/run-$(date +%Y%m%d-%H%M)
```

## Build the SLO report

```bash
python perf/report.py perf/reports/run-20260508-1200_stats.csv
```

Exits non-zero when any p95 budget is violated, so the result can gate CI.
