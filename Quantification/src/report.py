from pathlib import Path
from typing import Dict

import pandas as pd

from .io import write_csv, write_json


def save_tables(
    tables: Dict[str, pd.DataFrame],
    base_dir: Path,
) -> None:
    tables_dir = base_dir / "tables"
    tables_dir.mkdir(parents=True, exist_ok=True)
    for name, df in tables.items():
        write_csv(df, tables_dir / f"{name}.csv")


def save_metrics_json(metrics: Dict, path: Path) -> None:
    write_json(metrics, path)
