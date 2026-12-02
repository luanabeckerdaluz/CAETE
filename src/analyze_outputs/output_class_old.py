"""Export and load daily CAETE output for selected gridcells in a run."""

from __future__ import annotations

import argparse
import csv
import re
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from joblib import load


class CAETEOutput:

    TIME_ORIGIN = date(1860, 1, 1)
    SPIN_FILENAME = re.compile(r"spin(\d+)\.pkz$")

    def __init__(
        self,
        run_name: str,
        project_root: Path | None = None,
        first_spin: int = 36,
        start_year: int = 1979,
        end_year: int = 2016,
    ) -> None:
        self.project_root = (
            Path(project_root).resolve()
            if project_root is not None
            else Path(__file__).resolve().parents[2]
        )
        self.run_dir = self.project_root / "outputs" / run_name
        self.first_spin = first_spin
        self.start_year = start_year
        self.end_year = end_year

        if self.start_year > self.end_year:
            raise ValueError("start_year must not exceed end_year")
        if not self.run_dir.is_dir():
            raise FileNotFoundError(f"Output directory does not exist: {self.run_dir}")

        self.gridcell_folders = sorted(
            path.name
            for path in self.run_dir.iterdir()
            if path.is_dir() and path.name.startswith("gridcell")
        )
        if not self.gridcell_folders:
            raise FileNotFoundError(f"No gridcell directories found in {self.run_dir}")

        self.daily: dict[str, pd.DataFrame] = {}
        self.area: dict[str, pd.DataFrame] = {}

    @classmethod
    def get_spin_files(cls, folder: Path, first_spin: int) -> list[Path]:
        """Return spin PKZ files at or after the requested spin, in order."""
        files = []
        for path in folder.iterdir():
            match = cls.SPIN_FILENAME.fullmatch(path.name)
            if match and int(match.group(1)) >= first_spin:
                files.append((int(match.group(1)), path))
        return [path for _, path in sorted(files)]

    @staticmethod
    def get_daily_columns(
        data: dict[str, Any],
        n_days: int,
        day_indices: list[int],
    ) -> dict[str, np.ndarray]:
        """Return daily variables, expanding small component-by-day arrays."""
        result = {}
        for name, value in data.items():
            if name == "area":
                continue
            array = np.asarray(value)
            if array.ndim == 1 and array.shape[0] == n_days:
                result[name] = array[day_indices]
            elif (
                array.ndim == 2
                and array.shape[-1] == n_days
                and array.shape[0] <= 20
            ):
                for component in range(array.shape[0]):
                    result[f"{name}_{component + 1}"] = array[
                        component, day_indices
                    ]
        return result

    def generate_csv_for_one_gridcell(self, gridcell_folder_name: str) -> None:
        """Generate daily and area CSV files for one detected gridcell."""
        if gridcell_folder_name not in self.gridcell_folders:
            raise ValueError(
                f"Unknown gridcell {gridcell_folder_name!r}. "
                f"Choose from: {self.gridcell_folders}"
            )
        gridcell_dir = self.run_dir / gridcell_folder_name
        print(f"Processing PKZ files for gridcell {gridcell_folder_name}...")
        self._process_gridcell(gridcell_dir)

    def generate_csv_for_all_gridcells(self) -> None:
        """Generate CSV files for all detected gridcells."""
        for gridcell_folder_name in self.gridcell_folders:
            self.generate_csv_for_one_gridcell(gridcell_folder_name)

    def _process_gridcell(self, gridcell_dir: Path) -> None:
        files = self.get_spin_files(gridcell_dir, self.first_spin)
        if not files:
            raise FileNotFoundError(
                f"No spin files found from spin{self.first_spin:02d}.pkz onward: "
                f"{gridcell_dir}"
            )

        daily_csv = gridcell_dir / f"{gridcell_dir.name}_daily.csv"
        area_csv = gridcell_dir / f"{gridcell_dir.name}_area.csv"
        seen_dates: set[date] = set()
        daily_header = None
        area_header = None
        processed = 0

        with (
            daily_csv.open("w", newline="", encoding="utf-8") as daily_file,
            area_csv.open("w", newline="", encoding="utf-8") as area_file,
        ):
            daily_writer = csv.writer(daily_file)
            area_writer = csv.writer(area_file)

            for path in files:
                data = load(path)
                if "sind" not in data or "area" not in data:
                    raise ValueError(f"Missing 'sind' or 'area' in {path.name}")

                area = np.asarray(data["area"])
                if area.ndim != 2:
                    raise ValueError(
                        f"Expected area to be a 2D array (PLS, days): "
                        f"{path.name}, {area.shape}"
                    )
                n_pls, n_days = area.shape
                start_index = int(data["sind"])
                dates = [
                    self.TIME_ORIGIN + timedelta(days=start_index + i)
                    for i in range(n_days)
                ]
                selected = [
                    i
                    for i, current_date in enumerate(dates)
                    if self.start_year <= current_date.year <= self.end_year
                ]
                if not selected:
                    continue

                selected_dates = [dates[i] for i in selected]
                overlap = seen_dates.intersection(selected_dates)
                if overlap:
                    raise ValueError(
                        f"Duplicate date {min(overlap)} in {path.name}; "
                        "check first_spin"
                    )
                seen_dates.update(selected_dates)

                columns = self.get_daily_columns(data, n_days, selected)
                current_daily_header = ["date", "year", "spin", *columns]
                current_area_header = [
                    "date",
                    *(f"pls_{i:04d}" for i in range(n_pls)),
                ]
                if daily_header is None:
                    daily_header = current_daily_header
                    area_header = current_area_header
                    daily_writer.writerow(daily_header)
                    area_writer.writerow(area_header)
                elif (
                    current_daily_header != daily_header
                    or current_area_header != area_header
                ):
                    raise ValueError(
                        f"Variable list or number of PLSs changed in {path.name}"
                    )

                for row, index in enumerate(selected):
                    current_date = selected_dates[row]
                    daily_writer.writerow(
                        [current_date.isoformat(), current_date.year, path.name]
                        + [values[row] for values in columns.values()]
                    )
                    area_writer.writerow(
                        [current_date.isoformat(), *area[:, index].tolist()]
                    )

                processed += 1
                print(
                    f"Read: {path.name} | {selected_dates[0]} "
                    f"to {selected_dates[-1]}"
                )

        if processed == 0:
            daily_csv.unlink(missing_ok=True)
            area_csv.unlink(missing_ok=True)
            raise ValueError("No data found within the requested years")

    def load_csvs(self, gridcell_folder_name: str | None = None) -> None:
        """Load generated CSVs for one detected gridcell or for all of them."""
        if gridcell_folder_name is None:
            gridcell_folder_names = self.gridcell_folders
        else:
            if gridcell_folder_name not in self.gridcell_folders:
                raise ValueError(
                    f"Unknown gridcell {gridcell_folder_name!r}. "
                    f"Choose from: {self.gridcell_folders}"
                )
            gridcell_folder_names = [gridcell_folder_name]

        for folder_name in gridcell_folder_names:
            gridcell_dir = self.run_dir / folder_name
            daily_csv = gridcell_dir / f"{folder_name}_daily.csv"
            area_csv = gridcell_dir / f"{folder_name}_area.csv"
            if not daily_csv.is_file():
                raise FileNotFoundError(
                    f"Daily output CSV was not generated: {daily_csv}"
                )
            if not area_csv.is_file():
                raise FileNotFoundError(
                    f"Area output CSV was not generated: {area_csv}"
                )

            self.daily[folder_name] = pd.read_csv(daily_csv)
            self.area[folder_name] = pd.read_csv(area_csv)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generate daily and area CSV files for all gridcells in a run."
    )
    parser.add_argument(
        "run_name",
        help="Name of the run directory inside outputs/",
    )
    args = parser.parse_args()

    output = CAETEOutput(args.run_name)
    output.generate_csv_for_all_gridcells()


if __name__ == "__main__":
    main()
