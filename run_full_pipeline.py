# -*- coding: utf-8 -*-

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from pathlib import Path

from build_dim_mapping import build_dim_mapping
from build_iteration_priority import build_iteration_priority
from build_positive_insights import build_positive_insights
from build_positive_views import build_positive_views
from build_reason_views import rebuild_reason_views
from generate_charts import generate_all_charts
from reason_mapping_seed import export_reason_mapping_seed


PROJECT_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = PROJECT_DIR / "outputs"
DEFAULT_SUMMARY_JSON = OUTPUT_DIR / "full_pipeline_summary.json"

DEFAULT_REQUIRED_INPUTS = [
    OUTPUT_DIR / "reviews_sentiment.csv",
    OUTPUT_DIR / "reviews_negative_diagnosis.csv",
    PROJECT_DIR / "reason_mapping_manual_overrides.csv",
]

DEFAULT_STAGE_NAMES = [
    "validate_inputs",
    "reason_mapping_seed",
    "dim_reason_mapping",
    "negative_reason_views",
    "positive_insights",
    "positive_views",
    "iteration_priority",
    "charts",
]


@dataclass(frozen=True)
class PipelineStage:
    name: str
    runner: object


def write_summary_json(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def validate_required_inputs(paths=DEFAULT_REQUIRED_INPUTS):
    files = []
    missing = []
    for path in paths:
        path = Path(path)
        if not path.exists():
            missing.append(str(path))
            continue
        files.append(
            {
                "path": str(path),
                "bytes": path.stat().st_size,
            }
        )

    if missing:
        raise FileNotFoundError("Missing required pipeline input files: %s" % ", ".join(missing))

    return {
        "validated_files": len(files),
        "files": files,
    }


def build_default_stages():
    return [
        PipelineStage("validate_inputs", validate_required_inputs),
        PipelineStage("reason_mapping_seed", export_reason_mapping_seed),
        PipelineStage("dim_reason_mapping", build_dim_mapping),
        PipelineStage("negative_reason_views", rebuild_reason_views),
        PipelineStage("positive_insights", build_positive_insights),
        PipelineStage("positive_views", build_positive_views),
        PipelineStage("iteration_priority", build_iteration_priority),
        PipelineStage("charts", generate_all_charts),
    ]


def run_pipeline(stages=None, summary_json=DEFAULT_SUMMARY_JSON):
    stages = list(stages or build_default_stages())
    started_at = time.strftime("%Y-%m-%d %H:%M:%S")
    pipeline_start = time.perf_counter()
    stage_summaries = []

    summary = {
        "status": "running",
        "started_at": started_at,
        "stages": stage_summaries,
    }

    try:
        for stage in stages:
            stage_start = time.perf_counter()
            result = stage.runner()
            elapsed_seconds = round(time.perf_counter() - stage_start, 3)
            stage_summaries.append(
                {
                    "name": stage.name,
                    "status": "completed",
                    "elapsed_seconds": elapsed_seconds,
                    "result": result or {},
                }
            )

        summary.update(
            {
                "status": "completed",
                "finished_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                "elapsed_seconds": round(time.perf_counter() - pipeline_start, 3),
            }
        )
        write_summary_json(summary_json, summary)
        return summary
    except Exception as exc:
        failed_stage = stage.name if "stage" in locals() else ""
        summary.update(
            {
                "status": "failed",
                "failed_stage": failed_stage,
                "error": "%s: %s" % (exc.__class__.__name__, exc),
                "finished_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                "elapsed_seconds": round(time.perf_counter() - pipeline_start, 3),
            }
        )
        write_summary_json(summary_json, summary)
        raise


def main():
    summary = run_pipeline()
    print("Pipeline status:", summary["status"])
    print("Stages:", len(summary["stages"]))
    for stage in summary["stages"]:
        print(
            "%s: %s (%.3fs)"
            % (stage["name"], stage["status"], stage["elapsed_seconds"])
        )
    print("Summary file:", DEFAULT_SUMMARY_JSON)


if __name__ == "__main__":
    main()
