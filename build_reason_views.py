# -*- coding: utf-8 -*-

from __future__ import annotations

import csv
import json
from pathlib import Path

import pymysql

from build_dim_mapping import DB_CONFIG


PROJECT_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = PROJECT_DIR / "outputs"
DEFAULT_SUMMARY_JSON = OUTPUT_DIR / "reason_views_summary.json"
DEFAULT_PROBLEM_PRIORITY_CSV = OUTPUT_DIR / "problem_priority_ranking.csv"
DEFAULT_PROBLEM_MONTHLY_CSV = OUTPUT_DIR / "problem_priority_monthly.csv"

NEGATIVE_PROBLEM_PRIORITY_COLUMNS = [
    "ux_primary_label",
    "ux_secondary_label",
    "problem_frequency",
    "problem_frequency_ratio",
    "avg_negative_intensity",
    "max_negative_intensity",
    "high_intensity_count",
    "high_intensity_ratio",
    "frequency_threshold",
    "intensity_threshold",
    "priority_quadrant",
    "priority_level",
    "top_problem_reasons",
    "representative_review",
]

NEGATIVE_PROBLEM_MONTHLY_COLUMNS = [
    "review_month",
    "ux_primary_label",
    "ux_secondary_label",
    "monthly_problem_frequency",
    "monthly_problem_frequency_ratio",
    "monthly_avg_negative_intensity",
    "monthly_max_negative_intensity",
    "monthly_high_intensity_count",
    "monthly_high_intensity_ratio",
    "monthly_frequency_threshold",
    "monthly_intensity_threshold",
    "monthly_priority_quadrant",
    "monthly_priority_level",
    "monthly_top_reasons",
    "monthly_representative_review",
]


def build_negative_reason_drilldown_sql():
    return """
CREATE OR REPLACE VIEW `v_negative_reason_drilldown` AS
SELECT
  `r`.`id` AS `negative_diagnosis_id`,
  `r`.`commentId` AS `commentId`,
  `r`.`sentiment_uid` AS `sentiment_uid`,
  `r`.`content` AS `content`,
  COALESCE(NULLIF(`r`.`creationTime`, ''), NULLIF(`r`.`source_creationTime`, '')) AS `review_time`,
  DATE_FORMAT(
    STR_TO_DATE(COALESCE(NULLIF(`r`.`creationTime`, ''), NULLIF(`r`.`source_creationTime`, '')), '%Y-%m-%d %H:%i:%s'),
    '%Y-%m'
  ) AS `review_month`,
  `r`.`sentiment_label` AS `sentiment_label`,
  `r`.`negative_intensity_score` AS `negative_intensity_score`,
  `r`.`negative_intensity_level` AS `negative_intensity_level`,
  `r`.`negative_intensity_reason` AS `negative_intensity_reason`,
  `r`.`ux_primary_label` AS `ux_primary_label`,
  `r`.`ux_secondary_label` AS `ux_secondary_label`,
  `r`.`ux_label_reason` AS `raw_reason`,
  `m`.`standardized_reason` AS `standardized_reason`
FROM `reviews_negative_diagnosis` `r`
JOIN `dim_reason_mapping` `m`
  ON `m`.`ux_secondary_label` = `r`.`ux_secondary_label`
 AND `m`.`raw_reason` = `r`.`ux_label_reason`
WHERE `r`.`sentiment_label` = 0
  AND `r`.`ux_primary_label` IS NOT NULL
  AND `r`.`ux_primary_label` <> ''
  AND `r`.`ux_secondary_label` IS NOT NULL
  AND `r`.`ux_secondary_label` <> ''
  AND `m`.`standardized_reason` IS NOT NULL
  AND `m`.`standardized_reason` <> ''
""".strip()


