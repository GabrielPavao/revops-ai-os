"""Command-line entry point for the synthetic dataset generator.

Usage (from the repository root):

    python -m scripts.generate_demo_data --seed 42

See scripts/generate_demo_data/README.md for details.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from . import common, golden_truth, healthy, poor_data, problematic

DEFAULT_SEED = 42
DEFAULT_DATASETS_DIR = Path("examples/datasets")
DEFAULT_TRUTH_DIR = Path("examples/golden_truth")


def generate_all(seed: int) -> dict:
    """Generate all three datasets in memory. Returns a dict with the row
    lists and, for the problematic dataset, the anomaly metadata needed to
    build golden truth.
    """
    healthy_rows = healthy.generate_healthy(seed)
    problematic_rows, problematic_meta = problematic.generate_problematic(seed)
    poor_data_rows = poor_data.generate_poor_data(seed)
    return {
        "healthy": healthy_rows,
        "problematic": problematic_rows,
        "problematic_meta": problematic_meta,
        "poor_data": poor_data_rows,
    }


def write_all(seed: int, datasets_dir: Path, truth_dir: Path) -> dict:
    data = generate_all(seed)

    common.write_csv(datasets_dir / "demo-b2b-healthy.csv", data["healthy"])
    common.write_csv(datasets_dir / "demo-b2b-problematic.csv", data["problematic"])
    common.write_csv(datasets_dir / "demo-b2b-poor-data.csv", data["poor_data"])

    truth_dir.mkdir(parents=True, exist_ok=True)
    problematic_truth = golden_truth.build_problematic_truth(data["problematic"], data["problematic_meta"])
    healthy_truth = golden_truth.build_healthy_truth(data["healthy"])
    poor_data_truth = golden_truth.build_poor_data_truth(data["poor_data"])

    (truth_dir / "problematic-truth.json").write_text(
        json.dumps(problematic_truth, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    (truth_dir / "healthy-truth.json").write_text(
        json.dumps(healthy_truth, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    (truth_dir / "poor-data-truth.json").write_text(
        json.dumps(poor_data_truth, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    return data


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Generate Northstar Cloud synthetic demo datasets.")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED, help=f"Random seed (default: {DEFAULT_SEED})")
    parser.add_argument(
        "--datasets-dir", type=Path, default=DEFAULT_DATASETS_DIR,
        help=f"Output directory for CSV datasets (default: {DEFAULT_DATASETS_DIR})",
    )
    parser.add_argument(
        "--truth-dir", type=Path, default=DEFAULT_TRUTH_DIR,
        help=f"Output directory for golden-truth JSON files (default: {DEFAULT_TRUTH_DIR})",
    )
    args = parser.parse_args(argv)

    write_all(args.seed, args.datasets_dir, args.truth_dir)
    print(f"Generated datasets in {args.datasets_dir} and golden truth in {args.truth_dir} (seed={args.seed}).")


if __name__ == "__main__":
    main()
