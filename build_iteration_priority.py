# -*- coding: utf-8 -*-

from __future__ import annotations

import csv
import json
from pathlib import Path

import pymysql

from build_dim_mapping import DB_CONFIG


PROJECT_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = PROJECT_DIR / "outputs"
DEFAULT_OUTPUT_CSV = OUTPUT_DIR / "product_iteration_priority.csv"
DEFAULT_SUMMARY_JSON = OUTPUT_DIR / "iteration_priority_summary.json"

MAPPING_TABLE = "dim_iteration_topic_mapping"
PRIORITY_VIEW = "v_product_iteration_priority"

ITERATION_TOPIC_MAPPING = [
    ("连接与稳定性", "连接稳定", "连接、配对、断连、延迟等问题对应连接稳定卖点"),
    ("降噪与通透", "降噪通透", "降噪、通透、通勤场景体验对应降噪通透卖点"),
    ("材质与品控", "做工外观", "做工、质感、外观、品控问题对应做工外观卖点"),
    ("售后响应", "性价比/服务", "客服、售后、退换修体验归入服务价值卖点"),
    ("音质体验", "音质体验", "音质、音效、声音表现直接对应音质体验卖点"),
    ("底噪与杂音", "音质体验", "底噪、杂音、爆音属于声音体验短板"),
    ("软件与生态", "连接稳定", "App、兼容、系统生态问题优先归入连接稳定相关体验"),
    ("电池与续航", "续航表现", "续航、充电、电量问题对应续航表现卖点"),
    ("佩戴与人体工学", "佩戴舒适", "佩戴疼痛、掉落、重量问题对应佩戴舒适卖点"),
    ("交互控制", "", "当前正面卖点体系未单列交互控制，保留为空以避免硬映射"),
    ("价格变动", "性价比/服务", "价格波动、降价背刺归入价格价值与服务体验"),
    ("麦克风与通话", "通话麦克风", "麦克风、收音、通话问题对应通话麦克风卖点"),
    ("性价比预期", "性价比/服务", "不值、溢价、预期落差归入性价比/服务"),
    ("物流与包装", "性价比/服务", "物流、包装、履约体验归入服务价值卖点"),
]

ITERATION_PRIORITY_COLUMNS = [
    "iteration_priority_rank",
    "iteration_priority_level",
    "iteration_action_type",
    "ux_primary_label",
    "ux_secondary_label",
    "mapped_selling_point",
    "problem_frequency",
    "problem_frequency_ratio",
    "avg_negative_intensity",
    "high_intensity_ratio",
    "negative_impact_score",
    "priority_level",
    "top_reasons",
    "positive_total_mentions",
    "positive_primary_mentions",
    "positive_aha_moment_count",
    "positive_signal_score",
    "top_phrases",
    "representative_aha_moment",
    "iteration_priority_score",
    "representative_review",
]


def normalize_cell(value):
    if value is None:
        return ""
    return str(value).strip()


def build_iteration_topic_mapping_rows():
    rows = []
    seen = set()
    for ux_secondary_label, selling_point, mapping_note in ITERATION_TOPIC_MAPPING:
        if ux_secondary_label in seen:
            raise ValueError("Duplicate ux_secondary_label in mapping: %s" % ux_secondary_label)
        seen.add(ux_secondary_label)
        rows.append(
            {
                "ux_secondary_label": ux_secondary_label,
                "selling_point": selling_point,
                "mapping_note": mapping_note,
            }
        )
    return rows


def build_iteration_topic_mapping_table_sql():
    return """
CREATE TABLE `dim_iteration_topic_mapping` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `ux_secondary_label` varchar(64) NOT NULL,
  `selling_point` varchar(64) DEFAULT NULL,
  `mapping_note` varchar(255) DEFAULT NULL,
  `imported_at` timestamp NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_iteration_topic_mapping_secondary` (`ux_secondary_label`),
  KEY `idx_iteration_topic_mapping_selling_point` (`selling_point`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci
""".strip()