def build_negative_problem_priority_sql():
    return """
CREATE OR REPLACE VIEW `v_negative_problem_priority` AS
WITH `base` AS (
  SELECT * FROM `v_negative_reason_drilldown`
),
`grouped` AS (
  SELECT
    `base`.`ux_primary_label` AS `ux_primary_label`,
    `base`.`ux_secondary_label` AS `ux_secondary_label`,
    COUNT(0) AS `problem_frequency`,
    ROUND(AVG(`base`.`negative_intensity_score`), 2) AS `avg_negative_intensity`,
    MAX(`base`.`negative_intensity_score`) AS `max_negative_intensity`,
    SUM(CASE WHEN `base`.`negative_intensity_score` >= 4 THEN 1 ELSE 0 END) AS `high_intensity_count`,
    ROUND(SUM(CASE WHEN `base`.`negative_intensity_score` >= 4 THEN 1 ELSE 0 END) / COUNT(0), 4) AS `high_intensity_ratio`,
    SUBSTRING_INDEX(
      GROUP_CONCAT(`base`.`content` ORDER BY `base`.`negative_intensity_score` DESC, `base`.`negative_diagnosis_id` ASC SEPARATOR ' || '),
      ' || ',
      1
    ) AS `representative_review`
  FROM `base`
  GROUP BY `base`.`ux_primary_label`, `base`.`ux_secondary_label`
),
`reason_stats` AS (
  SELECT
    `base`.`ux_primary_label` AS `ux_primary_label`,
    `base`.`ux_secondary_label` AS `ux_secondary_label`,
    `base`.`standardized_reason` AS `standardized_reason`,
    COUNT(0) AS `reason_frequency`,
    ROUND(AVG(`base`.`negative_intensity_score`), 2) AS `reason_avg_negative_intensity`,
    MAX(`base`.`negative_intensity_score`) AS `reason_max_negative_intensity`
  FROM `base`
  GROUP BY `base`.`ux_primary_label`, `base`.`ux_secondary_label`, `base`.`standardized_reason`
),
`reason_ranked` AS (
  SELECT
    `reason_stats`.*,
    ROW_NUMBER() OVER (
      PARTITION BY `reason_stats`.`ux_primary_label`, `reason_stats`.`ux_secondary_label`
      ORDER BY `reason_stats`.`reason_frequency` DESC,
               `reason_stats`.`reason_avg_negative_intensity` DESC,
               `reason_stats`.`reason_max_negative_intensity` DESC,
               `reason_stats`.`standardized_reason` ASC
    ) AS `reason_rank`
  FROM `reason_stats`
),
`top_reason_grouped` AS (
  SELECT
    `reason_ranked`.`ux_primary_label` AS `ux_primary_label`,
    `reason_ranked`.`ux_secondary_label` AS `ux_secondary_label`,
    GROUP_CONCAT(
      CONCAT(`reason_ranked`.`standardized_reason`, '(', `reason_ranked`.`reason_frequency`, ')')
      ORDER BY `reason_ranked`.`reason_rank` ASC
      SEPARATOR '; '
    ) AS `top_reasons`
  FROM `reason_ranked`
  WHERE `reason_ranked`.`reason_rank` <= 3
  GROUP BY `reason_ranked`.`ux_primary_label`, `reason_ranked`.`ux_secondary_label`
),
`thresholds` AS (
  SELECT
    ROUND(AVG(`grouped`.`problem_frequency`), 2) AS `frequency_threshold`,
    ROUND(AVG(`grouped`.`avg_negative_intensity`), 2) AS `intensity_threshold`
  FROM `grouped`
),
`totals` AS (
  SELECT SUM(`grouped`.`problem_frequency`) AS `total_negative_reviews`
  FROM `grouped`
)
SELECT
  `g`.`ux_primary_label` AS `ux_primary_label`,
  `g`.`ux_secondary_label` AS `ux_secondary_label`,
  `g`.`problem_frequency` AS `problem_frequency`,
  ROUND(`g`.`problem_frequency` / NULLIF(`t`.`total_negative_reviews`, 0), 4) AS `problem_frequency_ratio`,
  `g`.`avg_negative_intensity` AS `avg_negative_intensity`,
  `g`.`max_negative_intensity` AS `max_negative_intensity`,
  `g`.`high_intensity_count` AS `high_intensity_count`,
  `g`.`high_intensity_ratio` AS `high_intensity_ratio`,
  `th`.`frequency_threshold` AS `frequency_threshold`,
  `th`.`intensity_threshold` AS `intensity_threshold`,
  CASE
    WHEN `g`.`problem_frequency` >= `th`.`frequency_threshold`
     AND `g`.`avg_negative_intensity` >= `th`.`intensity_threshold` THEN '第一象限：高频高强度'
    WHEN `g`.`problem_frequency` < `th`.`frequency_threshold`
     AND `g`.`avg_negative_intensity` >= `th`.`intensity_threshold` THEN '第二象限：低频高强度'
    WHEN `g`.`problem_frequency` >= `th`.`frequency_threshold`
     AND `g`.`avg_negative_intensity` < `th`.`intensity_threshold` THEN '第四象限：高频低强度'
    ELSE '第三象限：低频低强度'
  END AS `priority_quadrant`,
  CASE
    WHEN `g`.`problem_frequency` >= `th`.`frequency_threshold`
     AND `g`.`avg_negative_intensity` >= `th`.`intensity_threshold` THEN 'P0'
    WHEN `g`.`problem_frequency` < `th`.`frequency_threshold`
     AND `g`.`avg_negative_intensity` >= `th`.`intensity_threshold` THEN 'P1'
    WHEN `g`.`problem_frequency` >= `th`.`frequency_threshold`
     AND `g`.`avg_negative_intensity` < `th`.`intensity_threshold` THEN 'P2'
    ELSE 'P3'
  END AS `priority_level`,
  `tr`.`top_reasons` AS `top_reasons`,
  `tr`.`top_reasons` AS `top_problem_reasons`,
  `g`.`representative_review` AS `representative_review`
FROM `grouped` `g`
JOIN `thresholds` `th`
JOIN `totals` `t`
LEFT JOIN `top_reason_grouped` `tr`
  ON `g`.`ux_primary_label` = `tr`.`ux_primary_label`
 AND `g`.`ux_secondary_label` = `tr`.`ux_secondary_label`
""".strip()


