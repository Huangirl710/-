# -*- coding: utf-8 -*-

from __future__ import annotations

import argparse
import csv
import json
import math
import random
import re
import textwrap
import time
import warnings
from collections import defaultdict
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
from matplotlib import font_manager

try:
    from wordcloud import WordCloud
except ImportError:  # pragma: no cover - fallback is covered by integration behavior.
    WordCloud = None


PROJECT_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = PROJECT_DIR / "outputs"
DEFAULT_NEGATIVE_PRIORITY_CSV = OUTPUT_DIR / "problem_priority_ranking.csv"
DEFAULT_NEGATIVE_MONTHLY_CSV = OUTPUT_DIR / "problem_priority_monthly.csv"
DEFAULT_ITERATION_PRIORITY_CSV = OUTPUT_DIR / "product_iteration_priority.csv"
DEFAULT_POSITIVE_SUMMARY_CSV = OUTPUT_DIR / "positive_selling_point_summary.csv"
DEFAULT_POSITIVE_MONTHLY_CSV = OUTPUT_DIR / "positive_phrase_monthly.csv"
DEFAULT_POSITIVE_INSIGHTS_CSV = OUTPUT_DIR / "reviews_positive_insights.csv"
DEFAULT_CHART_DIR = OUTPUT_DIR / "charts"
DEFAULT_TOP_N = 8
DEFAULT_AHA_LIMIT = 10
DEFAULT_DPI = 180

FREQUENCY_INTENSITY_MATRIX_CHART = "frequency_intensity_matrix.png"
PRIORITY_LEVEL_DISTRIBUTION_CHART = "priority_level_distribution.png"
NEGATIVE_PROBLEM_PARETO_CHART = "negative_problem_pareto.png"
TOP_REASONS_BREAKDOWN_CHART = "top_reasons_breakdown.png"
ITERATION_PRIORITY_BUBBLE_CHART = "iteration_priority_bubble.png"
POSITIVE_NEGATIVE_SIGNAL_COMPARISON_CHART = "positive_negative_signal_comparison.png"
MONTHLY_P0_P1_TREND_CHART = "monthly_p0_p1_trend.png"
POSITIVE_SELLING_POINT_WORDCLOUD_CHART = "positive_selling_point_wordcloud.png"
NEGATIVE_PROBLEM_MONTHLY_TREND_CHART = "negative_problem_monthly_trend.png"
POSITIVE_SELLING_POINT_MONTHLY_TREND_CHART = "positive_selling_point_monthly_trend.png"
AHA_MOMENT_CHART = "aha_moment_cards.png"
MATRIX_DATA_FILE = "frequency_intensity_matrix_data.json"
TOP_REASONS_DATA_FILE = "top_reasons_breakdown_data.json"
ITERATION_BUBBLE_DATA_FILE = "iteration_priority_bubble_data.json"
ITERATION_PRIORITY_DATA_FILE = "iteration_priority_data.json"
SIGNAL_COMPARISON_DATA_FILE = "positive_negative_signal_comparison_data.json"
POSITIVE_WORDCLOUD_DATA_FILE = "positive_selling_point_wordcloud_data.json"
NEGATIVE_MONTHLY_TREND_DATA_FILE = "negative_problem_monthly_trend_data.json"
POSITIVE_MONTHLY_TREND_DATA_FILE = "positive_selling_point_monthly_trend_data.json"
MONTHLY_P0_P1_TREND_DATA_FILE = "monthly_p0_p1_trend_data.json"
AHA_MOMENT_DATA_FILE = "aha_moment_cards_data.json"
MANIFEST_FILE_NAME = "charts_manifest.json"

CHART_FILE_NAMES = [
    FREQUENCY_INTENSITY_MATRIX_CHART,
    PRIORITY_LEVEL_DISTRIBUTION_CHART,
    NEGATIVE_PROBLEM_PARETO_CHART,
    TOP_REASONS_BREAKDOWN_CHART,
    ITERATION_PRIORITY_BUBBLE_CHART,
    POSITIVE_NEGATIVE_SIGNAL_COMPARISON_CHART,
    MONTHLY_P0_P1_TREND_CHART,
    POSITIVE_SELLING_POINT_WORDCLOUD_CHART,
    NEGATIVE_PROBLEM_MONTHLY_TREND_CHART,
    POSITIVE_SELLING_POINT_MONTHLY_TREND_CHART,
    AHA_MOMENT_CHART,
]

DATA_FILE_NAMES = [
    MATRIX_DATA_FILE,
    TOP_REASONS_DATA_FILE,
    ITERATION_BUBBLE_DATA_FILE,
    ITERATION_PRIORITY_DATA_FILE,
    SIGNAL_COMPARISON_DATA_FILE,
    POSITIVE_WORDCLOUD_DATA_FILE,
    NEGATIVE_MONTHLY_TREND_DATA_FILE,
    POSITIVE_MONTHLY_TREND_DATA_FILE,
    MONTHLY_P0_P1_TREND_DATA_FILE,
    AHA_MOMENT_DATA_FILE,
]

NEGATIVE_PRIORITY_REQUIRED_COLUMNS = [
    "ux_secondary_label",
    "problem_frequency",
    "avg_negative_intensity",
]

NEGATIVE_MONTHLY_REQUIRED_COLUMNS = [
    "review_month",
    "ux_secondary_label",
    "monthly_problem_frequency",
]

POSITIVE_SUMMARY_REQUIRED_COLUMNS = [
    "selling_point",
    "total_mentions",
]

ITERATION_PRIORITY_REQUIRED_COLUMNS = [
    "ux_secondary_label",
    "negative_impact_score",
    "positive_signal_score",
    "iteration_priority_score",
]

POSITIVE_MONTHLY_REQUIRED_COLUMNS = [
    "review_month",
    "selling_point",
    "phrase_count",
]

POSITIVE_INSIGHTS_REQUIRED_COLUMNS = [
    "selling_point",
    "aha_moment",
    "aha_score",
]

FONT_CANDIDATES = [
    "Microsoft YaHei",
    "Microsoft YaHei UI",
    "SimHei",
    "Noto Sans CJK SC",
    "Source Han Sans SC",
    "Arial Unicode MS",
    "DejaVu Sans",
]

PRIORITY_COLORS = {
    "P0": "#C83E3A",
    "P1": "#E09132",
    "P2": "#2D7D9A",
    "P3": "#8A8F98",
}

PRIORITY_LABELS = {
    "P0": "P0 高频高强度",
    "P1": "P1 低频高强度",
    "P2": "P2 高频低强度",
    "P3": "P3 低频低强度",
}


def normalize_cell(value):
    if value is None:
        return ""
    return str(value).strip()


def parse_number(value, default=0.0):
    value = normalize_cell(value)
    if not value:
        return default
    cleaned = value.replace(",", "")
    is_percent = cleaned.endswith("%")
    if is_percent:
        cleaned = cleaned[:-1]
    try:
        parsed = float(cleaned)
    except ValueError as exc:
        raise ValueError("Expected numeric value, got %r" % value) from exc
    return parsed / 100 if is_percent else parsed


