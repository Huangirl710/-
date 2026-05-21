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
DEFAULT_INPUT_CSV = OUTPUT_DIR / "reviews_sentiment.csv"
DEFAULT_OUTPUT_CSV = OUTPUT_DIR / "reviews_negative_intensity.csv"
DEFAULT_ERROR_CSV = OUTPUT_DIR / "reviews_negative_intensity_errors.csv"
DEFAULT_SUMMARY_JSON = OUTPUT_DIR / "negative_intensity_summary.json"
DEFAULT_ENV_FILE = PROJECT_DIR / ".env"
DEFAULT_OPENAI_BASE_URL = "https://api.openai.com/v1"
PLACEHOLDER_CONFIG_VALUES = {
    "your_openai_compatible_api_key_here",
    "your_model_name_here",
    "https://your-openai-compatible-base-url/v1",
}

INTENSITY_COLUMNS = [
    "negative_intensity_score",
    "negative_intensity_level",
    "negative_intensity_reason",
    "negative_intensity_model",
]

ERROR_COLUMNS = [
    "sentiment_uid",
    "commentId",
    "review_type",
    "content",
    "error_message",
]

INTENSITY_LEVEL_BY_SCORE = {
    1: "边缘摩擦",
    2: "预期落差",
    3: "核心痛点",
    4: "致命故障",
    5: "品牌危机",
}
INTENSITY_LEVEL_VALUES = list(INTENSITY_LEVEL_BY_SCORE.values())

SYSTEM_PROMPT = """你是电商耳机负面评论强度分级员。评论对象是小米 Redmi Buds 5 蓝牙耳机。
任务：只根据评论正文，按照“行为意图 + 功能受损度 + 情绪特征”三维标准，对负面情感强度进行 1-5 分评定。
不要参考平台原始评分、好评/中评/差评标签、已有情感标签或已有情感原因。

输出要求：
1. 必须按输入顺序返回同样长度的 JSON 数组。
2. 每个输出对象必须包含 intensity_score、intensity_level、reason。
3. intensity_score 只能是 1、2、3、4、5 的整数。
4. intensity_level 只能是：边缘摩擦、预期落差、核心痛点、致命故障、品牌危机。
5. reason 必须控制在 20 个中文字符以内。
6. 不要输出序号、uid、Markdown、解释性文字或多余字段。

评分标准：
【1分】边缘摩擦
功能受损：核心功能完好，仅存在边缘设计的微小瑕疵，如外壳容易沾指纹、缝隙稍大、包装盒有点软。
行为与情绪：情绪平稳，带有建议性质。用户虽然指出缺点，但明确表示接受，或者觉得对得起这个价位。

【2分】预期落差
功能受损：核心功能可用，但特定场景或特定参数未达用户预期，如降噪没有宣传的那么强、音质略显单薄、续航比预期短。
行为与情绪：情绪是失望、吐槽。觉得产品不够完美，但依然会继续日常使用，没有退货念头。

【3分】核心痛点
功能受损：耳机的核心基础体验受到明确损害，直接影响正常使用感受，如偶尔断连/卡顿、有明显电流底噪、佩戴半小时以上耳朵痛。
行为与情绪：情绪是烦躁、抱怨。用户在正常使用中频频被打断或感到不适，体验大打折扣。

【4分】致命故障
功能受损：发生硬性故障，导致产品直接瘫痪或大部分功能无法使用，如单耳彻底没声音、充电仓充不进电、完全连不上蓝牙。
行为与情绪：情绪是愤怒、感觉被骗。用户失去对产品的信任，明确表达无法继续使用，并在寻求售后解决。

【5分】品牌危机
功能受损与特殊场景：遭遇安全隐患，如发烫、异味、过敏，或者遭遇极其恶劣的售后/客服推诿。
行为与情绪：情绪是极度愤怒、敌意。用户不仅自己要求立刻退货退款，还带有极强攻击性，出现爆粗口、拉踩，并强烈劝退其他潜在买家，如避雷、千万别买。

如果一条评论同时满足多个等级，按更严重的等级判定。"""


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
            for name in ["sentiment_uid", "sentiment_label", "content"]
            if name not in fieldnames
        ]
        if missing:
            raise ValueError("输入文件缺少必要列: %s" % ", ".join(missing))
        return list(reader), fieldnames


def select_negative_rows(rows):
    return [row for row in rows if normalize_cell(row.get("sentiment_label")) == "0"]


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


