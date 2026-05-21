# -*- coding: utf-8 -*-

from __future__ import annotations

import csv
import html
import json
import re
from collections import Counter
from datetime import datetime
from pathlib import Path

from openpyxl import load_workbook


INPUT_REQUIRED_COLUMNS = [
    "commentId",
    "creationTime",
    "nickname",
    "referenceName",
    "score",
    "content",
]

OUTPUT_COLUMNS = [
    "commentId",
    "creationTime",
    "nickname",
    "referenceName",
    "userLevelId",
    "isPlus",
    "score",
    "content",
]

PLACEHOLDER_TEXTS = {
    "此用户未填写评价内容",
    "此用户未及时填写评价内容",
    "系统默认好评",
}

LONG_TEXT_MIN_SEMANTIC_LENGTH = 20

PRODUCT_KEYWORD_GROUPS = {
    "device_identity": {
        "耳机",
        "蓝牙耳机",
        "buds",
        "redmi",
        "redmibuds",
        "redmi buds",
        "小米",
        "红米",
    },
    "connectivity": {
        "蓝牙",
        "连接",
        "配对",
        "断连",
        "断联",
        "断开",
        "掉线",
        "卡顿",
        "延迟",
        "延时",
        "稳定性",
        "兼容",
        "没声音",
        "无声",
        "单耳没声",
        "时断时续",
        "断触",
    },
    "sound_quality": {
        "音质",
        "音效",
        "音色",
        "声音",
        "听歌",
        "低音",
        "高音",
        "人声",
        "三频",
        "声场",
        "解析力",
        "漏音",
        "杂音",
        "底噪",
        "电流声",
        "听诊器效应",
        "轰头",
        "闷",
        "沙沙声",
        "滋滋声",
        "破音",
        "爆音",
    },
    "noise_control": {
        "降噪",
        "主动降噪",
        "通透",
        "透传",
        "环境音",
        "风噪",
        "风躁",
        "风大",
        "降噪模式",
        "通透模式",
        "anc",
    },
    "battery_and_charging": {
        "续航",
        "电量",
        "电池",
        "充电",
        "充电仓",
        "充电盒",
        "充不进电",
        "跳电",
        "虚标",
        "耐用",
        "快充",
    },
    "fit_and_comfort": {
        "佩戴",
        "耳朵",
        "左耳",
        "右耳",
        "单耳",
        "双耳",
        "耳塞",
        "耳帽",
        "入耳",
        "半入耳",
        "贴合",
        "松动",
        "脱落",
        "硌耳",
        "压耳",
    },
    "calls_and_mics": {
        "通话",
        "麦克风",
        "收音",
        "语音",
        "降噪麦",
        "通话质量",
    },
    "controls_and_experience": {
        "触控",
        "触摸",
        "双击",
        "切歌",
        "操作",
        "手势",
        "点击",
        "响应",
        "唤醒",
        "游戏模式",
        "暂停",
        "自动暂停",
        "误触",
        "跳绳",
        "运动",
        "出汗",
        "app",
        "小爱同学",
        "固件升级",
        "弹窗",
    },
    "build_quality": {
        "做工",
        "品控",
        "外壳",
        "外观",
        "仓盖",
        "盒盖",
        "异响",
        "塑料感",
        "廉价感",
        "吸灰",
        "缝隙",
        "划痕",
        "掉漆",
    },
    "usage_scenarios": {
        "地铁",
        "公交",
        "通勤",
        "骑行",
    },
    "ecosystem_and_comparison": {
        "小米手机",
        "苹果",
        "airpods",
        "华强北",
        "百元机",
        "平替",
    },
    "accessories_and_after_sales": {
        "保护套",
        "套子",
        "送的线",
        "运费险",
        "差价",
    },
}

PRODUCT_KEYWORDS = {
    keyword
    for keywords in PRODUCT_KEYWORD_GROUPS.values()
    for keyword in keywords
}

PLATFORM_PRESERVE_KEYWORDS = {
    "京东",
    "客服",
    "快递",
    "物流",
    "配送",
    "送货",
    "发货",
    "包装",
    "保价",
    "价保",
    "售后",
    "退货",
    "换货",
    "自营",
    "快递员",
    "平台",
    "商家",
    "店家",
}

