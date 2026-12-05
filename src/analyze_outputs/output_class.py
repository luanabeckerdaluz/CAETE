
# - gridcell_results:
#     - 127_230
#         - spin01.pkz
#         - spin10.pkz
#         - spin36.pkz
#         - run_1990.pkz
#         - run_1991.pkz
#         - run_2015.pkz
#         - run_2016.pkz
#     - 128_232
#         - spin01.pkz
#         - spin10.pkz
#         - spin35.pkz
#         - run_1990.pkz
#         - run_1991.pkz
#         - run_2015.pkz
#         - run_2016.pkz
# - spinup_start_state.pkz
# - spinup_end_state.pkz
# - pls_attrs_1000.csv
# - logfile.txt

# - post_processing:
#     - spinup_start_state.csv
#     - spinup_end_state.csv
#     - gridcells_csvs:
#         - 128_232:
#             - daily_experiment.csv
#             - daily_spinup.csv
#         - 127_230:
#             - daily_experiment.csv
#             - daily_spinup.csv
#     - nc_outputs (cada nc tem dimensões x,y,time)
#         - evapt.nc
#         - npp.nc
#         - gpp.nc

# Quando rodar caete, salvar informações da rodada além do log....




from __future__ import annotations

import os
import re
import shutil
import time
from datetime import date, timedelta
from pathlib import Path

from concurrent.futures import ThreadPoolExecutor, as_completed
import numpy as np
from joblib import load

import pandas as pd
from tqdm import tqdm
import sys
from loguru import logger


import xarray as xr

# import caete
# import caete_module

from typing import Callable, Optional

# xarray
# netCDF4
# cftime
# ....


import rioxarray

import re
import numpy as np
import pandas as pd
import xarray as xr
from pathlib import Path
from tqdm import tqdm

import random

import matplotlib.pyplot as plt







# -------------------
#     Setup Log
# -------------------

LOGFILE_NAME = "meu_log.log"

LOG_FORMAT = (
    "<green>{time:YYYY-MM-DD HH:mm:ss}</green> | "
    "<cyan>{function}</cyan> - "
    "<level>{message}</level>"
)

# Remove default handler to avoid duplicated logs
logger.remove()

# Set logger for console (terminal) with colors
logger.add(sys.stderr, format=LOG_FORMAT, colorize=True, level="DEBUG")

# Set logger for file (without colors)
logger.add(LOGFILE_NAME, format=LOG_FORMAT, colorize=False, mode="w", level="DEBUG")



# -------------------
#    Static methods
# -------------------

@staticmethod
def _parallel_executor(X: list,
                       func: Callable,
                       max_workers: Optional[int] = 8,
                       show_progress_bar: bool = True,
                       desc: str = "Processing",
                       unit: str = "item"):
    if not X:
        return []

    n_workers = min(max_workers, len(X))
    with ThreadPoolExecutor(max_workers=n_workers) as executor:
        if show_progress_bar:
            res = list(tqdm(executor.map(func, X), total=len(X), desc = desc, unit = unit))
        else:
            res = list(executor.map(func, X))
    return res


# -------------------
#      Classes
# -------------------

class pkz():
    def __init__(self, pkz_filepath: str):
        self.pkz_filepath = Path(pkz_filepath)

        self.DATE_ORIGIN = "1860-01-01"
         
        # Change these values if your run has a different spinup or time range.
        self.FIRST_PKZ_ID_EXPERIMENT = 36

        # Read pkz data
        self.data = load(self.pkz_filepath)
        if "sind" not in self.data or "area" not in self.data:
            error_msg = f"Missing 'sind' or 'area' in {self.pkz_filepath}"
            logger.error(error_msg)
            raise ValueError(error_msg)

        # Read column_names
        self.column_names = [k for k in self.data.keys()]
        # self.column_names = np.asarray(self.column_names)

        # Get n_days (365 or 366) (number of rows)
        self.n_days = len(next(v for v in self.data.values() if hasattr(v, "__len__")))
        
        # Get only column names with daily value
        self.column_names_daily = [
            k for k, v in self.data.items()
            if k not in ["calendar", "time_unit", "sind", "eind", "area"]
            and hasattr(v, "__len__") and len(v) == self.n_days
        ]

        # # Get number of PLSs
        # area = np.asarray(self.data["area"])
        # if area.ndim != 2:
        #     error_msg = f"Expected area to be 2D (PLS, days): {self.pkz_filepath}, {area.shape}"
        #     logger.error(error_msg)
        #     raise ValueError(error_msg)
        # self.npls, self.n_days = area.shape

    def read_as_df(self, column_names_to_read: Optional[list] = None):
        pkz_data = self.data

        # Read start date
        sim_timedelta = int(pkz_data["sind"])

        if column_names_to_read is not None:
            # Validate if column_names_to_read parameter values are contained in self.pkzs_column_names
            missing = [v for v in column_names_to_read if v not in self.column_names_daily]
            if missing:
                error_msg = f"Invalid column names with daily data: {missing}. Available column names with daily data: {self.column_names_daily}"
                logger.error(error_msg)
                raise ValueError(error_msg)

            # Filter pkz data
            pkz_data = {k: pkz_data[k] for k in column_names_to_read if k in pkz_data}

        #
        # Convert pkz_data to df
        #
        
        # Get dates column
        start = pd.Timestamp(self.DATE_ORIGIN) + pd.Timedelta(days = sim_timedelta)
        dates = pd.date_range(start=start, periods=self.n_days, freq="D")

        # Get values columns
        df_values = {
            k: v for k, v in pkz_data.items()
            if k not in {"calendar", "time_unit", "sind", "eind"}
            and hasattr(v, "__len__") and len(v) == self.n_days
        }

        # Create df
        df = pd.DataFrame(df_values, index=dates)

        # Add column with pkz filename
        # df["pkz_filepath"] = self.pkz_filepath.name
        df.insert(0, "pkz_filename", self.pkz_filepath.name)
        
        # Set date as index
        df.index.name = "date"
        
        # Sort by "pkz_filepath" and "date
        df = df.reset_index()
        df = df.sort_values(["pkz_filename", "date"]).set_index("date")

        return df
    

    
