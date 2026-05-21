# -*- coding: utf-8 -*-

from __future__ import annotations

import argparse
import csv
import json
import random
from pathlib import Path


PROJECT_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = PROJECT_DIR / "outputs"

DEFAULT_SENTIMENT_CSV = OUTPUT_DIR / "reviews_sentiment.csv"
DEFAULT_NEGATIVE_DIAGNOSIS_CSV = OUTPUT_DIR / "reviews_negative_diagnosis.csv"
DEFAULT_DIM_REASON_MAPPING_CSV = OUTPUT_DIR / "dim_reason_mapping.csv"
DEFAULT_SAMPLE_CSV = OUTPUT_DIR / "quality_review_sample.csv"
DEFAULT_EVALUATION_CSV = OUTPUT_DIR / "quality_review_evaluation.csv"
DEFAULT_EVALUATION_JSON = OUTPUT_DIR / "quality_review_evaluation_summary.json"
DEFAULT_POSITIVE_SAMPLE_SIZE = 25
DEFAULT_NEGATIVE_SAMPLE_SIZE = 25
DEFAULT_RANDOM_SEED = 20260515

SAMPLE_COLUMNS = [
    "sample_id",
    "sample_group",
    "sentiment_uid",
    "commentId",
    "review_type",
    "review_time",
    "content",
    "predicted_sentiment_label",
    "predicted_sentiment_dimension",
    "predicted_sentiment_reason",
    "predicted_negative_intensity_score",
    "predicted_negative_intensity_level",
    "predicted_negative_intensity_reason",
    "predicted_ux_primary_label",
    "predicted_ux_secondary_label",
    "predicted_ux_label_reason",
    "predicted_standardized_reason",
    "manual_sentiment_label",
    "manual_negative_intensity_score",
    "manual_ux_primary_label",
    "manual_ux_secondary_label",
    "manual_standardized_reason",
    "manual_review_note",
]

MATCH_COLUMNS = [
    "review_status",
    "sentiment_label_match",
    "negative_intensity_score_match",
    "ux_primary_label_match",
    "ux_secondary_label_match",
    "standardized_reason_match",
]

EVALUATION_COLUMNS = SAMPLE_COLUMNS + MATCH_COLUMNS

METRIC_SPECS = [
    ("sentiment_label", "predicted_sentiment_label", "manual_sentiment_label"),
    ("negative_intensity_score", "predicted_negative_intensity_score", "manual_negative_intensity_score"),
    ("ux_primary_label", "predicted_ux_primary_label", "manual_ux_primary_label"),
    ("ux_secondary_label", "predicted_ux_secondary_label", "manual_ux_secondary_label"),
    ("standardized_reason", "predicted_standardized_reason", "manual_standardized_reason"),
]


def normalize_cell(value):
    if value is None:
        return ""
    return str(value).strip()


