# -*- coding: utf-8 -*-

from __future__ import annotations

import csv
import json
from pathlib import Path

import pymysql

from build_dim_mapping import DB_CONFIG


PROJECT_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = PROJECT_DIR / "outputs"
DEFAULT_INPUT_CSV = OUTPUT_DIR / "reviews_positive_insights.csv"
DEFAULT_SUMMARY_JSON = OUTPUT_DIR / "positive_views_summary.json"

POSITIVE_INSIGHT_TABLE = "reviews_positive_insights"

POSITIVE_INSIGHT_TABLE_COLUMNS = [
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

REQUIRED_COLUMNS = [
    "sentiment_uid",
    "selling_point",
    "is_primary",
    "hit_count",
    "first_hit_position",
    "positive_phrase",
    "aha_score",
]


def normalize_cell(value):
    if value is None:
        return ""
    return str(value).strip()


def parse_int(value, default=0):
    value = normalize_cell(value)
    if not value:
        return default
    try:
        return int(float(value))
    except ValueError as exc:
        raise ValueError("Expected integer-like value, got %r" % value) from exc


def read_csv_rows(path):
    path = Path(path)
    with path.open("r", newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        fieldnames = list(reader.fieldnames or [])
        missing = [name for name in POSITIVE_INSIGHT_TABLE_COLUMNS if name not in fieldnames]
        if missing:
            raise ValueError("Input file missing required columns: %s" % ", ".join(missing))
        return list(reader)


def build_positive_insight_table_rows(rows):
    table_rows = []
    for row in rows:
        normalized = {name: normalize_cell(row.get(name)) for name in POSITIVE_INSIGHT_TABLE_COLUMNS}
        missing = [name for name in REQUIRED_COLUMNS if normalize_cell(normalized.get(name)) == ""]
        if missing:
            raise ValueError("positive insight row contains blank required values: %s" % ", ".join(missing))

        normalized["is_primary"] = 1 if parse_int(normalized["is_primary"]) else 0
        normalized["hit_count"] = parse_int(normalized["hit_count"])
        normalized["first_hit_position"] = parse_int(normalized["first_hit_position"])
        normalized["aha_score"] = parse_int(normalized["aha_score"])
        table_rows.append(normalized)

    return table_rows


def build_positive_insight_table_sql():
    return """
CREATE TABLE `reviews_positive_insights` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `sentiment_uid` varchar(128) NOT NULL,
  `commentId` varchar(64) DEFAULT NULL,
  `review_month` char(7) DEFAULT NULL,
  `content` text,
  `selling_point` varchar(64) NOT NULL,
  `is_primary` tinyint(1) NOT NULL DEFAULT 0,
  `hit_keywords` varchar(255) DEFAULT NULL,
  `hit_count` int NOT NULL DEFAULT 0,
  `first_hit_position` int NOT NULL DEFAULT 0,
  `positive_phrase` varchar(255) NOT NULL,
  `strong_emotion_words` varchar(255) DEFAULT NULL,
  `aha_score` int NOT NULL DEFAULT 0,
  `aha_moment` varchar(255) DEFAULT NULL,
  `imported_at` timestamp NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  KEY `idx_positive_insights_point_month` (`selling_point`, `review_month`),
  KEY `idx_positive_insights_primary` (`is_primary`),
  KEY `idx_positive_insights_aha_score` (`aha_score`),
  KEY `idx_positive_insights_sentiment_uid` (`sentiment_uid`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci
""".strip()


def build_positive_selling_point_summary_sql():
    return """
CREATE OR REPLACE VIEW `v_positive_selling_point_summary` AS
WITH `base` AS (
  SELECT * FROM `reviews_positive_insights`
),
`grouped` AS (
  SELECT
    `base`.`selling_point` AS `selling_point`,
    COUNT(0) AS `total_mentions`,
    COUNT(DISTINCT `base`.`sentiment_uid`) AS `review_count`,
    SUM(CASE WHEN `base`.`is_primary` = 1 THEN 1 ELSE 0 END) AS `primary_mentions`,
    ROUND(SUM(CASE WHEN `base`.`is_primary` = 1 THEN 1 ELSE 0 END) / COUNT(0), 4) AS `primary_ratio`,
    SUM(CASE WHEN `base`.`aha_moment` IS NOT NULL AND `base`.`aha_moment` <> '' THEN 1 ELSE 0 END) AS `aha_moment_count`,
    ROUND(SUM(CASE WHEN `base`.`aha_moment` IS NOT NULL AND `base`.`aha_moment` <> '' THEN 1 ELSE 0 END) / COUNT(0), 4) AS `aha_moment_ratio`,
    ROUND(AVG(`base`.`aha_score`), 2) AS `avg_aha_score`,
    SUBSTRING_INDEX(
      GROUP_CONCAT(`base`.`positive_phrase` ORDER BY `base`.`is_primary` DESC, `base`.`hit_count` DESC, `base`.`id` ASC SEPARATOR ' || '),
      ' || ',
      1
    ) AS `representative_phrase`,
    SUBSTRING_INDEX(
      GROUP_CONCAT(NULLIF(`base`.`aha_moment`, '') ORDER BY `base`.`aha_score` DESC, `base`.`is_primary` DESC, `base`.`hit_count` DESC, `base`.`id` ASC SEPARATOR ' || '),
      ' || ',
      1
    ) AS `representative_aha_moment`
  FROM `base`
  GROUP BY `base`.`selling_point`
),
`phrase_stats` AS (
  SELECT
    `base`.`selling_point` AS `selling_point`,
    `base`.`positive_phrase` AS `positive_phrase`,
    COUNT(0) AS `phrase_count`,
    MAX(`base`.`aha_score`) AS `max_aha_score`
  FROM `base`
  WHERE `base`.`positive_phrase` IS NOT NULL
    AND `base`.`positive_phrase` <> ''
  GROUP BY `base`.`selling_point`, `base`.`positive_phrase`
),
`phrase_ranked` AS (
  SELECT
    `phrase_stats`.*,
    ROW_NUMBER() OVER (
      PARTITION BY `phrase_stats`.`selling_point`
      ORDER BY `phrase_stats`.`phrase_count` DESC,
               `phrase_stats`.`max_aha_score` DESC,
               `phrase_stats`.`positive_phrase` ASC
    ) AS `phrase_rank`
  FROM `phrase_stats`
),
`top_phrase_grouped` AS (
  SELECT
    `phrase_ranked`.`selling_point` AS `selling_point`,
    GROUP_CONCAT(
      CONCAT(`phrase_ranked`.`positive_phrase`, '(', `phrase_ranked`.`phrase_count`, ')')
      ORDER BY `phrase_ranked`.`phrase_rank` ASC
      SEPARATOR '; '
    ) AS `top_phrases`
  FROM `phrase_ranked`
  WHERE `phrase_ranked`.`phrase_rank` <= 5
  GROUP BY `phrase_ranked`.`selling_point`
)
SELECT
  `g`.`selling_point` AS `selling_point`,
  `g`.`total_mentions` AS `total_mentions`,
  `g`.`review_count` AS `review_count`,
  `g`.`primary_mentions` AS `primary_mentions`,
  `g`.`primary_ratio` AS `primary_ratio`,
  `g`.`aha_moment_count` AS `aha_moment_count`,
  `g`.`aha_moment_ratio` AS `aha_moment_ratio`,
  `g`.`avg_aha_score` AS `avg_aha_score`,
  `t`.`top_phrases` AS `top_phrases`,
  `g`.`representative_phrase` AS `representative_phrase`,
  `g`.`representative_aha_moment` AS `representative_aha_moment`
FROM `grouped` `g`
LEFT JOIN `top_phrase_grouped` `t`
  ON `g`.`selling_point` = `t`.`selling_point`
""".strip()


def build_positive_phrase_monthly_sql():
    return """
CREATE OR REPLACE VIEW `v_positive_phrase_monthly` AS
WITH `base` AS (
  SELECT * FROM `reviews_positive_insights`
  WHERE `review_month` IS NOT NULL
    AND `review_month` <> ''
    AND `positive_phrase` IS NOT NULL
    AND `positive_phrase` <> ''
),
`phrase_stats` AS (
  SELECT
    `base`.`review_month` AS `review_month`,
    `base`.`selling_point` AS `selling_point`,
    `base`.`positive_phrase` AS `positive_phrase`,
    COUNT(0) AS `phrase_count`,
    SUM(CASE WHEN `base`.`is_primary` = 1 THEN 1 ELSE 0 END) AS `primary_phrase_count`,
    SUM(CASE WHEN `base`.`aha_moment` IS NOT NULL AND `base`.`aha_moment` <> '' THEN 1 ELSE 0 END) AS `aha_moment_count`,
    MAX(`base`.`aha_score`) AS `max_aha_score`
  FROM `base`
  GROUP BY `base`.`review_month`, `base`.`selling_point`, `base`.`positive_phrase`
),
`ranked` AS (
  SELECT
    `phrase_stats`.*,
    ROW_NUMBER() OVER (
      PARTITION BY `phrase_stats`.`review_month`, `phrase_stats`.`selling_point`
      ORDER BY `phrase_stats`.`phrase_count` DESC,
               `phrase_stats`.`aha_moment_count` DESC,
               `phrase_stats`.`max_aha_score` DESC,
               `phrase_stats`.`positive_phrase` ASC
    ) AS `phrase_rank`
  FROM `phrase_stats`
)
SELECT
  `ranked`.`review_month` AS `review_month`,
  `ranked`.`selling_point` AS `selling_point`,
  `ranked`.`positive_phrase` AS `positive_phrase`,
  `ranked`.`phrase_count` AS `phrase_count`,
  `ranked`.`primary_phrase_count` AS `primary_phrase_count`,
  `ranked`.`aha_moment_count` AS `aha_moment_count`,
  `ranked`.`max_aha_score` AS `max_aha_score`,
  `ranked`.`phrase_rank` AS `phrase_rank`
FROM `ranked`
""".strip()


def build_positive_aha_moment_sql():
    return """
CREATE OR REPLACE VIEW `v_positive_aha_moment` AS
WITH `base` AS (
  SELECT * FROM `reviews_positive_insights`
),
`ranked` AS (
  SELECT
    `base`.`id` AS `positive_insight_id`,
    `base`.`sentiment_uid` AS `sentiment_uid`,
    `base`.`commentId` AS `commentId`,
    `base`.`review_month` AS `review_month`,
    `base`.`selling_point` AS `selling_point`,
    `base`.`is_primary` AS `is_primary`,
    `base`.`positive_phrase` AS `positive_phrase`,
    `base`.`strong_emotion_words` AS `strong_emotion_words`,
    `base`.`aha_score` AS `aha_score`,
    `base`.`aha_moment` AS `aha_moment`,
    `base`.`content` AS `content`,
    ROW_NUMBER() OVER (
      PARTITION BY `base`.`selling_point`
      ORDER BY `base`.`aha_score` DESC,
               `base`.`is_primary` DESC,
               `base`.`hit_count` DESC,
               `base`.`id` ASC
    ) AS `aha_rank`
  FROM `base`
  WHERE `base`.`aha_moment` IS NOT NULL
    AND `base`.`aha_moment` <> ''
)
SELECT
  `ranked`.`positive_insight_id` AS `positive_insight_id`,
  `ranked`.`sentiment_uid` AS `sentiment_uid`,
  `ranked`.`commentId` AS `commentId`,
  `ranked`.`review_month` AS `review_month`,
  `ranked`.`selling_point` AS `selling_point`,
  `ranked`.`is_primary` AS `is_primary`,
  `ranked`.`positive_phrase` AS `positive_phrase`,
  `ranked`.`strong_emotion_words` AS `strong_emotion_words`,
  `ranked`.`aha_score` AS `aha_score`,
  `ranked`.`aha_moment` AS `aha_moment`,
  `ranked`.`content` AS `content`,
  `ranked`.`aha_rank` AS `aha_rank`
FROM `ranked`
""".strip()


def write_summary_json(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def rebuild_positive_insights_table(rows):
    with pymysql.connect(**DB_CONFIG) as conn:
        with conn.cursor() as cur:
            cur.execute("DROP VIEW IF EXISTS `v_positive_aha_moment`")
            cur.execute("DROP VIEW IF EXISTS `v_positive_phrase_monthly`")
            cur.execute("DROP VIEW IF EXISTS `v_positive_selling_point_summary`")
            cur.execute("DROP TABLE IF EXISTS `reviews_positive_insights`")
            cur.execute(build_positive_insight_table_sql())
            if rows:
                cur.executemany(
                    """
                    INSERT INTO `reviews_positive_insights`
                    (`sentiment_uid`, `commentId`, `review_month`, `content`,
                     `selling_point`, `is_primary`, `hit_keywords`, `hit_count`,
                     `first_hit_position`, `positive_phrase`, `strong_emotion_words`,
                     `aha_score`, `aha_moment`)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    [
                        (
                            row["sentiment_uid"],
                            row["commentId"],
                            row["review_month"] or None,
                            row["content"],
                            row["selling_point"],
                            row["is_primary"],
                            row["hit_keywords"],
                            row["hit_count"],
                            row["first_hit_position"],
                            row["positive_phrase"],
                            row["strong_emotion_words"],
                            row["aha_score"],
                            row["aha_moment"],
                        )
                        for row in rows
                    ],
                )
        conn.commit()


def rebuild_positive_views(summary_json=DEFAULT_SUMMARY_JSON):
    view_sql = [
        ("v_positive_selling_point_summary", build_positive_selling_point_summary_sql()),
        ("v_positive_phrase_monthly", build_positive_phrase_monthly_sql()),
        ("v_positive_aha_moment", build_positive_aha_moment_sql()),
    ]

    with pymysql.connect(**DB_CONFIG) as conn:
        with conn.cursor() as cur:
            for _name, sql in view_sql:
                cur.execute(sql)

            counts = {}
            cur.execute("SELECT COUNT(*) FROM `reviews_positive_insights`")
            counts["reviews_positive_insights"] = cur.fetchone()[0]
            for name, _sql in view_sql:
                cur.execute("SELECT COUNT(*) FROM `%s`" % name)
                counts[name] = cur.fetchone()[0]
        conn.commit()

    summary = {
        "database": DB_CONFIG["database"],
        "table": "reviews_positive_insights",
        "views": [name for name, _sql in view_sql],
        "row_counts": counts,
    }
    write_summary_json(summary_json, summary)
    return summary


def build_positive_views(
    input_csv=DEFAULT_INPUT_CSV,
    summary_json=DEFAULT_SUMMARY_JSON,
):
    csv_rows = read_csv_rows(input_csv)
    table_rows = build_positive_insight_table_rows(csv_rows)
    rebuild_positive_insights_table(table_rows)
    summary = rebuild_positive_views(summary_json)
    summary["input_csv"] = str(Path(input_csv))
    summary["input_rows"] = len(csv_rows)
    write_summary_json(summary_json, summary)
    return summary


def main():
    summary = build_positive_views()
    print("Input file:", summary["input_csv"])
    print("Database:", summary["database"])
    print("Table:", summary["table"])
    print("Input rows:", summary["input_rows"])
    for name, count in summary["row_counts"].items():
        print("%s rows: %s" % (name, count))


if __name__ == "__main__":
    main()
