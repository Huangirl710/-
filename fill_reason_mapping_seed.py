# -*- coding: utf-8 -*-

from __future__ import annotations

import csv
import json
import socket
import time
import urllib.error
import urllib.request
from collections import defaultdict
from pathlib import Path

from reason_mapping_seed import AUTO_REASON_RULES, normalize_cell
from sentiment_reviews import (
    DEFAULT_ENV_FILE,
    DEFAULT_OPENAI_BASE_URL,
    build_openai_chat_url,
    extract_json_payload,
    get_env_value,
    get_llm_config,
    parse_openai_response,
)


PROJECT_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = PROJECT_DIR / "outputs"
DEFAULT_INPUT_CSV = OUTPUT_DIR / "reason_mapping_seed.csv"
DEFAULT_OUTPUT_CSV = OUTPUT_DIR / "reason_mapping_seed_final.csv"
DEFAULT_SUMMARY_JSON = OUTPUT_DIR / "reason_mapping_seed_final_summary.json"

REQUIRED_COLUMNS = [
    "ux_primary_label",
    "ux_secondary_label",
    "raw_reason_example",
    "raw_reason_variants",
    "normalized_reason_key",
    "standardized_reason",
    "reason_count",
    "avg_negative_intensity",
    "max_negative_intensity",
    "representative_review",
    "mapping_status",
]

OUTPUT_COLUMNS = list(REQUIRED_COLUMNS)

SYSTEM_PROMPT = """你是一个严格的 VOC 标准原因归并员。现在做的是单选题，不是开放问答。
你的任务是：根据给定的【二级标签】、【原始原因摘要】和【代表评论】，从候选 standardized_reason 列表中选择一个最匹配的标准原因。

必须严格遵守：
1. 只能从候选 standardized_reason 列表中选择原词，绝对禁止自行创造、改写、扩写、缩写任何词。
2. 必须按输入顺序返回等长 JSON 数组。
3. 每个输出对象只允许包含 standardized_reason 一个字段。
4. standardized_reason 的值必须与候选列表中的某一个词完全一致。
5. 严格输出 JSON，不要输出解释、Markdown、序号或其他多余内容。"""


def read_csv_rows(path):
    with Path(path).open("r", newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        fieldnames = list(reader.fieldnames or [])
        missing = [name for name in REQUIRED_COLUMNS if name not in fieldnames]
        if missing:
            raise ValueError("Input file missing required columns: %s" % ", ".join(missing))
        return list(reader), fieldnames


def write_csv_rows(path, rows, fieldnames):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fieldnames})


def write_summary_json(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def select_pending_rows(rows):
    return [row for row in rows if not normalize_cell(row.get("standardized_reason"))]


def collect_candidate_reasons(rows):
    candidates = defaultdict(set)
    for secondary_label, rules in AUTO_REASON_RULES.items():
        for standardized_reason, _keywords in rules:
            candidates[secondary_label].add(standardized_reason)

    for row in rows:
        secondary_label = normalize_cell(row.get("ux_secondary_label"))
        standardized_reason = normalize_cell(row.get("standardized_reason"))
        if secondary_label and standardized_reason:
            candidates[secondary_label].add(standardized_reason)

    return {label: sorted(values) for label, values in candidates.items() if values}


def batched(rows, batch_size):
    for index in range(0, len(rows), batch_size):
        yield rows[index : index + batch_size]


def group_rows_by_secondary_label(rows):
    grouped = defaultdict(list)
    for row in rows:
        grouped[normalize_cell(row.get("ux_secondary_label"))].append(row)
    return grouped


def build_prompt(secondary_label, candidate_reasons, rows):
    request_rows = []
    for row in rows:
        request_rows.append(
            {
                "raw_reason_example": normalize_cell(row.get("raw_reason_example")),
                "representative_review": normalize_cell(row.get("representative_review")),
            }
        )

    return (
        "二级标签：%s\n"
        "候选 standardized_reason 列表：%s\n"
        "请你对下面 JSON 数组中的每一条记录进行单选分类。\n"
        "返回格式示例：["
        '{"standardized_reason":"候选列表中的原词"}'
        "]\n"
        "待分类数据：\n%s"
        % (
            secondary_label,
            json.dumps(candidate_reasons, ensure_ascii=False),
            json.dumps(request_rows, ensure_ascii=False),
        )
    )


def build_openai_request_body(secondary_label, candidate_reasons, rows, model):
    return {
        "model": model,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": build_prompt(secondary_label, candidate_reasons, rows),
            },
        ],
        "temperature": 0,
    }


