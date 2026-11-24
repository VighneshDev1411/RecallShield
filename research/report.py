import argparse
import json
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from research.common import artifact_root, atomic_write_text

INK = "#33405a"
WARN = "#d4511b"
GREY = "#8393a8"


def fmt(value: Any, digits: int = 3) -> str:
    if value is None:
        return "—"
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


def markdown_table(rows: list[dict[str, Any]], columns: list[str]) -> str:
    if not rows:
        return "_No rows._\n"
    lines = ["| " + " | ".join(columns) + " |", "| " + " | ".join("---" for _ in columns) + " |"]
    for row in rows:
        lines.append("| " + " | ".join(fmt(row.get(c)) for c in columns) + " |")
    return "\n".join(lines) + "\n"


def save(fig: Any, path: Path) -> None:
    fig.tight_layout()
    fig.savefig(path, dpi=140)
    plt.close(fig)


def render_retrieval(run_path: Path, aggregate: dict[str, Any]) -> None:
    plots = run_path / "plots"
    plots.mkdir(exist_ok=True)
    rows = [s for s in aggregate["strategies"] if s["subset"] == "all_queries"]
    n = aggregate["sample_counts"]["queries_total"]
    fig, ax = plt.subplots(figsize=(8, 4))
    labels = [f"{r['id']}" for r in rows]
    values = [r["metrics"]["recall@10"] or 0 for r in rows]
    errors = [
        [v - r["ci"].get("recall@10", [v, v])[0] for v, r in zip(values, rows, strict=True)],
        [r["ci"].get("recall@10", [v, v])[1] - v for v, r in zip(values, rows, strict=True)],
    ]
    ax.bar(labels, values, color=INK, yerr=errors, ecolor=WARN, capsize=4)
    ax.set_ylabel("Recall@10 (fraction of relevant products)")
    ax.set_ylim(0, 1)
    ax.set_title(f"Strict product Recall@10 by method, {aggregate['split']} split (n={n} queries; unsupported = 0)")
    save(fig, plots / "recall_at_10_by_method.png")
    fig, ax = plt.subplots(figsize=(7, 4))
    for r in rows:
        if r["latency_ms"]:
            ax.scatter(r["latency_ms"]["p95"], r["metrics"]["recall@10"] or 0, color=INK)
            ax.annotate(
                r["id"],
                (r["latency_ms"]["p95"], r["metrics"]["recall@10"] or 0),
                textcoords="offset points",
                xytext=(4, 4),
            )
    ax.set_xlabel("End-to-end p95 latency (ms, in-process, encode+DB+fusion+verify)")
    ax.set_ylabel("Recall@10")
    ax.set_title(f"Quality vs latency (n={n} queries)")
    save(fig, plots / "quality_vs_latency.png")
    modalities = aggregate["by_modality"]
    methods = [r["id"] for r in rows]
    matrix = []
    for modality in modalities:
        lookup = {row["id"]: row["metrics"]["recall@10"] for row in modalities[modality]}
        matrix.append([lookup.get(m) if lookup.get(m) is not None else float("nan") for m in methods])
    if matrix:
        fig, ax = plt.subplots(figsize=(8, 0.6 * len(matrix) + 1.5))
        image = ax.imshow(matrix, cmap="Greys", vmin=0, vmax=1, aspect="auto")
        ax.set_xticks(range(len(methods)), methods)
        ax.set_yticks(
            range(len(matrix)), [f"{m} (n={aggregate['sample_counts']['by_modality'][m]})" for m in modalities]
        )
        for i, row in enumerate(matrix):
            for j, value in enumerate(row):
                if value == value:
                    ax.text(
                        j,
                        i,
                        f"{value:.2f}",
                        ha="center",
                        va="center",
                        color="white" if value > 0.5 else "black",
                        fontsize=8,
                    )
        fig.colorbar(image, label="Recall@10 (supported queries only)")
        ax.set_title("Recall@10 by query modality (blank = method does not support modality)")
        save(fig, plots / "recall_by_modality.png")
    if aggregate.get("ablations"):
        fig, ax = plt.subplots(figsize=(7, 3.5))
        ablations = aggregate["ablations"]
        deltas = [a.get("delta_recall@10_vs_P2") or 0 for a in ablations]
        ax.barh([a["id"] for a in ablations], deltas, color=[WARN if d < 0 else INK for d in deltas])
        ax.axvline(0, color=GREY)
        ax.set_xlabel("Δ Recall@10 versus full P2 (paired by query group)")
        ax.set_title(f"Ablations (n={n} queries)")
        save(fig, plots / "ablation_deltas.png")
    report = [
        f"# Retrieval benchmark ({aggregate['split']} split)\n",
        f"Queries: {n} positive, {aggregate['sample_counts']['no_match_queries']} no-match, "
        f"{aggregate['sample_counts']['recall_groups']} recall groups, "
        f"{aggregate['sample_counts']['repetitions']} repetitions.\n",
        "Metrics are strict product-level (grade 2). Unsupported queries count as empty rankings in `all_queries`.\n",
        "## Methods\n",
        markdown_table(
            [{**r, **r["metrics"], "p95_ms": (r["latency_ms"] or {}).get("p95"), "n": r["n_eligible"]} for r in rows],
            ["id", "label", "n", "n_unsupported", "recall@1", "recall@10", "mrr@10", "ndcg@10", "p95_ms"],
        ),
        "## Validation sweep (description-only dense weight)\n",
        markdown_table(aggregate["validation_sweep"], ["dense_weight", "sparse_weight", "validation_recall@10", "n"]),
        "## Ablations\n",
        markdown_table(
            aggregate["ablations"],
            ["id", "recall@10", "delta_recall@10_vs_P2", "delta_recall@10_ci", "mrr@10", "p95_ms"],
        ),
        "## Paired differences\n",
        markdown_table(
            aggregate["paired_differences"], ["a", "b", "metric", "mean_diff", "ci_low", "ci_high", "groups"]
        ),
        "## Applicability verification\n",
        markdown_table(
            [
                {
                    "method": k,
                    **{
                        x: v.get(x)
                        for x in (
                            "precision",
                            "recall",
                            "f1",
                            "decisive_outputs",
                            "false_decisive",
                            "false_decisive_rate",
                        )
                    },
                }
                for k, v in aggregate["verification"].items()
                if isinstance(v, dict)
            ],
            ["method", "precision", "recall", "f1", "decisive_outputs", "false_decisive", "false_decisive_rate"],
        ),
        "## No-match queries\n",
        "```json\n" + json.dumps(aggregate["no_match"], indent=2) + "\n```\n",
        "## Same-image tests (not used for claims)\n",
        markdown_table(aggregate["same_image"], ["id", "n", "recall@1", "recall@10"]),
        "## Throughput\n",
        markdown_table(
            [{**t, "p95_ms": (t["latency_ms"] or {}).get("p95")} for t in aggregate["throughput"]],
            ["concurrency", "queries", "qps", "p95_ms", "failures"],
        ),
        "\nPlots: " + ", ".join(sorted(p.name for p in plots.glob("*.png"))) + "\n",
    ]
    atomic_write_text(run_path / "report.md", "\n".join(report))


def render_generic(run_path: Path, aggregate: dict[str, Any], title: str) -> None:
    sections = [f"# {title}\n"]
    for key, value in aggregate.items():
        if isinstance(value, list) and value and isinstance(value[0], dict):
            columns = [c for c in value[0] if not isinstance(value[0][c], (dict, list))]
            sections.append(f"## {key}\n")
            sections.append(markdown_table(value, columns))
    sections.append("\nPlots: " + ", ".join(sorted(p.name for p in (run_path / "plots").glob("*.png"))) + "\n")
    atomic_write_text(run_path / "report.md", "\n".join(sections))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("run_id")
    args = parser.parse_args()
    path = artifact_root() / "runs" / args.run_id
    aggregate = json.loads((path / "aggregate.json").read_text())
    if aggregate.get("run_type") == "retrieval":
        render_retrieval(path, aggregate)
    else:
        render_generic(path, aggregate, f"{aggregate.get('run_type', 'run')} report")
    print(path / "report.md")


if __name__ == "__main__":
    main()
