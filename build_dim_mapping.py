# -*- coding: utf-8 -*-

from __future__ import annotations

import csv
import json
import os
from pathlib import Path

import pymysql

from reason_mapping_seed import normalize_cell


PROJECT_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = PROJECT_DIR / "outputs"
DEFAULT_INPUT_CSV = OUTPUT_DIR / "reason_mapping_seed.csv"
DEFAULT_OUTPUT_CSV = OUTPUT_DIR / "dim_reason_mapping.csv"
DEFAULT_SUMMARY_JSON = OUTPUT_DIR / "dim_reason_mapping_summary.json"
DEFAULT_ENV_FILE = PROJECT_DIR / ".env"

REQUIRED_COLUMNS = [
    "ux_secondary_label",
    "raw_reason_example",
    "standardized_reason",
]

OUTPUT_COLUMNS = [
    "ux_secondary_label",
    "raw_reason",
    "standardized_reason",
]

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
        if name and os.environ.get(name) is None:
            os.environ[name] = value


def get_env_value(names, default=""):
    for name in names:
        value = os.environ.get(name)
        if value is not None and value != "":
            return value
    return default


def build_db_config(env_path=DEFAULT_ENV_FILE):
    load_env_file(env_path)
    port_value = get_env_value(["DB_PORT", "MYSQL_PORT"], "3306")
    try:
        port = int(port_value)
    except ValueError as exc:
        raise ValueError("DB_PORT must be an integer") from exc

    return {
        "host": get_env_value(["DB_HOST", "MYSQL_HOST"], "127.0.0.1"),
        "port": port,
        "user": get_env_value(["DB_USER", "MYSQL_USER"], "root"),
        "password": get_env_value(["DB_PASSWORD", "MYSQL_PASSWORD"], ""),
        "database": get_env_value(["DB_NAME", "DB_DATABASE", "MYSQL_DATABASE"], "bishe_reviews"),
        "charset": get_env_value(["DB_CHARSET", "MYSQL_CHARSET"], "utf8mb4"),
    }


DB_CONFIG = build_db_config()


def read_csv_rows(path):
    with Path(path).open("r", newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        fieldnames = list(reader.fieldnames or [])
        missing = [name for name in REQUIRED_COLUMNS if name not in fieldnames]
        if missing:
            raise ValueError("Input file missing required columns: %s" % ", ".join(missing))
        return list(reader)


def build_dim_rows(rows):
    dim_rows = []
    for row in rows:
        ux_secondary_label = normalize_cell(row.get("ux_secondary_label"))
        raw_reason = normalize_cell(row.get("raw_reason_example"))
        standardized_reason = normalize_cell(row.get("standardized_reason"))
        if not ux_secondary_label or not raw_reason or not standardized_reason:
            raise ValueError("dim_reason_mapping input contains blank required values")
        dim_rows.append(
            {
                "ux_secondary_label": ux_secondary_label,
                "raw_reason": raw_reason,
                "standardized_reason": standardized_reason,
            }
        )

    unique = {}
    for row in dim_rows:
        key = (
            row["ux_secondary_label"],
            row["raw_reason"],
            row["standardized_reason"],
        )
        unique[key] = row
    return list(unique.values())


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


def rebuild_dim_reason_mapping_table(rows):
    conn = pymysql.connect(**DB_CONFIG)
    try:
        with conn.cursor() as cur:
            cur.execute("DROP TABLE IF EXISTS `dim_reason_mapping`")
            cur.execute(
                """
                CREATE TABLE `dim_reason_mapping` (
                  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
                  `ux_secondary_label` varchar(64) NOT NULL,
                  `raw_reason` varchar(255) NOT NULL,
                  `standardized_reason` varchar(128) NOT NULL,
                  `imported_at` timestamp NOT NULL DEFAULT CURRENT_TIMESTAMP,
                  PRIMARY KEY (`id`),
                  UNIQUE KEY `uq_dim_reason_mapping_reason` (`ux_secondary_label`, `raw_reason`),
                  KEY `idx_dim_reason_mapping_standardized_reason` (`standardized_reason`)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci
                """
            )
            cur.executemany(
                """
                INSERT INTO `dim_reason_mapping`
                (`ux_secondary_label`, `raw_reason`, `standardized_reason`)
                VALUES (%s, %s, %s)
                """,
                [
                    (
                        row["ux_secondary_label"],
                        row["raw_reason"],
                        row["standardized_reason"],
                    )
                    for row in rows
                ],
            )
        conn.commit()
    finally:
        conn.close()


def build_dim_mapping(
    input_csv=DEFAULT_INPUT_CSV,
    output_csv=DEFAULT_OUTPUT_CSV,
    summary_json=DEFAULT_SUMMARY_JSON,
):
    rows = read_csv_rows(input_csv)
    dim_rows = build_dim_rows(rows)
    write_csv_rows(output_csv, dim_rows, OUTPUT_COLUMNS)
    rebuild_dim_reason_mapping_table(dim_rows)

    summary = {
        "input_csv": str(Path(input_csv)),
        "output_csv": str(Path(output_csv)),
        "input_rows": len(rows),
        "dim_rows": len(dim_rows),
        "database": DB_CONFIG["database"],
        "table": "dim_reason_mapping",
    }
    write_summary_json(summary_json, summary)
    return summary


def main():
    summary = build_dim_mapping()
    print("Input file:", summary["input_csv"])
    print("Output file:", summary["output_csv"])
    print("Input rows:", summary["input_rows"])
    print("dim_reason_mapping rows:", summary["dim_rows"])
    print("Database table:", summary["database"] + "." + summary["table"])


if __name__ == "__main__":
    main()