def call_openai_compatible(secondary_label, candidate_reasons, rows, api_key, base_url, model, timeout):
    request = urllib.request.Request(
        build_openai_chat_url(base_url or DEFAULT_OPENAI_BASE_URL),
        data=json.dumps(
            build_openai_request_body(secondary_label, candidate_reasons, rows, model),
            ensure_ascii=False,
        ).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer %s" % api_key,
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        error_body = exc.read().decode("utf-8", errors="replace")
        raise ValueError("OpenAI compatible API HTTP %s: %s" % (exc.code, error_body)) from exc

    return parse_openai_response(data)


def parse_llm_results(text, allowed_reasons, expected_count):
    parsed = extract_json_payload(text)
    if isinstance(parsed, dict) and isinstance(parsed.get("results"), list):
        parsed = parsed["results"]
    if not isinstance(parsed, list):
        raise ValueError("LLM result must be a JSON array")
    if len(parsed) != expected_count:
        raise ValueError("LLM result count mismatch: expected=%s actual=%s" % (expected_count, len(parsed)))

    allowed = set(allowed_reasons)
    normalized = []
    for item in parsed:
        if not isinstance(item, dict):
            raise ValueError("Each LLM result item must be a JSON object: %s" % item)
        reason = normalize_cell(item.get("standardized_reason"))
        if reason not in allowed:
            raise ValueError("LLM returned reason outside candidate list: %s" % reason)
        normalized.append(reason)
    return normalized


def apply_llm_results(rows, reasons):
    updated = []
    for row, reason in zip(rows, reasons):
        output = dict(row)
        output["standardized_reason"] = reason
        output["mapping_status"] = "llm_mapped"
        updated.append(output)
    return updated


def fill_reason_mapping_seed(
    input_csv=DEFAULT_INPUT_CSV,
    output_csv=DEFAULT_OUTPUT_CSV,
    summary_json=DEFAULT_SUMMARY_JSON,
):
    config = get_llm_config(DEFAULT_ENV_FILE)
    api_key = config["api_key"]
    model = config["model"]
    base_url = config["base_url"]
    batch_size = int(get_env_value(["OPENAI_BATCH_SIZE", "LLM_BATCH_SIZE"], "8"))
    max_retries = int(get_env_value(["OPENAI_MAX_RETRIES", "LLM_MAX_RETRIES"], "3"))
    timeout = int(get_env_value(["OPENAI_TIMEOUT_SECONDS", "LLM_TIMEOUT_SECONDS"], "60"))
    sleep_seconds = float(get_env_value(["OPENAI_SLEEP_SECONDS", "LLM_SLEEP_SECONDS"], "1.5"))

    rows, _fieldnames = read_csv_rows(input_csv)
    pending_rows = select_pending_rows(rows)
    candidate_map = collect_candidate_reasons(rows)

    rows_by_id = {id(row): dict(row) for row in rows}
    llm_mapped_count = 0

    for secondary_label, group_rows in group_rows_by_secondary_label(pending_rows).items():
        candidate_reasons = candidate_map.get(secondary_label)
        if not candidate_reasons:
            raise ValueError("No candidate reasons available for secondary label: %s" % secondary_label)

        for batch in batched(group_rows, batch_size):
            last_error = None
            for attempt in range(1, max_retries + 1):
                try:
                    response_text = call_openai_compatible(
                        secondary_label,
                        candidate_reasons,
                        batch,
                        api_key,
                        base_url,
                        model,
                        timeout,
                    )
                    reasons = parse_llm_results(
                        response_text,
                        candidate_reasons,
                        expected_count=len(batch),
                    )
                    updated_rows = apply_llm_results(batch, reasons)
                    for source_row, updated_row in zip(batch, updated_rows):
                        rows_by_id[id(source_row)] = updated_row
                    llm_mapped_count += len(updated_rows)
                    break
                except (urllib.error.URLError, socket.timeout, ValueError) as exc:
                    last_error = exc
                    if attempt >= max_retries:
                        raise RuntimeError(
                            "Failed to classify secondary label %s after %s attempts: %s"
                            % (secondary_label, max_retries, last_error)
                        ) from last_error
                    time.sleep(sleep_seconds * attempt)
            time.sleep(sleep_seconds)

    output_rows = [rows_by_id[id(row)] for row in rows]
    blank_count = sum(1 for row in output_rows if not normalize_cell(row.get("standardized_reason")))
    if blank_count:
        raise RuntimeError("There are still blank standardized_reason values after LLM fill: %s" % blank_count)

    write_csv_rows(output_csv, output_rows, OUTPUT_COLUMNS)
    summary = {
        "input_csv": str(Path(input_csv)),
        "output_csv": str(Path(output_csv)),
        "total_rows": len(rows),
        "pending_rows_before_fill": len(pending_rows),
        "llm_mapped_rows": llm_mapped_count,
        "blank_rows_after_fill": blank_count,
        "model": model,
        "base_url": base_url,
        "batch_size": batch_size,
        "candidate_reason_count": sum(len(values) for values in candidate_map.values()),
    }
    write_summary_json(summary_json, summary)
    return summary


def main():
    summary = fill_reason_mapping_seed()
    print("Input file:", summary["input_csv"])
    print("Output file:", summary["output_csv"])
    print("Total rows:", summary["total_rows"])
    print("Pending rows before fill:", summary["pending_rows_before_fill"])
    print("LLM mapped rows:", summary["llm_mapped_rows"])
    print("Blank rows after fill:", summary["blank_rows_after_fill"])
    print("Model:", summary["model"])
    print("Base URL:", summary["base_url"])


if __name__ == "__main__":
    main()