def build_iteration_priority_view_sql():
    return """
CREATE OR REPLACE VIEW `v_product_iteration_priority` AS
WITH `base` AS (
  SELECT
    `n`.`ux_primary_label` AS `ux_primary_label`,
    `n`.`ux_secondary_label` AS `ux_secondary_label`,
    COALESCE(`m`.`selling_point`, '') AS `mapped_selling_point`,
    `n`.`problem_frequency` AS `problem_frequency`,
    `n`.`problem_frequency_ratio` AS `problem_frequency_ratio`,
    `n`.`avg_negative_intensity` AS `avg_negative_intensity`,
    `n`.`high_intensity_ratio` AS `high_intensity_ratio`,
    `n`.`priority_level` AS `priority_level`,
    CASE `n`.`priority_level`
      WHEN 'P0' THEN 0
      WHEN 'P1' THEN 1
      WHEN 'P2' THEN 2
      ELSE 3
    END AS `negative_priority_sort`,
    `n`.`top_reasons` AS `top_reasons`,
    `n`.`representative_review` AS `representative_review`,
    COALESCE(`p`.`total_mentions`, 0) AS `positive_total_mentions`,
    COALESCE(`p`.`primary_mentions`, 0) AS `positive_primary_mentions`,
    COALESCE(`p`.`aha_moment_count`, 0) AS `positive_aha_moment_count`,
    COALESCE(`p`.`top_phrases`, '') AS `top_phrases`,
    COALESCE(`p`.`representative_aha_moment`, '') AS `representative_aha_moment`
  FROM `v_negative_problem_priority` `n`
  LEFT JOIN `dim_iteration_topic_mapping` `m`
    ON `n`.`ux_secondary_label` = `m`.`ux_secondary_label`
  LEFT JOIN `v_positive_selling_point_summary` `p`
    ON `m`.`selling_point` = `p`.`selling_point`
),
`scored` AS (
  SELECT
    `base`.*,
    ROUND(`base`.`problem_frequency` * `base`.`avg_negative_intensity`, 2) AS `negative_impact_score`,
    (
      `base`.`positive_total_mentions`
      + `base`.`positive_primary_mentions` * 2
      + `base`.`positive_aha_moment_count` * 5
    ) AS `positive_signal_score`,
    `base`.`negative_priority_sort` AS `priority_sort`,
    CASE `base`.`priority_level`
      WHEN 'P0' THEN 'I0'
      WHEN 'P1' THEN 'I1'
      WHEN 'P2' THEN 'I2'
      ELSE 'I3'
    END AS `iteration_priority_level`,
    CASE
      WHEN `base`.`priority_level` IN ('P0', 'P1')
       AND `base`.`positive_total_mentions` >= 150 THEN '优先修复核心卖点'
      WHEN `base`.`priority_level` IN ('P0', 'P1') THEN '优先修复基础体验'
      WHEN `base`.`priority_level` = 'P2'
       AND `base`.`positive_total_mentions` >= 150 THEN '巩固优势并修补短板'
      WHEN `base`.`priority_level` = 'P3'
       AND `base`.`positive_total_mentions` >= 150 THEN '营销强化并持续监控'
      WHEN `base`.`mapped_selling_point` = '' THEN '补充标签体系后再评估'
      ELSE '持续观察'
    END AS `iteration_action_type`
  FROM `base`
),
`final_scored` AS (
  SELECT
    `scored`.*,
    ROUND(
      `scored`.`negative_impact_score`
      * (1 + LEAST(`scored`.`positive_signal_score` / 1000, 0.30)),
      2
    ) AS `iteration_priority_score`
  FROM `scored`
),
`ranked` AS (
  SELECT
    `final_scored`.*,
    ROW_NUMBER() OVER (
      ORDER BY `priority_sort` ASC,
               `negative_impact_score` DESC,
               `positive_signal_score` DESC,
               `ux_secondary_label` ASC
    ) AS `iteration_priority_rank`
  FROM `final_scored`
)
SELECT
  `ranked`.`iteration_priority_rank` AS `iteration_priority_rank`,
  `ranked`.`iteration_priority_level` AS `iteration_priority_level`,
  `ranked`.`iteration_action_type` AS `iteration_action_type`,
  `ranked`.`ux_primary_label` AS `ux_primary_label`,
  `ranked`.`ux_secondary_label` AS `ux_secondary_label`,
  `ranked`.`mapped_selling_point` AS `mapped_selling_point`,
  `ranked`.`problem_frequency` AS `problem_frequency`,
  `ranked`.`problem_frequency_ratio` AS `problem_frequency_ratio`,
  `ranked`.`avg_negative_intensity` AS `avg_negative_intensity`,
  `ranked`.`high_intensity_ratio` AS `high_intensity_ratio`,
  `ranked`.`negative_impact_score` AS `negative_impact_score`,
  `ranked`.`priority_level` AS `priority_level`,
  `ranked`.`top_reasons` AS `top_reasons`,
  `ranked`.`positive_total_mentions` AS `positive_total_mentions`,
  `ranked`.`positive_primary_mentions` AS `positive_primary_mentions`,
  `ranked`.`positive_aha_moment_count` AS `positive_aha_moment_count`,
  `ranked`.`positive_signal_score` AS `positive_signal_score`,
  `ranked`.`top_phrases` AS `top_phrases`,
  `ranked`.`representative_aha_moment` AS `representative_aha_moment`,
  `ranked`.`iteration_priority_score` AS `iteration_priority_score`,
  `ranked`.`representative_review` AS `representative_review`
FROM `ranked`
ORDER BY `priority_sort` ASC,
         `negative_impact_score` DESC,
         `positive_signal_score` DESC,
         `ux_secondary_label` ASC
""".strip()


