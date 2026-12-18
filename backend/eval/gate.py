"""CI quality gate: retrieval-only hit rate on a fixed subset must stay near the baseline.

    uv run python -m eval.gate            # exit 1 if hit rate fell more than the tolerance
    uv run python -m eval.gate --update   # record the current hit rate as the baseline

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


class Baseline(BaseModel):
    config: str
    questions: int = Field(gt=0)
    hit_rate: float = Field(ge=0, le=1)
    tolerance: float = Field(default=0.03, ge=0)


def gate_passes(baseline: Baseline, hit_rate: float) -> bool:
    """Compared in whole basis points, so float noise can't fail an equal score."""
    return round(hit_rate * 10_000) >= round((baseline.hit_rate - baseline.tolerance) * 10_000)


def measure(baseline: Baseline) -> float:
    """A check, not an experiment: the run is deleted so it never shows on the dashboard."""
    try:
        run = asyncio.run(run_config(baseline.config, baseline.questions, retrieval_only=True))
        delete_run(run.id)
    finally:
        close_qdrant()
    hit_rate = run.metrics.get("hit_rate")
    if run.status != EvalRunStatus.DONE or hit_rate is None:
        raise SystemExit(f"Gate run failed: {run.error or 'no hit rate measured'}")
    return hit_rate


def main() -> None:
    parser = argparse.ArgumentParser(description="Fail if retrieval quality regressed.")
    parser.add_argument("--update", action="store_true", help="save the measured hit rate")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    baseline = Baseline.model_validate_json(BASELINE_PATH.read_text(encoding="utf-8"))
    hit_rate = measure(baseline)
    if args.update:
        updated = baseline.model_copy(update={"hit_rate": round(hit_rate, 4)})
        BASELINE_PATH.write_text(updated.model_dump_json(indent=2) + "\n", encoding="utf-8")
        print(f"Baseline hit rate set to {hit_rate:.1%}")
        return
    floor = baseline.hit_rate - baseline.tolerance
    print(f"Hit rate {hit_rate:.1%} (baseline {baseline.hit_rate:.1%}, floor {floor:.1%})")
    if not gate_passes(baseline, hit_rate):
        raise SystemExit("Retrieval quality regressed below the baseline.")


if __name__ == "__main__":
    main()