def read_csv_rows(path, required_columns=None):
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError("CSV file does not exist: %s" % path)

    with path.open("r", newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        fieldnames = list(reader.fieldnames or [])
        if required_columns:
            missing = [column for column in required_columns if column not in fieldnames]
            if missing:
                raise ValueError(
                    "%s missing required columns: %s" % (path.name, ", ".join(missing))
                )
        return list(reader)


def write_csv_rows(path, rows, fieldnames=None):
    path = Path(path)
    rows = list(rows)
    if fieldnames is None:
        fieldnames = []
        for row in rows:
            for key in row.keys():
                if key not in fieldnames:
                    fieldnames.append(key)

    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({field: normalize_cell(row.get(field)) for field in fieldnames})


def write_json(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def configure_matplotlib():
    available_fonts = {font.name for font in font_manager.fontManager.ttflist}
    selected_font = ""
    for font_name in FONT_CANDIDATES:
        if font_name in available_fonts:
            selected_font = font_name
            break

    if selected_font:
        plt.rcParams["font.sans-serif"] = [selected_font, "DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False
    plt.rcParams["figure.facecolor"] = "white"
    plt.rcParams["axes.facecolor"] = "white"
    return selected_font


def resolve_font_path(font_name):
    if not font_name:
        return None
    try:
        path = font_manager.findfont(font_name, fallback_to_default=False)
    except Exception:
        return None
    path = Path(path)
    return str(path) if path.exists() else None


def wrap_text(value, width=14):
    value = normalize_cell(value)
    if len(value) <= width:
        return value
    if " " in value:
        return textwrap.fill(value, width=width)
    return "\n".join(value[index : index + width] for index in range(0, len(value), width))


def clean_axes(ax, grid_axis="both"):
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color("#C8C8C8")
    ax.spines["bottom"].set_color("#C8C8C8")
    ax.grid(axis=grid_axis, color="#E7E7E7", linewidth=0.8)
    ax.set_axisbelow(True)


def threshold_from_rows(rows, field, value_field):
    values = [parse_number(row.get(value_field)) for row in rows]
    if not values:
        return 0.0

    for row in rows:
        if normalize_cell(row.get(field)):
            return parse_number(row.get(field))
    return round(sum(values) / len(values), 2)


def classify_priority_level(frequency, intensity, frequency_threshold, intensity_threshold):
    if frequency >= frequency_threshold and intensity >= intensity_threshold:
        return "P0"
    if frequency < frequency_threshold and intensity >= intensity_threshold:
        return "P1"
    if frequency >= frequency_threshold and intensity < intensity_threshold:
        return "P2"
    return "P3"


def quadrant_label(priority_level):
    return {
        "P0": "第一象限：高频高强度",
        "P1": "第二象限：低频高强度",
        "P2": "第四象限：高频低强度",
        "P3": "第三象限：低频低强度",
    }.get(priority_level, "")


def build_frequency_intensity_payload(rows, frequency_threshold=None, intensity_threshold=None):
    rows = list(rows)
    if frequency_threshold is None:
        frequency_threshold = threshold_from_rows(rows, "frequency_threshold", "problem_frequency")
    if intensity_threshold is None:
        intensity_threshold = threshold_from_rows(rows, "intensity_threshold", "avg_negative_intensity")

    points = []
    for row in rows:
        frequency = parse_number(row.get("problem_frequency"))
        intensity = parse_number(row.get("avg_negative_intensity"))
        priority_level = normalize_cell(row.get("priority_level")) or classify_priority_level(
            frequency,
            intensity,
            frequency_threshold,
            intensity_threshold,
        )
        priority_quadrant = normalize_cell(row.get("priority_quadrant")) or quadrant_label(priority_level)
        top_reasons = (
            normalize_cell(row.get("top_reasons"))
            or normalize_cell(row.get("top_problem_reasons"))
            or normalize_cell(row.get("monthly_top_reasons"))
        )

        points.append(
            {
                "ux_primary_label": normalize_cell(row.get("ux_primary_label")),
                "ux_secondary_label": normalize_cell(row.get("ux_secondary_label")),
                "problem_frequency": frequency,
                "problem_frequency_ratio": parse_number(row.get("problem_frequency_ratio")),
                "avg_negative_intensity": intensity,
                "high_intensity_ratio": parse_number(row.get("high_intensity_ratio")),
                "negative_impact_score": round(frequency * intensity, 2),
                "frequency_threshold": frequency_threshold,
                "intensity_threshold": intensity_threshold,
                "priority_level": priority_level,
                "priority_quadrant": priority_quadrant,
                "top_reasons": top_reasons,
                "representative_review": normalize_cell(row.get("representative_review")),
            }
        )

    return {
        "axis": {
            "x": "problem_frequency",
            "y": "avg_negative_intensity",
            "x_label": "问题爆发频次",
            "y_label": "平均负面情感强度",
        },
        "thresholds": {
            "frequency_threshold": frequency_threshold,
            "intensity_threshold": intensity_threshold,
        },
        "priority_rule": {
            "P0": "频次 >= 阈值 且 强度 >= 阈值",
            "P1": "频次 < 阈值 且 强度 >= 阈值",
            "P2": "频次 >= 阈值 且 强度 < 阈值",
            "P3": "频次 < 阈值 且 强度 < 阈值",
        },
        "points": points,
    }


def save_frequency_intensity_matrix(payload, output_path):
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    points = payload["points"]
    frequency_threshold = payload["thresholds"]["frequency_threshold"]
    intensity_threshold = payload["thresholds"]["intensity_threshold"]
    max_frequency = max([point["problem_frequency"] for point in points] + [frequency_threshold, 1])
    max_intensity = max([point["avg_negative_intensity"] for point in points] + [intensity_threshold, 5])

    fig, ax = plt.subplots(figsize=(11.5, 7.2))
    x_max = max_frequency * 1.16
    y_min = 0.8
    y_max = max(5.0, max_intensity * 1.08)

    ax.axvspan(frequency_threshold, x_max, ymin=(intensity_threshold - y_min) / (y_max - y_min), ymax=1, color="#F6D3CF", alpha=0.55)
    ax.axvspan(0, frequency_threshold, ymin=(intensity_threshold - y_min) / (y_max - y_min), ymax=1, color="#FBE9D7", alpha=0.65)
    ax.axvspan(frequency_threshold, x_max, ymin=0, ymax=(intensity_threshold - y_min) / (y_max - y_min), color="#D8ECF2", alpha=0.70)
    ax.axvspan(0, frequency_threshold, ymin=0, ymax=(intensity_threshold - y_min) / (y_max - y_min), color="#ECEFF3", alpha=0.80)

    for priority_level in ["P0", "P1", "P2", "P3"]:
        group = [point for point in points if point["priority_level"] == priority_level]
        if not group:
            continue
        sizes = [
            95 + min(max(point["negative_impact_score"], 0), 320) * 1.8
            for point in group
        ]
        ax.scatter(
            [point["problem_frequency"] for point in group],
            [point["avg_negative_intensity"] for point in group],
            s=sizes,
            color=PRIORITY_COLORS[priority_level],
            edgecolors="white",
            linewidths=1.2,
            alpha=0.88,
            label=PRIORITY_LABELS[priority_level],
        )

    label_offsets = [(6, 6), (6, -12), (-44, 8), (-54, -12), (10, 14), (-38, 16)]
    for index, point in enumerate(points):
        dx, dy = label_offsets[index % len(label_offsets)]
        ax.annotate(
            point["ux_secondary_label"],
            (point["problem_frequency"], point["avg_negative_intensity"]),
            textcoords="offset points",
            xytext=(dx, dy),
            fontsize=9,
            color="#202124",
        )

    ax.axvline(frequency_threshold, color="#333333", linestyle="--", linewidth=1.2)
    ax.axhline(intensity_threshold, color="#333333", linestyle="--", linewidth=1.2)

    ax.text(x_max * 0.73, y_max * 0.94, "P0\n高频高强度", ha="center", va="center", fontsize=13, fontweight="bold", color="#9F2F2B")
    ax.text(frequency_threshold * 0.42, y_max * 0.94, "P1\n低频高强度", ha="center", va="center", fontsize=13, fontweight="bold", color="#9C6519")
    ax.text(x_max * 0.73, y_min + (intensity_threshold - y_min) * 0.38, "P2\n高频低强度", ha="center", va="center", fontsize=13, fontweight="bold", color="#1F6177")
    ax.text(frequency_threshold * 0.42, y_min + (intensity_threshold - y_min) * 0.38, "P3\n低频低强度", ha="center", va="center", fontsize=13, fontweight="bold", color="#686D76")

    ax.set_xlim(0, x_max)
    ax.set_ylim(y_min, y_max)
    ax.set_title("问题爆发频次 - 负面情感强度二维矩阵", fontsize=16, fontweight="bold", pad=14)
    ax.set_xlabel("问题爆发频次", fontsize=11)
    ax.set_ylabel("平均负面情感强度", fontsize=11)
    ax.legend(loc="lower right", frameon=True, framealpha=0.95, fontsize=9)
    clean_axes(ax)
    fig.tight_layout()
    fig.savefig(output_path, dpi=DEFAULT_DPI, bbox_inches="tight")
    plt.close(fig)


def build_wordcloud_frequencies(rows, label_field="selling_point", weight_field="total_mentions"):
    frequencies = {}
    for row in rows:
        label = normalize_cell(row.get(label_field))
        if not label:
            continue
        weight = parse_number(row.get(weight_field))
        if weight <= 0:
            continue
        frequencies[label] = frequencies.get(label, 0.0) + weight
    return frequencies


def prepare_wordcloud_rows(rows):
    items = []
    for row in rows:
        selling_point = normalize_cell(row.get("selling_point"))
        if not selling_point:
            continue
        items.append(
            {
                "text": selling_point,
                "weight": parse_number(row.get("total_mentions")),
                "primary_mentions": parse_number(row.get("primary_mentions")),
                "primary_ratio": parse_number(row.get("primary_ratio")),
                "aha_moment_count": parse_number(row.get("aha_moment_count")),
                "representative_phrase": normalize_cell(row.get("representative_phrase")),
            }
        )
    return sorted(items, key=lambda item: item["weight"], reverse=True)


def prepare_iteration_priority_rows(rows):
    output_rows = []
    for row in rows:
        output_rows.append(
            {
                "rank": int(parse_number(row.get("iteration_priority_rank"))),
                "iteration_priority_level": normalize_cell(row.get("iteration_priority_level")),
                "iteration_action_type": normalize_cell(row.get("iteration_action_type")),
                "ux_primary_label": normalize_cell(row.get("ux_primary_label")),
                "ux_secondary_label": normalize_cell(row.get("ux_secondary_label")),
                "mapped_selling_point": normalize_cell(row.get("mapped_selling_point")),
                "problem_frequency": parse_number(row.get("problem_frequency")),
                "avg_negative_intensity": parse_number(row.get("avg_negative_intensity")),
                "high_intensity_ratio": parse_number(row.get("high_intensity_ratio")),
                "negative_impact_score": parse_number(row.get("negative_impact_score")),
                "priority_level": normalize_cell(row.get("priority_level")),
                "top_reasons": normalize_cell(row.get("top_reasons")),
                "positive_total_mentions": parse_number(row.get("positive_total_mentions")),
                "positive_primary_mentions": parse_number(row.get("positive_primary_mentions")),
                "positive_aha_moment_count": parse_number(row.get("positive_aha_moment_count")),
                "positive_signal_score": parse_number(row.get("positive_signal_score")),
                "representative_aha_moment": normalize_cell(row.get("representative_aha_moment")),
                "iteration_priority_score": parse_number(row.get("iteration_priority_score")),
                "representative_review": normalize_cell(row.get("representative_review")),
            }
        )
    return sorted(output_rows, key=lambda item: item["rank"])


def build_priority_distribution(rows):
    counts = defaultdict(int)
    for row in rows:
        priority_level = normalize_cell(row.get("priority_level"))
        if priority_level:
            counts[priority_level] += 1
    return [
        {
            "priority_level": priority_level,
            "priority_label": PRIORITY_LABELS.get(priority_level, priority_level),
            "count": counts.get(priority_level, 0),
        }
        for priority_level in ["P0", "P1", "P2", "P3"]
    ]


def save_priority_distribution_chart(distribution_rows, output_path):
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    labels = [row["priority_level"] for row in distribution_rows]
    values = [row["count"] for row in distribution_rows]
    colors = [PRIORITY_COLORS.get(label, "#8A8F98") for label in labels]

    fig, ax = plt.subplots(figsize=(8.8, 5.4))
    bars = ax.bar(labels, values, color=colors, edgecolor="none", width=0.62)
    for bar, value in zip(bars, values):
        ax.text(
            bar.get_x() + bar.get_width() / 2,
            value + 0.08,
            str(value),
            ha="center",
            va="bottom",
            fontsize=11,
            fontweight="bold",
        )
    ax.set_title("P0/P1/P2/P3 问题分层数量", fontsize=16, fontweight="bold", pad=14)
    ax.set_xlabel("优先级分层", fontsize=11)
    ax.set_ylabel("痛点数量", fontsize=11)
    ax.set_ylim(0, max(values + [1]) * 1.24)
    clean_axes(ax, grid_axis="y")
    fig.tight_layout()
    fig.savefig(output_path, dpi=DEFAULT_DPI, bbox_inches="tight")
    plt.close(fig)


def build_pareto_rows(rows):
    sorted_rows = sorted(
        rows,
        key=lambda row: parse_number(row.get("problem_frequency")),
        reverse=True,
    )
    total_frequency = sum(parse_number(row.get("problem_frequency")) for row in sorted_rows)
    cumulative_frequency = 0.0
    pareto_rows = []
    for row in sorted_rows:
        frequency = parse_number(row.get("problem_frequency"))
        cumulative_frequency += frequency
        output = dict(row)
        output["problem_frequency"] = frequency
        output["cumulative_frequency"] = cumulative_frequency
        output["cumulative_ratio"] = round(cumulative_frequency / total_frequency, 4) if total_frequency else 0.0
        pareto_rows.append(output)
    return pareto_rows


def save_negative_problem_pareto_chart(pareto_rows, output_path, top_n=DEFAULT_TOP_N):
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    rows = pareto_rows[: max(int(top_n), 0)]
    labels = [wrap_text(row.get("ux_secondary_label"), width=8) for row in rows]
    frequencies = [parse_number(row.get("problem_frequency")) for row in rows]
    ratios = [parse_number(row.get("cumulative_ratio")) for row in rows]
    x_values = list(range(len(rows)))

    fig, ax1 = plt.subplots(figsize=(11.5, 6.4))
    bars = ax1.bar(x_values, frequencies, color="#4C78A8", edgecolor="none", width=0.68)
    ax1.set_ylabel("问题频次", fontsize=11)
    ax1.set_xticks(x_values)
    ax1.set_xticklabels(labels, rotation=25, ha="right")
    for bar, value in zip(bars, frequencies):
        ax1.text(bar.get_x() + bar.get_width() / 2, value + 0.4, "%d" % value, ha="center", fontsize=9)
    clean_axes(ax1, grid_axis="y")

    ax2 = ax1.twinx()
    ax2.plot(x_values, [ratio * 100 for ratio in ratios], color="#C83E3A", marker="o", linewidth=2.2)
    ax2.axhline(80, color="#777777", linestyle="--", linewidth=1.0)
    ax2.set_ylabel("累计占比(%)", fontsize=11)
    ax2.set_ylim(0, 105)
    ax2.spines["top"].set_visible(False)
    ax2.spines["right"].set_color("#C8C8C8")
    ax1.set_title("负面问题 Pareto 分析", fontsize=16, fontweight="bold", pad=14)
    fig.tight_layout()
    fig.savefig(output_path, dpi=DEFAULT_DPI, bbox_inches="tight")
    plt.close(fig)


def parse_reason_count(value):
    value = normalize_cell(value)
    match = re.match(r"^(.*?)\((\d+(?:\.\d+)?)\)$", value)
    if not match:
        return value, 1.0
    return match.group(1).strip(), parse_number(match.group(2))


def split_reason_items(value):
    value = normalize_cell(value)
    if not value:
        return []
    return [item.strip() for item in re.split(r"[;；]", value) if item.strip()]


def build_top_reason_breakdown_rows(rows, max_topics=None, max_reasons=5, priority_levels=None):
    if isinstance(priority_levels, str):
        allowed_levels = {priority_levels}
    elif priority_levels is None:
        allowed_levels = None
    else:
        allowed_levels = {normalize_cell(level) for level in priority_levels if normalize_cell(level)}

    candidate_rows = [
        row for row in rows
        if (normalize_cell(row.get("top_reasons")) or normalize_cell(row.get("top_problem_reasons")))
        and (allowed_levels is None or normalize_cell(row.get("priority_level")) in allowed_levels)
    ]

    candidate_rows = sorted(
        candidate_rows,
        key=lambda row: parse_number(row.get("negative_impact_score"), parse_number(row.get("problem_frequency"))),
        reverse=True,
    )
    if max_topics is None:
        selected_rows = candidate_rows
    else:
        selected_rows = candidate_rows[: max(int(max_topics), 0)]

    breakdown_rows = []
    for row in selected_rows:
        reason_items = split_reason_items(
            normalize_cell(row.get("top_reasons")) or normalize_cell(row.get("top_problem_reasons"))
        )
        for item in reason_items[: max(int(max_reasons), 0)]:
            reason, count = parse_reason_count(item)
            breakdown_rows.append(
                {
                    "ux_secondary_label": normalize_cell(row.get("ux_secondary_label")),
                    "priority_level": normalize_cell(row.get("priority_level")),
                    "reason": reason,
                    "reason_count": count,
                }
            )
    return breakdown_rows


def save_top_reasons_breakdown_chart(breakdown_rows, output_path):
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    grouped = defaultdict(list)
    for row in breakdown_rows:
        grouped[row["ux_secondary_label"]].append(row)
    topics = list(grouped.keys())

    if not topics:
        fig, ax = plt.subplots(figsize=(10.5, 3.4))
        ax.axis("off")
        ax.text(0.5, 0.5, "暂无 top_reasons 数据", ha="center", va="center", fontsize=14)
        fig.savefig(output_path, dpi=DEFAULT_DPI, bbox_inches="tight")
        plt.close(fig)
        return

    fig, axes = plt.subplots(len(topics), 1, figsize=(11.5, max(4.0, 3.0 * len(topics))))
    if len(topics) == 1:
        axes = [axes]
    for ax, topic in zip(axes, topics):
        rows = sorted(grouped[topic], key=lambda row: row["reason_count"])
        labels = [wrap_text(row["reason"], width=18) for row in rows]
        values = [row["reason_count"] for row in rows]
        bars = ax.barh(labels, values, color="#6A8F3F", edgecolor="none")
        for bar, value in zip(bars, values):
            ax.text(value + max(values + [1]) * 0.015, bar.get_y() + bar.get_height() / 2, "%d" % value, va="center", fontsize=9)
        ax.set_title("%s top_reasons 拆解" % topic, fontsize=12, fontweight="bold", loc="left")
        clean_axes(ax, grid_axis="x")
    fig.suptitle("P0 痛点标准原因拆解", fontsize=16, fontweight="bold", y=0.995)
    fig.tight_layout()
    fig.savefig(output_path, dpi=DEFAULT_DPI, bbox_inches="tight")
    plt.close(fig)


def build_iteration_bubble_payload(rows):
    points = []
    for row in rows:
        points.append(
            {
                "ux_secondary_label": normalize_cell(row.get("ux_secondary_label")),
                "mapped_selling_point": normalize_cell(row.get("mapped_selling_point")),
                "iteration_priority_level": normalize_cell(row.get("iteration_priority_level")),
                "iteration_action_type": normalize_cell(row.get("iteration_action_type")),
                "negative_impact_score": parse_number(row.get("negative_impact_score")),
                "positive_signal_score": parse_number(row.get("positive_signal_score")),
                "iteration_priority_score": parse_number(row.get("iteration_priority_score")),
                "top_reasons": normalize_cell(row.get("top_reasons")),
                "representative_review": normalize_cell(row.get("representative_review")),
            }
        )
    return {
        "axis": {
            "x": "negative_impact_score",
            "y": "positive_signal_score",
            "size": "iteration_priority_score",
        },
        "points": points,
    }


def save_iteration_priority_bubble_chart(payload, output_path):
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    points = payload["points"]
    fig, ax = plt.subplots(figsize=(11.5, 6.8))
    if not points:
        ax.axis("off")
        ax.text(0.5, 0.5, "暂无迭代优先级数据", ha="center", va="center", fontsize=14)
    else:
        max_score = max([point["iteration_priority_score"] for point in points] + [1])
        labeled_points = {
            id(point)
            for point in sorted(points, key=lambda item: item["iteration_priority_score"], reverse=True)[:8]
        }
        label_offsets = [(8, 8), (8, -14), (-48, 10), (-52, -14), (12, 16), (-40, 18), (10, -22), (-58, 0)]
        for point in points:
            level = normalize_cell(point.get("iteration_priority_level")) or "I3"
            color = {
                "I0": "#C83E3A",
                "I1": "#E09132",
                "I2": "#2D7D9A",
                "I3": "#8A8F98",
            }.get(level, "#8A8F98")
            ax.scatter(
                point["negative_impact_score"],
                point["positive_signal_score"],
                s=90 + 900 * point["iteration_priority_score"] / max_score,
                color=color,
                edgecolors="white",
                linewidths=1.2,
                alpha=0.86,
                label=level,
            )
            if id(point) in labeled_points:
                dx, dy = label_offsets[len([item for item in points[: points.index(point)] if id(item) in labeled_points]) % len(label_offsets)]
                ax.annotate(
                    point["ux_secondary_label"],
                    (point["negative_impact_score"], point["positive_signal_score"]),
                    textcoords="offset points",
                    xytext=(dx, dy),
                    fontsize=9,
                )
        handles, labels = ax.get_legend_handles_labels()
        unique = {}
        for handle, label in zip(handles, labels):
            unique[label] = handle
        ax.legend(unique.values(), unique.keys(), title="迭代层级", loc="upper left", frameon=True)
        ax.set_xlabel("负面影响分", fontsize=11)
        ax.set_ylabel("正面卖点价值分", fontsize=11)
        clean_axes(ax)
    ax.set_title("产品迭代优先级气泡图", fontsize=16, fontweight="bold", pad=14)
    fig.tight_layout()
    fig.savefig(output_path, dpi=DEFAULT_DPI, bbox_inches="tight")
    plt.close(fig)


def build_positive_negative_signal_rows(rows, top_n=DEFAULT_TOP_N):
    signal_rows = []
    for row in rows:
        signal_rows.append(
            {
                "ux_secondary_label": normalize_cell(row.get("ux_secondary_label")),
                "mapped_selling_point": normalize_cell(row.get("mapped_selling_point")),
                "negative_impact_score": parse_number(row.get("negative_impact_score")),
                "positive_signal_score": parse_number(row.get("positive_signal_score")),
                "positive_total_mentions": parse_number(row.get("positive_total_mentions")),
                "iteration_priority_score": parse_number(row.get("iteration_priority_score")),
            }
        )
    signal_rows = sorted(signal_rows, key=lambda row: row["iteration_priority_score"], reverse=True)
    return signal_rows[: max(int(top_n), 0)]


def save_positive_negative_signal_comparison_chart(signal_rows, output_path):
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    rows = list(reversed(signal_rows))
    labels = [wrap_text(row["ux_secondary_label"], width=10) for row in rows]
    max_negative = max([row["negative_impact_score"] for row in rows] + [1])
    max_positive = max([row["positive_signal_score"] for row in rows] + [1])
    negative_values = [row["negative_impact_score"] / max_negative * 100 for row in rows]
    positive_values = [row["positive_signal_score"] / max_positive * 100 for row in rows]
    y_values = list(range(len(rows)))

    fig, ax = plt.subplots(figsize=(11.5, max(5.0, 0.46 * len(rows) + 2.0)))
    ax.barh([y - 0.18 for y in y_values], negative_values, height=0.34, color="#C83E3A", label="负面影响指数")
    ax.barh([y + 0.18 for y in y_values], positive_values, height=0.34, color="#2C7A72", label="正面卖点指数")
    ax.set_yticks(y_values)
    ax.set_yticklabels(labels)
    ax.set_xlabel("归一化指数(0-100)", fontsize=11)
    ax.legend(loc="lower right", frameon=True)
    ax.set_title("正负信号对照图", fontsize=16, fontweight="bold", pad=14)
    clean_axes(ax, grid_axis="x")
    fig.tight_layout()
    fig.savefig(output_path, dpi=DEFAULT_DPI, bbox_inches="tight")
    plt.close(fig)


def summarize_priority_monthly_series(rows, priority_levels=None):
    priority_levels = list(priority_levels or ["P0", "P1"])
    months = sorted({normalize_cell(row.get("review_month")) for row in rows if normalize_cell(row.get("review_month"))})
    values = {priority_level: defaultdict(float) for priority_level in priority_levels}
    for row in rows:
        month = normalize_cell(row.get("review_month"))
        priority_level = normalize_cell(row.get("monthly_priority_level"))
        if not month or priority_level not in values:
            continue
        values[priority_level][month] += parse_number(row.get("monthly_problem_frequency"))
    return {
        "months": months,
        "series": [
            {
                "category": priority_level,
                "total": sum(values[priority_level].values()),
                "values": [values[priority_level].get(month, 0.0) for month in months],
            }
            for priority_level in priority_levels
        ],
    }


def save_text_cloud_fallback(frequencies, output_path):
    rng = random.Random(20260515)
    items = sorted(frequencies.items(), key=lambda item: item[1], reverse=True)
    max_value = max(frequencies.values()) if frequencies else 1

    fig, ax = plt.subplots(figsize=(11.5, 6.5))
    ax.axis("off")
    ax.set_title("正面卖点词云", fontsize=16, fontweight="bold", pad=14)

    positions = [
        (0.50, 0.54),
        (0.25, 0.68),
        (0.73, 0.68),
        (0.30, 0.36),
        (0.72, 0.38),
        (0.49, 0.78),
        (0.50, 0.25),
        (0.16, 0.50),
        (0.84, 0.52),
        (0.36, 0.16),
        (0.66, 0.17),
    ]
    colors = ["#254E70", "#2C7A72", "#B06C2F", "#7C4D79", "#557C55", "#9A4D4D"]
    for index, (label, value) in enumerate(items[:28]):
        if index < len(positions):
            x, y = positions[index]
        else:
            x, y = rng.uniform(0.12, 0.88), rng.uniform(0.16, 0.84)
        font_size = 14 + 34 * math.sqrt(value / max_value)
        ax.text(
            x,
            y,
            label,
            ha="center",
            va="center",
            fontsize=font_size,
            color=colors[index % len(colors)],
            alpha=0.93,
            transform=ax.transAxes,
        )

    fig.tight_layout()
    fig.savefig(output_path, dpi=DEFAULT_DPI, bbox_inches="tight")
    plt.close(fig)


def save_wordcloud_chart(frequencies, output_path, font_path=None):
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if not frequencies:
        save_text_cloud_fallback({"暂无卖点": 1}, output_path)
        return "fallback-empty"

    if WordCloud is None or not font_path:
        save_text_cloud_fallback(frequencies, output_path)
        return "fallback"

    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", category=matplotlib.MatplotlibDeprecationWarning)
        wordcloud = WordCloud(
            width=1600,
            height=900,
            background_color="white",
            font_path=font_path,
            colormap="Dark2",
            prefer_horizontal=0.92,
            random_state=20260515,
            max_words=80,
            margin=10,
        ).generate_from_frequencies(frequencies)

    fig, ax = plt.subplots(figsize=(11.5, 6.5))
    ax.imshow(wordcloud, interpolation="bilinear")
    ax.axis("off")
    ax.set_title("正面卖点词云", fontsize=16, fontweight="bold", pad=14)
    fig.tight_layout()
    fig.savefig(output_path, dpi=DEFAULT_DPI, bbox_inches="tight")
    plt.close(fig)
    return "wordcloud"


def summarize_monthly_series(rows, month_field, category_field, value_field, top_n=DEFAULT_TOP_N):
    months = sorted({normalize_cell(row.get(month_field)) for row in rows if normalize_cell(row.get(month_field))})
    totals = defaultdict(float)
    first_seen = {}
    values = defaultdict(lambda: defaultdict(float))

    for row in rows:
        month = normalize_cell(row.get(month_field))
        category = normalize_cell(row.get(category_field))
        if not month or not category:
            continue
        if category not in first_seen:
            first_seen[category] = len(first_seen)
        value = parse_number(row.get(value_field))
        totals[category] += value
        values[category][month] += value

    categories = sorted(totals.keys(), key=lambda category: (-totals[category], first_seen[category], category))
    categories = categories[: max(int(top_n), 0)]

    return {
        "months": months,
        "series": [
            {
                "category": category,
                "total": totals[category],
                "values": [values[category].get(month, 0.0) for month in months],
            }
            for category in categories
        ],
    }


def save_monthly_trend_chart(summary, output_path, title, y_label):
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    months = summary["months"]
    series = summary["series"]
    fig, ax = plt.subplots(figsize=(11.5, 6.4))

    if not months or not series:
        ax.axis("off")
        ax.text(0.5, 0.5, "暂无月度趋势数据", ha="center", va="center", fontsize=14)
    else:
        x_values = list(range(len(months)))
        for item in series:
            ax.plot(
                x_values,
                item["values"],
                marker="o",
                linewidth=2.1,
                markersize=5,
                label=item["category"],
            )
        ax.set_xticks(x_values)
        ax.set_xticklabels(months, rotation=30, ha="right")
        ax.set_ylabel(y_label, fontsize=11)
        ax.legend(loc="upper left", bbox_to_anchor=(1.01, 1.0), frameon=False, fontsize=9)
        clean_axes(ax, grid_axis="y")

    ax.set_title(title, fontsize=16, fontweight="bold", pad=14)
    fig.tight_layout()
    fig.savefig(output_path, dpi=DEFAULT_DPI, bbox_inches="tight")
    plt.close(fig)


def build_aha_moment_rows(rows, limit=DEFAULT_AHA_LIMIT):
    candidates = []
    for row in rows:
        aha_moment = normalize_cell(row.get("aha_moment"))
        if not aha_moment:
            continue
        normalized = dict(row)
        normalized["selling_point"] = normalize_cell(row.get("selling_point"))
        normalized["aha_moment"] = aha_moment
        normalized["aha_score"] = normalize_cell(row.get("aha_score"))
        candidates.append(normalized)

    candidates = sorted(
        candidates,
        key=lambda row: (
            parse_number(row.get("aha_score")),
            parse_number(row.get("is_primary")),
            parse_number(row.get("hit_count")),
        ),
        reverse=True,
    )

    deduped = []
    seen = set()
    for row in candidates:
        key = normalize_cell(row.get("aha_moment"))
        if key in seen:
            continue
        seen.add(key)
        deduped.append(row)
        if len(deduped) >= max(int(limit), 0):
            break

    return deduped


def save_aha_table(rows, output_path):
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    rows = list(rows)

    if rows:
        cell_text = [
            [
                wrap_text(row.get("selling_point"), width=8),
                wrap_text(row.get("aha_moment"), width=32),
                normalize_cell(row.get("aha_score")),
            ]
            for row in rows
        ]
        height = max(4.2, 0.58 * len(rows) + 1.8)
    else:
        cell_text = [["", "暂无可用 Aha Moment", ""]]
        height = 3.2

    fig, ax = plt.subplots(figsize=(11.5, height))
    ax.axis("off")
    ax.set_title("正面 Aha Moment 示例", fontsize=15, fontweight="bold", pad=14)

    table = ax.table(
        cellText=cell_text,
        colLabels=["卖点", "Aha Moment", "分数"],
        cellLoc="left",
        loc="center",
        colWidths=[0.18, 0.70, 0.10],
    )
    table.auto_set_font_size(False)
    table.set_fontsize(9.5)
    table.scale(1, 1.65)

    for (row_index, column_index), cell in table.get_celld().items():
        cell.set_edgecolor("#D9D9D9")
        cell.set_linewidth(0.6)
        if row_index == 0:
            cell.set_facecolor("#294C60")
            cell.get_text().set_color("white")
            cell.get_text().set_fontweight("bold")
        else:
            cell.set_facecolor("#F7F9FA" if row_index % 2 else "white")
            if column_index == 2:
                cell.get_text().set_ha("center")

    fig.tight_layout()
    fig.savefig(output_path, dpi=DEFAULT_DPI, bbox_inches="tight")
    plt.close(fig)


def save_aha_cards(rows, output_path):
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    rows = list(rows)
    card_count = max(len(rows), 1)
    fig_height = max(4.8, 0.84 * card_count + 1.6)
    fig, ax = plt.subplots(figsize=(11.5, fig_height))
    ax.axis("off")
    ax.set_title("Aha Moment 展示卡片", fontsize=16, fontweight="bold", pad=14)

    if not rows:
        ax.text(0.5, 0.5, "暂无可用 Aha Moment", ha="center", va="center", fontsize=14)
        fig.savefig(output_path, dpi=DEFAULT_DPI, bbox_inches="tight")
        plt.close(fig)
        return

    y = 0.94
    card_height = min(0.11, 0.82 / len(rows))
    for index, row in enumerate(rows):
        selling_point = normalize_cell(row.get("selling_point"))
        aha_moment = normalize_cell(row.get("aha_moment"))
        aha_score = normalize_cell(row.get("aha_score"))
        facecolor = "#F7F9FA" if index % 2 == 0 else "#FFFFFF"
        rect = plt.Rectangle(
            (0.04, y - card_height),
            0.92,
            card_height * 0.88,
            transform=ax.transAxes,
            facecolor=facecolor,
            edgecolor="#D8DEE4",
            linewidth=1.0,
        )
        ax.add_patch(rect)
        ax.text(0.065, y - card_height * 0.34, selling_point, transform=ax.transAxes, fontsize=10, fontweight="bold", color="#294C60")
        ax.text(0.20, y - card_height * 0.34, wrap_text(aha_moment, width=42), transform=ax.transAxes, fontsize=10.5, color="#202124", va="center")
        ax.text(0.91, y - card_height * 0.34, "分数 %s" % aha_score, transform=ax.transAxes, fontsize=9.5, color="#666666", ha="right")
        y -= card_height

    fig.tight_layout()
    fig.savefig(output_path, dpi=DEFAULT_DPI, bbox_inches="tight")
    plt.close(fig)


def generate_all_charts(
    negative_priority_csv=DEFAULT_NEGATIVE_PRIORITY_CSV,
    negative_monthly_csv=DEFAULT_NEGATIVE_MONTHLY_CSV,
    iteration_priority_csv=DEFAULT_ITERATION_PRIORITY_CSV,
    positive_summary_csv=DEFAULT_POSITIVE_SUMMARY_CSV,
    positive_monthly_csv=DEFAULT_POSITIVE_MONTHLY_CSV,
    positive_insights_csv=DEFAULT_POSITIVE_INSIGHTS_CSV,
    output_dir=DEFAULT_CHART_DIR,
    top_n=DEFAULT_TOP_N,
    aha_limit=DEFAULT_AHA_LIMIT,
):
    selected_font = configure_matplotlib()
    font_path = resolve_font_path(selected_font)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    negative_priority_rows = read_csv_rows(negative_priority_csv, NEGATIVE_PRIORITY_REQUIRED_COLUMNS)
    negative_monthly_rows = read_csv_rows(negative_monthly_csv, NEGATIVE_MONTHLY_REQUIRED_COLUMNS)
    iteration_priority_rows = read_csv_rows(iteration_priority_csv, ITERATION_PRIORITY_REQUIRED_COLUMNS)
    positive_summary_rows = read_csv_rows(positive_summary_csv, POSITIVE_SUMMARY_REQUIRED_COLUMNS)
    positive_monthly_rows = read_csv_rows(positive_monthly_csv, POSITIVE_MONTHLY_REQUIRED_COLUMNS)
    positive_insight_rows = read_csv_rows(positive_insights_csv, POSITIVE_INSIGHTS_REQUIRED_COLUMNS)

    matrix_payload = build_frequency_intensity_payload(negative_priority_rows)
    matrix_data_path = output_dir / MATRIX_DATA_FILE
    write_json(matrix_data_path, matrix_payload)
    matrix_chart_path = output_dir / FREQUENCY_INTENSITY_MATRIX_CHART
    save_frequency_intensity_matrix(matrix_payload, matrix_chart_path)

    priority_distribution_rows = build_priority_distribution(negative_priority_rows)
    priority_distribution_path = output_dir / PRIORITY_LEVEL_DISTRIBUTION_CHART
    save_priority_distribution_chart(priority_distribution_rows, priority_distribution_path)

    pareto_rows = build_pareto_rows(negative_priority_rows)
    pareto_path = output_dir / NEGATIVE_PROBLEM_PARETO_CHART
    save_negative_problem_pareto_chart(pareto_rows, pareto_path, top_n=top_n)

    top_reason_rows = build_top_reason_breakdown_rows(iteration_priority_rows, max_reasons=5)
    top_reason_data_path = output_dir / TOP_REASONS_DATA_FILE
    write_json(top_reason_data_path, {"rows": top_reason_rows})
    top_reason_chart_rows = build_top_reason_breakdown_rows(
        iteration_priority_rows,
        max_topics=2,
        max_reasons=5,
        priority_levels=("P0",),
    )
    if not top_reason_chart_rows:
        top_reason_chart_rows = build_top_reason_breakdown_rows(iteration_priority_rows, max_topics=2, max_reasons=5)
    top_reason_path = output_dir / TOP_REASONS_BREAKDOWN_CHART
    save_top_reasons_breakdown_chart(top_reason_chart_rows, top_reason_path)

    bubble_payload = build_iteration_bubble_payload(iteration_priority_rows)
    bubble_data_path = output_dir / ITERATION_BUBBLE_DATA_FILE
    write_json(bubble_data_path, bubble_payload)
    iteration_priority_data = {"rows": prepare_iteration_priority_rows(iteration_priority_rows)}
    iteration_priority_data_path = output_dir / ITERATION_PRIORITY_DATA_FILE
    write_json(iteration_priority_data_path, iteration_priority_data)
    bubble_path = output_dir / ITERATION_PRIORITY_BUBBLE_CHART
    save_iteration_priority_bubble_chart(bubble_payload, bubble_path)

    signal_rows = build_positive_negative_signal_rows(iteration_priority_rows, top_n=top_n)
    signal_data_path = output_dir / SIGNAL_COMPARISON_DATA_FILE
    write_json(signal_data_path, {"rows": signal_rows})
    signal_path = output_dir / POSITIVE_NEGATIVE_SIGNAL_COMPARISON_CHART
    save_positive_negative_signal_comparison_chart(signal_rows, signal_path)

    p0_p1_monthly_summary = summarize_priority_monthly_series(negative_monthly_rows)
    p0_p1_monthly_data_path = output_dir / MONTHLY_P0_P1_TREND_DATA_FILE
    write_json(p0_p1_monthly_data_path, p0_p1_monthly_summary)
    p0_p1_monthly_path = output_dir / MONTHLY_P0_P1_TREND_CHART
    save_monthly_trend_chart(
        p0_p1_monthly_summary,
        p0_p1_monthly_path,
        title="P0/P1 问题月度爆发趋势",
        y_label="月度 P0/P1 问题频次",
    )

    wordcloud_frequencies = build_wordcloud_frequencies(positive_summary_rows)
    wordcloud_data_path = output_dir / POSITIVE_WORDCLOUD_DATA_FILE
    write_json(wordcloud_data_path, {"items": prepare_wordcloud_rows(positive_summary_rows)})
    wordcloud_path = output_dir / POSITIVE_SELLING_POINT_WORDCLOUD_CHART
    wordcloud_mode = save_wordcloud_chart(wordcloud_frequencies, wordcloud_path, font_path=font_path)

    negative_monthly_summary = summarize_monthly_series(
        negative_monthly_rows,
        month_field="review_month",
        category_field="ux_secondary_label",
        value_field="monthly_problem_frequency",
        top_n=top_n,
    )
    negative_monthly_data_path = output_dir / NEGATIVE_MONTHLY_TREND_DATA_FILE
    write_json(negative_monthly_data_path, negative_monthly_summary)
    negative_monthly_path = output_dir / NEGATIVE_PROBLEM_MONTHLY_TREND_CHART
    save_monthly_trend_chart(
        negative_monthly_summary,
        negative_monthly_path,
        title="负面问题月度爆发趋势",
        y_label="月度问题频次",
    )

    positive_monthly_summary = summarize_monthly_series(
        positive_monthly_rows,
        month_field="review_month",
        category_field="selling_point",
        value_field="phrase_count",
        top_n=top_n,
    )
    positive_monthly_data_path = output_dir / POSITIVE_MONTHLY_TREND_DATA_FILE
    write_json(positive_monthly_data_path, positive_monthly_summary)
    positive_monthly_path = output_dir / POSITIVE_SELLING_POINT_MONTHLY_TREND_CHART
    save_monthly_trend_chart(
        positive_monthly_summary,
        positive_monthly_path,
        title="正面卖点月度热度趋势",
        y_label="月度短语提及次数",
    )

    aha_rows = build_aha_moment_rows(positive_insight_rows, limit=aha_limit)
    aha_data_path = output_dir / AHA_MOMENT_DATA_FILE
    write_json(aha_data_path, {"rows": aha_rows})
    aha_path = output_dir / AHA_MOMENT_CHART
    save_aha_cards(aha_rows, aha_path)

    charts = [
        {
            "name": "frequency_intensity_matrix",
            "file_name": FREQUENCY_INTENSITY_MATRIX_CHART,
            "path": str(matrix_chart_path),
            "source_csv": str(Path(negative_priority_csv)),
            "rows_used": len(matrix_payload["points"]),
        },
        {
            "name": "priority_level_distribution",
            "file_name": PRIORITY_LEVEL_DISTRIBUTION_CHART,
            "path": str(priority_distribution_path),
            "source_csv": str(Path(negative_priority_csv)),
            "rows_used": len(priority_distribution_rows),
        },
        {
            "name": "negative_problem_pareto",
            "file_name": NEGATIVE_PROBLEM_PARETO_CHART,
            "path": str(pareto_path),
            "source_csv": str(Path(negative_priority_csv)),
            "rows_used": min(len(pareto_rows), int(top_n)),
        },
        {
            "name": "top_reasons_breakdown",
            "file_name": TOP_REASONS_BREAKDOWN_CHART,
            "path": str(top_reason_path),
            "source_csv": str(Path(iteration_priority_csv)),
            "rows_used": len(top_reason_chart_rows),
        },
        {
            "name": "iteration_priority_bubble",
            "file_name": ITERATION_PRIORITY_BUBBLE_CHART,
            "path": str(bubble_path),
            "source_csv": str(Path(iteration_priority_csv)),
            "rows_used": len(bubble_payload["points"]),
        },
        {
            "name": "positive_negative_signal_comparison",
            "file_name": POSITIVE_NEGATIVE_SIGNAL_COMPARISON_CHART,
            "path": str(signal_path),
            "source_csv": str(Path(iteration_priority_csv)),
            "rows_used": len(signal_rows),
        },
        {
            "name": "monthly_p0_p1_trend",
            "file_name": MONTHLY_P0_P1_TREND_CHART,
            "path": str(p0_p1_monthly_path),
            "source_csv": str(Path(negative_monthly_csv)),
            "rows_used": len(negative_monthly_rows),
            "series_count": len(p0_p1_monthly_summary["series"]),
        },
        {
            "name": "positive_selling_point_wordcloud",
            "file_name": POSITIVE_SELLING_POINT_WORDCLOUD_CHART,
            "path": str(wordcloud_path),
            "source_csv": str(Path(positive_summary_csv)),
            "rows_used": len(wordcloud_frequencies),
            "render_mode": wordcloud_mode,
        },
        {
            "name": "negative_problem_monthly_trend",
            "file_name": NEGATIVE_PROBLEM_MONTHLY_TREND_CHART,
            "path": str(negative_monthly_path),
            "source_csv": str(Path(negative_monthly_csv)),
            "rows_used": len(negative_monthly_rows),
            "series_count": len(negative_monthly_summary["series"]),
        },
        {
            "name": "positive_selling_point_monthly_trend",
            "file_name": POSITIVE_SELLING_POINT_MONTHLY_TREND_CHART,
            "path": str(positive_monthly_path),
            "source_csv": str(Path(positive_monthly_csv)),
            "rows_used": len(positive_monthly_rows),
            "series_count": len(positive_monthly_summary["series"]),
        },
        {
            "name": "aha_moment_cards",
            "file_name": AHA_MOMENT_CHART,
            "path": str(aha_path),
            "source_csv": str(Path(positive_insights_csv)),
            "rows_used": len(aha_rows),
        },
    ]

    data_files = [
        {
            "name": "frequency_intensity_matrix_data",
            "file_name": MATRIX_DATA_FILE,
            "path": str(matrix_data_path),
            "source_csv": str(Path(negative_priority_csv)),
            "rows_used": len(matrix_payload["points"]),
        },
        {
            "name": "top_reasons_breakdown_data",
            "file_name": TOP_REASONS_DATA_FILE,
            "path": str(top_reason_data_path),
            "source_csv": str(Path(iteration_priority_csv)),
            "rows_used": len(top_reason_rows),
        },
        {
            "name": "iteration_priority_bubble_data",
            "file_name": ITERATION_BUBBLE_DATA_FILE,
            "path": str(bubble_data_path),
            "source_csv": str(Path(iteration_priority_csv)),
            "rows_used": len(bubble_payload["points"]),
        },
        {
            "name": "iteration_priority_data",
            "file_name": ITERATION_PRIORITY_DATA_FILE,
            "path": str(iteration_priority_data_path),
            "source_csv": str(Path(iteration_priority_csv)),
            "rows_used": len(iteration_priority_data["rows"]),
        },
        {
            "name": "positive_negative_signal_comparison_data",
            "file_name": SIGNAL_COMPARISON_DATA_FILE,
            "path": str(signal_data_path),
            "source_csv": str(Path(iteration_priority_csv)),
            "rows_used": len(signal_rows),
        },
        {
            "name": "positive_selling_point_wordcloud_data",
            "file_name": POSITIVE_WORDCLOUD_DATA_FILE,
            "path": str(wordcloud_data_path),
            "source_csv": str(Path(positive_summary_csv)),
            "rows_used": len(wordcloud_frequencies),
        },
        {
            "name": "negative_problem_monthly_trend_data",
            "file_name": NEGATIVE_MONTHLY_TREND_DATA_FILE,
            "path": str(negative_monthly_data_path),
            "source_csv": str(Path(negative_monthly_csv)),
            "rows_used": len(negative_monthly_rows),
        },
        {
            "name": "positive_selling_point_monthly_trend_data",
            "file_name": POSITIVE_MONTHLY_TREND_DATA_FILE,
            "path": str(positive_monthly_data_path),
            "source_csv": str(Path(positive_monthly_csv)),
            "rows_used": len(positive_monthly_rows),
        },
        {
            "name": "monthly_p0_p1_trend_data",
            "file_name": MONTHLY_P0_P1_TREND_DATA_FILE,
            "path": str(p0_p1_monthly_data_path),
            "source_csv": str(Path(negative_monthly_csv)),
            "rows_used": len(negative_monthly_rows),
        },
        {
            "name": "aha_moment_cards_data",
            "file_name": AHA_MOMENT_DATA_FILE,
            "path": str(aha_data_path),
            "source_csv": str(Path(positive_insights_csv)),
            "rows_used": len(aha_rows),
        }
    ]

    summary = {
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "output_dir": str(output_dir),
        "chart_count": len(charts),
        "data_file_count": len(data_files),
        "top_n": int(top_n),
        "aha_limit": int(aha_limit),
        "matplotlib_font": selected_font,
        "font_path": font_path,
        "matrix_thresholds": matrix_payload["thresholds"],
        "charts": charts,
        "data_files": data_files,
    }
    write_json(output_dir / MANIFEST_FILE_NAME, summary)
    return summary


def build_arg_parser():
    parser = argparse.ArgumentParser(description="Generate thesis-ready VOC charts.")
    parser.add_argument("--negative-priority-csv", default=str(DEFAULT_NEGATIVE_PRIORITY_CSV))
    parser.add_argument("--negative-monthly-csv", default=str(DEFAULT_NEGATIVE_MONTHLY_CSV))
    parser.add_argument("--iteration-priority-csv", default=str(DEFAULT_ITERATION_PRIORITY_CSV))
    parser.add_argument("--positive-summary-csv", default=str(DEFAULT_POSITIVE_SUMMARY_CSV))
    parser.add_argument("--positive-monthly-csv", default=str(DEFAULT_POSITIVE_MONTHLY_CSV))
    parser.add_argument("--positive-insights-csv", default=str(DEFAULT_POSITIVE_INSIGHTS_CSV))
    parser.add_argument("--output-dir", default=str(DEFAULT_CHART_DIR))
    parser.add_argument("--top-n", type=int, default=DEFAULT_TOP_N)
    parser.add_argument("--aha-limit", type=int, default=DEFAULT_AHA_LIMIT)
    return parser


def main():
    args = build_arg_parser().parse_args()
    summary = generate_all_charts(
        negative_priority_csv=args.negative_priority_csv,
        negative_monthly_csv=args.negative_monthly_csv,
        iteration_priority_csv=args.iteration_priority_csv,
        positive_summary_csv=args.positive_summary_csv,
        positive_monthly_csv=args.positive_monthly_csv,
        positive_insights_csv=args.positive_insights_csv,
        output_dir=args.output_dir,
        top_n=args.top_n,
        aha_limit=args.aha_limit,
    )
    print("Chart output dir:", summary["output_dir"])
    print("Chart count:", summary["chart_count"])
    print("Data file count:", summary["data_file_count"])
    print("Matrix thresholds:", summary["matrix_thresholds"])
    for chart in summary["charts"]:
        print("%s: %s" % (chart["name"], chart["path"]))
    for data_file in summary["data_files"]:
        print("%s: %s" % (data_file["name"], data_file["path"]))
    print("Manifest:", str(Path(summary["output_dir"]) / MANIFEST_FILE_NAME))


if __name__ == "__main__":
    main()
