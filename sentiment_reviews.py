# -*- coding: utf-8 -*-

from __future__ import annotations

import csv
import json
import os
import re
import time
import urllib.error
import urllib.request
from pathlib import Path


PROJECT_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = PROJECT_DIR / "outputs"
DEFAULT_INPUT_CSV = OUTPUT_DIR / "reviews_cleaned.csv"
DEFAULT_OUTPUT_CSV = OUTPUT_DIR / "reviews_sentiment.csv"
DEFAULT_ERROR_CSV = OUTPUT_DIR / "reviews_sentiment_errors.csv"
DEFAULT_SUMMARY_JSON = OUTPUT_DIR / "sentiment_summary.json"
DEFAULT_ENV_FILE = PROJECT_DIR / ".env"
DEFAULT_OPENAI_BASE_URL = "https://api.openai.com/v1"
PLACEHOLDER_CONFIG_VALUES = {
    "your_openai_compatible_api_key_here",
    "your_model_name_here",
    "https://your-openai-compatible-base-url/v1",
}

DIMENSION_VALUES = [
    "产品硬件",
    "产品体验",
    "服务物流",
    "价格价值",
    "混合问题",
    "无明显问题",
]

REQUIRED_INPUT_COLUMNS = [
    "commentId",
    "content",
    "review_type",
]

SENTIMENT_COLUMNS = [
    "sentiment_uid",
    "sentiment_label",
    "sentiment_dimension",
    "sentiment_reason",
    "sentiment_model",
]

ERROR_COLUMNS = [
    "sentiment_uid",
    "commentId",
    "review_type",
    "content",
    "error_message",
]

SYSTEM_PROMPT = """你是电商评论情感标注员。商品是小米 Redmi Buds 5 蓝牙耳机。
任务：只根据评论正文判断情感极性，不参考平台原始评分或好评/中评/差评标签。
标签定义：
1 = 正面、满意、推荐、中性偏满意、勉强接受、没有明确痛点。
0 = 明确负面、不满意、质量问题、功能故障、售后/物流/平台服务抱怨、后悔购买、劝退。
中性规则："一般""勉强能用""还行""能用"默认判 1；但如果同时出现明确痛点或抱怨，判 0。
平台服务规则：物流慢、客服差、售后差、包装破损等购物体验负面判 0，并标注为"服务物流"。
维度只能从以下枚举中单选：产品硬件、产品体验、服务物流、价格价值、混合问题、无明显问题。
reason 必须控制在 20 个中文字符以内。"""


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


def build_review_uid(row, row_number):
    comment_id = normalize_cell(row.get("commentId")) or "no_comment_id"
    review_type = normalize_cell(row.get("review_type")) or "unknown_type"
    source_row = normalize_cell(row.get("_source_row")) or str(row_number)
    return "%s|%s|%s" % (comment_id, review_type, source_row)


