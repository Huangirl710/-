# -*- coding: utf-8 -*-

from __future__ import annotations

import csv
import json
import os
import re
import socket
import time
import urllib.error
import urllib.request
from pathlib import Path


PROJECT_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = PROJECT_DIR / "outputs"
DEFAULT_INPUT_CSV = OUTPUT_DIR / "reviews_negative_intensity.csv"
DEFAULT_OUTPUT_CSV = OUTPUT_DIR / "reviews_ux_labels.csv"
DEFAULT_ERROR_CSV = OUTPUT_DIR / "reviews_ux_label_errors.csv"
DEFAULT_SUMMARY_JSON = OUTPUT_DIR / "ux_label_summary.json"
DEFAULT_ENV_FILE = PROJECT_DIR / ".env"
DEFAULT_OPENAI_BASE_URL = "https://api.openai.com/v1"
PLACEHOLDER_CONFIG_VALUES = {
    "your_openai_compatible_api_key_here",
    "your_model_name_here",
    "https://your-openai-compatible-base-url/v1",
}

LABEL_LIBRARY = {
    "产品硬件": ["连接与稳定性", "电池与续航", "佩戴与人体工学", "材质与品控"],
    "声音表现": ["音质体验", "底噪与杂音", "降噪与通透"],
    "产品体验": ["交互控制", "软件与生态", "麦克风与通话"],
    "服务与履约": ["售后响应", "物流与包装"],
    "价格价值": ["价格变动", "性价比预期"],
}

UX_LABEL_COLUMNS = [
    "ux_primary_label",
    "ux_secondary_label",
    "ux_label_reason",
]

ERROR_COLUMNS = [
    "sentiment_uid",
    "commentId",
    "review_type",
    "content",
    "error_message",
]


def normalize_cell(value):
    if value is None:
        return ""
    return str(value).strip()


def get_env_value(names, default=""):
    for name in names:
        value = os.environ.get(name)
        if value:
            return value
    return default


def strip_env_value(value):
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
        return value[1:-1]
    return value


def load_env_file(path=DEFAULT_ENV_FILE):
    path = Path(path)
    if not path.exists():
        return

    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        if "=" not in line:
            continue

        name, value = line.split("=", 1)
        name = name.strip()
        value = strip_env_value(value)
        if name and not os.environ.get(name):
            os.environ[name] = value


def default_api_base_url():
    return get_env_value(["OPENAI_BASE_URL", "LLM_BASE_URL"], DEFAULT_OPENAI_BASE_URL).rstrip("/")


def is_missing_config_value(value):
    return not value or value in PLACEHOLDER_CONFIG_VALUES


def get_llm_config(env_path=DEFAULT_ENV_FILE):
    load_env_file(env_path)

    api_key = get_env_value(["OPENAI_API_KEY", "LLM_API_KEY"])
    if is_missing_config_value(api_key):
        raise RuntimeError("请先设置环境变量 OPENAI_API_KEY 或 LLM_API_KEY")

    model = get_env_value(["OPENAI_MODEL", "LLM_MODEL"])
    if is_missing_config_value(model):
        raise RuntimeError("请先设置环境变量 OPENAI_MODEL 或 LLM_MODEL")

    base_url = default_api_base_url()
    if is_missing_config_value(base_url):
        raise RuntimeError("请先设置环境变量 OPENAI_BASE_URL 或 LLM_BASE_URL")

    return {
        "api_key": api_key,
        "model": model,
        "base_url": base_url,
    }


