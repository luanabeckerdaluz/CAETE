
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

import csv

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
    # "<cyan>{function}</cyan> - "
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

@staticmethod
def _list_all_pkz_files_from_gridcell(gridcell_folderpath: Path):
    
    """Function to list all pkz files from a gridcell folder."""

    # List all pkz files from a gridcell folder
    SPIN_FILENAME_RE = re.compile(r"spin(\d+)\.pkz$")
    files = []
    for path in gridcell_folderpath.iterdir():
        match = SPIN_FILENAME_RE.fullmatch(path.name)
        if match:
            files.append((int(match.group(1)), path))
    files = [path for _, path in sorted(files)]

    return files

@staticmethod
def _list_experiment_or_spinup_pkz_files_from_gridcell(gridcell_folderpath: Path,
                                                       first_pkz_id__experiment: int = 36,
                                                       spinup_or_experiment: str = "experiment"):
    
    """Function to list experiment pkzs or spinup pkzs filepaths."""
    
    # Check spinup_or_experiment parameter
    if spinup_or_experiment not in ["spinup", "experiment"]:
        error_msg = f"Parameter 'spinup_or_experiment' must be 'spinup' or 'experiment'. Value = '{spinup_or_experiment}'. "
        logger.error(error_msg)
        raise ValueError(error_msg)

    # List all pkz files from a gridcell folder
    all_pkz_files = _list_all_pkz_files_from_gridcell(gridcell_folderpath)
    
    # Separate pkz files into experiment and spinup
    pkzs_experiment_filenames = []
    pkzs_spinup_filenames = []
    for f in all_pkz_files:
        m = re.search(r'spin(\d+)\.pkz', f.name)
        if m and int(m.group(1)) >= first_pkz_id__experiment:
            pkzs_experiment_filenames.append(f)
        else:
            pkzs_spinup_filenames.append(f)

    # Return experiment or spinup pkz filepaths
    if spinup_or_experiment == "experiment":
        return pkzs_experiment_filenames
    else:
        return pkzs_spinup_filenames

# -------------------
#      Classes
# -------------------

class pkz():
    def __init__(self, pkz_filepath: str, read_npls: bool = False):
        self.pkz_filepath = Path(pkz_filepath)

        self.DATE_ORIGIN = "1860-01-01"
         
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

        if read_npls:
            # Get number of PLSs
            area = np.asarray(self.data["area"])
            if area.ndim != 2:
                error_msg = f"Expected area to be 2D (PLS, days): {self.pkz_filepath}, {area.shape}"
                logger.error(error_msg)
                raise ValueError(error_msg)
            self.npls, _ = area.shape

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
    