def build_negative_problem_monthly_sql():
    return """
CREATE OR REPLACE VIEW `v_negative_problem_monthly` AS
WITH `base` AS (
  SELECT * FROM `v_negative_reason_drilldown`
  WHERE `review_month` IS NOT NULL
),
`grouped` AS (
  SELECT
    `base`.`review_month` AS `review_month`,
    `base`.`ux_primary_label` AS `ux_primary_label`,
    `base`.`ux_secondary_label` AS `ux_secondary_label`,
    COUNT(0) AS `monthly_problem_frequency`,
    ROUND(AVG(`base`.`negative_intensity_score`), 2) AS `monthly_avg_negative_intensity`,
    MAX(`base`.`negative_intensity_score`) AS `monthly_max_negative_intensity`,
    SUM(CASE WHEN `base`.`negative_intensity_score` >= 4 THEN 1 ELSE 0 END) AS `monthly_high_intensity_count`,
    ROUND(SUM(CASE WHEN `base`.`negative_intensity_score` >= 4 THEN 1 ELSE 0 END) / COUNT(0), 4) AS `monthly_high_intensity_ratio`,
    SUBSTRING_INDEX(
      GROUP_CONCAT(`base`.`content` ORDER BY `base`.`negative_intensity_score` DESC, `base`.`negative_diagnosis_id` ASC SEPARATOR ' || '),
      ' || ',
      1
    ) AS `monthly_representative_review`
  FROM `base`
  GROUP BY `base`.`review_month`, `base`.`ux_primary_label`, `base`.`ux_secondary_label`
),
`reason_stats` AS (
  SELECT
    `base`.`review_month` AS `review_month`,
    `base`.`ux_primary_label` AS `ux_primary_label`,
    `base`.`ux_secondary_label` AS `ux_secondary_label`,
    `base`.`standardized_reason` AS `standardized_reason`,
    COUNT(0) AS `reason_frequency`,
    ROUND(AVG(`base`.`negative_intensity_score`), 2) AS `reason_avg_negative_intensity`,
    MAX(`base`.`negative_intensity_score`) AS `reason_max_negative_intensity`
  FROM `base`
  GROUP BY `base`.`review_month`, `base`.`ux_primary_label`, `base`.`ux_secondary_label`, `base`.`standardized_reason`
),
`reason_ranked` AS (
  SELECT
    `reason_stats`.*,
    ROW_NUMBER() OVER (
      PARTITION BY `reason_stats`.`review_month`, `reason_stats`.`ux_primary_label`, `reason_stats`.`ux_secondary_label`
      ORDER BY `reason_stats`.`reason_frequency` DESC,
               `reason_stats`.`reason_avg_negative_intensity` DESC,
               `reason_stats`.`reason_max_negative_intensity` DESC,
               `reason_stats`.`standardized_reason` ASC
    ) AS `reason_rank`
  FROM `reason_stats`
),
`top_reason_grouped` AS (
  SELECT
    `reason_ranked`.`review_month` AS `review_month`,
    `reason_ranked`.`ux_primary_label` AS `ux_primary_label`,
    `reason_ranked`.`ux_secondary_label` AS `ux_secondary_label`,
    GROUP_CONCAT(
      CONCAT(`reason_ranked`.`standardized_reason`, '(', `reason_ranked`.`reason_frequency`, ')')
      ORDER BY `reason_ranked`.`reason_rank` ASC
      SEPARATOR '; '
    ) AS `monthly_top_reasons`
  FROM `reason_ranked`
  WHERE `reason_ranked`.`reason_rank` <= 3
  GROUP BY `reason_ranked`.`review_month`, `reason_ranked`.`ux_primary_label`, `reason_ranked`.`ux_secondary_label`
),
`monthly_totals` AS (
  SELECT
    `grouped`.`review_month` AS `review_month`,
    SUM(`grouped`.`monthly_problem_frequency`) AS `monthly_total_negative_reviews`
  FROM `grouped`
  GROUP BY `grouped`.`review_month`
),
`monthly_thresholds` AS (
  SELECT
    `grouped`.`review_month` AS `review_month`,
    ROUND(AVG(`grouped`.`monthly_problem_frequency`), 2) AS `monthly_frequency_threshold`,
    ROUND(AVG(`grouped`.`monthly_avg_negative_intensity`), 2) AS `monthly_intensity_threshold`
  FROM `grouped`
  GROUP BY `grouped`.`review_month`
)
SELECT
  `g`.`review_month` AS `review_month`,
  `g`.`ux_primary_label` AS `ux_primary_label`,
  `g`.`ux_secondary_label` AS `ux_secondary_label`,
  `g`.`monthly_problem_frequency` AS `monthly_problem_frequency`,
  ROUND(`g`.`monthly_problem_frequency` / NULLIF(`t`.`monthly_total_negative_reviews`, 0), 4) AS `monthly_problem_frequency_ratio`,
  `g`.`monthly_avg_negative_intensity` AS `monthly_avg_negative_intensity`,
  `g`.`monthly_max_negative_intensity` AS `monthly_max_negative_intensity`,
  `g`.`monthly_high_intensity_count` AS `monthly_high_intensity_count`,
  `g`.`monthly_high_intensity_ratio` AS `monthly_high_intensity_ratio`,
  `th`.`monthly_frequency_threshold` AS `monthly_frequency_threshold`,
  `th`.`monthly_intensity_threshold` AS `monthly_intensity_threshold`,
  CASE
    WHEN `g`.`monthly_problem_frequency` >= `th`.`monthly_frequency_threshold`
     AND `g`.`monthly_avg_negative_intensity` >= `th`.`monthly_intensity_threshold` THEN '第一象限：高频高强度'
    WHEN `g`.`monthly_problem_frequency` < `th`.`monthly_frequency_threshold`
     AND `g`.`monthly_avg_negative_intensity` >= `th`.`monthly_intensity_threshold` THEN '第二象限：低频高强度'
    WHEN `g`.`monthly_problem_frequency` >= `th`.`monthly_frequency_threshold`
     AND `g`.`monthly_avg_negative_intensity` < `th`.`monthly_intensity_threshold` THEN '第四象限：高频低强度'
    ELSE '第三象限：低频低强度'
  END AS `monthly_priority_quadrant`,
  CASE
    WHEN `g`.`monthly_problem_frequency` >= `th`.`monthly_frequency_threshold`
     AND `g`.`monthly_avg_negative_intensity` >= `th`.`monthly_intensity_threshold` THEN 'P0'
    WHEN `g`.`monthly_problem_frequency` < `th`.`monthly_frequency_threshold`
     AND `g`.`monthly_avg_negative_intensity` >= `th`.`monthly_intensity_threshold` THEN 'P1'
    WHEN `g`.`monthly_problem_frequency` >= `th`.`monthly_frequency_threshold`
     AND `g`.`monthly_avg_negative_intensity` < `th`.`monthly_intensity_threshold` THEN 'P2'
    ELSE 'P3'
  END AS `monthly_priority_level`,
  `tr`.`monthly_top_reasons` AS `monthly_top_reasons`,
  `g`.`monthly_representative_review` AS `monthly_representative_review`
FROM `grouped` `g`
JOIN `monthly_totals` `t`
  ON `g`.`review_month` = `t`.`review_month`
JOIN `monthly_thresholds` `th`
  ON `g`.`review_month` = `th`.`review_month`
LEFT JOIN `top_reason_grouped` `tr`
  ON `g`.`review_month` = `tr`.`review_month`
 AND `g`.`ux_primary_label` = `tr`.`ux_primary_label`
 AND `g`.`ux_secondary_label` = `tr`.`ux_secondary_label`
""".strip()