class gridcell_output_folder:
    def __init__(self,
                 folder_path: str,
                 check_pkzs_columns: bool = True,
                 validate_gridcell_folder: bool = True,
                 show_progress_bar: bool = True):

        self.FIRST_PKZ_ID_EXPERIMENT = 36

        self.NUMBER_OF_PKZ_FILES_PER_GRIDCELL = 73
        
        self.gridcell_folder_path = Path(folder_path).resolve()
        self.gridcell_id = os.path.basename(self.gridcell_folder_path)
        # Post processing folder is located at output folder (which is parent
        # ...from gridcell_folder_path)
        self.gridcell_post_processing_folder_path = \
            self.gridcell_folder_path.parent / \
            "post_processing" / \
            self.gridcell_id

        self.pkzs_column_names = []
        self.csvs_were_generated = False
        self.pkzs_filepaths = []
        self.pkzs_spinup_filenames = []
        self.pkzs_experiment_filenames = []

        # Daily CSVs filepaths
        self.csv_daily_experiment_path = self.gridcell_post_processing_folder_path / "daily_experiment.csv"
        self.csv_daily_spinup_path = self.gridcell_post_processing_folder_path / "daily_spinup.csv"

        # Daily CSVs flags
        self.generated_daily_experiment_csv = True if self.csv_daily_experiment_path.exists() else False
        self.generated_daily_spinup_csv = True if self.csv_daily_spinup_path.exists() else False

        # Area CSVs filepaths and flags
        # self.csv_area_path = self.gridcell_post_processing_folder_path / "area_experiment.csv"
        # self.generated_area_csv = True if self.csv_area_path.exists() else False

        
        # TODO FIX AREA
        

        # Check if gridcell folder is a directory
        if not self.gridcell_folder_path.is_dir():
            raise SystemExit(f"Directory does not exist: {self.gridcell_folder_path}")

        # Get all pkz filepaths
        self.pkzs_filepaths = self._list_all_pkz_files()

        # Separate pkzs into spinup and experiment
        self._separate_pkzs_filenames_into_spin_and_experiment()

        if check_pkzs_columns:
            # Check if all pkz columns are equal
            self._validate_pkzs_column_names(show_progress_bar = show_progress_bar)

        if validate_gridcell_folder:
            # Validate folder structure
            self._validate_gridcell_folder()

   
    def _update_if_csvs_were_generated(self):
        # Daily CSVs flags
        self.generated_daily_experiment_csv = True if self.csv_daily_experiment_path.exists() else False
        self.generated_daily_spinup_csv = True if self.csv_daily_spinup_path.exists() else False

        # Area CSVs filepaths and flags
        # self.csv_area_path = self.gridcell_post_processing_folder_path / "area_experiment.csv"
        # self.generated_area_csv = True if self.csv_area_path.exists() else False
    
        
    def _list_all_pkz_files(self):
        """Function to get all 'spin....pkz' filepaths."""

        SPIN_FILENAME_RE = re.compile(r"spin(\d+)\.pkz$")

        files = []
        for path in self.gridcell_folder_path.iterdir():
            match = SPIN_FILENAME_RE.fullmatch(path.name)
            if match:
                files.append((int(match.group(1)), path))
        files = [path for _, path in sorted(files)]

        return files


    def _separate_pkzs_filenames_into_spin_and_experiment(self):
        for f in self.pkzs_filepaths:
            m = re.search(r'spin(\d+)\.pkz', f.name)
            if m and int(m.group(1)) >= self.FIRST_PKZ_ID_EXPERIMENT:
                self.pkzs_experiment_filenames.append(f)
            else:
                self.pkzs_spinup_filenames.append(f)


    def _validate_gridcell_folder(self):

        # Check if folder contains N pkzs
        all_pkz_files = self._list_all_pkz_files()

        if len(all_pkz_files) != self.NUMBER_OF_PKZ_FILES_PER_GRIDCELL:
            error_msg = f"Invalid gridcell folder '{self.gridcell_id}'! This folder should contain {self.NUMBER_OF_PKZ_FILES_PER_GRIDCELL} pkz files but it contains {len(all_pkz_files)}"
            logger.error(error_msg)
            raise ValueError(error_msg)

        return True


    def _validate_pkzs_column_names(self,
                                    debug_console: Optional[bool] = False,
                                    show_progress_bar: bool = True):

        """Get column names from all pkz files and check integrity."""

        if debug_console:
            logger.info(f"{self.gridcell_id}: Validating pkzs column names...")

        #
        # Get column names from pkzs in parallel
        #

        # Check only first pkz, last and a random other pkz
        filtered_pkzs_experiment_filenames = [
            self.pkzs_experiment_filenames[0],
            self.pkzs_experiment_filenames[-1],
            random.choice(self.pkzs_experiment_filenames[1:-1])
        ]

        def _read_pkz_column_names(f):
            column_names = pkz(f).column_names
            return {f.name: column_names}

        t0 = time.perf_counter()
        
        # Read all pkzs column names
        column_names_for_each_pkz = _parallel_executor(
            X = filtered_pkzs_experiment_filenames,
            func = _read_pkz_column_names,
            show_progress_bar = show_progress_bar
        )

        #
        # Check if all column names are equal
        #

        # Get column names of first pkz file
        (first_pkz_filename, first_pkz_column_names), = column_names_for_each_pkz[0].items()

        # Check if column names match
        for d in column_names_for_each_pkz[1:]:
            (pkz_filename, column_names), = d.items()
            if not np.array_equal(first_pkz_column_names, column_names):
                error_msg = f"Column names in file '{pkz_filename}' differ from the first pk file '{first_pkz_filename}'"
                logger.error(error_msg)
                raise ValueError(error_msg)

        if debug_console:
            elapsed = time.perf_counter() - t0
            logger.success(f"pkz column names were checked for gridcell {self.gridcell_id} in {elapsed:.4f} seconds")

        # At this point, all pkz column names are equal! So set self.pkzs_column_names
        # ... with first_pkz_column_names
        self.pkzs_column_names = first_pkz_column_names


    def generate_daily_df_for_gridcell(self,
                                       spinup_or_experiment: str = "experiment",
                                       debug_console: Optional[bool] = False,
                                       column_names_to_read: Optional[list] = None,
                                       show_progress_bar: bool = True):
        
        #
        # Check if dataframe will be generated for spinup pkz files or for
        # ... experiment pkz files
        #
        if spinup_or_experiment not in ["spinup", "experiment"]:
            error_msg = f"Parameter 'spinup_or_experiment' must be 'spinup' or 'experiment'. Value = '{spinup_or_experiment}'. "
            logger.error(error_msg)
            raise ValueError(error_msg)

        pkzs_filepaths_to_process = self.pkzs_experiment_filenames
        if spinup_or_experiment == "spinup":
            pkzs_filepaths_to_process = self.pkzs_spinup_filenames

        #
        # processing
        #

        if debug_console:
            logger.info(f"Merging pkzs daily dataframes for {spinup_or_experiment}...")

        t0 = time.perf_counter()        

        # Read all pkzs daily dataframes
        dfs = _parallel_executor(
            X = pkzs_filepaths_to_process,
            func = lambda f: pkz(f).read_as_df(column_names_to_read = column_names_to_read),
            show_progress_bar = show_progress_bar
        )

        # Concat dataframes and sort index (date)
        df_all = pd.concat(dfs)
        
        # Sort by "pkz_filepath" and "date
        df_all = df_all.reset_index()
        df_all = df_all.sort_values(["pkz_filename", "date"]).set_index("date")

        if debug_console:
            elapsed = time.perf_counter() - t0
            logger.success(f"It took {elapsed:.4f} seconds to merge all pkzs daily dataframes")

        return df_all


    
    def generate_daily_csv(self,
                           spinup_or_experiment: str = "experiment",
                           debug_console: Optional[bool] = False,
                           column_names_to_read: Optional[list] = None):

        """Write daily CSV (experiment or spinup)."""

        #
        # Check if dataframe will be generated for spinup pkz files or for
        # ... experiment pkz files
        #
        if spinup_or_experiment not in ["spinup", "experiment"]:
            error_msg = f"Parameter 'spinup_or_experiment' must be 'spinup' or 'experiment'. Value = '{spinup_or_experiment}'. "
            logger.error(error_msg)
            raise ValueError(error_msg)

        # Set csv filepath
        csv_filepath_to_save = self.csv_daily_experiment_path
        if spinup_or_experiment == "spinup":
            csv_filepath_to_save = self.csv_daily_spinup_path

        if debug_console:
            logger.info("Generating daily CSV...")

        t0 = time.perf_counter()

        # Merge daily pkzs dataframes and save CSV
        df_all = self.generate_daily_df_for_gridcell(
            column_names_to_read = column_names_to_read,
            spinup_or_experiment = spinup_or_experiment
        )
        df_all.to_csv(csv_filepath_to_save, index=True, encoding="utf-8")

        # Check if CSV was generated
        if not csv_filepath_to_save.exists():
            error_msg = f"CSV {csv_filepath_to_save} was not generated!"
            logger.error(error_msg)
            raise ValueError(error_msg)

        # Update flags when CSVs were generated
        self._update_if_csvs_were_generated()

        if debug_console:
            elapsed = time.perf_counter() - t0
            logger.success(f"Generated daily CSV. It took {elapsed:.4f} seconds", flush=True)


    def REVER_generate_area_csv(self,
                          all_data: list,
                          debug_console: Optional[bool] = False):

        """Write area_experiment.csv using the already-loaded pkz data."""
        if debug_console:
            logger.info("Generating area CSV...")

        t0 = time.perf_counter()

        seen_dates = set()
        area_header = None
        processed = 0

        with self.csv_area_path.open("w", newline="", encoding="utf-8",
                        buffering=1024 * 1024) as area_file:
            writer = csv.writer(area_file)

            for path, data in zip(self.pkzs_experiment_filenames, all_data):
                if "sind" not in data or "area" not in data:
                    error_msg = f"Missing 'sind' or 'area' in {path.name}"
                    logger.error(error_msg)
                    raise ValueError(error_msg)

                area = np.asarray(data["area"])
                if area.ndim != 2:
                    error_msg = f"Expected area to be 2D (PLS, days): {path.name}, {area.shape}"
                    logger.error(error_msg)
                    raise ValueError(error_msg)

                n_pls, n_days = area.shape
                area_T = area.T  # view (n_days, n_pls); no copy

                start_index = int(data["sind"])
                dates = [self.TIORI date(1860, 1, 1) + timedelta(days=start_index + i)
                        for i in range(n_days)]
                selected = [i for i, d in enumerate(dates)
                            if STartYEAR__1979  <= d.year <= 2016]
                              
                if not selected:
                    continue

                selected_dates = [dates[i] for i in selected]
                overlap = seen_dates.intersection(selected_dates)
                if overlap:
                    error_msg = f"Duplicate date {min(overlap)} in {path.name};"
                    logger.error(error_msg)
                    raise ValueError(error_msg)

                seen_dates.update(selected_dates)

                current_header = ["date"] + [f"pls_{i:04d}" for i in range(n_pls)]
                if area_header is None:
                    area_header = current_header
                    writer.writerow(area_header)
                elif current_header != area_header:
                    error_msg = f"Number of PLSs changed in {path.name}"
                    logger.error(error_msg)
                    raise ValueError(error_msg)

                for row, index in enumerate(selected):
                    date_str = selected_dates[row].isoformat()
                    writer.writerow([date_str, *area_T[index]])

                processed += 1

        if processed == 0:
            self.csv_area_path.unlink(missing_ok=True)
            
            error_msg = f"No data found within the requested years for gridcell '{self.gridcell_post_processing_folder_path.name}'"
            logger.error(error_msg)
            raise ValueError(error_msg)

        # Check if CSV was generated
        self.generated_area_csv = True if self.csv_area_path.exists() else False

        if debug_console:
            elapsed = time.perf_counter() - t0
            logger.success(f"Area CSV was generated. It took {elapsed:.4f} seconds")

        return True


