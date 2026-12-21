"""CI quality gate: retrieval-only hit rates on a fixed subset must stay near the baseline.

    uv run python -m eval.gate            # exit 1 if a hit rate fell more than the tolerance
    uv run python -m eval.gate --update   # record the current hit rates as the baseline

Both wordings are gated: the documents' own terms, and the everyday rewordings.

No LLM is called, so the gate costs nothing to run.
"""

import argparse
import asyncio
import logging

from pydantic import BaseModel, Field

from app.models import EvalRunStatus
from app.vector_store import close_qdrant
from eval.config import EVAL_DIR
from eval.run import delete_run, run_config

BASELINE_PATH = EVAL_DIR / "baseline.json"
GATED = ("hit_rate", "hit_rate_everyday")
Measured = dict[str, float | None]


class Baseline(BaseModel):
    config: str
    questions: int = Field(gt=0)
    hit_rate: float = Field(ge=0, le=1)
    hit_rate_everyday: float | None = Field(default=None, ge=0, le=1)
    tolerance: float = Field(default=0.03, ge=0)

    def expected(self) -> dict[str, float]:
        values = {key: getattr(self, key) for key in GATED}
        return {key: value for key, value in values.items() if value is not None}


def gate_passes(baseline: Baseline, measured: Measured) -> bool:
    """Compared in whole basis points, so float noise can't fail an equal score."""
    return all(
        (value := measured.get(key)) is not None
        and round(value * 10_000) >= round((expected - baseline.tolerance) * 10_000)
        for key, expected in baseline.expected().items()
    )


def report(baseline: Baseline, measured: Measured) -> str:
    parts = []
    for key, expected in baseline.expected().items():
        value = measured.get(key)
        shown = "not measured" if value is None else f"{value:.1%}"
        floor = expected - baseline.tolerance
        parts.append(f"{key} {shown} (baseline {expected:.1%}, floor {floor:.1%})")
    return "; ".join(parts)


def measure(baseline: Baseline) -> Measured:
    """A check, not an experiment: the run is deleted so it never shows on the dashboard."""
    try:
        run = asyncio.run(run_config(baseline.config, baseline.questions, retrieval_only=True))
        delete_run(run.id)
    finally:
        close_qdrant()
    measured = {key: run.metrics.get(key) for key in GATED}
    if run.status != EvalRunStatus.DONE or measured["hit_rate"] is None:
        raise SystemExit(f"Gate run failed: {run.error or 'no hit rate measured'}")
    return measured


def main() -> None:
    parser = argparse.ArgumentParser(description="Fail if retrieval quality regressed.")
    parser.add_argument("--update", action="store_true", help="save the measured hit rate")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    baseline = Baseline.model_validate_json(BASELINE_PATH.read_text(encoding="utf-8"))
    measured = measure(baseline)
    if args.update:
        values = {key: round(value, 4) for key, value in measured.items() if value is not None}
        updated = baseline.model_copy(update=values)
        BASELINE_PATH.write_text(updated.model_dump_json(indent=2) + "\n", encoding="utf-8")
        print(f"Baseline set: {report(updated, measured)}")
        return
    print(report(baseline, measured))
    if not gate_passes(baseline, measured):
        raise SystemExit("Retrieval quality regressed below the baseline.")


if __name__ == "__main__":
    main()
