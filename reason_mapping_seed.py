# -*- coding: utf-8 -*-

from __future__ import annotations

import csv
import json
import re
import unicodedata
from collections import defaultdict
from pathlib import Path


PROJECT_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = PROJECT_DIR / "outputs"
DEFAULT_INPUT_CSV = OUTPUT_DIR / "reviews_negative_diagnosis.csv"
DEFAULT_OUTPUT_CSV = OUTPUT_DIR / "reason_mapping_seed.csv"
DEFAULT_SUMMARY_JSON = OUTPUT_DIR / "reason_mapping_seed_summary.json"
DEFAULT_MANUAL_OVERRIDE_CSV = PROJECT_DIR / "reason_mapping_manual_overrides.csv"

REQUIRED_COLUMNS = [
    "sentiment_uid",
    "sentiment_label",
    "ux_primary_label",
    "ux_secondary_label",
    "ux_label_reason",
    "negative_intensity_score",
    "content",
]

OUTPUT_COLUMNS = [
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

MANUAL_OVERRIDE_COLUMNS = [
    "ux_secondary_label",
    "normalized_reason_key",
    "standardized_reason",
]

AUTO_REASON_RULES = {
    "交互控制": [
        ("触控失灵", ("失灵", "没反应", "不灵敏", "断触", "无法切歌", "触控失灵", "触摸失灵", "手势", "快捷操作", "无法使用")),
        ("操作设计不便", ("按键位置", "操作困难", "操作不便", "按钮面积", "交互体验差", "使用感受一般", "难用")),
        ("容易误触", ("误触", "侧躺", "睡觉")),
        ("缺乏低电量提示", ("没电提醒", "低电量提醒", "电量提醒")),
    ],
    "软件与生态": [
        ("App/系统兼容性差", ("app连不上", "app打不开", "系统兼容", "不兼容", "适配差", "连不上app", "连不上手机")),
        ("弹窗不灵敏/异常", ("弹窗", "动画异常")),
        ("空间音频效果差", ("空间音频", "头部追踪")),
        ("软件功能Bug", ("固件升级失败", "升级失败", "切换不顺畅", "多设备切换", "切换卡顿", "系统bug", "蓝牙音频异常", "强制切换音效", "音效切换")),
        ("整体负面无具体问题", ("整体负面", "无具体问题", "不要买")),
    ],
    "麦克风与通话": [
        ("通话对方听不清", ("对方听不清", "声音小", "麦克风差", "通话不清楚", "通话声音模糊", "模糊不清")),
        ("麦克风收音杂音/风噪", ("风噪", "风噪干扰", "收音杂音", "麦克风杂音", "通话杂音", "收音差")),
    ],
    "售后响应": [
        ("客服敷衍/响应慢", ("机器人", "敷衍", "不理人", "态度差", "客服不响应", "响应慢", "不回复", "客服长时间", "人工客服", "客服歉意", "售后处理差", "售后体验差", "售后垃圾", "服务质量不高")),
        ("退换修困难/推诿", ("不给换", "退货", "退换", "检测", "网点", "推诿", "不处理", "推卸责任", "甩锅", "返厂", "维修", "检修", "送检", "检测无果", "换新")),
    ],
    "物流与包装": [
        ("物流配送慢", ("物流配送太慢", "配送太慢", "物流慢")),
        ("疑似二手/退换件", ("二手", "拆过", "别人用过", "有使用痕迹", "耳屎", "脏污")),
        ("包装破损/简陋", ("破损", "压扁", "包装差", "包装烂", "盒子烂")),
        ("少发配件", ("少配件", "少发", "没有数据线", "缺耳帽", "缺配件")),
    ],
    "价格变动": [
        ("频繁降价/背刺老用户", ("降价", "背刺", "半价", "买完就降", "刚买就便宜")),
        ("保价失败", ("保价失败", "不给保价", "保价")),
    ],
    "性价比预期": [
        ("不值这个价/溢价高", ("不值这个价", "智商税", "价格虚高", "溢价高", "不值", "百元", "百元水平", "性价比低", "嫌贵", "便宜品牌", "价位")),
        ("整体体验差不推荐", ("不推荐", "太差了", "很垃圾", "拉胯", "不如竞品", "不如某为")),
    ],
    "连接与稳定性": [
        ("连接稳定性差/反复故障", ("反复出现故障", "稳定性差", "硬件缺陷")),
        ("蓝牙频繁断连", ("断连", "断联", "断开连接", "断开链接", "掉线", "连接中断", "连接频繁中断", "频繁断开", "频繁断连", "连接不稳定", "连接不稳", "断开蓝牙", "断掉", "断掉重连")),
        ("单耳无声/断连", ("单耳", "单边", "一边", "一只耳", "左耳没声音", "右耳没声音", "一只没声音", "左耳", "右耳", "只有左边", "只有右边")),
        ("声音卡顿/断续", ("断断续续", "卡顿", "声音断续", "一卡一卡", "断音", "断声", "时断时续", "突然没声音", "突然没有声音", "突然无声", "音频中断", "播放卡顿")),
        ("无法配对/连不上", ("连不上", "配对失败", "搜不到", "无法配对", "连接失败", "无法连接", "无法重连", "连接慢", "连接很慢", "连接耗时", "连接速度", "无法切换", "只能连", "连不起")),
        ("延迟高/音画不同步", ("延迟高", "打游戏延迟", "音画不同步", "延迟严重", "明显延迟")),
        ("蓝牙音频传输异常", ("蓝牙音频传输", "音频传输", "后台干扰", "声音忽大忽小", "音频路由")),
        ("自动连接异常", ("无法自动连接", "异常连接", "未开盖异常连接", "自动连接")),
    ],
    "电池与续航": [
        ("耳机/仓充不进电", ("充不进电", "无法充电", "充不上电", "充不进去")),
        ("续航短/掉电快", ("续航短", "掉电快", "耗电快", "电量掉得快", "虚标", "不耐用", "续航不足", "续航严重不足", "续航很差", "续航太差", "续航真不行", "续航极差", "续航时间过短", "使用时长过短", "续航差", "低于预期", "远低预期", "远低于", "严重缩水", "续航缩水", "满电只能", "仅2小时", "两个小时", "三小时", "不足3小时", "不到三小时", "单次续航")),
        ("电量显示异常/跳电", ("跳电", "电量显示异常", "虚电", "电量乱跳")),
        ("左右耳耗电不均", ("左右耳耗电不均", "耗电不均", "差10%", "左右耳电量不一样", "左右耳电量差别", "电量不均衡")),
    ],
    "佩戴与人体工学": [
        ("佩戴疼痛/不适", ("耳朵痛", "耳朵疼", "耳朵疼痛", "戴久了痛", "长时间佩戴", "压耳", "佩戴不适", "难受", "胀痛", "不舒服", "压迫")),
        ("容易掉落/戴不稳", ("容易掉", "戴不稳", "老是掉", "很松", "太松", "过松", "不稳固", "松动移位", "佩戴松脱", "戴不太稳", "贴合", "不太合身", "掉落隐患")),
        ("耳机太大/太重", ("太大", "太重", "塞不下", "耳道小戴不了")),
        ("材质致敏/发炎", ("过敏", "发痒", "发炎", "致敏")),
    ],
    "材质与品控": [
        ("做工粗糙/缝隙大", ("缝隙大", "做工粗糙", "品控差", "装配粗糙", "品控缺陷", "品质缺陷", "品控瑕疵", "品控存疑", "内含异物", "异物", "毛发", "质量堪忧", "品质不佳", "品质问题", "坏的", "损坏", "故障")),
        ("材质廉价/塑料感", ("廉价", "塑料感", "质感差", "镜面材质太滑", "拿不住", "很滑")),
        ("舱盖/铰链松动", ("盖子松", "铰链松", "仓盖松", "晃动松动", "壳子铰链松动", "开盖松动", "盒盖松动", "充电盒盖松动", "松松垮垮")),
        ("容易刮花/沾指纹", ("刮花", "刮痕", "划痕", "磨损", "沾指纹", "容易花", "指纹收集")),
        ("晃动有异响", ("异响", "晃动响", "里面有响声")),
    ],
    "音质体验": [
        ("声音功能异常/无声", ("声音功能", "没声音", "无声")),
        ("声音小/音量异常", ("声音小", "声音偏小", "声音太小", "音量小", "音量异常")),
        ("声音发闷/不清晰", ("发闷", "模糊", "不清晰", "听着糊", "声音闷", "混响过重", "鼓点音质差")),
        ("播放杂音/炸音", ("杂音", "炸音", "刺刺啦啦")),
        ("高音刺耳", ("刺耳", "高音尖", "高音炸")),
        ("低音缺失", ("没有低音", "低音不足", "低音缺失")),
        ("左右耳音量不一", ("大小音", "音量不一", "左右耳不平衡", "偏音")),
        ("音质差/像听个响", ("听个响", "音质差", "音质很差", "音质拉胯", "音质如同", "音质体验差", "音质烂", "音质未达预期", "没有区别", "无差异化", "效果差")),
    ],
    "底噪与杂音": [
        ("底噪/电流声明显", ("电流声", "滋滋声", "沙沙声", "底噪明显", "底噪")),
        ("出现啸叫/爆音", ("啸叫", "爆音", "炸音")),
        ("播放有杂音", ("杂音", "异响", "噪音很大", "刺刺啦啦")),
    ],
    "降噪与通透": [
        ("降噪效果弱/没感觉", ("降噪没效果", "降噪太弱", "形同虚设", "几乎等于没有", "没感觉", "降噪功能无法", "降噪功能不灵敏", "降噪功能完全失效", "降噪功能失效", "降噪功能时有时无", "降噪时有时无", "降噪失灵", "降噪失效", "降噪效果差", "降噪不行", "无法隔绝", "开和没开没区别", "没有降噪", "不如苹果", "不如三星", "未达预期")),
        ("降噪功能不稳定/自动切换", ("降噪功能不稳定", "降噪不稳定", "自动切换", "切换失控", "声音不稳", "波动不稳", "音量波动", "智能识别差", "调节不稳")),
        ("降噪耳压大/头晕", ("耳压", "头晕", "压迫感", "压耳感")),
        ("通透模式体验差", ("通透模式", "通透不自然", "通透很假")),
        ("漏音严重", ("漏音",)),
        ("降噪抗风噪差", ("风噪", "抗风噪差")),
        ("开启降噪有底噪", ("开降噪有电流声", "开启降噪有底噪", "降噪有沙沙声", "降噪模式电流声", "开启降噪模式电流声", "降噪底噪")),
    ],
}


def normalize_cell(value):
    if value is None:
        return ""
    return str(value).strip()


def parse_int(value, default=0):
    try:
        return int(normalize_cell(value))
    except ValueError:
        return default


def normalize_reason_key(reason):
    text = unicodedata.normalize("NFKC", normalize_cell(reason))
    if not text:
        return ""

    chars = []
    for char in text:
        category = unicodedata.category(char)
        if category.startswith("P") or category.startswith("S"):
            chars.append(" ")
        else:
            chars.append(char)

    text = "".join(chars).lower()
    text = re.sub(r"\s+", "", text)
    return text


def _normalize_keywords(keywords):
    return tuple(normalize_reason_key(keyword) for keyword in keywords if normalize_reason_key(keyword))


NORMALIZED_AUTO_REASON_RULES = {
    secondary_label: [
        (standardized_reason, _normalize_keywords(keywords))
        for standardized_reason, keywords in rules
    ]
    for secondary_label, rules in AUTO_REASON_RULES.items()
}


def collect_standardized_reason_sets():
    return {
        secondary_label: {standardized_reason for standardized_reason, _keywords in rules}
        for secondary_label, rules in AUTO_REASON_RULES.items()
    }


def load_manual_overrides(path=DEFAULT_MANUAL_OVERRIDE_CSV):
    path = Path(path)
    if not path.exists():
        return {}

    allowed_reasons = collect_standardized_reason_sets()
    overrides = {}
    with path.open("r", newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        fieldnames = list(reader.fieldnames or [])
        missing = [name for name in MANUAL_OVERRIDE_COLUMNS if name not in fieldnames]
        if missing:
            raise ValueError("Manual override file missing required columns: %s" % ", ".join(missing))

        for row_number, row in enumerate(reader, start=2):
            secondary_label = normalize_cell(row.get("ux_secondary_label"))
            normalized_key = normalize_reason_key(row.get("normalized_reason_key"))
            standardized_reason = normalize_cell(row.get("standardized_reason"))
            if not secondary_label or not normalized_key or not standardized_reason:
                raise ValueError("Manual override row %s contains blank required values" % row_number)

            if standardized_reason not in allowed_reasons.get(secondary_label, set()):
                raise ValueError(
                    "Manual override row %s uses invalid standardized_reason for %s: %s"
                    % (row_number, secondary_label, standardized_reason)
                )

            key = (secondary_label, normalized_key)
            existing = overrides.get(key)
            if existing and existing != standardized_reason:
                raise ValueError("Manual override row %s conflicts with an earlier row" % row_number)
            overrides[key] = standardized_reason

    return overrides


def read_csv_rows(path):
    with Path(path).open("r", newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        fieldnames = list(reader.fieldnames or [])
        missing = [name for name in REQUIRED_COLUMNS if name not in fieldnames]
        if missing:
            raise ValueError("Input file missing required columns: %s" % ", ".join(missing))
        return list(reader)


def select_negative_rows(rows):
    selected = []
    for row in rows:
        if normalize_cell(row.get("sentiment_label")) != "0":
            continue
        if not normalize_cell(row.get("ux_secondary_label")):
            continue
        if not normalize_cell(row.get("ux_label_reason")):
            continue
        selected.append(row)
    return selected


def _representative_key(row):
    return (
        parse_int(row.get("negative_intensity_score")),
        len(normalize_cell(row.get("content"))),
        normalize_cell(row.get("sentiment_uid")),
    )


def prefill_standardized_reason(secondary_label, *parts):
    secondary_label = normalize_cell(secondary_label)
    text = normalize_reason_key(" ".join(normalize_cell(part) for part in parts if normalize_cell(part)))
    if not secondary_label or not text:
        return "", "needs_manual_review"

    matched_reasons = []
    for standardized_reason, keywords in NORMALIZED_AUTO_REASON_RULES.get(secondary_label, []):
        if any(keyword in text for keyword in keywords):
            matched_reasons.append(standardized_reason)

    distinct_reasons = list(dict.fromkeys(matched_reasons))
    if len(distinct_reasons) == 1:
        return distinct_reasons[0], "auto_mapped"
    return "", "needs_manual_review"


def build_reason_mapping_seed(rows, manual_overrides=None):
    manual_overrides = manual_overrides or {}
    groups = defaultdict(list)
    for row in select_negative_rows(rows):
        key = (
            normalize_cell(row.get("ux_primary_label")),
            normalize_cell(row.get("ux_secondary_label")),
            normalize_reason_key(row.get("ux_label_reason")),
        )
        groups[key].append(row)

    seed_rows = []
    for (primary_label, secondary_label, normalized_key), items in groups.items():
        if not normalized_key:
            continue

        sorted_items = sorted(items, key=_representative_key, reverse=True)
        representative = sorted_items[0]
        unique_variants = []
        seen_variants = set()
        for item in sorted_items:
            variant = normalize_cell(item.get("ux_label_reason"))
            if variant and variant not in seen_variants:
                seen_variants.add(variant)
                unique_variants.append(variant)

        scores = [parse_int(item.get("negative_intensity_score")) for item in items]
        avg_score = round(sum(scores) / len(scores), 2) if scores else 0
        override_reason = manual_overrides.get((secondary_label, normalized_key))
        if override_reason:
            standardized_reason = override_reason
            mapping_status = "manual_mapped"
        else:
            standardized_reason, mapping_status = prefill_standardized_reason(
                secondary_label,
                representative.get("ux_label_reason"),
                " ".join(unique_variants),
                representative.get("content"),
            )
        seed_rows.append(
            {
                "ux_primary_label": primary_label,
                "ux_secondary_label": secondary_label,
                "raw_reason_example": normalize_cell(representative.get("ux_label_reason")),
                "raw_reason_variants": " | ".join(unique_variants[:5]),
                "normalized_reason_key": normalized_key,
                "standardized_reason": standardized_reason,
                "reason_count": len(items),
                "avg_negative_intensity": avg_score,
                "max_negative_intensity": max(scores) if scores else 0,
                "representative_review": normalize_cell(representative.get("content")),
                "mapping_status": mapping_status,
            }
        )

    seed_rows.sort(
        key=lambda row: (
            row["ux_primary_label"],
            row["ux_secondary_label"],
            -row["max_negative_intensity"],
            -row["reason_count"],
            -row["avg_negative_intensity"],
            row["normalized_reason_key"],
        )
    )
    return seed_rows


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
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def export_reason_mapping_seed(
    input_csv=DEFAULT_INPUT_CSV,
    output_csv=DEFAULT_OUTPUT_CSV,
    summary_json=DEFAULT_SUMMARY_JSON,
    manual_override_csv=DEFAULT_MANUAL_OVERRIDE_CSV,
):
    rows = read_csv_rows(input_csv)
    negative_rows = select_negative_rows(rows)
    manual_overrides = load_manual_overrides(manual_override_csv)
    seed_rows = build_reason_mapping_seed(negative_rows, manual_overrides=manual_overrides)

    write_csv_rows(output_csv, seed_rows, OUTPUT_COLUMNS)
    summary = {
        "input_total_rows": len(rows),
        "negative_rows_with_reason": len(negative_rows),
        "reason_seed_rows": len(seed_rows),
        "auto_mapped_rows": sum(1 for row in seed_rows if row.get("mapping_status") == "auto_mapped"),
        "manual_mapped_rows": sum(1 for row in seed_rows if row.get("mapping_status") == "manual_mapped"),
        "needs_manual_review_rows": sum(
            1 for row in seed_rows if row.get("mapping_status") == "needs_manual_review"
        ),
        "unique_standardized_reasons": len(
            {row.get("standardized_reason") for row in seed_rows if normalize_cell(row.get("standardized_reason"))}
        ),
        "input_csv": str(Path(input_csv)),
        "output_csv": str(Path(output_csv)),
        "manual_override_csv": str(Path(manual_override_csv)),
    }
    write_summary_json(summary_json, summary)
    return summary


def main():
    summary = export_reason_mapping_seed()
    print("Input total rows:", summary["input_total_rows"])
    print("Negative rows with reason:", summary["negative_rows_with_reason"])
    print("Reason seed rows:", summary["reason_seed_rows"])
    print("Auto mapped rows:", summary["auto_mapped_rows"])
    print("Manual mapped rows:", summary["manual_mapped_rows"])
    print("Needs manual review rows:", summary["needs_manual_review_rows"])
    print("Unique standardized reasons:", summary["unique_standardized_reasons"])
    print("Output file:", summary["output_csv"])


if __name__ == "__main__":
    main()