class CAETEOutputs:

    def __init__(self,
                 output_folder_path,
                 startup_checking: bool = True):
        
        self.gridcells = None
        # self.npls = None
        # self.input_arguments = None
        self.output_folder_path = Path(output_folder_path).resolve()
        
        self.NUMBER_OF_PKZ_FILES_PER_GRIDCELL = 73
        self.FIRST_PKZ_ID_EXPERIMENT = 36

        self.CSV_DAILY_EXPERIMENT_FILENAME = "daily_experiment.csv"
        self.CSV_DAILY_SPINUP_FILENAME = "daily_spinup.csv"
        self.CSV_AREA_EXPERIMENT_FILENAME = "area_experiment.csv"

        # Post processing folder
        self.post_processing_folder_path = self.output_folder_path / "post_processing"
        self.post_processing_gridcells_folder_path = self.post_processing_folder_path / \
            "gridcells"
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

        
        if startup_checking:
            # Validate each gridcell folder
            self._validate_gridcell_folders()

            # Check if all pkzs columns matches
            self._validate_pkzs_column_names()

        
        # From first pkz file, get:
        #   1) Number of PLSs
        #   2) Number of days for experiment simulation
        #   3) All column names for pkz files
        #   4) Only daily columns from pkz (ignore 'area', 'stime', etc)
        
        first_pkz = sorted((self.output_folder_path / self.gridcells[0]).glob("*.pkz"))[0]
        p = pkz(pkz_filepath = first_pkz, read_npls = True)
        self.npls = p.npls
        self.pkzs_column_names = p.column_names
        self.pkzs_column_names_daily = p.column_names_daily


    # ======================================================
    # Class startup checking
    # ======================================================

    def _validate_gridcell_folders(self):
        
        logger.info("Validating gridcell folders")

        # For each gridcell folders, check number of pkzs
        invalid_gridcell_folders = []
        for gridcell_id in tqdm(self.gridcells, unit="gridcell"):
            
            gridcell_folderpath = self.output_folder_path / gridcell_id
            
            # Check if gridcell folder is a directory
            if not gridcell_folderpath.is_dir():
                raise SystemExit(f"Directory does not exist: {gridcell_folderpath}")

            # Check if folder contains N pkzs
            all_pkz_files = _list_all_pkz_files_from_gridcell(gridcell_folderpath)

            if len(all_pkz_files) != self.NUMBER_OF_PKZ_FILES_PER_GRIDCELL:
                invalid_gridcell_folders.append(gridcell_id)
                
                error_msg = f"Invalid gridcell folder '{gridcell_id}'! This folder should contain {self.NUMBER_OF_PKZ_FILES_PER_GRIDCELL} pkz files but it contains {len(all_pkz_files)}"
                logger.error(error_msg)

        if len(invalid_gridcell_folders) > 0:
            error_msg = f"Invalid gridcell folders: '{invalid_gridcell_folders}'! This folders contains less than {self.NUMBER_OF_PKZ_FILES_PER_GRIDCELL} pkz files"
            logger.error(error_msg)
            raise ValueError(error_msg)

        return True
 
    def _validate_pkzs_column_names(self,
                                    debug_console: Optional[bool] = False):

        """Get column names from all pkz files and check integrity."""

        logger.info("Validating pkz columns consistency...")

        # Get the complete list of all pkzs files to check column names
        # 3 pkzs from each gridcell will be checked later in parallel

        pkzs_filepaths_to_check = []
        for gridcell_id in self.gridcells:
            gridcell_folderpath = self.output_folder_path / gridcell_id
            
            # Get all pkz files from gridcell
            all_pkzs_from_gridcell = _list_all_pkz_files_from_gridcell(gridcell_folderpath)

            # Select only 3 pkzs for this gfridcell to check later
            pkzs_filepaths_to_check.append(all_pkzs_from_gridcell[0])
            pkzs_filepaths_to_check.append(all_pkzs_from_gridcell[-1])
            pkzs_filepaths_to_check.append(random.choice(all_pkzs_from_gridcell[1:-1]))

        #
        # Read column names for all (len(self.gridcells) * 3) pkz files
        #
        def _read_pkz_column_names(f):
            column_names = pkz(f).column_names
            return {f.name: np.asarray(column_names)}

        # Read all pkzs column names
        t0 = time.perf_counter()
        column_names_for_all_pkzs = _parallel_executor(
            X = pkzs_filepaths_to_check,
            func = _read_pkz_column_names,
            show_progress_bar = False,
            # desc = "Checking pkzs column names",
            unit = "pkz"
        )

        #
        # For each list of column names, check if they are equal
        #
        
        # Get column names of first pkz file
        (first_pkz_filename, first_pkz_column_names), = column_names_for_all_pkzs[0].items()

        # Check if column names match
        for d in tqdm(column_names_for_all_pkzs[1:], unit="pkz"):
            (pkz_filename, column_names), = d.items()
            if not np.array_equal(first_pkz_column_names, column_names):
                error_msg = f"Column names in pkz file '{pkz_filename}' differ from the first pkz file '{first_pkz_filename}'"
                logger.error(error_msg)
                raise ValueError(error_msg)

        if debug_console:
            elapsed = time.perf_counter() - t0
            logger.success(f"pkz column names were checked for all gridcells in {elapsed:.4f} seconds")

    
    # ======================================================
    # Class utils functions
    # ======================================================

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


    # ======================================================
    # Creates or read parquet files (gridcell daily df)
    # ======================================================
    
    def _get_daily_df_parquet_or_generate_for_gridcell(
            self,
            gridcell_id: str,
            silent: bool = False,
            spinup_or_experiment: str = "experiment",
            debug_console: Optional[bool] = False,
            show_progress_bar: bool = True):
        
        # Check spinup_or_experiment parameter
        if spinup_or_experiment not in ["spinup", "experiment"]:
            error_msg = f"Parameter 'spinup_or_experiment' must be 'spinup' or 'experiment'. Value = '{spinup_or_experiment}'. "
            logger.error(error_msg)
            raise ValueError(error_msg)

        # Checks if parquet was already generated
        post_processing_gridcell_path = self.post_processing_gridcells_folder_path / \
            gridcell_id
        parquet_filepath = post_processing_gridcell_path / \
            f"daily_{spinup_or_experiment}.parquet"

        # if parquet already exists, read it and return df
        if parquet_filepath.exists():
            if not silent:
                logger.info(f"Parquet file {parquet_filepath.parent.name}/{parquet_filepath.name} already exists!")
            
            # Read parquet file
            df = pd.read_parquet(parquet_filepath)

            # Return df
            return df                            

        # Otherwise, create parquet and return df
        else:
            if not silent:
                logger.info(f"Generating parquet file {parquet_filepath.parent.name}/{parquet_filepath.name}...")

            t0 = time.perf_counter()

            # Creates post processing gridcell folder in case it does not exist
            post_processing_gridcell_path.mkdir(parents=True, exist_ok=True)

            # Set pkz paths that will need to be read
            pkz_files_to_read = _list_experiment_or_spinup_pkz_files_from_gridcell(
                gridcell_folderpath = self.output_folder_path / gridcell_id,
                first_pkz_id__experiment = self.FIRST_PKZ_ID_EXPERIMENT,
                spinup_or_experiment = spinup_or_experiment
            )

            # Generates a df for each pkz
            dfs = _parallel_executor(
                X = pkz_files_to_read,
                func = lambda f: pkz(f).read_as_df(),
                show_progress_bar = show_progress_bar,
                unit = "pkz"
            )

            # Concat all pkz dataframes
            df_all = pd.concat(dfs)

            # Sort by "pkz_filepath" and "date
            df_all = df_all.reset_index()
            df_all = df_all.sort_values(["pkz_filename", "date"]).set_index("date")

            if not silent and debug_console:
                elapsed = time.perf_counter() - t0
                logger.success(f"It took {elapsed:.4f} seconds to merge all pkzs daily dataframes")

            # Saves parquet file
            df_all.to_parquet(parquet_filepath, index=True)

            # Return df
            return df_all

    def _generate_daily_df_parquet_for_N_gridcells(self,
                                                  gridcells_ids: list,
                                                  spinup_or_experiment: str = "experiment"):

        # Check spinup_or_experiment parameter
        if spinup_or_experiment not in ["spinup", "experiment"]:
            error_msg = f"Parameter 'spinup_or_experiment' must be 'spinup' or 'experiment'. Value = '{spinup_or_experiment}'. "
            logger.error(error_msg)
            raise ValueError(error_msg)

        logger.info("Checking if all parquet files were already generated...")
        
        # Check if all parpquet files were already generated
        missing_parquets_gridcells = []
        for gridcell_id in gridcells_ids:
            
            parquet_filepath = self.post_processing_gridcells_folder_path / \
                gridcell_id / \
                f"daily_{spinup_or_experiment}.parquet"
    
            # Checks if parquet was already generated
            if not parquet_filepath.exists():
                missing_parquets_gridcells.append(gridcell_id)

        if len(missing_parquets_gridcells) == 0:
            logger.success("All .parquet files are already generated!")
            return True
        else:
            logger.warning(f"{len(missing_parquets_gridcells)} parquet files from total of {len(gridcells_ids)} requested are missing! Generating missing parquets...")

        # At this point, all or some parquet files were not generated.
        # Generating missing parquets!

        for gridcell_id in tqdm(missing_parquets_gridcells, desc=f"Generating {spinup_or_experiment} parquets", unit="gridcell"):
            self._get_daily_df_parquet_or_generate_for_gridcell(
                gridcell_id = gridcell_id,
                spinup_or_experiment = spinup_or_experiment,
                show_progress_bar = False
            )


    # ======================================================
    # TODO Methods to create CSV files
    # ======================================================

    def _generate_daily_csv_for_gridcell(self,
                            gridcell_id: str,
                            spinup_or_experiment: str = "experiment",
                            debug_console: Optional[bool] = False):

        """Write daily CSV (experiment or spinup)."""

        # TODO check valid gridcell id

        # Check spinup_or_experiment parameter
        if spinup_or_experiment not in ["spinup", "experiment"]:
            error_msg = f"Parameter 'spinup_or_experiment' must be 'spinup' or 'experiment'. Value = '{spinup_or_experiment}'. "
            logger.error(error_msg)
            raise ValueError(error_msg)

        # Set csv filepath
        csv_filepath = None
        if spinup_or_experiment == "experiment":
            csv_filepath = self.post_processing_gridcells_folder_path / \
                gridcell_id / \
                self.CSV_DAILY_EXPERIMENT_FILENAME
        else:
            csv_filepath = self.post_processing_gridcells_folder_path / \
                gridcell_id / \
                self.CSV_DAILY_SPINUP_FILENAME

        # Check if CSV was already generated
        if csv_filepath.exists():
            logger.info(f"CSV daily {spinup_or_experiment} CSV for gridcell {gridcell_id} already exists. Skipping...")
            return False

        logger.info(f"Generating daily {spinup_or_experiment} CSV for gridcell {gridcell_id}...")

        t0 = time.perf_counter()

        # Read df (from generated parquet or from raw pkz files)
        df = self._get_daily_df_parquet_or_generate_for_gridcell(
            gridcell_id = gridcell_id,
            spinup_or_experiment = spinup_or_experiment
        )

        # Save CSV
        df.to_csv(csv_filepath, index=True, encoding="utf-8")

        # Check if CSV was generated
        if not csv_filepath.exists():
            error_msg = f"CSV {csv_filepath} was not generated!"
            logger.error(error_msg)
            raise ValueError(error_msg)

        if debug_console:
            elapsed = time.perf_counter() - t0
            logger.success(f"Generated daily {spinup_or_experiment} CSV in {elapsed:.4f} seconds")

    def generate_daily_csv_for_N_gridcells(self,
                                           gridcells_ids: list,
                                           spinup_or_experiment: str = "experiment"):

        # # TODO estimated time

        # # Estimated size and time for all gridcells
        # estimated_size_for_all_gridcells_in_bytes = (self.ESTIMATED_SIZE_FOR_DAILY_CSV_IN_BYTES + self.ESTIMATED_SIZE_FOR_AREA_CSV_IN_BYTES) * len(self.gridcells)
        # estimated_time_for_all_gridcells_in_s = self.ESTIMATED_TIME_TO_GENERATE_CSVS_FOR_ONE_GRIDCELL_IN_S * len(self.gridcells)

        # # Check if user wants to continue
        # if not self._check_estimated_time_and_space_with_user(estimated_size_for_all_gridcells_in_bytes, estimated_time_for_all_gridcells_in_s):
        #     return False

        
        # Check spinup_or_experiment parameter
        if spinup_or_experiment not in ["spinup", "experiment"]:
            error_msg = f"Parameter 'spinup_or_experiment' must be 'spinup' or 'experiment'. Value = '{spinup_or_experiment}'. "
            logger.error(error_msg)
            raise ValueError(error_msg)

        logger.info(f"Generating CSVs for {len(gridcells_ids)} gridcells...")

        for gridcell_id in tqdm(gridcells_ids, desc=f"Generating {spinup_or_experiment} parquets", unit="gridcell"):
            self._generate_daily_csv_for_gridcell(
                gridcell_id = gridcell_id,
                spinup_or_experiment = spinup_or_experiment
            )

    def REVER_generate_area_csv(self,
                                all_data: list,
                                debug_console: Optional[bool] = False):

        a = 1
        
        # """Write area_experiment.csv using the already-loaded pkz data."""
        # if debug_console:
        #     logger.info("Generating area CSV...")

        # t0 = time.perf_counter()

        # seen_dates = set()
        # area_header = None
        # processed = 0

        # with self.csv_area_path.open("w", newline="", encoding="utf-8",
        #                 buffering=1024 * 1024) as area_file:
        #     writer = csv.writer(area_file)

        #     for path, data in zip(self.pkzs_experiment_filenames, all_data):
        #         if "sind" not in data or "area" not in data:
        #             error_msg = f"Missing 'sind' or 'area' in {path.name}"
        #             logger.error(error_msg)
        #             raise ValueError(error_msg)

        #         area = np.asarray(data["area"])
        #         if area.ndim != 2:
        #             error_msg = f"Expected area to be 2D (PLS, days): {path.name}, {area.shape}"
        #             logger.error(error_msg)
        #             raise ValueError(error_msg)

        #         n_pls, n_days = area.shape
        #         area_T = area.T  # view (n_days, n_pls); no copy

        #         start_index = int(data["sind"])
        #         dates = [date(1860, 1, 1) + timedelta(days=start_index + i)
        #                 for i in range(n_days)]
        #         selected = [i for i, d in enumerate(dates)
        #                     if 1979  <= d.year <= 2016]
                                
        #         if not selected:
        #             continue

        #         selected_dates = [dates[i] for i in selected]
        #         overlap = seen_dates.intersection(selected_dates)
        #         if overlap:
        #             error_msg = f"Duplicate date {min(overlap)} in {path.name};"
        #             logger.error(error_msg)
        #             raise ValueError(error_msg)

        #         seen_dates.update(selected_dates)

        #         current_header = ["date"] + [f"pls_{i:04d}" for i in range(n_pls)]
        #         if area_header is None:
        #             area_header = current_header
        #             writer.writerow(area_header)
        #         elif current_header != area_header:
        #             error_msg = f"Number of PLSs changed in {path.name}"
        #             logger.error(error_msg)
        #             raise ValueError(error_msg)

        #         for row, index in enumerate(selected):
        #             date_str = selected_dates[row].isoformat()
        #             writer.writerow([date_str, *area_T[index]])

        #         processed += 1

        # if processed == 0:
        #     self.csv_area_path.unlink(missing_ok=True)
            
        #     error_msg = f"No data found within the requested years for gridcell '{self.gridcell_post_processing_folder_path.name}'"
        #     logger.error(error_msg)
        #     raise ValueError(error_msg)

        # # Check if CSV was generated
        # self.generated_area_csv = True if self.csv_area_path.exists() else False

        # if debug_console:
        #     elapsed = time.perf_counter() - t0
        #     logger.success(f"Area CSV was generated. It took {elapsed:.4f} seconds")

        # return True


    # ======================================================
    # Methods to create netcdf files
    # ======================================================
    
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

    def generate_netcdf_for_N_variables(self, variables: list):
        """Build one NetCDF per variable with dims (time, gridcell).

        Parameters
        ----------
        variables : list
            Variables to extract (e.g. ['npp', 'photo', ...]).
        """

        # Creates netcdf folder if it does not exist
        self.post_processing_nc_files_folder_path.mkdir(parents=True, exist_ok=True)

        # Generates parquet files for all gridcells
        self._generate_daily_df_parquet_for_N_gridcells(
            gridcells_ids = self.gridcells,
            spinup_or_experiment = "experiment"
        )

        #
        # # Now, just read parquet pre-processed files!
        #

        # Generates nc for each var
        for var_name in variables:
            var_nc_filename = f"{var_name}.nc"
            var_nc_path = self.post_processing_nc_files_folder_path / var_nc_filename
            
            # Skip if var nc was already generated
            if var_nc_path.exists():
                logger.info(f"netcdf file {var_nc_path.name} was already generated. Skipping...")
                continue

            logger.info(f"Generating netcdf file {var_nc_filename}...")

            
            daily_df_per_gridcell = []
            lats_list, lons_list = [], []
            for gridcell_id in tqdm(self.gridcells, desc=f"Building {var_nc_filename}", unit="gridcell"):
                
                # Load df from .parquet file or creates it
                df = self._get_daily_df_parquet_or_generate_for_gridcell(
                    gridcell_id = gridcell_id,
                    spinup_or_experiment = "experiment",
                    silent = True
                )

                #
                # Creates nc file
                #

                # Parse gridcell name
                y, x = self._parse_gridcell_name(gridcell_id)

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




    # # ---------------------------------
    # # CAETE Outputs
    # # ---------------------------------

    out_path = "/home/luanabeckerdaluz/git/CAETE/outputs/run_for_caete_ws"
    # out_path = "/home/amazonfaceme/luanaluz/git/CAETE-bacia/outputs/HISTORICAL-RUN-OLD-500"
    
    
    o = CAETEOutputs(output_folder_path = out_path, startup_checking = False)

    # print(o.npls)
    # print(o.pkzs_column_names)
    # print(o.pkzs_column_names_daily)
    # print(o.gridcells)
    # print(o.output_folder_path)
    # print(o.post_processing_folder_path)
    # print(o.post_processing_nc_files_folder_path)


    # TODO estimate time
    

    o.generate_daily_csv_for_N_gridcells(
        # gridcells_ids = o.gridcells,
        # gridcells_ids = ["gridcell176-218", "gridcell176-219"],
        gridcells_ids = ["gridcell176-218"],
        spinup_or_experiment = "spinup"
    )

    # o.generate_netcdf_for_N_variables(variables = ['npp', 'photo', 'emaxm'])






    # # ---------------------------------
    # # mask
    # # ---------------------------------

    # mask = np.load("/home/luanabeckerdaluz/git/CAETE/input/mask/mask_BIOMA.npy")
    # # mask = np.load("/home/luanabeckerdaluz/git/CAETE/input/mask/mask_raisg-360-720.npy")
    # mask = ~mask
    # # print(mask.shape)        # ex: (61, 71), (360, 720), etc.
    # # print(mask.dtype)        # bool, uint8, float?
    # # print(np.unique(mask))   # valores presentes (0/1? True/False?)

    # y, x = 186, 249
    # print(mask[y, x])   # deve ser True
    # print(mask[0, 0])   # deve ser True




    # # ---------------------------------
    # # Logger
    # # ---------------------------------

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
