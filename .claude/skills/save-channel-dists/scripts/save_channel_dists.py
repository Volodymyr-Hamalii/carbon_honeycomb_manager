"""Write model_dists.txt (min distances to plane / carbon / inter) for each structure of an element."""

import argparse
from pathlib import Path

import pandas as pd

from src.mcp_server.mvp_params_adapter import MvpParamsAdapter
from src.projects.intercalation_and_sorption.intercalation_and_sorption import IntercalationAndSorption

DATA_ROOT: Path = Path("data/projects")
FILE_GLOB: str = "final_one_ch-polygon-*.csv"
FILE_PREFIX: str = "final_one_ch-polygon-"
OUTPUT_NAME: str = "model_dists.txt"


def column_min(df: pd.DataFrame, name: str) -> float:
    """Min of the 'Min distance to' column `name`, for flat or two-level column labels."""
    for key in (("Min distance to", name), f"Min distance to / {name}"):
        if key in df.columns:
            return float(df[key].min())
    raise KeyError(f"No 'Min distance to {name}' column in {list(df.columns)}")


def build_report(project_dir: str, element: str, structure_dir: Path) -> str | None:
    files: list[Path] = sorted(structure_dir.glob(FILE_GLOB))
    if not files:
        return None
    lines: list[str] = [structure_dir.name, ""]
    for file in files:
        model: str = file.stem.removeprefix(FILE_PREFIX).removesuffix("-Claude")
        df: pd.DataFrame = IntercalationAndSorption.get_distance_matrix(
            project_dir=project_dir,
            subproject_dir=element,
            structure_dir=structure_dir.name,
            params=MvpParamsAdapter.build(file_name=file.name),
        )
        lines += [
            f"* {model}",
            f"Min distance to plane (A):  {column_min(df, 'plane'):.2f}",
            f"Min distance to carbon (A): {column_min(df, 'C'):.2f}",
            f"Min distance to inter (A):  {column_min(df, 'inter'):.2f}",
            "",
        ]
    return "\n".join(lines).rstrip("\n") + "\n"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("element")
    parser.add_argument("structures", nargs="*", help="structure folders; default: all")
    parser.add_argument("--project-dir", default="intercalation_and_sorption")
    args = parser.parse_args()

    root: Path = DATA_ROOT / args.project_dir / args.element / "result_data"
    names: list[str] = args.structures or sorted(p.name for p in root.iterdir() if p.is_dir())
    for name in names:
        structure_dir: Path = root / name
        report: str | None = build_report(args.project_dir, args.element, structure_dir)
        if report is None:
            print(f"{name}: skipped (no {FILE_GLOB})")
            continue
        (structure_dir / OUTPUT_NAME).write_text(report)
        print(f"{name}: wrote {OUTPUT_NAME} ({report.count('* ')} models)")


if __name__ == "__main__":
    main()
