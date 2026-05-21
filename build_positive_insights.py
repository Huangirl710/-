# -*- coding: utf-8 -*-

from __future__ import annotations

import csv
import json
import re
from collections import Counter, defaultdict
from pathlib import Path


PROJECT_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = PROJECT_DIR / "outputs"
DEFAULT_INPUT_CSV = OUTPUT_DIR / "reviews_sentiment.csv"
DEFAULT_OUTPUT_CSV = OUTPUT_DIR / "reviews_positive_insights.csv"
DEFAULT_SELLING_POINT_SUMMARY_CSV = OUTPUT_DIR / "positive_selling_point_summary.csv"
DEFAULT_PHRASE_MONTHLY_CSV = OUTPUT_DIR / "positive_phrase_monthly.csv"
DEFAULT_SUMMARY_JSON = OUTPUT_DIR / "positive_insights_summary.json"

REQUIRED_COLUMNS = [
    "sentiment_uid",
    "sentiment_label",
    "content",
]

OUTPUT_COLUMNS = [
    "sentiment_uid",
    "commentId",
    "review_month",
    "content",
    "selling_point",
    "is_primary",
    "hit_keywords",
    "hit_count",
    "first_hit_position",
    "positive_phrase",
    "strong_emotion_words",
    "aha_score",
    "aha_moment",
]

SELLING_POINT_SUMMARY_COLUMNS = [
    "selling_point",
    "total_mentions",
    "primary_mentions",
    "primary_ratio",
    "aha_moment_count",
    "top_keywords",
    "representative_phrase",
]

PHRASE_MONTHLY_COLUMNS = [
    "review_month",
    "selling_point",
    "positive_phrase",
    "phrase_count",
    "aha_moment_count",
]

SELLING_POINT_RULES = [
    (
        "音质体验",
        [
            "音质",
            "音效",
            "音色",
            "低音",
            "重低音",
            "高音",
            "声场",
            "空间音频",
            "解析",
            "听歌",
            "声音清晰",
            "无杂音",
            "立体声",
            "音量",
        ],
    ),
    (
        "佩戴舒适",
        [
            "佩戴",
            "戴着",
            "舒适",
            "舒服",
            "久戴不痛",
            "不痛",
            "耳朵不疼",
            "不硌",
            "轻",
            "很轻",
            "贴合",
            "稳固",
            "不掉",
            "不夹耳",
        ],
    ),
    (
        "降噪通透",
        [
            "降噪",
            "降躁",
            "通透",
            "透明模式",
            "环境音",
            "抗风噪",
            "风噪",
            "隔音",
            "安静",
            "地铁",
            "通勤",
        ],
    ),
    (
        "连接稳定",
        [
            "秒连",
            "蓝牙",
            "连接稳定",
            "连接快",
            "不断连",
            "不掉线",
            "开盖即连",
            "配对",
            "切换",
            "兼容",
            "延迟低",
            "低延迟",
        ],
    ),
    (
        "续航表现",
        [
            "续航",
            "电量",
            "电池",
            "充电",
            "充电快",
            "快充",
            "仓电",
            "待机",
            "耐用",
            "用很久",
            "持久",
        ],
    ),
    (
        "做工外观",
        [
            "颜值",
            "好看",
            "外观",
            "颜色",
            "质感",
            "做工",
            "精致",
            "高级",
            "上档次",
            "小巧",
            "漂亮",
            "设计",
            "材质",
        ],
    ),
    (
        "通话麦克风",
        [
            "通话",
            "麦克风",
            "收音",
            "打电话",
            "电话",
            "语音",
            "会议",
            "人声清晰",
            "清晰无杂音",
        ],
    ),
    (
        "性价比/服务",
        [
            "性价比",
            "价格",
            "划算",
            "很值",
            "值得",
            "物超所值",
            "物流",
            "客服",
            "售后",
            "服务",
            "京东",
            "到货",
            "配送",
            "便宜",
            "活动",
            "优惠",
            "赠品",
        ],
    ),
]