def read_csv_rows(path):
    path = Path(path)
    with path.open("r", newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def write_csv_rows(path, rows, fieldnames):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({field: normalize_cell(row.get(field)) for field in fieldnames})


def write_summary_json(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def load_standard_reason_mapping(rows):
    mapping = {}
    for row in rows:
        secondary_label = normalize_cell(row.get("ux_secondary_label"))
        raw_reason = normalize_cell(row.get("raw_reason"))
        standardized_reason = normalize_cell(row.get("standardized_reason"))
        if not secondary_label or not raw_reason or not standardized_reason:
            continue
        mapping[(secondary_label, raw_reason)] = standardized_reason
    return mapping


def review_time(row):
    return normalize_cell(row.get("creationTime")) or normalize_cell(row.get("source_creationTime"))


def select_random_rows(rows, sample_size, rng):
    sample_size = min(max(int(sample_size), 0), len(rows))
    if sample_size == 0:
        return []
    return rng.sample(rows, sample_size)


def build_sample_row(row, sample_id, sample_group, reason_mapping):
    ux_secondary_label = normalize_cell(row.get("ux_secondary_label"))
    ux_label_reason = normalize_cell(row.get("ux_label_reason"))
    standardized_reason = reason_mapping.get((ux_secondary_label, ux_label_reason), "")

    return {
        "sample_id": sample_id,
        "sample_group": sample_group,
        "sentiment_uid": normalize_cell(row.get("sentiment_uid")),
        "commentId": normalize_cell(row.get("commentId")),
        "review_type": normalize_cell(row.get("review_type")),
        "review_time": review_time(row),
        "content": normalize_cell(row.get("content")),
        "predicted_sentiment_label": normalize_cell(row.get("sentiment_label")),
        "predicted_sentiment_dimension": normalize_cell(row.get("sentiment_dimension")),
        "predicted_sentiment_reason": normalize_cell(row.get("sentiment_reason")),
        "predicted_negative_intensity_score": normalize_cell(row.get("negative_intensity_score")),
        "predicted_negative_intensity_level": normalize_cell(row.get("negative_intensity_level")),
        "predicted_negative_intensity_reason": normalize_cell(row.get("negative_intensity_reason")),
        "predicted_ux_primary_label": normalize_cell(row.get("ux_primary_label")),
        "predicted_ux_secondary_label": ux_secondary_label,
        "predicted_ux_label_reason": ux_label_reason,
        "predicted_standardized_reason": standardized_reason,
        "manual_sentiment_label": "",
        "manual_negative_intensity_score": "",
        "manual_ux_primary_label": "",
        "manual_ux_secondary_label": "",
        "manual_standardized_reason": "",
        "manual_review_note": "",
    }


def build_quality_sample_rows(
    sentiment_rows,
    negative_rows,
    reason_mapping,
    positive_sample_size=DEFAULT_POSITIVE_SAMPLE_SIZE,
    negative_sample_size=DEFAULT_NEGATIVE_SAMPLE_SIZE,
    random_seed=DEFAULT_RANDOM_SEED,
):
    rng = random.Random(random_seed)
    positive_rows = [row for row in sentiment_rows if normalize_cell(row.get("sentiment_label")) == "1"]
    negative_rows = [row for row in negative_rows if normalize_cell(row.get("sentiment_label")) == "0"]

    selected_positive = select_random_rows(positive_rows, positive_sample_size, rng)
    selected_negative = select_random_rows(negative_rows, negative_sample_size, rng)

    sample_rows = []
    for row in selected_positive:
        sample_rows.append(
            build_sample_row(row, "QS%04d" % (len(sample_rows) + 1), "positive", reason_mapping)
        )
    for row in selected_negative:
        sample_rows.append(
            build_sample_row(row, "QS%04d" % (len(sample_rows) + 1), "negative", reason_mapping)
        )
    return sample_rows


def compare_prediction(row, predicted_field, manual_field):
    manual_value = normalize_cell(row.get(manual_field))
    if not manual_value:
        return ""
    predicted_value = normalize_cell(row.get(predicted_field))
    return "1" if predicted_value == manual_value else "0"


def evaluate_review_rows(rows):
    evaluated_rows = []
    metric_totals = {
        metric_name: {"reviewed": 0, "correct": 0, "accuracy": None}
        for metric_name, _predicted, _manual in METRIC_SPECS
    }
    reviewed_rows = 0

    for row in rows:
        output = dict(row)
        is_reviewed = bool(normalize_cell(row.get("manual_sentiment_label")))
        output["review_status"] = "reviewed" if is_reviewed else "pending"
        if is_reviewed:
            reviewed_rows += 1

        for metric_name, predicted_field, manual_field in METRIC_SPECS:
            match_field = "%s_match" % metric_name
            match_value = compare_prediction(row, predicted_field, manual_field)
            output[match_field] = match_value
            if match_value:
                metric_totals[metric_name]["reviewed"] += 1
                if match_value == "1":
                    metric_totals[metric_name]["correct"] += 1

        evaluated_rows.append(output)

    for metric in metric_totals.values():
        reviewed = metric["reviewed"]
        metric["accuracy"] = round(metric["correct"] / reviewed, 4) if reviewed else None

    summary = {
        "total_rows": len(rows),
        "reviewed_rows": reviewed_rows,
        "pending_rows": len(rows) - reviewed_rows,
        "metrics": metric_totals,
    }
    return evaluated_rows, summary


def generate_quality_sample(
    sentiment_csv=DEFAULT_SENTIMENT_CSV,
    negative_diagnosis_csv=DEFAULT_NEGATIVE_DIAGNOSIS_CSV,
    dim_reason_mapping_csv=DEFAULT_DIM_REASON_MAPPING_CSV,
    output_csv=DEFAULT_SAMPLE_CSV,
    positive_sample_size=DEFAULT_POSITIVE_SAMPLE_SIZE,
    negative_sample_size=DEFAULT_NEGATIVE_SAMPLE_SIZE,
    random_seed=DEFAULT_RANDOM_SEED,
):
    sentiment_rows = read_csv_rows(sentiment_csv)
    negative_rows = read_csv_rows(negative_diagnosis_csv)
    reason_mapping = load_standard_reason_mapping(read_csv_rows(dim_reason_mapping_csv))
    sample_rows = build_quality_sample_rows(
        sentiment_rows,
        negative_rows,
        reason_mapping,
        positive_sample_size=positive_sample_size,
        negative_sample_size=negative_sample_size,
        random_seed=random_seed,
    )
    write_csv_rows(output_csv, sample_rows, SAMPLE_COLUMNS)
    return {
        "output_csv": str(Path(output_csv)),
        "sample_rows": len(sample_rows),
        "positive_sample_size": sum(1 for row in sample_rows if row["sample_group"] == "positive"),
        "negative_sample_size": sum(1 for row in sample_rows if row["sample_group"] == "negative"),
        "random_seed": random_seed,
    }


def evaluate_quality_sample(
    sample_csv=DEFAULT_SAMPLE_CSV,
    evaluation_csv=DEFAULT_EVALUATION_CSV,
    summary_json=DEFAULT_EVALUATION_JSON,
):
    rows = read_csv_rows(sample_csv)
    evaluated_rows, summary = evaluate_review_rows(rows)
    write_csv_rows(evaluation_csv, evaluated_rows, EVALUATION_COLUMNS)
    summary["sample_csv"] = str(Path(sample_csv))
    summary["evaluation_csv"] = str(Path(evaluation_csv))
    write_summary_json(summary_json, summary)
    return summary


def build_arg_parser():
    parser = argparse.ArgumentParser(description="Generate or evaluate manual quality review samples.")
    parser.add_argument("--mode", choices=["sample", "evaluate"], default="sample")
    parser.add_argument("--positive-size", type=int, default=DEFAULT_POSITIVE_SAMPLE_SIZE)
    parser.add_argument("--negative-size", type=int, default=DEFAULT_NEGATIVE_SAMPLE_SIZE)
    parser.add_argument("--seed", type=int, default=DEFAULT_RANDOM_SEED)
    parser.add_argument("--sample-csv", default=str(DEFAULT_SAMPLE_CSV))
    parser.add_argument("--evaluation-csv", default=str(DEFAULT_EVALUATION_CSV))
    parser.add_argument("--summary-json", default=str(DEFAULT_EVALUATION_JSON))
    return parser


def main():
    args = build_arg_parser().parse_args()
    if args.mode == "sample":
        summary = generate_quality_sample(
            output_csv=args.sample_csv,
            positive_sample_size=args.positive_size,
            negative_sample_size=args.negative_size,
            random_seed=args.seed,
        )
        print("Quality sample file:", summary["output_csv"])
        print("Sample rows:", summary["sample_rows"])
        print("Positive sample rows:", summary["positive_sample_size"])
        print("Negative sample rows:", summary["negative_sample_size"])
        print("Random seed:", summary["random_seed"])
    else:
        summary = evaluate_quality_sample(
            sample_csv=args.sample_csv,
            evaluation_csv=args.evaluation_csv,
            summary_json=args.summary_json,
        )
        print("Reviewed rows:", summary["reviewed_rows"])
        print("Pending rows:", summary["pending_rows"])
        for metric_name, metric in summary["metrics"].items():
            print(
                "%s accuracy: %s (%s/%s)"
                % (metric_name, metric["accuracy"], metric["correct"], metric["reviewed"])
            )


if __name__ == "__main__":
    main()