def read_csv_rows(path):
    with path.open("r", newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        missing = [name for name in REQUIRED_INPUT_COLUMNS if name not in (reader.fieldnames or [])]
        if missing:
            raise ValueError("输入文件缺少必要列: %s" % ", ".join(missing))
        return list(reader), list(reader.fieldnames or [])


def load_existing_uids(path):
    if not path.exists():
        return set()
    with path.open("r", newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        if "sentiment_uid" not in (reader.fieldnames or []):
            return set()
        return {normalize_cell(row.get("sentiment_uid")) for row in reader if normalize_cell(row.get("sentiment_uid"))}


def write_rows(path, rows, fieldnames):
    if not rows:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    file_exists = path.exists() and path.stat().st_size > 0
    with path.open("a", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        if not file_exists:
            writer.writeheader()
        for row in rows:
            writer.writerow({field: normalize_cell(row.get(field)) for field in fieldnames})


def build_prompt(contents):
    clean_contents = [normalize_cell(content) for content in contents]
    return (
        "请对下面 JSON 数组中的评论逐条判断情感，必须按输入顺序返回同样长度的 JSON 数组。"
        "不要输出序号、uid、Markdown 或解释性文字。\n\n"
        "每条输出对象格式："
        '{"label":0或1,"dimension":"产品硬件/产品体验/服务物流/价格价值/混合问题/无明显问题",'
        '"reason":"20个中文字符以内"}。\n\n'
        "评论数组：\n%s"
        % json.dumps(clean_contents, ensure_ascii=False)
    )


def build_openai_request_body(contents, model):
    return {
        "model": model,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": build_prompt(contents)},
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


def parse_llm_results(text, expected_count=None):
    parsed = extract_json_payload(text)
    if isinstance(parsed, dict) and isinstance(parsed.get("results"), list):
        parsed = parsed["results"]
    if not isinstance(parsed, list):
        raise ValueError("模型返回 JSON 必须是数组，或包含 results 数组")
    if expected_count is not None and len(parsed) != expected_count:
        raise ValueError("模型返回数量不匹配 expected=%s actual=%s" % (expected_count, len(parsed)))

    normalized = []
    for item in parsed:
        if not isinstance(item, dict):
            raise ValueError("模型返回数组元素必须是对象: %s" % item)
        label = item.get("label")
        if label not in (0, 1, "0", "1"):
            raise ValueError("情感标签必须是 0 或 1: %s" % item)
        dimension = normalize_cell(item.get("dimension"))
        if dimension not in DIMENSION_VALUES:
            raise ValueError("dimension 不在允许范围内: %s" % item)
        reason = normalize_cell(item.get("reason"))[:20]
        normalized.append(
            {
                "sentiment_label": int(label),
                "sentiment_dimension": dimension,
                "sentiment_reason": reason,
            }
        )
    return normalized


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


def call_openai_compatible(contents, api_key, base_url, model, timeout):
    request = urllib.request.Request(
        build_openai_chat_url(base_url),
        data=json.dumps(build_openai_request_body(contents, model), ensure_ascii=False).encode("utf-8"),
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


def batched(rows, batch_size):
    for index in range(0, len(rows), batch_size):
        yield rows[index : index + batch_size]


def build_output_row(row, sentiment, model):
    output = dict(row)
    output.update(sentiment)
    output["sentiment_model"] = model
    return output


def build_error_row(row, error_message):
    return {
        "sentiment_uid": row.get("sentiment_uid"),
        "commentId": row.get("commentId"),
        "review_type": row.get("review_type"),
        "content": row.get("content"),
        "error_message": error_message,
    }


def analyze_sentiment(
    input_csv=DEFAULT_INPUT_CSV,
    output_csv=DEFAULT_OUTPUT_CSV,
    error_csv=DEFAULT_ERROR_CSV,
    summary_json=DEFAULT_SUMMARY_JSON,
):
    config = get_llm_config()
    api_key = config["api_key"]
    model = config["model"]
    base_url = config["base_url"]
    batch_size = int(get_env_value(["OPENAI_BATCH_SIZE", "LLM_BATCH_SIZE"], "10"))
    max_retries = int(get_env_value(["OPENAI_MAX_RETRIES", "LLM_MAX_RETRIES"], "3"))
    timeout = int(get_env_value(["OPENAI_TIMEOUT_SECONDS", "LLM_TIMEOUT_SECONDS"], "60"))
    sleep_seconds = float(get_env_value(["OPENAI_SLEEP_SECONDS", "LLM_SLEEP_SECONDS"], "1.5"))
    limit = int(get_env_value(["OPENAI_LIMIT", "LLM_LIMIT"], "0"))

    rows, input_fields = read_csv_rows(Path(input_csv))
    for index, row in enumerate(rows, start=1):
        row["sentiment_uid"] = build_review_uid(row, index)

    existing_uids = load_existing_uids(Path(output_csv))
    pending_rows = [row for row in rows if row["sentiment_uid"] not in existing_uids]
    if limit > 0:
        pending_rows = pending_rows[:limit]

    output_fields = input_fields + SENTIMENT_COLUMNS
    analyzed_count = 0
    error_count = 0

    for batch in batched(pending_rows, batch_size):
        last_error = None
        contents = [row.get("content") for row in batch]
        for attempt in range(1, max_retries + 1):
            try:
                response_text = call_openai_compatible(contents, api_key, base_url, model, timeout)
                results = parse_llm_results(response_text, expected_count=len(batch))
                output_rows = [
                    build_output_row(row, sentiment, model)
                    for row, sentiment in zip(batch, results)
                ]

                write_rows(Path(output_csv), output_rows, output_fields)
                analyzed_count += len(output_rows)
                break
            except (urllib.error.URLError, ValueError) as exc:
                last_error = exc
                if attempt >= max_retries:
                    error_rows = [build_error_row(row, str(last_error)) for row in batch]
                    write_rows(Path(error_csv), error_rows, ERROR_COLUMNS)
                    error_count += len(error_rows)
                else:
                    time.sleep(sleep_seconds * attempt)
        time.sleep(sleep_seconds)

    summary = {
        "input_csv": str(input_csv),
        "output_csv": str(output_csv),
        "error_csv": str(error_csv),
        "total_input_rows": len(rows),
        "skipped_existing_rows": len(existing_uids),
        "pending_rows_this_run": len(pending_rows),
        "analyzed_rows_this_run": analyzed_count,
        "error_rows_this_run": error_count,
        "model": model,
        "base_url": base_url,
        "batch_size": batch_size,
        "limit": limit,
        "dimension_values": DIMENSION_VALUES,
    }
    Path(summary_json).write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary


def main():
    summary = analyze_sentiment()
    print("输入文件: %s" % summary["input_csv"])
    print("输出文件: %s" % summary["output_csv"])
    print("错误文件: %s" % summary["error_csv"])
    print("输入总行数: %s" % summary["total_input_rows"])
    print("本次跳过已完成行数: %s" % summary["skipped_existing_rows"])
    print("本次待分析行数: %s" % summary["pending_rows_this_run"])
    print("本次成功分析行数: %s" % summary["analyzed_rows_this_run"])
    print("本次失败行数: %s" % summary["error_rows_this_run"])
    print("模型: %s" % summary["model"])
    print("接口: %s" % summary["base_url"])


if __name__ == "__main__":
    main()