def build_prompt(contents):
    clean_contents = [normalize_cell(content) for content in contents]
    return (
        "请对下面 JSON 数组中的负面评论逐条评定负面情感强度，必须按输入顺序返回同样长度的 JSON 数组。"
        "不要输出序号、uid、Markdown 或解释性文字。\n\n"
        "每条输出对象格式："
        '{"intensity_score":1到5的整数,"intensity_level":"边缘摩擦/预期落差/核心痛点/致命故障/品牌危机",'
        '"reason":"20个中文字符以内"}。\n\n'
        "负面评论数组：\n%s"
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


def parse_score(value, item):
    try:
        score = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("强度分数必须是 1-5 的整数: %s" % item) from exc
    if score not in INTENSITY_LEVEL_BY_SCORE:
        raise ValueError("强度分数必须在 1-5 范围内: %s" % item)
    return score


def parse_llm_results(text, expected_count=None):
    parsed = extract_json_payload(text)
    if isinstance(parsed, dict) and isinstance(parsed.get("results"), list):
        parsed = parsed["results"]
    if not isinstance(parsed, list):
        raise ValueError("模型返回 JSON 必须是数组，或包含 results 数组")
    if expected_count is not None and len(parsed) != expected_count:
        raise ValueError("模型返回数量不匹配: expected=%s actual=%s" % (expected_count, len(parsed)))

    normalized = []
    for item in parsed:
        if not isinstance(item, dict):
            raise ValueError("模型返回数组元素必须是对象: %s" % item)

        score = parse_score(
            item.get("intensity_score", item.get("score", item.get("label"))),
            item,
        )
        level = normalize_cell(item.get("intensity_level", item.get("level")))
        expected_level = INTENSITY_LEVEL_BY_SCORE[score]
        if level not in INTENSITY_LEVEL_VALUES:
            raise ValueError("强度等级不在允许范围内: %s" % item)
        if level != expected_level:
            raise ValueError("强度分数与等级不匹配: %s" % item)

        reason = normalize_cell(item.get("reason"))[:20]
        normalized.append(
            {
                "negative_intensity_score": score,
                "negative_intensity_level": level,
                "negative_intensity_reason": reason,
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


def build_output_row(row, intensity, model):
    output = dict(row)
    output.update(intensity)
    output["negative_intensity_model"] = model
    return output


def build_error_row(row, error_message):
    return {
        "sentiment_uid": row.get("sentiment_uid"),
        "commentId": row.get("commentId"),
        "review_type": row.get("review_type"),
        "content": row.get("content"),
        "error_message": error_message,
    }


def analyze_negative_intensity(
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
    negative_rows = select_negative_rows(rows)

    existing_uids = load_existing_uids(Path(output_csv))
    pending_rows = [
        row
        for row in negative_rows
        if normalize_cell(row.get("sentiment_uid")) not in existing_uids
    ]
    if limit > 0:
        pending_rows = pending_rows[:limit]

    output_fields = input_fields + INTENSITY_COLUMNS
    analyzed_count = 0
    error_count = 0
    retryable_errors = (urllib.error.URLError, ValueError, TimeoutError, socket.timeout)

    for batch in batched(pending_rows, batch_size):
        last_error = None
        contents = [row.get("content") for row in batch]
        for attempt in range(1, max_retries + 1):
            try:
                response_text = call_openai_compatible(contents, api_key, base_url, model, timeout)
                results = parse_llm_results(response_text, expected_count=len(batch))
                output_rows = [
                    build_output_row(row, intensity, model)
                    for row, intensity in zip(batch, results)
                ]
                write_rows(Path(output_csv), output_rows, output_fields)
                analyzed_count += len(output_rows)
                break
            except retryable_errors as exc:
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
        "negative_rows_total": len(negative_rows),
        "skipped_existing_rows": len(existing_uids),
        "pending_rows_this_run": len(pending_rows),
        "analyzed_rows_this_run": analyzed_count,
        "error_rows_this_run": error_count,
        "model": model,
        "base_url": base_url,
        "batch_size": batch_size,
        "limit": limit,
        "intensity_levels": INTENSITY_LEVEL_BY_SCORE,
    }
    Path(summary_json).write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary


def main():
    summary = analyze_negative_intensity()
    print("输入文件: %s" % summary["input_csv"])
    print("输出文件: %s" % summary["output_csv"])
    print("错误文件: %s" % summary["error_csv"])
    print("输入总行数: %s" % summary["total_input_rows"])
    print("负面评论总行数: %s" % summary["negative_rows_total"])
    print("本次跳过已完成行数: %s" % summary["skipped_existing_rows"])
    print("本次待分析行数: %s" % summary["pending_rows_this_run"])
    print("本次成功分析行数: %s" % summary["analyzed_rows_this_run"])
    print("本次失败行数: %s" % summary["error_rows_this_run"])
    print("模型: %s" % summary["model"])
    print("接口: %s" % summary["base_url"])


if __name__ == "__main__":
    main()