APPEND_SPLIT_RE = re.compile(r"\s*\|\s*(?:\[追评\]|追评)\s*[:：]\s*", re.IGNORECASE)
APPEND_TIME_RE = re.compile(
    r"^\s*[\(\[]?(?P<ts>20\d{2}[/-]\d{1,2}[/-]\d{1,2}(?:\s+\d{1,2}:\d{2}(?::\d{2})?)?)[\)\]]?\s*(?:[，,。:：-]\s*)?(?P<rest>.*)$"
)
HTML_TAG_RE = re.compile(r"<[^>]+>")
URL_RE = re.compile(r"(?:https?://|www\.)\S+", re.IGNORECASE)
INVISIBLE_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060\ufeff]")
CONTROL_RE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
GARBLED_RE = re.compile(r"(?:\ufffd|锟斤拷)+")
CONTACT_PREFIX_RE = re.compile(
    r"(?:微信|v信|vx|qq|QQ|扣扣|联系|加我|私聊)[:：\s-]*[A-Za-z0-9_-]{5,}",
    re.IGNORECASE,
)
PHONE_RE = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")
REPEATED_PUNCT_RE = re.compile(r"([。！？!?、；;，,~～…])\1+")
SEMANTIC_CHAR_RE = re.compile(r"[0-9A-Za-z\u4e00-\u9fff]")


def normalize_cell(value):
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    return str(value).strip()


def is_missing_text(value):
    normalized = normalize_cell(value).strip().lower()
    return normalized in {"", "nan", "none", "null"}


