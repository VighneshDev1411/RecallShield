import hashlib
import json
import os
import platform
import subprocess
import tempfile
import uuid
from datetime import UTC, datetime
from importlib import metadata
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent
RESEARCH_DIR = ROOT / "research"
RUN_SCHEMA_VERSION = 1
TRACKED_LIBRARIES = (
    "qdrant-client",
    "fastembed",
    "sentence-transformers",
    "transformers",
    "torch",
    "numpy",
    "pandas",
    "scikit-learn",
    "sqlalchemy",
    "fastapi",
)


def artifact_root() -> Path:
    return Path(os.environ.get("ARTIFACT_DIR", ROOT / "artifacts"))


def load_config(path: str | Path) -> dict[str, Any]:
    resolved = Path(path)
    if not resolved.is_absolute():
        resolved = ROOT / resolved
    return yaml.safe_load(resolved.read_text())


def stable_hash(payload: Any) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()


def file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def git_output(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True, cwd=ROOT, check=True).stdout.strip()


def sysctl(name: str) -> str:
    return subprocess.run(["sysctl", "-n", name], capture_output=True, text=True, check=True).stdout.strip()


def code_version() -> dict[str, Any]:
    try:
        commit = git_output("rev-parse", "HEAD")
        dirty = bool(git_output("status", "--porcelain"))
        return {"git_commit": commit, "dirty": dirty, "source_hash": source_hash()}
    except (subprocess.CalledProcessError, FileNotFoundError):
        return {"git_commit": None, "dirty": None, "source_hash": source_hash()}


def source_hash() -> str:
    digest = hashlib.sha256()
    for base in (ROOT / "backend" / "app", ROOT / "research"):
        if not base.exists():
            continue
        for path in sorted(base.rglob("*.py")):
            digest.update(str(path.relative_to(ROOT)).encode())
            digest.update(path.read_bytes())
    return digest.hexdigest()


def library_versions() -> dict[str, str | None]:
    versions: dict[str, str | None] = {}
    for name in TRACKED_LIBRARIES:
        try:
            versions[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            versions[name] = None
    return versions


def hardware_summary() -> dict[str, Any]:
    info: dict[str, Any] = {
        "machine": platform.machine(),
        "platform": platform.platform(),
        "python": platform.python_version(),
        "cpu_count": os.cpu_count(),
        "in_container": Path("/.dockerenv").exists(),
    }
    try:
        if platform.system() == "Darwin":
            info["cpu"] = sysctl("machdep.cpu.brand_string")
            info["memory_gb"] = round(int(sysctl("hw.memsize")) / 1e9, 1)
        elif Path("/proc/meminfo").exists():
            mem_kb = int(Path("/proc/meminfo").read_text().split("\n")[0].split()[1])
            info["memory_gb"] = round(mem_kb / 1e6, 1)
            cpuinfo = Path("/proc/cpuinfo").read_text().splitlines()
            cpu_lines = [line for line in cpuinfo if line.startswith("model name")]
            info["cpu"] = cpu_lines[0].split(":", 1)[1].strip() if cpu_lines else platform.processor()
    except (OSError, subprocess.CalledProcessError, ValueError):
        pass
    info["summary"] = (
        f"{info.get('cpu', info['machine'])}, {info['cpu_count']} logical CPUs, {info.get('memory_gb', '?')} GB"
    )
    return info


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    with os.fdopen(fd, "w") as handle:
        handle.write(text)
    os.replace(temp, path)


def atomic_write_json(path: Path, payload: Any) -> None:
    atomic_write_text(path, json.dumps(payload, indent=2, sort_keys=True, default=str))


class RunDirectory:
    def __init__(self, run_type: str, label: str) -> None:
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        safe_label = "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in label)[:40]
        self.run_id = f"{stamp}-{run_type}-{safe_label}-{uuid.uuid4().hex[:6]}"
        self.path = artifact_root() / "runs" / self.run_id
        if self.path.exists():
            raise FileExistsError(f"Run directory already exists: {self.path}")
        self.path.mkdir(parents=True)
        (self.path / "plots").mkdir()
        self.run_type = run_type
        self.created_at = datetime.now(UTC).isoformat()

    def write_json(self, name: str, payload: Any) -> None:
        atomic_write_json(self.path / name, payload)

    def write_jsonl(self, name: str, rows: list[dict[str, Any]]) -> None:
        atomic_write_text(
            self.path / name, "".join(json.dumps(row, sort_keys=True, default=str) + "\n" for row in rows)
        )

    def plot_path(self, name: str) -> Path:
        return self.path / "plots" / name

    def manifest(self, status: str, **fields: Any) -> dict[str, Any]:
        payload = {
            "schema_version": RUN_SCHEMA_VERSION,
            "run_id": self.run_id,
            "run_type": self.run_type,
            "status": status,
            "created_at": self.created_at,
            "completed_at": datetime.now(UTC).isoformat(),
            "code": code_version(),
            "libraries": library_versions(),
            "hardware": hardware_summary(),
            **fields,
        }
        self.write_json("manifest.json", payload)
        return payload
