"""Local pipeline: load raw CSVs (or DataFrames) into DuckDB and run the SQL layers in order.

The same SQL files are what a cloud warehouse would run (see README "Portability"); DuckDB is the
local stand-in so reviewers can execute everything without cloud accounts.
"""
from __future__ import annotations

from datetime import date
from pathlib import Path

import duckdb
import pandas as pd

REPO = Path(__file__).resolve().parents[1]
SQL_DIR = REPO / "sql"
DATA_DIR = REPO / "sample-data"
SQL_FILES = ["00_staging.sql", "01_dimensions.sql", "02_facts.sql", "03_kpi_views.sql", "04_dq_checks.sql"]
RAW_TABLES = ["facilities", "departments", "payers", "diagnosis_groups", "providers", "denial_reasons",
              "security_entitlements", "patients", "encounters", "ed_visits", "claims", "or_cases", "surveys"]
DEFAULT_AS_OF = date(2025, 12, 31)
DEFAULT_PERIOD_START = date(2024, 1, 1)


def load_raw_from_csv(con: duckdb.DuckDBPyConnection, data_dir: Path = DATA_DIR) -> None:
    """Raw layer = files as delivered: every column VARCHAR, typing happens in staging."""
    for name in RAW_TABLES:
        path = (Path(data_dir) / f"{name}.csv").as_posix()
        con.execute(f"CREATE OR REPLACE TABLE raw_{name} AS "
                    f"SELECT * FROM read_csv('{path}', header = true, all_varchar = true)")


def load_raw_from_frames(con: duckdb.DuckDBPyConnection, frames: dict[str, pd.DataFrame]) -> None:
    """Test helper: register DataFrames as raw_* tables (cast to strings like the CSV loader)."""
    for name, df in frames.items():
        cols = ", ".join(f'"{c}" VARCHAR' for c in df.columns)
        con.execute(f"CREATE OR REPLACE TABLE raw_{name} ({cols})")
        if len(df):
            rows = [[None if pd.isna(v) else str(v) for v in r] for r in df.itertuples(index=False)]
            con.executemany(f"INSERT INTO raw_{name} VALUES ({', '.join('?' * len(df.columns))})", rows)


def set_config(con, as_of: date = DEFAULT_AS_OF, period_start: date = DEFAULT_PERIOD_START) -> None:
    con.execute("CREATE OR REPLACE TABLE cfg AS SELECT CAST(? AS DATE) AS as_of_date, CAST(? AS DATE) AS period_start",
                [as_of.isoformat(), period_start.isoformat()])


def run_sql_layers(con) -> None:
    for f in SQL_FILES:
        con.execute((SQL_DIR / f).read_text(encoding="utf-8"))


def build(db_path: str = ":memory:", data_dir: Path | None = DATA_DIR, frames: dict | None = None,
          as_of: date = DEFAULT_AS_OF, period_start: date = DEFAULT_PERIOD_START) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(db_path)
    if frames is not None:
        load_raw_from_frames(con, frames)
    else:
        load_raw_from_csv(con, data_dir)
    set_config(con, as_of, period_start)
    run_sql_layers(con)
    return con


def dq_results(con) -> pd.DataFrame:
    return con.execute("SELECT * FROM dq_results").df()
