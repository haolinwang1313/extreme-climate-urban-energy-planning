from pathlib import Path
from typing import Dict, List
import datetime as dt
import subprocess

from .io import file_info


def get_git_commit(repo_dir: Path) -> str:
    try:
        return (
            subprocess.check_output(
                ["git", "-C", str(repo_dir), "rev-parse", "HEAD"], stderr=subprocess.DEVNULL
            )
            .decode()
            .strip()
        )
    except Exception:
        return "unknown"


def build_inputs_snapshot(paths: List[Path], field_mappings: Dict, unit_rules: Dict) -> Dict:
    return {
        "files": {p.name: file_info(p) for p in paths},
        "field_mappings": field_mappings,
        "unit_rules": unit_rules,
    }


def build_run_metadata(repo_dir: Path, outputs: Dict, inputs_snapshot_path: Path) -> Dict:
    return {
        "run_time": dt.datetime.now().isoformat(),
        "git_commit": get_git_commit(repo_dir),
        "inputs_snapshot": str(inputs_snapshot_path),
        "outputs": outputs,
    }
