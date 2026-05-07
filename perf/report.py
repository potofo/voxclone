"""Generate a Markdown SLO report from Locust ``--csv`` output (Requirement 9.x).

Usage::

    python perf/report.py perf/reports/run-20260508-1200_stats.csv

The script reads ``*_stats.csv`` produced by Locust and compares the p95
column for each named endpoint to the SLO targets declared in design.md.
Exit code is non-zero when any SLO is violated, so CI can fail the run.
"""
from __future__ import annotations

import csv
import sys
from dataclasses import dataclass
from pathlib import Path

# Locust column for the 95th-percentile response time (milliseconds).
P95_COLUMN = "95%"


@dataclass(frozen=True)
class SloTarget:
    name: str
    locust_label: str
    p95_max_ms: float


SLO_TARGETS: tuple[SloTarget, ...] = (
    SloTarget("Metadata GET", "GET /voices/profiles", 300.0),
    SloTarget("Metadata GET (jobs)", "GET /jobs", 300.0),
    SloTarget("Sync synth ≤200ch", "POST /voices/synthesize (sync ≤200ch)", 8_000.0),
    SloTarget(
        "Async synth 1000ch", "POST /voices/synthesize (async 1000ch)", 25_000.0
    ),
)


@dataclass(frozen=True)
class SloRow:
    target: SloTarget
    p95_ms: float | None

    @property
    def status(self) -> str:
        if self.p95_ms is None:
            return "MISSING"
        return "PASS" if self.p95_ms <= self.target.p95_max_ms else "FAIL"


def parse(csv_path: Path) -> list[SloRow]:
    measurements: dict[str, float] = {}
    with csv_path.open(encoding="utf-8") as fp:
        reader = csv.DictReader(fp)
        for row in reader:
            name = row.get("Name", "").strip()
            if not name or name == "Aggregated":
                continue
            try:
                measurements[name] = float(row[P95_COLUMN])
            except (KeyError, ValueError):
                continue

    return [SloRow(t, measurements.get(t.locust_label)) for t in SLO_TARGETS]


def render(rows: list[SloRow]) -> str:
    lines = [
        "| SLO | Endpoint | p95 budget | observed p95 | result |",
        "| --- | --- | ---: | ---: | --- |",
    ]
    for row in rows:
        observed = (
            f"{row.p95_ms:,.0f} ms" if row.p95_ms is not None else "n/a"
        )
        lines.append(
            f"| {row.target.name} | `{row.target.locust_label}` | "
            f"{row.target.p95_max_ms:,.0f} ms | {observed} | {row.status} |"
        )
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: python perf/report.py <stats.csv>", file=sys.stderr)
        return 2
    csv_path = Path(argv[1])
    if not csv_path.exists():
        print(f"file not found: {csv_path}", file=sys.stderr)
        return 2
    rows = parse(csv_path)
    print(render(rows))
    return 0 if all(row.status == "PASS" for row in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