def read_csv_rows(path):
    with Path(path).open("r", newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        fieldnames = list(reader.fieldnames or [])
        missing = [
            name
            for name in ["sentiment_uid", "sentiment_label", "content", "negative_intensity_score"]
            if name not in fieldnames
        ]
        if missing:
            raise ValueError("输入文件缺少必要列: %s" % ", ".join(missing))
        return list(reader), fieldnames


def select_rows_for_labeling(rows):
    return [
        row
        for row in rows
        if normalize_cell(row.get("sentiment_label")) == "0"
        and normalize_cell(row.get("negative_intensity_score"))
    ]


def load_existing_uids(path):
    path = Path(path)
    if not path.exists():
        return set()
    with path.open("r", newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        if "sentiment_uid" not in (reader.fieldnames or []):
            return set()
        return {
            normalize_cell(row.get("sentiment_uid"))
            for row in reader
            if normalize_cell(row.get("sentiment_uid"))
        }


def write_rows(path, rows, fieldnames):
    if not rows:
        return
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    file_exists = path.exists() and path.stat().st_size > 0
    with path.open("a", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        if not file_exists:
            writer.writeheader()
        for row in rows:
            writer.writerow({field: normalize_cell(row.get(field)) for field in fieldnames})


def build_prompt(content):
    content = normalize_cell(content)
    return f"""你是一个电商客户体验专家。请对以下【负面评价】进行深度诊断，并将其映射到标准的产品迭代标签库中。

【约束铁律】（必须严格遵守）：
1. 只能从下方的标签库中选择一个最精准的一级与二级标签，绝对禁止自行创造新标签。
2. 如果评价同时涉及多个问题，请选择对用户使用影响最大、情绪最强的主痛点。
3. 严格返回 JSON 格式，不要有任何多余的解释说明。

【产品体验缺陷标签库】：
- 产品硬件：连接与稳定性, 电池与续航, 佩戴与人体工学, 材质与品控
- 声音表现：音质体验, 底噪与杂音, 降噪与通透
- 产品体验：交互控制, 软件与生态, 麦克风与通话
- 服务与履约：售后响应, 物流与包装
- 价格价值：价格变动, 性价比预期

【输出 JSON 字段规范】：
{{
  "ux_primary_label": "必须是上述5个一级标签之一",
  "ux_secondary_label": "必须是上述对应的一级标签下的二级标签",
  "ux_label_reason": "20个字以内的极简痛点摘要"
}}

评价内容：{content}
"""


def build_openai_request_body(content, model):
    return {
        "model": model,
        "messages": [
            {"role": "user", "content": build_prompt(content)},
        ],
        "temperature": 0,
    }


def build_openai_chat_url(base_url):
    base_url = base_url.rstrip("/")
    if base_url.endswith("/chat/completions"):
        return base_url
    return "%s/chat/completions" % base_url


def extract_json_payload(text):
    text = normalize_cell(text)
    if not text:
        raise ValueError("模型返回为空")

    fenced = re.search(r"```(?:json)?\s*(.*?)\s*```", text, flags=re.DOTALL | re.IGNORECASE)
    if fenced:
        text = fenced.group(1).strip()

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        starts = [index for index in (text.find("["), text.find("{")) if index >= 0]
        start = min(starts) if starts else -1
        end = max(text.rfind("]"), text.rfind("}"))
        if start < 0 or end < start:
            raise
        return json.loads(text[start : end + 1])


def parse_llm_results(text):
    parsed = extract_json_payload(text)
    if isinstance(parsed, list):
        if len(parsed) != 1:
            raise ValueError("单条标签映射只允许返回 1 个对象: %s" % parsed)
        parsed = parsed[0]
    if not isinstance(parsed, dict):
        raise ValueError("模型返回 JSON 必须是对象: %s" % parsed)

    primary = normalize_cell(parsed.get("ux_primary_label"))
    secondary = normalize_cell(parsed.get("ux_secondary_label"))
    reason = normalize_cell(parsed.get("ux_label_reason", parsed.get("reason")))[:20]

    if primary not in LABEL_LIBRARY:
        raise ValueError("一级标签不在标签库中: %s" % parsed)
    if secondary not in LABEL_LIBRARY[primary]:
        raise ValueError("二级标签不属于对应一级标签: %s" % parsed)
    if not reason:
        raise ValueError("ux_label_reason 不能为空: %s" % parsed)

    return {
        "ux_primary_label": primary,
        "ux_secondary_label": secondary,
        "ux_label_reason": reason,
    }


def normalize_openai_message_content(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        texts = []
        for item in content:
            if isinstance(item, dict):
                texts.append(normalize_cell(item.get("text")))
            else:
                texts.append(normalize_cell(item))
        return "".join(texts)
    return normalize_cell(content)


def parse_openai_response(data):
    choices = data.get("choices") or []
    if not choices:
        raise ValueError("OpenAI 兼容响应缺少 choices")
    message = choices[0].get("message") or {}
    text = normalize_openai_message_content(message.get("content"))
    if not text:
        raise ValueError("OpenAI 兼容响应缺少 message.content")
    return text


def call_openai_compatible(content, api_key, base_url, model, timeout):
    request = urllib.request.Request(
        build_openai_chat_url(base_url),
        data=json.dumps(build_openai_request_body(content, model), ensure_ascii=False).encode("utf-8"),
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
        raise ValueError("OpenAI 兼容 API HTTP %s: %s" % (exc.code, error_body)) from exc

    return parse_openai_response(data)


def build_output_row(row, ux_label, model):
    output = dict(row)
    output.update(ux_label)
    return output


def build_error_row(row, error_message):
    return {
        "sentiment_uid": row.get("sentiment_uid"),
        "commentId": row.get("commentId"),
        "review_type": row.get("review_type"),
        "content": row.get("content"),
        "error_message": error_message,
    }


def analyze_ux_labels(
    input_csv=DEFAULT_INPUT_CSV,
    output_csv=DEFAULT_OUTPUT_CSV,
    error_csv=DEFAULT_ERROR_CSV,
    summary_json=DEFAULT_SUMMARY_JSON,
):
    config = get_llm_config()
    api_key = config["api_key"]
    model = config["model"]
    base_url = config["base_url"]
    max_retries = int(get_env_value(["OPENAI_MAX_RETRIES", "LLM_MAX_RETRIES"], "3"))
    timeout = int(get_env_value(["OPENAI_TIMEOUT_SECONDS", "LLM_TIMEOUT_SECONDS"], "60"))
    sleep_seconds = float(get_env_value(["OPENAI_SLEEP_SECONDS", "LLM_SLEEP_SECONDS"], "1.5"))
    limit = int(get_env_value(["OPENAI_LIMIT", "LLM_LIMIT"], "0"))

    rows, input_fields = read_csv_rows(Path(input_csv))
    labelable_rows = select_rows_for_labeling(rows)

    existing_uids = load_existing_uids(Path(output_csv))
    pending_rows = [
        row
        for row in labelable_rows
        if normalize_cell(row.get("sentiment_uid")) not in existing_uids
    ]
    if limit > 0:
        pending_rows = pending_rows[:limit]

    output_fields = input_fields + UX_LABEL_COLUMNS
    analyzed_count = 0
    error_count = 0
    retryable_errors = (urllib.error.URLError, ValueError, TimeoutError, socket.timeout)

    for row in pending_rows:
        last_error = None
        for attempt in range(1, max_retries + 1):
            try:
                response_text = call_openai_compatible(
                    row.get("content"),
                    api_key,
                    base_url,
                    model,
                    timeout,
                )
                ux_label = parse_llm_results(response_text)
                write_rows(Path(output_csv), [build_output_row(row, ux_label, model)], output_fields)
                analyzed_count += 1
                break
            except retryable_errors as exc:
                last_error = exc
                if attempt >= max_retries:
                    write_rows(Path(error_csv), [build_error_row(row, str(last_error))], ERROR_COLUMNS)
                    error_count += 1
                else:
                    time.sleep(sleep_seconds * attempt)
        time.sleep(sleep_seconds)

    summary = {
        "input_csv": str(input_csv),
        "output_csv": str(output_csv),
        "error_csv": str(error_csv),
        "total_input_rows": len(rows),
        "labelable_rows_total": len(labelable_rows),
        "skipped_existing_rows": len(existing_uids),
        "pending_rows_this_run": len(pending_rows),
        "analyzed_rows_this_run": analyzed_count,
        "error_rows_this_run": error_count,
        "model": model,
        "base_url": base_url,
        "limit": limit,
        "label_library": LABEL_LIBRARY,
    }
    Path(summary_json).write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary


def main():
    summary = analyze_ux_labels()
    print("输入文件: %s" % summary["input_csv"])
    print("输出文件: %s" % summary["output_csv"])
    print("错误文件: %s" % summary["error_csv"])
    print("输入总行数: %s" % summary["total_input_rows"])
    print("待打标签总行数: %s" % summary["labelable_rows_total"])
    print("本次跳过已完成行数: %s" % summary["skipped_existing_rows"])
    print("本次待分析行数: %s" % summary["pending_rows_this_run"])
    print("本次成功分析行数: %s" % summary["analyzed_rows_this_run"])
    print("本次失败行数: %s" % summary["error_rows_this_run"])
    print("模型: %s" % summary["model"])
    print("接口: %s" % summary["base_url"])


if __name__ == "__main__":
    main()