class CAETEOutputs:

    def __init__(self,
                 output_folder_path,
                 check_pkzs_columns: bool = True,
                 validate_gridcell_folder: str = True):
        self.gridcells = None
        # self.npls = None
        # self.input_arguments = None
        self.output_folder_path = Path(output_folder_path).resolve()
        self.pkzs_column_names = None

        # Post processing folder
        self.post_processing_folder_path = self.output_folder_path / "post_processing"
        self.post_processing_nc_files_folder_path = self.post_processing_folder_path / \
            "netcdf_files"
        self.post_processing_parquet_dfs_folder_path = self.post_processing_folder_path / \
            "gridcells_dfs_parquet_files"

        # Create post processing folders
        self.post_processing_folder_path.mkdir(parents=True, exist_ok=True)
        
        
        # self._gridcells_results_folder = "gridcell_results"
        # self._state_start_filename = "CAETE_STATE_START.pkz"
        # self._state_end_filename = "CAETE_STATE_END.pkz"
        
        self.ESTIMATED_SIZE_FOR_DAILY_CSV_IN_BYTES = 17887656
        self.ESTIMATED_SIZE_FOR_AREA_CSV_IN_BYTES  = 637657983
        self.ESTIMATED_TIME_TO_GENERATE_CSVS_FOR_ONE_GRIDCELL_IN_S = 2.3

        # Check if output folder is a directory
        if not self.output_folder_path.is_dir():
            raise SystemExit(f"Directory does not exist: {output_folder_path}")

        # Get all gridcells folder names
        self.gridcells = [
            p for p in os.listdir(self.output_folder_path)
            if os.path.isdir(os.path.join(self.output_folder_path, p)) and p.startswith("gridcell")
        ]

        if check_pkzs_columns:
            # Check if all pkzs columns matches
            self._check_pkzs_columns()

        if validate_gridcell_folder:
            # Check if output folder structure is valid and also all gridcells
            self._validate_folder_structure()


    def _check_pkzs_columns(self):
        logger.info("Checking pkz columns consistency...")
        
        # Get first gridcell folder column names
        first_gridcell_folder = self.gridcells[0]
        grd_out_folder = gridcell_output_folder(
            folder_path = self.output_folder_path / first_gridcell_folder,
            show_progress_bar = False
        )
        first_gridcell_column_names = np.asarray(grd_out_folder.pkzs_column_names)

        # For the other gridcell folders, check if columns names match
        for gridcell_folder in tqdm(self.gridcells, desc=f"Checking pkzs", unit="gridcell"):
            grd_out_folder = gridcell_output_folder(
                folder_path = self.output_folder_path / gridcell_folder,
                show_progress_bar = False
            )
            gridcell_column_names = np.asarray(grd_out_folder.pkzs_column_names)

            if not np.array_equal(first_gridcell_column_names, gridcell_column_names):
                error_msg = f"Column names in gridcell '{gridcell_folder}' differ from the first gridcell '{first_gridcell_folder}'"
                logger.error(error_msg)
                raise ValueError(error_msg)

        # At this point, all gridcells pkzs column names are equal! So set self.pkzs_column_names
        # ... with first_gridcell_column_names
        self.pkzs_column_names = first_gridcell_column_names
        
        return True

    
    def _validate_folder_structure(self):

        logger.info("Checking if output folder structure is valid...")
        
        # TODO Tem que ter pls table
        
        # TODO Tem que ter state start
        
        # TODO Tem que ter state end
        
        # For each gridcell folders, check folder structure
        for gridcell_folder in tqdm(self.gridcells, desc=f"Checking folders", unit="gridcell"):
            grd = gridcell_output_folder(
                folder_path = self.output_folder_path / gridcell_folder,
                validate_gridcell_folder = True,
                check_pkzs_columns = False
            )
        
        return True
        

    def REVER_check_if_all_csvs_were_generated(self):
        gridcell_ids_of_generated_daily_csvs = []
        gridcell_ids_of_generated_area_csvs = []
        for gridcell_folder in self.gridcells:
            grd_output = gridcell_output_folder(self.output_folder_path / gridcell_folder)
            if grd_output.generated_daily_csv:
                gridcell_ids_of_generated_daily_csvs.append(gridcell_folder)
            if grd_output.generated_area_csv:
                gridcell_ids_of_generated_area_csvs.append(gridcell_folder)

        logger.info("Generated CSVs:")
        logger.info(f"  Gridcells count: {len(self.gridcells)}")
        logger.info(f"  Generated daily CSVs: {len(gridcell_ids_of_generated_daily_csvs)}")
        if len(gridcell_ids_of_generated_daily_csvs) != len(self.gridcells):
            diff = list(set(self.gridcells) - set(gridcell_ids_of_generated_daily_csvs))
            logger.info(f"    Missing daily CSVs gridcells ids: {diff}")
        logger.info(f"  Generated area CSVs: {len(gridcell_ids_of_generated_area_csvs)}")
        if len(gridcell_ids_of_generated_area_csvs) != len(self.gridcells):
            diff = list(set(self.gridcells) - set(gridcell_ids_of_generated_area_csvs))
            logger.info(f"    Missing area CSVs gridcells ids: {diff}")


        # TODO Finish missing ids
        # TODO Finish missing ids
        # TODO Finish missing ids
        

    def _check_estimated_time_and_space_with_user(self,
                                                  estimated_size_bytes: int,
                                                  estimated_time_s: int):
        estimated_size_GB = estimated_size_bytes / (1024**3)
        estimated_time_min = estimated_time_s / 60

        estimated_time_string = ""
        if estimated_time_min < 1:
            estimated_time_string = f"{estimated_time_s:.2f} seconds"
        else:
            estimated_time_string = f"{estimated_time_min:.2f} min"

        # Check storage available space
        total, used, free = shutil.disk_usage(Path(self.output_folder_path).resolve())
        # total_gb     = total     / (1024 ** 3)
        # used_gb      = used      / (1024 ** 3)
        free_GB = free / (1024**3)
        
        # Check if estimated total size is greater than available disk space
        if (estimated_size_bytes > free):
            error_msg = f"Total estimated size for all CSV files ({estimated_size_GB:.2f}GB) are greater than the available disk space ({free_GB}GB)!"
            logger.error(error_msg)
            raise ValueError(error_msg)

        # Check if user wants to continue
        while True:
            i = input(f"Total estimated size is {estimated_size_GB:.2f} GB and the estimated time is {estimated_time_string}. Do you want to continue? (y/n): ")
            if i == 'y':
                return True
            elif i == 'n':
                return False
            else:
                pass

    
    def REVER_generate_csvs_for_gridcell_folder(self,
                                          gridcell_folder: str,
                                          debug_console: Optional[bool] = False,
                                          generate_daily_csv: Optional[bool] = True,
                                          generate_area_csv: Optional[bool] = False,
                                          output_vars: list = ["npp"]):

        """Process one gridcell: read pkz files, then write the requested CSVs."""

        # Check if parameter gridcell_folder is a valid gridcell
        if not gridcell_folder in self.gridcells:
            error_msg = f"Gridcell folder {gridcell_folder} does not exist on gridcells list!"
            logger.error(error_msg)
            raise FileNotFoundError(error_msg)

        start_time = time.perf_counter()

        if debug_console:
            if generate_area_csv:
                logger.info(F"Generating daily and area CSVs for gridcell '{gridcell_folder}'...")
            else:
                logger.info(F"Generating daily CSV for gridcell '{gridcell_folder}'...")

        # Instantiate the gridcell handler and ensure the output folder exists
        grd = gridcell_output_folder(self.output_folder_path / gridcell_folder)
        grd.gridcell_post_processing_folder_path.mkdir(parents=True, exist_ok=True)

        # Phase 1: load all pkz files in parallel (I/O-bound)
        all_data, _ = grd.read_pkzs_parallel(
            debug_console = debug_console,
            column_names_to_read = output_vars
        )

        # Phase 2: write the requested CSVs.
        # Both functions raise ValueError if no data falls within the requested years,
        # so there's no need to check their return values here.
        if generate_daily_csv:
            grd.generate_daily_csv(debug_console = debug_console)
        # if generate_area_csv:
        #     grd.generate_area_csv(all_data, debug_console = debug_console)

        if debug_console:
            elapsed = time.perf_counter() - start_time
            logger.success(f"Total processing time = {elapsed:.4f} seconds! CSV file(s) was(were) saved in: {grd.gridcell_post_processing_folder_path.resolve()}")


    def REVER_generate_csvs_for_all_gridcells(self,
                                        debug_console: Optional[bool] = False,
                                        generate_daily_csv: Optional[bool] = True,
                                        generate_area_csv: Optional[bool] = False):

        if not generate_daily_csv and not generate_area_csv:
            logger.warning(f"When generating CSV files, at least one of the function parameters 'generate_daily_csv' ({generate_daily_csv}) or 'generate_area_csv' ({generate_area_csv}) must be True!")
            return False


        # TODO calcular estimativa baseada em quais CSVs serão gerados...


        # Estimated size and time for all gridcells
        estimated_size_for_all_gridcells_in_bytes = (self.ESTIMATED_SIZE_FOR_DAILY_CSV_IN_BYTES + self.ESTIMATED_SIZE_FOR_AREA_CSV_IN_BYTES) * len(self.gridcells)
        estimated_time_for_all_gridcells_in_s = self.ESTIMATED_TIME_TO_GENERATE_CSVS_FOR_ONE_GRIDCELL_IN_S * len(self.gridcells)

        # Check if user wants to continue
        if not self._check_estimated_time_and_space_with_user(estimated_size_for_all_gridcells_in_bytes, estimated_time_for_all_gridcells_in_s):
            return False

        # Process each gridcell
        
        # No use of parallel processing here because it is being used inside each
        # ... gridcell call when reading pkzs files. Otherwise we would have I/O saturation.
        
        start_time = time.perf_counter()

        logger.info("Generating gridcells CSVs...")
        for gridcell_folder in tqdm(self.gridcells, desc="Gridcells", unit="gridcells"):
            self.generate_csvs_for_gridcell_folder(
                gridcell_folder,
                debug_console = debug_console,
                generate_daily_csv = generate_daily_csv,
                generate_area_csv = generate_area_csv
            )

        elapsed = time.perf_counter() - start_time
        logger.success(f"Total processing time = {elapsed:.4f} seconds!")
        
        # After creating all csvs, check if they were generated
        self.check_if_all_csvs_were_generated()
      

    def _parse_gridcell_name(self, name):
        """'gridcell186-249' -> (y=186, x=249)."""
        m = re.fullmatch(r"gridcell(\d+)-(\d+)", name)
        if not m:
            raise ValueError(f"Invalid gridcell name: {name!r}")
        y, x = int(m.group(1)), int(m.group(2))
        return y, x


    def _gridcell_to_latlon(self, y, x):
        """Convert (y, x) grid indices to (lat, lon) in WGS84."""
        # lon = np.arange(-179.75, 180, 0.5)
        # lat = np.arange(89.75, -90, -0.5)
        # Yc = lat[Yind]
        # Xc = lon[Xind]
        RES = 0.5
    
        lon = -179.75 + x * RES
        lat = 89.75 - y * RES
        return lat, lon

        """ reverse_coord - Given Y and X indices in the array (360,720//0.5° lon-lat returns the corresponding geographic (WGS84) coordinates (decimal degrees)"""


    def _creates_parquet_path(self, spinup_or_experiment, gridcell_id):
        return self.post_processing_parquet_dfs_folder_path / f"daily_{spinup_or_experiment}_{gridcell_id}.parquet"


    def generate_daily_parquet_for_each_gridcell(self, spinup_or_experiment: str = "experiment"):

        #
        # Check if dataframe will be generated for spinup pkz files or for
        # ... experiment pkz files
        #
        if spinup_or_experiment not in ["spinup", "experiment"]:
            error_msg = f"Parameter 'spinup_or_experiment' must be 'spinup' or 'experiment'. Value = '{spinup_or_experiment}'. "
            logger.error(error_msg)
            raise ValueError(error_msg)

        
        # Creates parquet folder if it does not exist
        self.post_processing_parquet_dfs_folder_path.mkdir(parents=True, exist_ok=True)

        # Check if all parpquet files were already generated
        all_parquets_already_generated = True
        for gridcell_id in tqdm(self.gridcells, desc=f"Checking parquets", unit="gridcell"):
            parquet_output_path = self._creates_parquet_path(spinup_or_experiment, gridcell_id)

            if not parquet_output_path.exists():
                all_parquets_already_generated = False
                break

        if all_parquets_already_generated:
            logger.success("All .parquet files are already generated!")
            return True
        else:
            logger.success("Some parquet files are missing! Generating missing parquets...")

        # At this point, all or some parquet files were not generated.
        # Generating missing parquets!

        for gridcell_id in tqdm(self.gridcells, desc=f"Generating {spinup_or_experiment} parquets", unit="gridcell"):
            parquet_output_path = self._creates_parquet_path(spinup_or_experiment, gridcell_id)

            if parquet_output_path.exists():
                continue

            # At this point, this parquet file was not generated. So generates it.
                        
            grd = gridcell_output_folder(
                folder_path = self.output_folder_path / gridcell_id,
                check_pkzs_columns = False,
                validate_gridcell_folder = False
            )
            df = grd.generate_daily_df_for_gridcell(
                spinup_or_experiment = spinup_or_experiment,
                show_progress_bar = False
            )
            # Save parquet
            df.to_parquet(parquet_output_path, index=True)


    def build_netcdf_for_vars(self, vars, mask=None):
        """Build one NetCDF per variable with dims (time, gridcell).

        Parameters
        ----------
        var : str
            Variables to extract (e.g. ['npp',...]).
        mask : np.ndarray or None
            Boolean mask (360, 720) where True = INSIDE the Amazon.
            If given, only gridcells inside the mask are processed.
        """

        # Creates netcdf folder if it does not exist
        self.post_processing_nc_files_folder_path.mkdir(parents=True, exist_ok=True)
        
        lats, lons = [], []
        daily_df_per_gridcell = []
        lats_list, lons_list = [], []

        # Generates nc for each var
        for var_name in vars:
            var_nc_filename = f"{var_name}.nc"
            var_nc_path = self.post_processing_nc_files_folder_path / var_nc_filename

            # Skip if var nc was already generated
            if var_nc_path.exists():
                logger.info(f"netcdf file {var_nc_path.name} was already generated. Skipping...")
                continue

            for gridcell_id in tqdm(self.gridcells, desc=f"Building {var_nc_filename}", unit="gridcell"):
                
                # Load df from .parquet file
                parquet_output_path = self.post_processing_parquet_dfs_folder_path / f"daily_{gridcell_id}.parquet"

                df = pd.read_parquet(parquet_output_path, columns=[var_name])
                
                #
                # Creates nc file
                #

                # Parse gridcell name
                y, x = self._parse_gridcell_name(gridcell_id)

                # Skip gridcells outside the mask (if provided)
                if mask is not None and not mask[y, x]:
                    continue

                lat, lon = self._gridcell_to_latlon(y, x)
                daily_df_per_gridcell.append(df[var_name])
                lats_list.append(lat)
                lons_list.append(lon)

            if not daily_df_per_gridcell:
                raise ValueError(f"No gridcells to process for {var_name!r}")

            # ---------- 2) Alinhar todos no mesmo eixo de tempo ----------
            series = pd.concat(daily_df_per_gridcell, axis=1)
            dates = series.index

            if series.isna().all(axis=1).any():
                # há dias sem dados em nenhum gridcell — normal em bordas
                pass

            # ---------- 3) Grade regular (lat, lon) ----------
            lats = np.unique(np.array(lats_list, dtype=np.float32))
            lons = np.unique(np.array(lons_list, dtype=np.float32))
            # QGIS espera lat decrescente (norte no topo)
            lats = lats[::-1]
            ny, nx = len(lats), len(lons)

            lat_to_iy = {v: i for i, v in enumerate(lats)}
            lon_to_ix = {v: i for i, v in enumerate(lons)}

            # ---------- 4) Array 3D (time, lat, lon) com NaN ----------
            data_3d = np.full((len(dates), ny, nx), np.nan, dtype=np.float32)

            for i, (lat, lon) in enumerate(zip(lats_list, lons_list)):
                iy = lat_to_iy[lat]
                ix = lon_to_ix[lon]
                data_3d[:, iy, ix] = series.iloc[:, i].to_numpy(dtype=np.float32)

            # ---------- 5) Dataset com CRS ----------
            ds = xr.Dataset(
                {var_name: (("time", "lat", "lon"), data_3d)},
                coords={"time": dates, "lat": lats, "lon": lons},
            )

            ds[var_name].attrs["long_name"] = var_name
            ds["lat"].attrs.update(units="degrees_north", standard_name="latitude")
            ds["lon"].attrs.update(units="degrees_east", standard_name="longitude")

            # Georreferenciamento para QGIS/GDAL
            ds = ds.rio.set_spatial_dims(x_dim="lon", y_dim="lat", inplace=False)
            ds = ds.rio.write_crs("EPSG:4326", inplace=False)
            ds = ds.rio.write_grid_mapping(inplace=False)

            # ---------- 6) Salvar ----------
            encoding = {
                var_name: {"zlib": True, "complevel": 4, "dtype": "float32"},
                "lat": {"dtype": "float32"},
                "lon": {"dtype": "float32"},
                "time": {
                    "units": "days since 1979-01-01 00:00:00",
                    "calendar": "proleptic_gregorian",
                    "dtype": "float64",
                }
            }
            
            
            # Overwrite nc file
            var_nc_path.unlink(missing_ok=True)
            ds.to_netcdf(var_nc_path, encoding=encoding)
            
            return var_nc_path




        # # Faz uma estimativa de tamanho e pede se sim
        # self._get_storage_available_space_in_bytes()

        # Pra cada variável:
        #     Verifica se esse nc já foi gerado, vê as variáveis dele e vê quais variáveis vai gerar agora. Se for diferente, sobreescreve..
        
        # Precisa dos csvs? Ou Lê diretamente dos pkzsz filtrando variáveis????
        