def normalize_content(text):
    text = normalize_cell(text)
    if not text:
        return ""

    text = html.unescape(text)
    text = HTML_TAG_RE.sub(" ", text)
    text = INVISIBLE_RE.sub("", text)
    text = CONTROL_RE.sub(" ", text)
    text = URL_RE.sub(" ", text)
    text = CONTACT_PREFIX_RE.sub(" ", text)
    text = PHONE_RE.sub(" ", text)
    text = GARBLED_RE.sub(" ", text)
    text = text.replace("\r", " ").replace("\n", " ")
    text = REPEATED_PUNCT_RE.sub(r"\1", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def semantic_length(text):
    normalized = normalize_content(text)
    return sum(1 for ch in normalized if SEMANTIC_CHAR_RE.match(ch))


def normalize_match_text(text):
    return re.sub(r"\s+", "", normalize_content(text)).lower()


def is_placeholder_text(text):
    return normalize_match_text(text) in PLACEHOLDER_TEXTS


def extract_append_review_time(text):
    original = normalize_cell(text)
    if not original:
        return "", ""

    match = APPEND_TIME_RE.match(original)
    if not match:
        return "", original

    review_time = match.group("ts").strip()
    remainder = match.group("rest").strip()
    if not remainder:
        return "", original
    return review_time, remainder


def split_review_content(text, source_creation_time=""):
    original = normalize_cell(text)
    if not original:
        return []

    parts = APPEND_SPLIT_RE.split(original, maxsplit=1)
    if len(parts) != 2:
        return [
            {
                "review_type": "初评",
                "content": original,
                "review_time": normalize_cell(source_creation_time),
                "review_time_status": "initial_review_time",
            }
        ]

    initial_text = parts[0].strip()
    append_text = parts[1].strip()
    append_review_time, append_text = extract_append_review_time(append_text)
    records = []

    if initial_text:
        records.append(
            {
                "review_type": "初评",
                "content": initial_text,
                "review_time": normalize_cell(source_creation_time),
                "review_time_status": "initial_review_time",
            }
        )
    if append_text:
        records.append(
            {
                "review_type": "追评",
                "content": append_text,
                "review_time": append_review_time,
                "review_time_status": (
                    "parsed_append_time" if append_review_time else "append_time_missing_in_source"
                ),
            }
        )

    return records or [
        {
            "review_type": "初评",
            "content": original,
            "review_time": normalize_cell(source_creation_time),
            "review_time_status": "initial_review_time",
        }
    ]


def find_keyword_hits(text, keywords):
    normalized = normalize_content(text).lower()
    if not normalized:
        return []
    hits = {keyword for keyword in keywords if keyword.lower() in normalized}
    return sorted(hits)


def join_hits(hits):
    return " | ".join(hits)


def build_raw_dedup_key(nickname, content):
    return normalize_cell(nickname).lower(), normalize_cell(content)


def classify_relevance(text):
    text_length = semantic_length(text)
    product_hits = find_keyword_hits(text, PRODUCT_KEYWORDS)
    platform_hits = find_keyword_hits(text, PLATFORM_PRESERVE_KEYWORDS)

    if text_length < LONG_TEXT_MIN_SEMANTIC_LENGTH:
        return "keep", ""

    if product_hits:
        return "keep", ""

    if platform_hits:
        return "manual_review", "platform_only_long_text_without_product_keyword"

    return "remove", "irrelevant_long_text_without_whitelist"


def summarize_step_counts(before, removed, after, added=0, changed=0):
    return {
        "before": before,
        "removed": removed,
        "added": added,
        "changed": changed,
        "after": after,
    }


def iter_sheet_rows(xlsx_path: Path, sheet_name: str = "Sheet1"):
    wb = load_workbook(xlsx_path, read_only=True, data_only=True)
    try:
        ws = wb[sheet_name]
        rows = ws.iter_rows(values_only=True)
        header = [normalize_cell(value) for value in next(rows)]
        missing = [col for col in INPUT_REQUIRED_COLUMNS if col not in header]
        if missing:
            raise ValueError("缺少必要列: %s" % ", ".join(missing))

        index = {name: pos for pos, name in enumerate(header)}
        for row_num, raw_row in enumerate(rows, start=2):
            item = {}
            for name in OUTPUT_COLUMNS:
                pos = index.get(name)
                item[name] = raw_row[pos] if pos is not None and pos < len(raw_row) else None
            item["_source_row"] = row_num
            yield item
    finally:
        wb.close()


def build_row_snapshot(
    row,
    review_type,
    original_content,
    fragment_content,
    review_time,
    review_time_status,
):
    snapshot = dict(row)
    snapshot["source_creationTime"] = normalize_cell(row.get("creationTime"))
    snapshot["creationTime"] = normalize_cell(review_time)
    snapshot["review_time_status"] = review_time_status
    snapshot["review_type"] = review_type
    snapshot["content_original"] = fragment_content
    snapshot["content_before_cleaning"] = fragment_content
    snapshot["content"] = fragment_content
    snapshot["product_keyword_hits"] = ""
    snapshot["platform_preserve_hits"] = ""
    return snapshot


def mark_removed(row, removed_rows, removed_reason_counter, reason):
    removed_reason_counter[reason] += 1
    row["drop_reason"] = reason
    removed_rows.append(row)


def build_removed_export_rows(removed_rows):
    export_rows = []
    for row in removed_rows:
        export_rows.append(dict(row, content=normalize_cell(row.get("content_original"))))
    return export_rows


def clean_reviews(xlsx_path: Path, output_dir: Path, sheet_name: str = "Sheet1"):
    output_dir.mkdir(parents=True, exist_ok=True)

    total_rows = 0
    rows_after_step1 = 0
    rows_after_split = 0
    split_source_rows = 0
    content_changed = 0
    step1_removed = 0
    step3_changed = 0
    step4_removed = 0
    step5_removed = 0
    step5_manual_review = 0
    append_records = 0
    append_time_parsed_count = 0
    append_time_missing_count = 0

    base_rows = []
    kept_rows = []
    manual_review_rows = []
    removed_rows = []
    removed_reason_counter = Counter()
    manual_review_reason_counter = Counter()
    seen_raw = set()

    for row in iter_sheet_rows(xlsx_path, sheet_name=sheet_name):
        total_rows += 1
        original_content = normalize_cell(row.get("content"))
        snapshot = build_row_snapshot(
            row=row,
            review_type="初评",
            original_content=original_content,
            fragment_content=original_content,
            review_time=normalize_cell(row.get("creationTime")),
            review_time_status="source_row_creation_time",
        )

        if is_missing_text(original_content):
            mark_removed(snapshot, removed_rows, removed_reason_counter, "missing_content")
            step1_removed += 1
            continue

        dedup_key = build_raw_dedup_key(row.get("nickname"), original_content)
        if dedup_key in seen_raw:
            mark_removed(snapshot, removed_rows, removed_reason_counter, "duplicate_by_nickname_content")
            step1_removed += 1
            continue

        seen_raw.add(dedup_key)
        rows_after_step1 += 1
        base_rows.append(dict(row, content_original=original_content))

    expanded_rows = []
    for row in base_rows:
        fragments = split_review_content(
            row["content_original"],
            normalize_cell(row.get("creationTime")),
        )
        if len(fragments) > 1:
            split_source_rows += 1
        for fragment in fragments:
            if fragment["review_type"] == "追评":
                append_records += 1
                if fragment["review_time"]:
                    append_time_parsed_count += 1
                else:
                    append_time_missing_count += 1
            expanded_rows.append(
                build_row_snapshot(
                    row=row,
                    review_type=fragment["review_type"],
                    original_content=row["content_original"],
                    fragment_content=fragment["content"],
                    review_time=fragment["review_time"],
                    review_time_status=fragment["review_time_status"],
                )
            )

    rows_after_split = len(expanded_rows)

    denoised_rows = []
    for row in expanded_rows:
        pre_clean_text = normalize_cell(row.get("content_before_cleaning"))
        cleaned_text = normalize_content(pre_clean_text)
        row["content"] = cleaned_text

        if cleaned_text != pre_clean_text:
            content_changed += 1
            step3_changed += 1

        denoised_rows.append(row)

    step3_after = len(denoised_rows)

    step4_rows = []
    for row in denoised_rows:
        cleaned_text = normalize_cell(row.get("content"))

        if not cleaned_text:
            mark_removed(row, removed_rows, removed_reason_counter, "empty_after_cleaning")
            step4_removed += 1
            continue

        if is_placeholder_text(cleaned_text):
            mark_removed(row, removed_rows, removed_reason_counter, "placeholder_text")
            step4_removed += 1
            continue

        if semantic_length(cleaned_text) < 4:
            mark_removed(row, removed_rows, removed_reason_counter, "too_short_after_cleaning")
            step4_removed += 1
            continue

        step4_rows.append(row)

    step4_after = len(step4_rows)

    for row in step4_rows:
        cleaned_text = normalize_cell(row.get("content"))

        row["product_keyword_hits"] = join_hits(find_keyword_hits(cleaned_text, PRODUCT_KEYWORDS))
        row["platform_preserve_hits"] = join_hits(find_keyword_hits(cleaned_text, PLATFORM_PRESERVE_KEYWORDS))

        decision, reason = classify_relevance(cleaned_text)
        if decision == "remove":
            mark_removed(row, removed_rows, removed_reason_counter, reason)
            step5_removed += 1
            continue

        if decision == "manual_review":
            row["review_reason"] = reason
            manual_review_rows.append(row)
            manual_review_reason_counter[reason] += 1
            step5_manual_review += 1
            continue

        kept_rows.append(row)

    enriched_fields = OUTPUT_COLUMNS + [
        "source_creationTime",
        "review_time_status",
        "review_type",
        "content_original",
        "content_before_cleaning",
        "product_keyword_hits",
        "platform_preserve_hits",
        "_source_row",
    ]
    removed_fields = [
        "commentId",
        "creationTime",
        "nickname",
        "score",
        "review_type",
        "review_time_status",
        "content",
        "drop_reason",
    ]
    manual_review_fields = enriched_fields + ["review_reason"]

    cleaned_csv = output_dir / "reviews_cleaned.csv"
    manual_review_csv = output_dir / "reviews_manual_review.csv"
    removed_csv = output_dir / "reviews_removed.csv"
    summary_json = output_dir / "cleaning_summary.json"

    write_csv(cleaned_csv, kept_rows, enriched_fields)
    write_csv(manual_review_csv, manual_review_rows, manual_review_fields)
    write_csv(removed_csv, build_removed_export_rows(removed_rows), removed_fields)

    summary = {
        "input_file": str(xlsx_path),
        "sheet_name": sheet_name,
        "raw_input_rows": total_rows,
        "rows_after_step1": rows_after_step1,
        "rows_after_split": rows_after_split,
        "split_source_rows": split_source_rows,
        "append_records": append_records,
        "append_time_parsed_count": append_time_parsed_count,
        "append_time_missing_count": append_time_missing_count,
        "rows_kept": len(kept_rows),
        "rows_manual_review": len(manual_review_rows),
        "rows_removed": len(removed_rows),
        "content_changed": content_changed,
        "removed_reason_counts": dict(removed_reason_counter),
        "manual_review_reason_counts": dict(manual_review_reason_counter),
        "dedup_key": "nickname + raw content",
        "strategy": "dedup_drop_null_then_split_then_denoise_then_filter_then_length_graded_whitelist",
        "step_stats": {
            "step1_physical_cleanup": summarize_step_counts(
                before=total_rows,
                removed=step1_removed,
                after=rows_after_step1,
            ),
            "step2_split_append_reviews": summarize_step_counts(
                before=rows_after_step1,
                removed=0,
                added=rows_after_split - rows_after_step1,
                after=rows_after_split,
            ),
            "step3_text_denoise": summarize_step_counts(
                before=rows_after_split,
                removed=0,
                changed=step3_changed,
                after=step3_after,
            ),
            "step4_drop_low_value_text": summarize_step_counts(
                before=step3_after,
                removed=step4_removed,
                after=step4_after,
            ),
            "step5_domain_whitelist_filter": summarize_step_counts(
                before=step4_after,
                removed=step5_removed,
                after=len(kept_rows),
            ),
        },
    }
    summary["step_stats"]["step5_domain_whitelist_filter"]["manual_review"] = step5_manual_review
    summary_json.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary


def write_csv(path: Path, rows, fieldnames):
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            output = {field: normalize_cell(row.get(field)) for field in fieldnames}
            writer.writerow(output)


def default_input_path():
    base_dir = Path(__file__).resolve().parent.parent
    candidates = [
        base_dir / "xiaomi redmi buds 5.xlsx",
        base_dir / "新建 XLSX 工作表.xlsx",
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return candidates[0]


def default_output_dir():
    return Path(__file__).resolve().parent / "outputs"


def main():
    input_path = default_input_path()
    output_dir = default_output_dir()
    summary = clean_reviews(input_path, output_dir)

    print("输入文件: %s" % input_path)
    print("输出目录: %s" % output_dir)
    print("原始行数: %s" % summary["raw_input_rows"])
    print(
        "Step 1 物理层清理: before=%s, removed=%s, after=%s"
        % (
            summary["step_stats"]["step1_physical_cleanup"]["before"],
            summary["step_stats"]["step1_physical_cleanup"]["removed"],
            summary["step_stats"]["step1_physical_cleanup"]["after"],
        )
    )
    print(
        "Step 2 结构裂变: before=%s, removed=%s, added=%s, after=%s"
        % (
            summary["step_stats"]["step2_split_append_reviews"]["before"],
            summary["step_stats"]["step2_split_append_reviews"]["removed"],
            summary["step_stats"]["step2_split_append_reviews"]["added"],
            summary["step_stats"]["step2_split_append_reviews"]["after"],
        )
    )
    print("含追评并被拆分的原始行数: %s" % summary["split_source_rows"])
    print(
        "追评记录数: %s, 追评真实时间解析成功: %s, 追评真实时间缺失: %s"
        % (
            summary["append_records"],
            summary["append_time_parsed_count"],
            summary["append_time_missing_count"],
        )
    )
    print(
        "Step 3 文本降噪: before=%s, removed=%s, changed=%s, after=%s"
        % (
            summary["step_stats"]["step3_text_denoise"]["before"],
            summary["step_stats"]["step3_text_denoise"]["removed"],
            summary["step_stats"]["step3_text_denoise"]["changed"],
            summary["step_stats"]["step3_text_denoise"]["after"],
        )
    )
    print(
        "Step 4 无价值语料剔除: before=%s, removed=%s, after=%s"
        % (
            summary["step_stats"]["step4_drop_low_value_text"]["before"],
            summary["step_stats"]["step4_drop_low_value_text"]["removed"],
            summary["step_stats"]["step4_drop_low_value_text"]["after"],
        )
    )
    print(
        "Step 5 领域相关性校验: before=%s, removed=%s, manual_review=%s, after=%s"
        % (
            summary["step_stats"]["step5_domain_whitelist_filter"]["before"],
            summary["step_stats"]["step5_domain_whitelist_filter"]["removed"],
            summary["step_stats"]["step5_domain_whitelist_filter"]["manual_review"],
            summary["step_stats"]["step5_domain_whitelist_filter"]["after"],
        )
    )
    print("保留行数: %s" % summary["rows_kept"])
    print("人工复核行数: %s" % summary["rows_manual_review"])
    print("删除行数: %s" % summary["rows_removed"])
    print("文本被清洗的行数: %s" % summary["content_changed"])
    print("删除原因统计: %s" % json.dumps(summary["removed_reason_counts"], ensure_ascii=False))
    print("人工复核原因统计: %s" % json.dumps(summary["manual_review_reason_counts"], ensure_ascii=False))


if __name__ == "__main__":
    main()