STRONG_EMOTION_WORDS = [
    "绝了",
    "天花板",
    "超出预期",
    "超预期",
    "完美",
    "惊艳",
    "太棒了",
    "非常喜欢",
    "强烈推荐",
    "满意",
    "很值",
    "物超所值",
    "闭眼入",
    "神器",
    "爱了",
    "真香",
    "无敌",
    "绝绝子",
]

PHRASE_SPLIT_RE = re.compile(r"[。！？!?；;，,、\s]+")
NEGATED_EMOTION_PREFIX_RE = re.compile(r"(不太|不是|并不|没有|不算|算不上|谈不上|没|未|无|非|不).{0,2}$")


def normalize_cell(value):
    if value is None:
        return ""
    return str(value).strip()


def normalize_text(value):
    return normalize_cell(value).lower()


def read_csv_rows(path):
    path = Path(path)
    with path.open("r", newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        fieldnames = list(reader.fieldnames or [])
        missing = [name for name in REQUIRED_COLUMNS if name not in fieldnames]
        if missing:
            raise ValueError("Input file missing required columns: %s" % ", ".join(missing))
        return list(reader)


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


def select_positive_rows(rows):
    return [row for row in rows if normalize_cell(row.get("sentiment_label")) == "1"]


def parse_review_month(row):
    review_time = normalize_cell(row.get("creationTime")) or normalize_cell(row.get("source_creationTime"))
    match = re.match(r"^(\d{4})-(\d{2})", review_time)
    if not match:
        return ""
    return "%s-%s" % (match.group(1), match.group(2))


def find_keyword_hits(text, keywords):
    normalized = normalize_text(text)
    candidates = []
    seen = set()
    for keyword in keywords:
        keyword = normalize_cell(keyword)
        if not keyword:
            continue
        position = normalized.find(keyword.lower())
        if position >= 0 and keyword not in seen:
            seen.add(keyword)
            candidates.append((keyword, position, position + len(keyword)))

    accepted = []
    for keyword, start, end in sorted(candidates, key=lambda item: (-(item[2] - item[1]), item[1], item[0])):
        if any(start < accepted_end and end > accepted_start for _kw, accepted_start, accepted_end in accepted):
            continue
        accepted.append((keyword, start, end))

    hits = [(keyword, start) for keyword, start, _end in accepted]
    hits.sort(key=lambda item: (item[1], item[0]))
    return hits


def match_selling_points(content):
    matches = []
    for selling_point, keywords in SELLING_POINT_RULES:
        hits = find_keyword_hits(content, keywords)
        if not hits:
            continue
        matches.append(
            {
                "selling_point": selling_point,
                "hit_keywords": [keyword for keyword, _position in hits],
                "hit_count": len(hits),
                "first_hit_position": min(position for _keyword, position in hits),
            }
        )
    return sorted(
        matches,
        key=lambda row: (-row["hit_count"], row["first_hit_position"], row["selling_point"]),
    )


def split_phrases(content):
    phrases = [normalize_cell(part) for part in PHRASE_SPLIT_RE.split(normalize_cell(content))]
    return [phrase for phrase in phrases if phrase]


def extract_positive_phrase(content, hit_keywords):
    phrases = split_phrases(content)
    if not phrases:
        return normalize_cell(content)[:80]

    candidates = []
    for index, phrase in enumerate(phrases):
        hits = find_keyword_hits(phrase, hit_keywords)
        if not hits:
            continue
        strong_count = len(find_strong_emotion_words(phrase))
        candidates.append((index, -len(hits), -strong_count, phrase))

    if not candidates:
        return phrases[0][:80]

    candidates.sort(key=lambda item: (item[1], item[2], item[0]))
    return candidates[0][3][:80]


def find_strong_emotion_words(text):
    normalized = normalize_text(text)
    words = []
    seen = set()
    for word in STRONG_EMOTION_WORDS:
        search_word = word.lower()
        start = normalized.find(search_word)
        while start >= 0:
            prefix = normalized[max(0, start - 6) : start]
            if not NEGATED_EMOTION_PREFIX_RE.search(prefix) and word not in seen:
                seen.add(word)
                words.append(word)
                break
            start = normalized.find(search_word, start + len(search_word))
    return words


def score_aha_moment(phrase, hit_count, is_primary):
    strong_words = find_strong_emotion_words(phrase)
    if not strong_words:
        return 0, [], ""
    score = len(strong_words) * 2 + int(hit_count) + (1 if is_primary else 0)
    return score, strong_words, phrase


def build_positive_insight_rows(rows):
    insight_rows = []
    skipped_rows = []

    for row in select_positive_rows(rows):
        content = normalize_cell(row.get("content"))
        matches = match_selling_points(content)
        if not matches:
            skipped_rows.append(row)
            continue

        primary_key = (
            -matches[0]["hit_count"],
            matches[0]["first_hit_position"],
            matches[0]["selling_point"],
        )
        for match in matches:
            current_key = (
                -match["hit_count"],
                match["first_hit_position"],
                match["selling_point"],
            )
            is_primary = current_key == primary_key
            phrase = extract_positive_phrase(content, match["hit_keywords"])
            aha_score, strong_words, aha_moment = score_aha_moment(
                phrase,
                match["hit_count"],
                is_primary,
            )
            insight_rows.append(
                {
                    "sentiment_uid": normalize_cell(row.get("sentiment_uid")),
                    "commentId": normalize_cell(row.get("commentId")),
                    "review_month": parse_review_month(row),
                    "content": content,
                    "selling_point": match["selling_point"],
                    "is_primary": "1" if is_primary else "0",
                    "hit_keywords": " | ".join(match["hit_keywords"]),
                    "hit_count": str(match["hit_count"]),
                    "first_hit_position": str(match["first_hit_position"]),
                    "positive_phrase": phrase,
                    "strong_emotion_words": " | ".join(strong_words),
                    "aha_score": str(aha_score),
                    "aha_moment": aha_moment,
                }
            )

    return insight_rows, skipped_rows


def split_joined_keywords(value):
    return [normalize_cell(part) for part in normalize_cell(value).split("|") if normalize_cell(part)]


def build_selling_point_summary_rows(insight_rows):
    grouped = defaultdict(list)
    for row in insight_rows:
        grouped[normalize_cell(row.get("selling_point"))].append(row)

    summary_rows = []
    for selling_point, rows in grouped.items():
        keyword_counter = Counter()
        keyword_order = {}
        phrase_counter = Counter()
        primary_mentions = 0
        aha_moment_count = 0

        for row in rows:
            if normalize_cell(row.get("is_primary")) == "1":
                primary_mentions += 1
            if normalize_cell(row.get("aha_moment")):
                aha_moment_count += 1
            phrase = normalize_cell(row.get("positive_phrase"))
            if phrase:
                phrase_counter[phrase] += 1
            for keyword in split_joined_keywords(row.get("hit_keywords")):
                if keyword not in keyword_order:
                    keyword_order[keyword] = len(keyword_order)
                keyword_counter[keyword] += 1

        total_mentions = len(rows)
        top_keywords = sorted(
            keyword_counter.items(),
            key=lambda item: (-item[1], keyword_order[item[0]]),
        )[:5]
        representative_phrase = ""
        if phrase_counter:
            representative_phrase = sorted(
                phrase_counter.items(),
                key=lambda item: (-item[1], item[0]),
            )[0][0]

        summary_rows.append(
            {
                "selling_point": selling_point,
                "total_mentions": str(total_mentions),
                "primary_mentions": str(primary_mentions),
                "primary_ratio": "%.4f" % (primary_mentions / total_mentions if total_mentions else 0),
                "aha_moment_count": str(aha_moment_count),
                "top_keywords": "; ".join("%s(%s)" % (keyword, count) for keyword, count in top_keywords),
                "representative_phrase": representative_phrase,
            }
        )

    return sorted(
        summary_rows,
        key=lambda row: (
            -int(row["total_mentions"]),
            -int(row["primary_mentions"]),
            -int(row["aha_moment_count"]),
            row["selling_point"],
        ),
    )


def build_phrase_monthly_rows(insight_rows):
    grouped = defaultdict(lambda: {"phrase_count": 0, "aha_moment_count": 0})
    for row in insight_rows:
        review_month = normalize_cell(row.get("review_month"))
        selling_point = normalize_cell(row.get("selling_point"))
        phrase = normalize_cell(row.get("positive_phrase"))
        if not review_month or not selling_point or not phrase:
            continue
        key = (review_month, selling_point, phrase)
        grouped[key]["phrase_count"] += 1
        if normalize_cell(row.get("aha_moment")):
            grouped[key]["aha_moment_count"] += 1

    monthly_rows = []
    for (review_month, selling_point, phrase), stats in grouped.items():
        monthly_rows.append(
            {
                "review_month": review_month,
                "selling_point": selling_point,
                "positive_phrase": phrase,
                "phrase_count": str(stats["phrase_count"]),
                "aha_moment_count": str(stats["aha_moment_count"]),
            }
        )

    return sorted(
        monthly_rows,
        key=lambda row: (
            row["review_month"],
            -int(row["phrase_count"]),
            -int(row["aha_moment_count"]),
            row["selling_point"],
            row["positive_phrase"],
        ),
    )


def build_positive_insights(
    input_csv=DEFAULT_INPUT_CSV,
    output_csv=DEFAULT_OUTPUT_CSV,
    selling_point_summary_csv=DEFAULT_SELLING_POINT_SUMMARY_CSV,
    phrase_monthly_csv=DEFAULT_PHRASE_MONTHLY_CSV,
    summary_json=DEFAULT_SUMMARY_JSON,
):
    rows = read_csv_rows(input_csv)
    positive_rows = select_positive_rows(rows)
    insight_rows, skipped_rows = build_positive_insight_rows(rows)
    selling_point_summary_rows = build_selling_point_summary_rows(insight_rows)
    phrase_monthly_rows = build_phrase_monthly_rows(insight_rows)

    write_csv_rows(output_csv, insight_rows, OUTPUT_COLUMNS)
    write_csv_rows(selling_point_summary_csv, selling_point_summary_rows, SELLING_POINT_SUMMARY_COLUMNS)
    write_csv_rows(phrase_monthly_csv, phrase_monthly_rows, PHRASE_MONTHLY_COLUMNS)

    summary = {
        "input_csv": str(Path(input_csv)),
        "output_csv": str(Path(output_csv)),
        "selling_point_summary_csv": str(Path(selling_point_summary_csv)),
        "phrase_monthly_csv": str(Path(phrase_monthly_csv)),
        "total_input_rows": len(rows),
        "positive_rows": len(positive_rows),
        "positive_insight_rows": len(insight_rows),
        "skipped_positive_rows": len(skipped_rows),
        "selling_point_summary_rows": len(selling_point_summary_rows),
        "phrase_monthly_rows": len(phrase_monthly_rows),
        "aha_moment_rows": sum(1 for row in insight_rows if normalize_cell(row.get("aha_moment"))),
        "selling_point_values": [name for name, _keywords in SELLING_POINT_RULES],
    }
    write_summary_json(summary_json, summary)
    return summary


def main():
    summary = build_positive_insights()
    print("Input file:", summary["input_csv"])
    print("Output file:", summary["output_csv"])
    print("Positive rows:", summary["positive_rows"])
    print("Positive insight rows:", summary["positive_insight_rows"])
    print("Skipped positive rows:", summary["skipped_positive_rows"])
    print("Selling point summary rows:", summary["selling_point_summary_rows"])
    print("Phrase monthly rows:", summary["phrase_monthly_rows"])
    print("Aha Moment rows:", summary["aha_moment_rows"])


if __name__ == "__main__":
    main()