# -------------------
#       Main
# -------------------

if __name__ == "__main__":

    # # ---------------------------------
    # # pkz
    # # ---------------------------------

    # # p = pkz("/home/luanabeckerdaluz/git/CAETE/outputs/run_for_caete_ws/gridcell186-239/spin36.pkz")
    # p = pkz("/home/luanabeckerdaluz/git/CAETE/outputs/run_for_caete_ws/gridcell186-239/spin37.pkz")
    # # p = pkz("/home/luanabeckerdaluz/git/CAETE/outputs/run_for_caete_ws/gridcell186-239/spin01.pkz")
    
    # print(p.column_names)
    # print(p.column_names_daily)
    # print(p.n_days)
    
    # df = p.read_as_df(column_names_to_read = ["sorbed_p", "npp", "cfroot"])
    # print(df.head())
    # print(df.tail())

    
    # ---------------------------------
    # gridcell_output_folder
    # ---------------------------------

    # out = gridcell_output_folder("/home/luanabeckerdaluz/git/CAETE/outputs/run_for_caete_ws/gridcell186-239")

    # df = out.generate_daily_df_for_gridcell(
    #     column_names_to_read = ["sorbed_p", "npp"],
    #     debug_console = True,
    #     spinup_or_experiment = "experiment"
    #     # spinup_or_experiment = "spinup"
    # )
    # print(df.head())
    # print(df.tail())
    # print(df.shape)
    
    
    # out.generate_daily_csv(
    #     debug_console = True,
    #     column_names_to_read = ["photo"]
    #     # spinup_or_experiment = "experiment",
    #     spinup_or_experiment = "spinup",
    # )





    # mask = np.load("/home/luanabeckerdaluz/git/CAETE/input/mask/mask_BIOMA.npy")
    # # mask = np.load("/home/luanabeckerdaluz/git/CAETE/input/mask/mask_raisg-360-720.npy")
    # mask = ~mask
    # # print(mask.shape)        # ex: (61, 71), (360, 720), etc.
    # # print(mask.dtype)        # bool, uint8, float?
    # # print(np.unique(mask))   # valores presentes (0/1? True/False?)

    # y, x = 186, 249
    # print(mask[y, x])   # deve ser True
    # print(mask[0, 0])   # deve ser True






    o = CAETEOutputs("/home/luanabeckerdaluz/git/CAETE/outputs/run_for_caete_ws")

    # print(o.pkzs_column_names)
    o.generate_daily_parquet_for_each_gridcell(spinup_or_experiment="spinup")
    
    # o.build_netcdf_for_vars(vars = ['npp', 'photo', 'emaxm'])






    # o = CAETEOutputs(
    #     output_folder_path = "/home/amazonfaceme/luanaluz/git/CAETE-bacia/outputs/HISTORICAL-RUN-OLD-500",
    #     check_pkzs_columns = False,
    #     validate_gridcell_folder = False
    # )

    # o.build_netcdf_for_variable(var_name = "npp")





    # ds = xr.open_dataset("/home/luanabeckerdaluz/git/CAETE/outputs/run_for_caete_ws/post_processing/netcdf_files/npp.nc")

    # # 2) Eixos únicos de lat/lon
    # lats = np.unique(ds["lat"].values)
    # lons = np.unique(ds["lon"].values)
    # ny, nx = len(lats), len(lons)

    # lat_to_iy = {v: i for i, v in enumerate(lats)}
    # lon_to_ix = {v: i for i, v in enumerate(lons)}

    # # Cria um gradiente: cada pixel recebe iy + ix (varia espacialmente)
    # data_3d = np.full((ds.sizes["time"], ny, nx), np.nan, dtype=np.float32)
    # for i in range(ds.sizes["gridcell"]):
    #     iy = lat_to_iy[ds["lat"].values[i]]
    #     ix = lon_to_ix[ds["lon"].values[i]]
    #     # Valor artificial: soma dos índices (cada pixel tem um valor diferente)
    #     data_3d[:, iy, ix] = iy + ix

    # ds3 = xr.Dataset(
    #     {"test": (("time", "lat", "lon"), data_3d)},
    #     coords={"time": ds["time"], "lat": lats, "lon": lons},
    # )

    # ds3["test"].isel(time=0).plot(figsize=(10, 8), cmap="viridis")
    # plt.title("Gradiente artificial (iy + ix)")
    # plt.show()





    
    # out = CAETEOutputs("/home/amazonfaceme/luanaluz/git/CAETE-bacia/outputs/HISTORICAL-RUN-OLD-500")

    # logger.info(out.gridcells)
    # logger.info(out.output_folder_path)ting daily CSV for gr
    # logger.info(out.pkzs_column_names)

    # out.generate_csvs_for_gridcell_folder("gridcell186-239", debug_console = True)
    



    # print(out.pkzs_column_names)
    # out.generate_csvs_for_all_gridcells(debug_console = True)

    # logger.debug("Mensagem de debug")
    # logger.info("Mensagem informativa")
    # logger.success("Operação concluída com sucesso")   # nível extra do Loguru
    # logger.warning("Atenção")
    # logger.error("Algo deu errado")
    # logger.critical("Falha crítica")







# def main() -> None:
#     parser = argparse.ArgumentParser(
#         description="Generate daily and area CSV files for all gridcells in a run."
#     )
#     parser.add_argument(
#         "run_name",
#         help="Name of the run directory inside outputs/",
#     )
#     args = parser.parse_args()

#     output = CAETEOutput(args.run_name)
#     output.generate_csv_for_all_gridcells()


# if __name__ == "__main__":
#     main()
