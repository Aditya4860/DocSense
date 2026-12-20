"""Copy finished evaluation runs between databases through a JSON file.

The public demo cannot run evaluations, so its image imports a snapshot of measured runs and
the Evaluation page shows real results:

    uv run python -m eval.snapshot export data/eval_snapshot.json          # latest run per config
    uv run python -m eval.snapshot export data/eval_snapshot.json --runs <id> <id>
    uv run python -m eval.snapshot import data/eval_snapshot.json
"""

import argparse
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from sqlmodel import Session, col, select

from app.db import get_engine, init_db
from app.models import EvalResult, EvalRun
from eval.run import latest_runs_per_config


def run_entry(session: Session, run: EvalRun) -> dict[str, Any]:
    results = session.exec(
        select(EvalResult).where(EvalResult.run_id == run.id).order_by(col(EvalResult.id))
    ).all()
    entry = run.model_dump(mode="json")
    entry["results"] = [result.model_dump(mode="json", exclude={"id"}) for result in results]
    return entry


def export_runs(path: Path, run_ids: Sequence[str] = ()) -> int:
    """Write the given runs (default: the latest finished run of each config); return the count."""
    ids = list(run_ids) or [run.id for run in latest_runs_per_config()]
    with Session(get_engine()) as session:
        runs = session.exec(select(EvalRun).where(col(EvalRun.id).in_(ids))).all()
        missing = set(ids) - {run.id for run in runs}
        if missing:
            raise SystemExit(f"No such runs: {', '.join(sorted(missing))}")
        entries = [run_entry(session, run) for run in sorted(runs, key=lambda r: r.created_at)]
    path.write_text(json.dumps({"runs": entries}, indent=1) + "\n", encoding="utf-8")
    return len(entries)


def import_runs(path: Path) -> int:
    """Add the snapshot's runs that the database does not have yet; return how many were added."""
    init_db()
    entries = json.loads(path.read_text(encoding="utf-8"))["runs"]
    added = 0
    with Session(get_engine()) as session:
        for entry in entries:
            if session.get(EvalRun, entry["id"]):
                continue
            results = entry.pop("results")
            session.add(EvalRun.model_validate(entry))
            session.add_all(EvalResult.model_validate(result) for result in results)
            added += 1
        session.commit()
    return added


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    exporter = commands.add_parser("export", help="write runs to a JSON file")
    exporter.add_argument("path", type=Path)
    exporter.add_argument("--runs", nargs="*", default=[], help="run ids (default: latest)")
    importer = commands.add_parser("import", help="add a JSON file's runs to the database")
    importer.add_argument("path", type=Path)
    args = parser.parse_args()
    if args.command == "export":
        print(f"Exported {export_runs(args.path, args.runs)} runs to {args.path}")
    else:
        print(f"Imported {import_runs(args.path)} new runs from {args.path}")


if __name__ == "__main__":
    main()
