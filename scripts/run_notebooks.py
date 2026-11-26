import argparse
import json
import os
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import nbformat
from nbclient import NotebookClient
from nbclient.exceptions import CellExecutionError, CellTimeoutError

ROOT = Path(__file__).resolve().parent.parent
NOTEBOOK_DIR = ROOT / "notebooks"
TIMEOUTS = {"smoke": 1800, "full": 7200}
KERNEL_NAME = "recallshield"


def artifact_dir() -> Path:
    return Path(os.environ.get("ARTIFACT_DIR", ROOT / "artifacts")) / "notebooks"


def register_kernel(out_dir: Path) -> None:
    spec_dir = out_dir / "jupyter" / "kernels" / KERNEL_NAME
    spec_dir.mkdir(parents=True)
    spec = {
        "argv": [sys.executable, "-m", "ipykernel_launcher", "-f", "{connection_file}"],
        "display_name": "RecallShield (Python 3.12)",
        "language": "python",
    }
    (spec_dir / "kernel.json").write_text(json.dumps(spec, indent=2))
    os.environ["JUPYTER_PATH"] = os.pathsep.join(
        p for p in [str(out_dir / "jupyter"), os.environ.get("JUPYTER_PATH", "")] if p
    )


def execute(profile: str, only: list[str]) -> int:
    run_id = f"{datetime.now(UTC):%Y%m%dT%H%M%SZ}-{profile}"
    out_dir = artifact_dir() / run_id
    out_dir.mkdir(parents=True, exist_ok=False)
    register_kernel(out_dir)
    os.environ["RECALLSHIELD_NB_PROFILE"] = profile
    os.environ["RECALLSHIELD_NB_RUN_ID"] = run_id
    os.environ.setdefault("PYTHONPATH", f"{ROOT / 'backend'}{os.pathsep}{ROOT}")
    statuses = []
    notebooks = sorted(NOTEBOOK_DIR.glob("[0-9][0-9]_*.ipynb"))
    if only:
        notebooks = [nb for nb in notebooks if any(nb.name.startswith(prefix) for prefix in only)]
    for path in notebooks:
        notebook = nbformat.read(path, as_version=4)
        client = NotebookClient(
            notebook,
            timeout=TIMEOUTS[profile],
            kernel_name=KERNEL_NAME,
            resources={"metadata": {"path": str(NOTEBOOK_DIR)}},
            allow_errors=False,
        )
        started = time.perf_counter()
        status, error = "succeeded", None
        try:
            client.execute()
        except (CellExecutionError, CellTimeoutError) as caught:
            status, error = "failed", str(caught).splitlines()[-1][:500] if str(caught) else type(caught).__name__
        duration = round(time.perf_counter() - started, 1)
        nbformat.write(notebook, out_dir / path.name)
        statuses.append({"notebook": path.name, "status": status, "duration_s": duration, "error": error})
        print(f"{path.name}: {status} in {duration}s" + (f" ({error})" if error else ""), flush=True)
    summary = {
        "run_id": run_id,
        "profile": profile,
        "finished_at": datetime.now(UTC).isoformat(),
        "notebooks": statuses,
        "all_succeeded": all(s["status"] == "succeeded" for s in statuses),
    }
    (out_dir / "status.json").write_text(json.dumps(summary, indent=2))
    print(
        json.dumps(
            {"run_id": run_id, "succeeded": sum(s["status"] == "succeeded" for s in statuses), "total": len(statuses)}
        )
    )
    return 0 if summary["all_succeeded"] else 1


def report() -> int:
    from nbconvert import HTMLExporter

    runs = sorted(p for p in artifact_dir().iterdir() if (p / "status.json").exists())
    if not runs:
        print("No executed notebook run found; run make notebooks-smoke or make notebooks-run first")
        return 1
    latest = runs[-1]
    status = json.loads((latest / "status.json").read_text())
    exporter = HTMLExporter()
    html_dir = latest / "html"
    html_dir.mkdir(exist_ok=True)
    index = [
        f"# Notebook report {status['run_id']} ({status['profile']})",
        "",
        "| Notebook | Status | Duration (s) | Figures |",
        "| --- | --- | --- | --- |",
    ]
    for entry in status["notebooks"]:
        body, _ = exporter.from_notebook_node(nbformat.read(latest / entry["notebook"], as_version=4))
        (html_dir / entry["notebook"].replace(".ipynb", ".html")).write_text(body)
        figure_dir = latest / entry["notebook"].replace(".ipynb", "")
        figures = sorted(p.name for p in figure_dir.glob("*.png")) if figure_dir.exists() else []
        index.append(
            f"| {entry['notebook']} | {entry['status']} | {entry['duration_s']} | {', '.join(figures) or '—'} |"
        )
    (latest / "report.md").write_text("\n".join(index) + "\n")
    print(latest / "report.md")
    return 0 if status["all_succeeded"] else 1


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["smoke", "full", "report"])
    parser.add_argument("--only", nargs="*", default=[])
    args = parser.parse_args()
    if args.mode == "report":
        return report()
    return execute(args.mode, args.only)


if __name__ == "__main__":
    sys.exit(main())
