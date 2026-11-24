import json
import os
import platform
import random
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np

from research.common import ROOT, artifact_root, hardware_summary, library_versions, load_config

PROFILE_ENV = "RECALLSHIELD_NB_PROFILE"
RUN_ENV = "RECALLSHIELD_NB_RUN_ID"


class MissingRunError(RuntimeError):
    pass


@dataclass(frozen=True)
class NotebookContext:
    name: str
    profile: str
    settings: dict[str, Any]
    notebook_run_id: str
    output_dir: Path
    seed: int

    def budget(self, key: str, default: Any = None) -> Any:
        return self.settings.get(key, default)


def configure_environment() -> None:
    os.environ.setdefault("DATA_DIR", str(ROOT / "data"))
    os.environ.setdefault("ARTIFACT_DIR", str(ROOT / "artifacts"))
    os.environ.setdefault("MODEL_CACHE_DIR", str(ROOT / ".models"))
    os.environ.setdefault("HF_HOME", str(ROOT / ".models" / "hf"))
    os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
    env_file = ROOT / ".env"
    if env_file.exists():
        for line in env_file.read_text().splitlines():
            if "=" in line and not line.startswith(("DATA_DIR", "ARTIFACT_DIR", "MODEL_CACHE_DIR")):
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip())
    for path in (ROOT / "backend", ROOT):
        if str(path) not in sys.path:
            sys.path.insert(0, str(path))


def start(name: str) -> NotebookContext:
    configure_environment()
    config = load_config("research/configs/notebooks.yaml")
    profile = os.environ.get(PROFILE_ENV, config.get("default_profile", "smoke"))
    settings = {**config["profiles"][profile], **config.get("notebooks", {}).get(name, {}).get(profile, {})}
    seed = int(config.get("seed", 42))
    random.seed(seed)
    np.random.seed(seed)
    notebook_run_id = os.environ.get(RUN_ENV) or f"{datetime.now(UTC):%Y%m%dT%H%M%SZ}-{profile}-interactive"
    output_dir = artifact_root() / "notebooks" / notebook_run_id / name
    output_dir.mkdir(parents=True, exist_ok=True)
    return NotebookContext(name, profile, settings, notebook_run_id, output_dir, seed)


def environment_record(context: NotebookContext) -> dict[str, Any]:
    record = {
        "notebook": context.name,
        "profile": context.profile,
        "notebook_run_id": context.notebook_run_id,
        "python": platform.python_version(),
        "libraries": library_versions(),
        "hardware": hardware_summary(),
        "device": select_device(),
        "executed_at": datetime.now(UTC).isoformat(),
    }
    (context.output_dir / "environment.json").write_text(json.dumps(record, indent=2, default=str))
    return record


def select_device() -> str:
    try:
        import torch

        if torch.cuda.is_available():
            return "cuda"
    except ImportError:
        return "cpu"
    return "cpu"


def list_runs(run_type: str | None = None, statuses: tuple[str, ...] = ("completed",)) -> list[dict[str, Any]]:
    runs_dir = artifact_root() / "runs"
    found = []
    if not runs_dir.exists():
        return found
    for path in sorted(runs_dir.iterdir(), reverse=True):
        manifest_path = path / "manifest.json"
        if not manifest_path.exists():
            continue
        manifest = json.loads(manifest_path.read_text())
        if run_type and manifest.get("run_type") != run_type:
            continue
        if manifest.get("status") not in statuses:
            continue
        found.append({"run_id": path.name, "path": path, "manifest": manifest})
    return found


def latest_run(run_type: str, statuses: tuple[str, ...] = ("completed",)) -> dict[str, Any]:
    runs = list_runs(run_type, statuses)
    if not runs:
        raise MissingRunError(f"No {'/'.join(statuses)} {run_type} run found under {artifact_root() / 'runs'}")
    return runs[0]


def load_run(run_id: str) -> dict[str, Any]:
    path = artifact_root() / "runs" / run_id
    manifest = json.loads((path / "manifest.json").read_text())
    aggregate_path = path / "aggregate.json"
    aggregate = json.loads(aggregate_path.read_text()) if aggregate_path.exists() else None
    if manifest.get("status") not in ("completed", "partial"):
        raise MissingRunError(f"Run {run_id} has status {manifest.get('status')}")
    return {"run_id": run_id, "path": path, "manifest": manifest, "aggregate": aggregate}


def compatible(
    runs: list[dict[str, Any]], keys: tuple[str, ...] = ("dataset_hash",)
) -> tuple[bool, dict[str, set[Any]]]:
    values = {key: {run["manifest"].get(key) for run in runs} for key in keys}
    return all(len(v) == 1 for v in values.values()), values


def stamp(ax: Any, run_id: str, n: int | str, unit_note: str = "") -> None:
    note = f"run {run_id} · n={n}" + (f" · {unit_note}" if unit_note else "")
    ax.annotate(note, xy=(0, -0.22), xycoords="axes fraction", fontsize=7, color="#5f6f85")


def save_figure(context: NotebookContext, fig: Any, name: str) -> Path:
    path = context.output_dir / f"{name}.png"
    fig.tight_layout()
    fig.savefig(path, dpi=130, bbox_inches="tight")
    return path


def save_table(context: NotebookContext, frame: Any, name: str) -> Path:
    path = context.output_dir / f"{name}.csv"
    frame.to_csv(path, index=False)
    return path


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)