def write_summary_json(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def write_csv_rows(path, rows, fieldnames):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({field: normalize_cell(row.get(field)) for field in fieldnames})


def rebuild_iteration_topic_mapping_table(rows):
    with pymysql.connect(**DB_CONFIG) as conn:
        with conn.cursor() as cur:
            cur.execute("DROP VIEW IF EXISTS `v_product_iteration_priority`")
            cur.execute("DROP TABLE IF EXISTS `dim_iteration_topic_mapping`")
            cur.execute(build_iteration_topic_mapping_table_sql())
            cur.executemany(
                """
                INSERT INTO `dim_iteration_topic_mapping`
                (`ux_secondary_label`, `selling_point`, `mapping_note`)
                VALUES (%s, %s, %s)
                """,
                [
                    (
                        row["ux_secondary_label"],
                        row["selling_point"] or None,
                        row["mapping_note"],
                    )
                    for row in rows
                ],
            )
        conn.commit()


def rebuild_iteration_priority_view():
    with pymysql.connect(**DB_CONFIG) as conn:
        with conn.cursor() as cur:
            cur.execute(build_iteration_priority_view_sql())
        conn.commit()


def fetch_iteration_priority_rows():
    with pymysql.connect(**DB_CONFIG, cursorclass=pymysql.cursors.DictCursor) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                  `iteration_priority_rank`,
                  `iteration_priority_level`,
                  `iteration_action_type`,
                  `ux_primary_label`,
                  `ux_secondary_label`,
                  `mapped_selling_point`,
                  `problem_frequency`,
                  `problem_frequency_ratio`,
                  `avg_negative_intensity`,
                  `high_intensity_ratio`,
                  `negative_impact_score`,
                  `priority_level`,
                  `top_reasons`,
                  `positive_total_mentions`,
                  `positive_primary_mentions`,
                  `positive_aha_moment_count`,
                  `positive_signal_score`,
                  `top_phrases`,
                  `representative_aha_moment`,
                  `iteration_priority_score`,
                  `representative_review`
                FROM `v_product_iteration_priority`
                ORDER BY `iteration_priority_rank` ASC
                """
            )
            return list(cur.fetchall())


def build_iteration_priority(
    output_csv=DEFAULT_OUTPUT_CSV,
    summary_json=DEFAULT_SUMMARY_JSON,
):
    mapping_rows = build_iteration_topic_mapping_rows()
    rebuild_iteration_topic_mapping_table(mapping_rows)
    rebuild_iteration_priority_view()
    priority_rows = fetch_iteration_priority_rows()
    write_csv_rows(output_csv, priority_rows, ITERATION_PRIORITY_COLUMNS)

    summary = {
        "database": DB_CONFIG["database"],
        "mapping_table": MAPPING_TABLE,
        "priority_view": PRIORITY_VIEW,
        "output_csv": str(Path(output_csv)),
        "mapping_rows": len(mapping_rows),
        "priority_rows": len(priority_rows),
    }
    write_summary_json(summary_json, summary)
    return summary


def main():
    summary = build_iteration_priority()
    print("Database:", summary["database"])
    print("Mapping table:", summary["mapping_table"])
    print("Priority view:", summary["priority_view"])
    print("Mapping rows:", summary["mapping_rows"])
    print("Priority rows:", summary["priority_rows"])
    print("Output file:", summary["output_csv"])


if __name__ == "__main__":
    main()