def write_summary_json(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def normalize_cell(value):
    if value is None:
        return ""
    return str(value).strip()


def write_csv_rows_to_path(path, rows, fieldnames):
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({field: normalize_cell(row.get(field)) for field in fieldnames})


def write_csv_rows(path, rows, fieldnames):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    write_csv_rows_to_path(path, rows, fieldnames)
    return path


def fetch_negative_problem_priority_rows():
    with pymysql.connect(**DB_CONFIG, cursorclass=pymysql.cursors.DictCursor) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                  `ux_primary_label`,
                  `ux_secondary_label`,
                  `problem_frequency`,
                  `problem_frequency_ratio`,
                  `avg_negative_intensity`,
                  `max_negative_intensity`,
                  `high_intensity_count`,
                  `high_intensity_ratio`,
                  `frequency_threshold`,
                  `intensity_threshold`,
                  `priority_quadrant`,
                  `priority_level`,
                  `top_problem_reasons`,
                  `representative_review`
                FROM `v_negative_problem_priority`
                ORDER BY
                  CASE `priority_level`
                    WHEN 'P0' THEN 0
                    WHEN 'P1' THEN 1
                    WHEN 'P2' THEN 2
                    ELSE 3
                  END,
                  `problem_frequency` DESC,
                  `avg_negative_intensity` DESC,
                  `ux_secondary_label` ASC
                """
            )
            return list(cur.fetchall())


def fetch_negative_problem_monthly_rows():
    with pymysql.connect(**DB_CONFIG, cursorclass=pymysql.cursors.DictCursor) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                  `review_month`,
                  `ux_primary_label`,
                  `ux_secondary_label`,
                  `monthly_problem_frequency`,
                  `monthly_problem_frequency_ratio`,
                  `monthly_avg_negative_intensity`,
                  `monthly_max_negative_intensity`,
                  `monthly_high_intensity_count`,
                  `monthly_high_intensity_ratio`,
                  `monthly_frequency_threshold`,
                  `monthly_intensity_threshold`,
                  `monthly_priority_quadrant`,
                  `monthly_priority_level`,
                  `monthly_top_reasons`,
                  `monthly_representative_review`
                FROM `v_negative_problem_monthly`
                ORDER BY
                  `review_month` ASC,
                  CASE `monthly_priority_level`
                    WHEN 'P0' THEN 0
                    WHEN 'P1' THEN 1
                    WHEN 'P2' THEN 2
                    ELSE 3
                  END,
                  `monthly_problem_frequency` DESC,
                  `ux_secondary_label` ASC
                """
            )
            return list(cur.fetchall())


def rebuild_reason_views(summary_json=DEFAULT_SUMMARY_JSON):
    view_sql = [
        ("v_negative_reason_drilldown", build_negative_reason_drilldown_sql()),
        ("v_negative_problem_priority", build_negative_problem_priority_sql()),
        ("v_negative_problem_monthly", build_negative_problem_monthly_sql()),
    ]

    with pymysql.connect(**DB_CONFIG) as conn:
        with conn.cursor() as cur:
            for _name, sql in view_sql:
                cur.execute(sql)

            counts = {}
            for name, _sql in view_sql:
                cur.execute("SELECT COUNT(*) FROM `%s`" % name)
                counts[name] = cur.fetchone()[0]
        conn.commit()

    priority_rows = fetch_negative_problem_priority_rows()
    monthly_rows = fetch_negative_problem_monthly_rows()
    priority_csv = write_csv_rows(DEFAULT_PROBLEM_PRIORITY_CSV, priority_rows, NEGATIVE_PROBLEM_PRIORITY_COLUMNS)
    monthly_csv = write_csv_rows(DEFAULT_PROBLEM_MONTHLY_CSV, monthly_rows, NEGATIVE_PROBLEM_MONTHLY_COLUMNS)

    summary = {
        "database": DB_CONFIG["database"],
        "views": [name for name, _sql in view_sql],
        "row_counts": counts,
        "output_csvs": {
            "problem_priority_ranking": str(priority_csv),
            "problem_priority_monthly": str(monthly_csv),
        },
        "exported_rows": {
            "problem_priority_ranking": len(priority_rows),
            "problem_priority_monthly": len(monthly_rows),
        },
    }
    write_summary_json(summary_json, summary)
    return summary


def main():
    summary = rebuild_reason_views()
    print("Database:", summary["database"])
    for view_name in summary["views"]:
        print("%s rows: %s" % (view_name, summary["row_counts"][view_name]))


if __name__ == "__main__":
    main()
