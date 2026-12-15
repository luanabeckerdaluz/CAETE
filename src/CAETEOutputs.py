# Standard library
import argparse
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import random
import re
import shutil
import sys
import time
from datetime import datetime
from collections.abc import Callable

# Third-party (direct usage)
from InquirerPy import inquirer
from InquirerPy.base.control import Choice
from joblib import load
from loguru import logger
import numpy as np
import pandas as pd
import questionary
from tqdm import tqdm
import xarray as xr
from caete import grd
import CAETEUtils

# Third-party (required at runtime by pandas/xarray...)
import rioxarray
import cftime
import netCDF4
import pyarrow


# -------------------
#    Static methods
# -------------------

@staticmethod
def _parallel_executor(x: list,
                       func: Callable,
                       max_workers: int | None = 8,
                       show_progress_bar: bool = True,
                       desc: str = "Processing",
                       unit: str = "item"):
    if not x:
        return []

    n_workers = min(max_workers, len(x))
    with ThreadPoolExecutor(max_workers=n_workers) as executor:
        if show_progress_bar:
            res = list(tqdm(executor.map(func, x), total=len(x), desc = desc, unit = unit))
        else:
            res = list(executor.map(func, x))
    return res

@staticmethod
def _list_all_pkz_files_from_gridcell(gridcell_folderpath: Path):

    """Function to list all pkz files from a gridcell folder."""

    # spin_filename_format = re.compile(r"spin(\d+)\.pkz$")
    spin_filename_format = re.compile(r".*\.pkz$")

    # List all pkz files from a gridcell folder
    files = []
    for path in gridcell_folderpath.iterdir():
        match = spin_filename_format.fullmatch(path.name)
        if match:
            files.append(path)
    files = sorted(files)

    return files

@staticmethod
def _list_experiment_or_spinup_pkz_files_from_gridcell(gridcell_folderpath: Path,
                                                       first_pkz_id__experiment: int = 36,
                                                       spinup_or_experiment: str = "experiment"):

    """Function to list experiment pkzs or spinup pkzs filepaths."""

    # Check spinup_or_experiment parameter
    if spinup_or_experiment not in ["spinup", "experiment"]:
        error_msg = (
            f"Parameter 'spinup_or_experiment' must be 'spinup' or "
            "'experiment'. Value = '{spinup_or_experiment}'. "
        )
        logger.error(error_msg)
        raise ValueError(error_msg)

    # List all pkz files from a gridcell folder
    all_pkz_files = _list_all_pkz_files_from_gridcell(gridcell_folderpath)

    # TODO - Pessoa escolhe aqui qual dos prefixos quer processar?
    # Exemplo
    #   Prefix "spin1" - 10 files
    #   Prefix "spin2" - 32 files
    #   Prefix "exp1"  - 8 files
    #   Prefix "exp2"  - 8 files
    #

    # Separate pkz files into experiment and spinup
    pkzs_experiment_filenames = []
    pkzs_spinup_filenames = []
    for f in all_pkz_files:
        # m = re.search(r'spin(\d+)\.pkz', f.name)
        # if m and int(m.group(1)) >= first_pkz_id__experiment:
        if "exp" in f.name:
            pkzs_experiment_filenames.append(f)
        elif "spin" in f.name:
            pkzs_spinup_filenames.append(f)

    # Return experiment or spinup pkz filepaths
    if spinup_or_experiment == "experiment":
        return pkzs_experiment_filenames
    else:
        return pkzs_spinup_filenames

@staticmethod
def is_valid_date_str(date_str: str, format: str) -> bool:
    if not isinstance(date_str, str):
        return False
    try:
        datetime.strptime(date_str, format)
        return True
    except ValueError:
        return False



# -------------------
#      Classes
# -------------------

class pkz():
    def __init__(self, pkz_filepath: str, read_npls: bool | None = False):
        self.pkz_filepath = Path(pkz_filepath)

        # Read pkz data
        self.data = load(self.pkz_filepath)
        
        # Check if pkz contains some required keys
        required_keys = {"sind", "area", "time_unit", "calendar"}
        missing = [k for k in required_keys if k not in self.data]
        if missing:
            error_msg = f"Missing keys {missing} in {self.pkz_filepath}"
            logger.error(error_msg)
            raise ValueError(error_msg)

        # Get origin date from "time_unit" and "calendar" keys
        self.calendar_origin_date = cftime.num2date(0, self.data['time_unit'], self.data['calendar']).strftime("%Y-%m-%d")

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
                error_msg = (
                    f"Expected area to be 2D (PLS, days): "
                    "{self.pkz_filepath}, {area.shape}"
                )
                logger.error(error_msg)
                raise ValueError(error_msg)
            self.npls, _ = area.shape

    def read_daily_df(self, column_names_to_read: list | None = None):
        # Copy pkz to filter columns if necessary
        pkz_data = self.data.copy()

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
        start = pd.Timestamp(self.calendar_origin_date) + pd.Timedelta(days = sim_timedelta)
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

    def read_area_df(self):
        # Read start date
        sim_timedelta = int(self.data["sind"])

        #
        # Convert 'area' to df
        #

        # Get dates column
        start = pd.Timestamp(self.calendar_origin_date) + pd.Timedelta(days = sim_timedelta)
        dates = pd.date_range(start=start, periods=self.n_days, freq="D")

        # Read "area" column
        area = np.asarray(self.data["area"])
        if area.ndim != 2:
            error_msg = f"Expected area to be 2D (PLS, days): {self.pkz_filepath.name}, {area.shape}"
            logger.error(error_msg)
            raise ValueError(error_msg)

        n_pls, _ = area.shape
        area_T = area.T

        # Create df
        df = pd.DataFrame(area_T, index=dates)

        # Set column names with PLSs ids
        df.columns = [i for i in range(n_pls)]

        # Pivot longer
        df = df.melt(
            value_vars = df.columns,
            var_name="pls_id", # Name of the column with var
            value_name="area", # Name of the column with value
        )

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
                 existing_output_path: str | None = None,
                 startup_checking: bool | None = True):

        
        # Print Header
        green = "\033[92m"
        bold = "\033[1m"
        reset = "\033[0m"
        print(f"\n{green}╭──────────────────────────────────────────────╮")
        print(f"│{reset}  {bold}🌿 CAETÊ · Output Post-Processing{reset}           {green}│")
        print(f"╰──────────────────────────────────────────────╯{reset}\n")

        if existing_output_path:

            self.output_folder_path = Path(existing_output_path).resolve()
            # Check if output path is a valid folder
            if not self.output_folder_path.exists():
                raise SystemExit(
                    f"Output folder {self.output_folder_path} does not exist"
                    " or format is incorrect!"
                )
            if not self.output_folder_path.is_dir():
                raise SystemExit(f"Directory does not exist: {self.output_folder_path}")
        else:
            # Automatically finds the outputs/ folder
            outputs_path: Path | None = None
            base_dir = Path(__file__).resolve().parent
            max_levels = 5
            for candidate in [base_dir, *list(base_dir.parents)[:max_levels]]:
                candidate_outputs = candidate / "outputs"
                if candidate_outputs.is_dir():
                    outputs_path = candidate_outputs
                    break

            # If outputs/ folder was not found, user enters CAETÊ outputs/ path manually
            if outputs_path is None:
                manual_path = questionary.text("Could not find automatically CAETÊ outputs folder. Please enter CAETÊ output folder path:").ask()
                if not manual_path:
                    raise FileNotFoundError("Could not find outputs/ folder!")
                outputs_path = Path(manual_path).expanduser().resolve()
                if not outputs_path.is_dir():
                    raise FileNotFoundError(f"Provided path is not a directory: {outputs_path}")
                if outputs_path.name != "outputs":
                    raise FileNotFoundError(f"Invalid CAETÊ outputs/ folder: {outputs_path}")
            else:
                print(f"CAETÊ outputs path '{outputs_path}' was detected automatically!")

            # In case of outputs/ folder contains more than one subfolder, user selects subfolder
            subfolders = sorted([p for p in outputs_path.iterdir() if p.is_dir()], key=lambda p: p.name)
            if len(subfolders) > 1:
                selected_folder = questionary.select(
                    f"More than one CAETÊ output folder was found in {outputs_path}. Please select output folder to process:",
                    choices=[questionary.Choice(title=p.name, value=p) for p in subfolders],
                ).ask()
                if selected_folder is None:
                    raise SystemExit("Operation cancelled by user")
                output_folder_path = selected_folder
            elif len(subfolders) == 1:
                output_folder_path = subfolders[0]
                print(f"Selecting automatically the only run name available '{output_folder_path}'")
            else:
                output_folder_path = outputs_path

            self.output_folder_path = output_folder_path


        
        # TODO tem que ser uma pasta válida de outputs


        
        # Post processing folder
        self.post_processing_folder_path = self.output_folder_path / "post_processing"
        self.post_processing_gridcells_folder_path = self.post_processing_folder_path / \
            "gridcells"
        self.post_processing_nc_files_folder_path = self.post_processing_folder_path / \
            "netcdf_files"
        self.post_processing_parquet_dfs_folder_path = self.post_processing_folder_path / \
            "gridcells_dfs_parquet_files"

        #
        # Get automatic stime from one grd object of "last_state.pkz"
        #

        state_pkz_path = self.output_folder_path / "last_state.pkz"
        # Check if state_pkz_path exists
        if not state_pkz_path.exists():
            error_msg = f"Pkz state file '{state_pkz_path}' does not exist!"
            logger.error(error_msg)
            raise FileNotFoundError(error_msg)

        # Load pkz with gridcells states
        loaded_gridcell_objs = load(state_pkz_path)

        # Check if loaded gridcell objs are a list with grd
        if not isinstance(loaded_gridcell_objs, list) or not all(isinstance(item, grd) for item in loaded_gridcell_objs):
            error_msg = "loaded_gridcell_objs must be a list of grd instances!"
            logger.error(error_msg)
            raise TypeError(error_msg)

        # Get stime from first grd object
        stime = loaded_gridcell_objs[0].stime
        # Get first date from calendar (this will be stime calendar origin date)
        ref_date = cftime.num2date(
            times = 0,
            units = stime["units"],
            calendar = stime["calendar"],
        )
        self.STIME_CALENDAR_ORIGIN_DATE = ref_date.strftime("%Y-%m-%d")
        
        # Setup logger
        logfile_name = self.post_processing_folder_path / "CAETEOutputs.log"
        log_format = (
            "<green>{time:YYYY-MM-DD HH:mm:ss}</green> | "
            # "<cyan>{function}</cyan> - "
            "<level>{message}</level>"
        )
        # Remove default handler to avoid duplicated logs
        logger.remove()
        # Set logger for console (terminal) with colors
        logger.add(sys.stderr, format=log_format, colorize=True, level="DEBUG")
        # Set logger for file (without colors)
        logger.add(logfile_name, format=log_format, colorize=False, mode="a", level="DEBUG")

        # Set pkzs infos
        self.number_of_pkz_files_per_gridcell = 73
        self.first_pkz_id_experiment = 36

        # # Size estimations
        # self.ESTIMATED_SIZE_MB_CSV_DAILY_EXPERIMENT_PARQUET = 4.7
        # self.ESTIMATED_SIZE_MB_CSV_DAILY_EXPERIMENT_CSV = 9.3
        # self.ESTIMATED_SIZE_MB_CSV_DAILY_SPINUP_PARQUET = 45
        # self.ESTIMATED_SIZE_MB_CSV_DAILY_SPINUP_CSV = 94
        # self.ESTIMATED_SIZE_MB_CSV_DAILY_AREA_PARQUET = 139
        # self.ESTIMATED_SIZE_MB_CSV_DAILY_AREA_CSV = 516

        # self.ESTIMATED_SIZE_FOR_DAILY_CSV_IN_BYTES = 17887656
        # self.ESTIMATED_SIZE_FOR_AREA_CSV_IN_BYTES  = 637657983
        # self.ESTIMATED_TIME_TO_GENERATE_CSVS_FOR_ONE_GRIDCELL_IN_S = 2.3

        # Check valid CAETÊ output folder (must contain pls table, gridcell folders, etc)
        self._validate_caete_output_folder()

        # Create post processing folders
        self.post_processing_folder_path.mkdir(parents=True, exist_ok=True)

        # self._gridcells_results_folder = "gridcell_results"
        # self._state_start_filename = "CAETE_STATE_START.pkz"
        # self._state_end_filename = "CAETE_STATE_END.pkz"

        # Get all gridcells folder names
        self.gridcells_ids = [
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

        first_pkz = sorted((self.output_folder_path / self.gridcells_ids[0]).glob("*.pkz"))[0]
        p = pkz(pkz_filepath = first_pkz, read_npls = True)
        self.npls = p.npls
        self.pkzs_column_names = p.column_names
        self.available_daily_variables = p.column_names_daily


    # ==========================================================
    # Class startup checking
    # ==========================================================

    def _validate_caete_output_folder(self) -> bool:
        has_pls_attrs_csv = False
        has_gridcell_dir = False

        for entry in self.output_folder_path.iterdir():
            name = entry.name
            if entry.is_file():
                if name.startswith("pls_attrs-") and name.endswith(".csv"):
                    has_pls_attrs_csv = True
            elif entry.is_dir() and name.startswith("gridcell"):
                has_gridcell_dir = True

            if (
                has_pls_attrs_csv
                and has_gridcell_dir
            ):
                return True

        raise FileNotFoundError(
            f"Folder '{self.output_folder_path}' is not a valid"
            " CAETÊ output folder!"
        )

    def _validate_gridcell_folders(self):

        logger.info("Validating gridcell folders")

        # For each gridcell folders, check number of pkzs
        invalid_gridcell_folders = []
        for gridcell_id in tqdm(self.gridcells_ids, unit="gridcell"):

            gridcell_folderpath = self.output_folder_path / gridcell_id

            # Check if gridcell folder is a directory
            if not gridcell_folderpath.is_dir():
                raise SystemExit(f"Directory does not exist: {gridcell_folderpath}")

            # Check if folder contains N pkzs
            all_pkz_files = _list_all_pkz_files_from_gridcell(gridcell_folderpath)

            if len(all_pkz_files) != self.number_of_pkz_files_per_gridcell:
                invalid_gridcell_folders.append(gridcell_id)

        # if len(invalid_gridcell_folders) > 0:
        #     error_msg = f"Invalid gridcell folders: '{invalid_gridcell_folders}'! This folders contains less than {self.number_of_pkz_files_per_gridcell} pkz files"
        #     logger.error(error_msg)
        #     raise ValueError(error_msg)

        return True

    def _validate_pkzs_column_names(self):

        """Get column names from pkz files and check integrity."""

        logger.info("Validating pkz columns consistency...")

        # Get the complete list of all pkzs files to check column names
        # 3 pkzs from each gridcell will be checked later in parallel

        pkzs_filepaths_to_check = []
        for gridcell_id in self.gridcells_ids:
            gridcell_folderpath = self.output_folder_path / gridcell_id

            # Get all pkz files from gridcell
            all_pkzs_from_gridcell = _list_all_pkz_files_from_gridcell(gridcell_folderpath)

            # Select only 3 pkzs for this gfridcell to check later
            pkzs_filepaths_to_check.append(all_pkzs_from_gridcell[0])
            pkzs_filepaths_to_check.append(all_pkzs_from_gridcell[-1])
            pkzs_filepaths_to_check.append(random.choice(all_pkzs_from_gridcell[1:-1]))

        #
        # Read column names for all (len(self.gridcells_ids) * 3) pkz files
        #
        def _read_pkz_column_names(f):
            column_names = pkz(f).column_names
            return {f.name: np.asarray(column_names)}

        # Read all pkzs column names
        t0 = time.perf_counter()
        column_names_for_all_pkzs = _parallel_executor(
            x = pkzs_filepaths_to_check,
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
                error_msg = (
                    f"Column names in pkz file '{pkz_filename}' differ"
                    " from the first pkz file '{first_pkz_filename}'"
                )
                logger.error(error_msg)
                raise ValueError(error_msg)

        # elapsed = time.perf_counter() - t0
        # logger.success(f"pkz column names were checked for all gridcells in {elapsed:.4f} seconds")

    # ==========================================================
    # Class utils functions
    # ==========================================================

    def _build_path(self, gridcell_id, df_to_read: str, ext: str):
            filepath = None
            if df_to_read == "daily_experiment":
                filepath = self.post_processing_gridcells_folder_path / \
                    gridcell_id / \
                    f"daily_experiment.{ext}"
            elif df_to_read == "daily_spinup":
                filepath = self.post_processing_gridcells_folder_path / \
                    gridcell_id / \
                    f"daily_spinup.{ext}"
            elif df_to_read == "area_experiment":
                filepath = self.post_processing_gridcells_folder_path / \
                    gridcell_id / \
                    f"area_experiment.{ext}"

            return filepath

    def _validate_gridcells_ids(self, gridcells_ids: list):
        invalid_gridcells_ids = []
        for gridcell_id in gridcells_ids:
            if gridcell_id not in self.gridcells_ids:
                invalid_gridcells_ids.append(gridcell_id)

        if len(invalid_gridcells_ids) == 0:
            return True
        else:
            error_msg = f"Gridcells {invalid_gridcells_ids} are not valid! Please check 'gridcells' valid values!"
            logger.error(error_msg)
            raise ValueError(error_msg)

    def _validate_available_netcdf_variables(self, variables: list):
        invalid_variables = []
        for var_id in variables:
            if var_id not in self.available_daily_variables:
                invalid_variables.append(var_id)

        if len(invalid_variables) == 0:
            return True
        else:
            error_msg = f"Variables {invalid_variables} are not valid! Please check 'available_daily_variables' valid values!"
            logger.error(error_msg)
            raise ValueError(error_msg)

    # def _check_estimated_time_and_space_with_user(self,
    #                                               estimated_size_bytes: int,
    #                                               estimated_time_s: int):
    #     estimated_size_GB = estimated_size_bytes / (1024**3)
    #     estimated_time_min = estimated_time_s / 60

    #     estimated_time_string = ""
    #     if estimated_time_min < 1:
    #         estimated_time_string = f"{estimated_time_s:.2f} seconds"
    #     else:
    #         estimated_time_string = f"{estimated_time_min:.2f} min"

    #     # Check storage available space
    #     total, used, free = shutil.disk_usage(Path(self.output_folder_path).resolve())
    #     # total_gb     = total     / (1024 ** 3)
    #     # used_gb      = used      / (1024 ** 3)
    #     free_GB = free / (1024**3)

    #     # Check if estimated total size is greater than available disk space
    #     if (estimated_size_bytes > free):
    #         error_msg = f"Total estimated size for all CSV files ({estimated_size_GB:.2f}GB) are greater than the available disk space ({free_GB}GB)!"
    #         logger.error(error_msg)
    #         raise ValueError(error_msg)

    #     # Check if user wants to continue
    #     while True:
    #         i = input(f"Estimated size / time: {estimated_size_GB:.2f} GB / {estimated_time_string}. Continue? (y/n): ")
    #         if i == 'y':
    #             return True
    #         elif i == 'n':
    #             return False
    #         else:
    #             pass

    # ==========================================================
    # Creates or read parquet files (gridcell daily or area df)
    # ==========================================================

    def _get_df_parquet_or_generate_it_for_gridcell(self,
                                                    gridcell_id: str,
                                                    df_to_read: str,
                                                    silent: bool | None = False,
                                                    show_progress_bar: bool | None = True):

        # Check df_to_read parameter
        PARAMETER_OPTIONS = ["daily_experiment", "daily_spinup", "area_experiment"]
        if df_to_read not in PARAMETER_OPTIONS:
            error_msg = (
                f"Parameter 'df_to_read' must be {PARAMETER_OPTIONS}."
                " Value = '{df_to_read}'. "
            )
            logger.error(error_msg)
            raise ValueError(error_msg)

        # Checks if parquet was already generated
        parquet_filepath = self._build_path(
            gridcell_id = gridcell_id,
            df_to_read = df_to_read,
            ext = "parquet"
        )

        # if parquet already exists, read it and return df
        if parquet_filepath.exists():
            if not silent:
                logger.info(f"Parquet file {parquet_filepath.parent.name}/{parquet_filepath.name} already exists! Reading it...")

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
            parquet_filepath.parent.mkdir(parents=True, exist_ok=True)

            # Set pkz paths that will need to be read
            spinup_or_experiment = None
            if df_to_read == "daily_experiment":
                spinup_or_experiment = "experiment"
            elif df_to_read == "daily_spinup":
                spinup_or_experiment = "spinup"
            elif df_to_read == "area_experiment":
                spinup_or_experiment = "experiment"
            pkz_files_to_read = _list_experiment_or_spinup_pkz_files_from_gridcell(
                gridcell_folderpath = self.output_folder_path / gridcell_id,
                first_pkz_id__experiment = self.first_pkz_id_experiment,
                spinup_or_experiment = spinup_or_experiment
            )

            # Set function to read df
            func_to_read_df = None
            if df_to_read == "daily_experiment":
                func_to_read_df = lambda f: pkz(f).read_daily_df()
            elif df_to_read == "daily_spinup":
                func_to_read_df = lambda f: pkz(f).read_daily_df()
            elif df_to_read == "area_experiment":
                func_to_read_df = lambda f: pkz(f).read_area_df()

            # Generates a df for each pkz
            dfs = _parallel_executor(
                x = pkz_files_to_read,
                func = func_to_read_df,
                show_progress_bar = show_progress_bar,
                unit = "pkz"
            )

            # Concat all pkz dataframes
            df_all = pd.concat(dfs)
            
            
            # TODO ver se tem datas repetidas, aí apontar os valores da coluna de pkz_filename


            # Sort by "pkz_filepath" and "date
            df_all = df_all.reset_index()
            df_all = df_all.sort_values(["pkz_filename", "date"]).set_index("date")

            if not silent:
                elapsed = time.perf_counter() - t0
                logger.success(f"Parquet file {parquet_filepath.parent.name}/{parquet_filepath.name} was generated in {elapsed:.4f} seconds!")

            # Saves parquet file
            df_all.to_parquet(parquet_filepath, index=True)

            # Return df
            return df_all

    # ==========================================================
    # Create CSV files
    # ==========================================================

    def generate_csv_for_N_gridcells(self,
                                     csv_type: str,
                                     gridcells_ids: list[str] = None,
                                     debug_console: bool | None = False):

        """Write daily CSV (experiment or spinup) for 1 or N gridcells."""

        # In case gridcells_ids is None, get current self.gridcells_ids
        if gridcells_ids is None:
            gridcells_ids = self.gridcells_ids

        # Check csv_type parameter
        PARAMETER_OPTIONS = ["daily_experiment", "daily_spinup", "area_experiment"]
        if csv_type not in PARAMETER_OPTIONS:
            error_msg = f"Parameter 'csv_type' must be {PARAMETER_OPTIONS}. Value = '{csv_type}'. "
            logger.error(error_msg)
            raise ValueError(error_msg)

        # Validate gridcells ids
        self._validate_gridcells_ids(gridcells_ids)

        # Check already generated CSVs
        missing_gridcells_ids = []
        for gridcell_id in gridcells_ids:
            csv_filepath = self._build_path(
                gridcell_id = gridcell_id,
                df_to_read = csv_type,
                ext = "csv"
            )
            if csv_filepath.exists():
                logger.success(f"CSV {csv_filepath.parent.name}/{csv_filepath.name} already exists! Skipping...")
                continue
            else:
                missing_gridcells_ids.append(gridcell_id)

        if len(missing_gridcells_ids) == 0:
            logger.success(f"All requested {csv_type} CSVs were already generated!")
            return True

        # At this point, generates only CSVs for missing_gridcells_ids

        # TODO Estimate size and time!

        # # Estimated size and time for all gridcells
        # estimated_size_for_all_gridcells_in_bytes = (self.ESTIMATED_SIZE_FOR_DAILY_CSV_IN_BYTES + self.ESTIMATED_SIZE_FOR_AREA_CSV_IN_BYTES) * len(self.gridcells_ids)
        # estimated_time_for_all_gridcells_in_s = self.ESTIMATED_TIME_TO_GENERATE_CSVS_FOR_ONE_GRIDCELL_IN_S * len(self.gridcells_ids)

        # # Check if user wants to continue
        # if not self._check_estimated_time_and_space_with_user(estimated_size_for_all_gridcells_in_bytes, estimated_time_for_all_gridcells_in_s):
        #     return False


        logger.info(f"Generating {csv_type} CSV(s) for {len(missing_gridcells_ids)} gridcells...")

        for gridcell_id in missing_gridcells_ids:
            # Set csv filepath
            csv_filepath = self._build_path(
                gridcell_id = gridcell_id,
                df_to_read = csv_type,
                ext = "csv"
            )

            logger.info(f"Saving {csv_filepath.parent.name}/{csv_filepath.name} CSV...")

            t0 = time.perf_counter()

            # Read df (from generated parquet or from raw pkz files)
            df = self._get_df_parquet_or_generate_it_for_gridcell(
                gridcell_id = gridcell_id,
                df_to_read = csv_type
            )

            # Save CSV
            df.to_csv(csv_filepath, index=True, encoding="utf-8")
            logger.success(f"CSV {csv_filepath.parent.name}/{csv_filepath.name} was saved!")

            # Check if CSV was generated
            if not csv_filepath.exists():
                error_msg = f"CSV {csv_filepath.parent.name}/{csv_filepath.name} was not generated!"
                logger.error(error_msg)
                raise ValueError(error_msg)

            if debug_console:
                elapsed = time.perf_counter() - t0
                logger.success(f"Generated {csv_filepath.parent.name}/{csv_filepath.name} CSV in {elapsed:.4f} seconds")

    # ==========================================================
    # Methods to create netcdf files
    # ==========================================================

    def _gridcell_id_to_latlon(self, gridcell_id: str):
        # # Check valid gridcell id
        # gridcell_id

        # parse gridcell id into Y X
        m = re.fullmatch(r"gridcell(\d+)-(\d+)", gridcell_id)
        if not m:
            raise ValueError(f"Invalid gridcell name: {gridcell_id!r}")
        y, x = int(m.group(1)), int(m.group(2))

        # Convert (y, x) grid indices to (lat, lon) in WGS84."""
        RES = 0.5
        lon = -179.75 + x * RES
        lat = 89.75 - y * RES
        return lat, lon

        # TODO ? reverse_coord - Given Y and X indices in the array (360,720//0.5° lon-lat returns the corresponding geographic (WGS84) coordinates (decimal degrees)"""

    def generate_netcdf_for_N_variables(self, variables: list):
        """Build one NetCDF per variable with dims (time, gridcell).

        Parameters
        ----------
        variables : list
            Variables to extract (e.g. ['npp', 'photo', ...]).
        """

        # TODO set NO_DATA = [-9999.0, -9999.0]

        # Check if all variable names are valid
        self._validate_available_netcdf_variables(variables)

        # Creates netcdf folder if it does not exist
        self.post_processing_nc_files_folder_path.mkdir(parents=True, exist_ok=True)

        # Check if all required nc files were already generated
        missin_variables_to_generate = []
        for var_name in variables:
            var_nc_path = self.post_processing_nc_files_folder_path / f"{var_name}.nc"
            if var_nc_path.exists():
                logger.success(f"Netcdf '{var_nc_path.name}' already exists! Skipping...")
                continue
            else:
                missin_variables_to_generate.append(var_name)

        if len(missin_variables_to_generate) == 0:
            logger.success("All required netcdf files were already generated! Skipping...")
            return True

        # At this point, it is necessary to generate at least one nc file.
        # So it is necessary to generate daily experiment parquet files for all gridcells

        logger.info("Generating gridcells daily experiment .parquet files before build nc file(s)...")

        # Generates parquet files for all gridcells
        for gridcell_id in tqdm(self.gridcells_ids, desc="Generating daily experiment parquets", unit="gridcell"):
            self._get_df_parquet_or_generate_it_for_gridcell(
                gridcell_id = gridcell_id,
                df_to_read = "daily_experiment",
                silent = True,
                show_progress_bar = False
            )

        #
        # # Now, just read parquet pre-processed files!
        #

        logger.info(f"Generating netcdf for {len(missin_variables_to_generate)} variables...")

        # Generates nc for each var
        for var_name in missin_variables_to_generate:
            var_nc_filename = f"{var_name}.nc"
            var_nc_path = self.post_processing_nc_files_folder_path / var_nc_filename

            logger.info(f"Generating netcdf file {var_nc_filename}...")

            daily_df_per_gridcell = []
            lats_list, lons_list = [], []
            for gridcell_id in tqdm(self.gridcells_ids, desc=f"Building {var_nc_filename}", unit="gridcell"):

                # Load df from .parquet file or creates it
                df = self._get_df_parquet_or_generate_it_for_gridcell(
                    gridcell_id = gridcell_id,
                    df_to_read = "daily_experiment",
                    silent = True
                )

                #
                # Creates nc file
                #

                # Parse gridcell name
                lat, lon = CAETEUtils.gridcell_id_to_latlon(gridcell_id)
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

            # TODO traduzir

            # TODO mudar days since 1979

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
            logger.success(f"netcdf file {var_nc_filename} was saved!")




        # # Faz uma estimativa de tamanho e pede se sim
        # self._get_storage_available_space_in_bytes()

        # Pra cada variável:
        #     Verifica se esse nc já foi gerado, vê as variáveis dele e vê quais variáveis vai gerar agora. Se for diferente, sobreescreve..

        # Precisa dos csvs? Ou Lê diretamente dos pkzsz filtrando variáveis????




# -------------------
#       Main
# -------------------

def main() -> None:

    # # Hoje allom
    # 'cawood', 'cfroot', 'cleaf', 'evapm', 'ls', 'photo'

    # # Hoje no não allom
    # 'aleaf', 'amp', 'aresp', 'aroot', 'awood', 'awood', 'c', 'c4', 'cawood', 'cfroot', 'cleaf', 'csoil', 'cue', 'cwd', 'evapm', 'froot', 'g1', 'hresp', 'inorg', 'lai', 'leaf', 'litter', 'ls', 'nmin', 'npp', 'nupt', 'ocp', 'org', 'pdia', 'photo', 'pmin', 'pupt', 'rcm', 'resopfrac', 'root', 'runom', 'sla', 'sorbed', 'sto', 'tleaf', 'troot', 'twood', 'upt', 'vcmax', 'wood', 'wsoil', 'wue'

    # Pelo pkz hoje:
    # ['tsoil', 'litter_l', 'cwd', 'litter_fr', 'c_cost', 'wsoil', 'evapm', 'emaxm', 'runom', 'photo', 'npp', 'lai', 'rcm', 'hresp', 'inorg_n', 'inorg_p', 'sorbed_p', 'nmin', 'pmin', 'rm', 'rg', 'wue', 'cawood', 'cfroot', 'cleaf', 'ls']



    # Tem todos
    # cawood, cfroot cleaf evapm ls photo

    # Só tem no nutry_cycle e falta no pkz:
    # 'aleaf', 'amp', 'aresp', 'aroot', 'awood', 'c', 'c4', 'csoil', 'cue', 'froot', 'g1', 'inorg', 'leaf', 'litter', 'nupt', 'ocp', 'org', 'pdia', 'pupt', 'resopfrac', 'root', 'sla', 'sorbed', 'sto', 'tleaf', 'troot', 'twood', 'upt', 'vcmax', 'wood'

    # # Só tem no pkz e falta nos outros:
    # ['tsoil', 'litter_l', 'litter_fr', 'c_cost', 'emaxm', 'inorg_n', 'inorg_p', 'sorbed_p', 'rm', 'rg']

    # Dá pra por pkz do allom:
    # nupt, vp_ocp? vp_ocp_allom pupt specific_la uptake_strategy vcmax

    AVAILABLE_OUTPUT_VARIABLES = {
    # id      Description         unit      var     daily
        'rsds'         : ['short_wav_rad_down', 'W m-2', True],
        'wind'         : ['wind_velocity', 'm s-1', False],
        'ps'           : ['sur_pressure', 'Pa', False],
        'tas'          : ['sur_temperature_2m', 'celcius', False],
        'tsoil'        : ['soil_temperature', 'celcius', 'soil_temp', False],
        ####################
        'pr'           : ['precipitation', 'Kg m-2 month-1', False],
        'litter_l'     : ['Litter C flux - leaf', 'g m-2 day-1', 'll', False],
        ####################
        'cwd'          : ['Litter C flux - wood', 'g m-2 day-1', False],
        'litter_fr'    : ['Litter C flux fine root', 'g m-2 day-1', 'lr', False],
        ####################
        'litter_n'     : ['Litter Nitrogen Flux', 'g m-2 day-1', 'ln', False],
        ####################
        'litter_p'     : ['Litter phosphorus flux', 'g m-2 day-1', 'lp', False],
        ####################
        'sto_c'        : ['PLant Reserve Carbon', 'g m-2', False],
        'sto_n'        : ['Pant Reserve Nitrogen', 'g m-2', False],
        'sto_p'        : ['Plant Reserve Phosphorus', 'g m-2', False],
        'c_cost'       : ['Carbon costs of Nutrients Uptake', 'g m-2 day-1', 'cc', False],
        ####################
        'wsoil'        : ['soil_water_content-wsoil', 'kg m-2', 'mrso', False],
        ####################
        'evapm'        : ['evapotranspiration', 'kg m-2 day-1', 'et', False],
        ####################
        'emaxm'        : ['potent. evapotrasnpiration', 'kg m-2 day-1', 'etpot', False],
        ####################
        'runom'        : ['total_runoff', 'kg m-2 day-1', 'mrro', False],
        ####################
        'aresp'        : ['autothrophic respiration', 'kg m-2 year-1', 'ar', False],
        ####################
        'photo'        : ['gross primary productivity', 'kg m-2 year-1', 'gpp', False],
        'npp'          : ['net primary productivity', 'kg m-2 year-1', False],
        'lai'          : ['Leaf Area Index - LAI - BIG LEAF', 'm2 m-2', False],
        'rcm'          : ['stomatal resistence', 's m-1', False],
        'hresp'        : ['Soil heterotrophic respiration', 'g m-2 day-1', 'hr', False],
        ####################
        'nupt'         : ['Nitrogen uptake', 'g m-2 day-1', False],
        'pupt'         : ['Phosphorus uptake', 'g m-2 day-1', False],
        'csoil'        : ['Soil Organic Carbon', 'g m-2', False],
        'org_n'        : ['Soil Organic Nitrogen', 'g m-2', False],
        'org_p'        : ['Soil Organic Phosphorus', 'g m-2', False],
        'inorg_n'      : ['Soil Inorganic Nitrogen', 'g m-2', False],
        'inorg_p'      : ['Soil Inorganic Phosphorus', 'g m-2', False],
        'sorbed_p'     : ['Soil Sorbed Phosphorus', 'g m-2', False],
        'nmin'         : ['Soil Inorganic Nitrogen (solution)', 'g m-2', False],
        'pmin'         : ['Soil Inorganic Phosphorus (solution)', 'g m-2', False],
        'rm'           : ['maintenance respiration', 'kg m-2 year-1', False],
        'rg'           : ['growth respiration', 'kg m-2 year-1', False],
        'wue'          : ['water use efficiency', '1', False],
        'vcmax'        : ['maximum RuBisCo activity', 'mol m-2 s-1', False],
        'sla'          : ['specfic leaf area', 'm2 g-1', False],
        'cue'          : ['Carbon use efficiency', '1', False],
        'cawood'       : ['C in woody tissues', 'kg m-2', False],
        'cfroot'       : ['C in fine roots', 'kg m-2', False],
        'cleaf'        : ['C in leaves', 'kg m-2', False],
        'cmass'        : ['total Carbon -Biomass', 'kg m-2', False],
        'leaf_nolim'   : ['no lim. in leaf growth', 'Time fraction', False],
        'leaf_lim_n'   : ['N lim. growth L', 'Time fraction', False],
        'leaf_lim_p'   : ['P lim. growth L', 'Time fraction', False],
        'leaf_colim_n' : ['colim N L', 'Time fraction', False],
        'leaf_colim_p' : ['colim P L', 'Time fraction', False],
        'leaf_colim_np': ['colim NP L', 'Time fraction', False],
        'wood_nolim'   : ['no lim. in wood growth', 'Time fraction', False],
        'wood_lim_n'   : ['N lim. growth W', 'Time fraction', False],
        'wood_lim_p'   : ['P lim. growth W', 'Time fraction', False],
        'wood_colim_n' : ['colim N W', 'Time fraction', False],
        'wood_colim_p' : ['colim P W', 'Time fraction', False],
        'wood_colim_np': ['colim NP W', 'Time fraction', False],
        'root_nolim'   : ['no lim. in root growth', 'Time fraction', False],
        'root_lim_n'   : ['N lim. growth R', 'Time fraction', False],
        'root_lim_p'   : ['P lim. growth R', 'Time fraction', False],
        'root_colim_n' : ['colim N R', 'Time fraction', False],
        'root_colim_p' : ['colim P R', 'Time fraction', False],
        'root_colim_np': ['colim NP R', 'Time fraction', False],
        'upt_stratN0'  : ['passive N uptake', 'Time fraction', False],
        'upt_stratN1'  : ['active N uptake via AM ROOT surface - nma', 'Time fraction', False],
        'upt_stratN2'  : ['active N uptake via ECM ROOT surface - nme', 'Time fraction', False],
        'upt_stratN3'  : ['active N uptake via AM surface - am', 'Time fraction', False],
        'upt_stratN4'  : ['active N uptake via ECM surface - em', 'Time fraction', False],
        'upt_stratN6'  : ['N uptake via ECM NITROGENASE activity - em0', 'Time fraction', False],
        'upt_stratP0'  : ['passive P uptake', 'Time fraction', False],
        'upt_stratP1'  : ['active P uptake via AM ROOT surface - nma', 'Time fraction', False],
        'upt_stratP2'  : ['active P uptake via ECM ROOT surface - nme', 'Time fraction', False],
        'upt_stratP3'  : ['active P uptake via AM surface - am', 'Time fraction', False],
        'upt_stratP4'  : ['active P uptake via ECMM surface - em', 'Time fraction', False],
        'upt_stratP5'  : ['P uptake via ROOT AM Ptase activity - ram-ap', 'Time fraction', False],
        'upt_stratP6'  : ['P uptake via ROOT ECM Ptase activity - rem-ap', 'Time fraction', False],
        'upt_stratP7'  : ['P uptake via AM Ptase activity - amap', 'Time fraction', False],
        'upt_stratP8': ['P uptake via exudates activity - em0x', 'Time fraction', False],
        'g1': ['G1 param - Stomatal Resistence model', 'hPA', False],
        'resopfrac': ['Leaf resorpton fraction N & P', '%', False],
        'tleaf': ['leaf C residence time', 'years', False],
        'twood': ['wood C residence time', 'years', False],
        'troot': ['fine root C residence time', 'years', False],
        'aleaf': ['allocation coefficients for leaf', '1', False],
        'awood': ['allocation coefficients for wood', '1', False],
        'aroot': ['allocation coefficients for root', '1', False],
        'c4': ['c4 photosynthesis pathway', '1', False],
        'leaf_n2c': ['leaf N:C', 'g g-1', False],
        'awood_n2c': ['wood tissues N:C', 'g g-1', False],
        'froot_n2c': ['fine root N:C', 'g g-1', False],
        'leaf_p2c': ['leaf P:C', 'g g-1', False],
        'awood_p2c': ['wood tissues P:C', 'g g-1', False],
        'froot_p2c': ['fine root P:C', 'g g-1', False],
        'amp': ['Percentage of fine root colonized by AM', '%', False],
        'pdia': ['NPP alocated to N fixers', 'fraction_of_npp', False],
        'ls': ['Living Plant Life Strategies', '1']
    }


    # TODO filtrar AVAILABLE_OUTPUT_VARIABLES


    # Initialize CAETE Outputs
    o = CAETEOutputs()

    # ---------------------------------
    # From now on, logger is available!
    # ---------------------------------

    # User select desired operation
    op = questionary.select(
        "Select operation",
        choices=[
            "Generate CSV daily for experiment results",
            "Generate CSV daily for spinup results",
            "Generate CSV area for experiment results",
            "Generate netcdf files for some variables"
        ]
    ).ask()


    # available_vars = [
    #     # f"{k:<12} | {v[0]} ({v[1]})"
    #     k
    #     for k, v in AVAILABLE_OUTPUT_VARIABLES.items()
    #     if k in o.available_daily_variables
    # ]
    # print(available_vars)


    selected_variables = None
    selected_gridcells_ids = None

    # When generating netcdfs, ask user for variable names to process
    if op == "Generate netcdf files for some variables":
        # User select netcdf variables to be generated
        selected_variables = inquirer.fuzzy(
            message="Type to filter | TAB to toggle select | Ctrl+A to select all.",
            choices=[
                Choice(value=k, name=f"{k:<12} | {v[0]} ({v[1]})")
                for k, v in AVAILABLE_OUTPUT_VARIABLES.items()
                if k in o.available_daily_variables
            ],
            multiselect=True,
            validate=lambda result: len(result) > 0,
            invalid_message="Select at least one variable."
        ).execute()

        if not selected_variables:
            raise SystemExit("You need to specify at least 1 variable to process")

    # When generating CSVs, ask user for gridcells ids to process
    else:
        # In case there are more gridcells than N, just ask to select all of them
        if len(o.gridcells_ids) > 8:
            select_all_gridcells = questionary.confirm(
                f"There are {len(o.gridcells_ids)} gridcells (too many to list). Select all?",
                default=True
            ).ask()

            if select_all_gridcells:
                selected_gridcells_ids = list(o.gridcells_ids)
            else:
                raise SystemExit("You need to specify at least 1 gridcell to process")
        else:
            def build_choice_gridcell(gridcell_id: str) -> questionary.Choice:
                GRIDCELLs_ALIAS: dict[str, str] = {
                    "gridcell186-239": "central",
                    "gridcell183-257": "east",
                    "gridcell188-213": "nort_west",
                    "gridcell199-248": "south"
                }
                alias = GRIDCELLs_ALIAS.get(gridcell_id.strip().lower())
                title = f"{gridcell_id} ({alias})" if alias else gridcell_id
                return questionary.Choice(title=title, value=gridcell_id)

            selected_gridcells_ids = questionary.checkbox(
                "Select gridcells:",
                choices=[build_choice_gridcell(g) for g in o.gridcells_ids],
                validate=lambda selecionados: True if len(selecionados) > 0 else "Select at least 1 gridcell to process."
            ).ask()

            if not selected_gridcells_ids:
                raise SystemExit("You need to specify at least 1 gridcell to process")

    logger.info("---------------------------------------------------")
    logger.info(f"Operation: {op}")
    if selected_gridcells_ids is not None:
        if len(selected_gridcells_ids) <= 10:
            logger.info(f"Gridcells: {selected_gridcells_ids}")
        else:
            logger.info(f"Gridcells: {len(selected_gridcells_ids)} selected (too many to list)")
    if selected_variables is not None:
        logger.info(f"Netcdf Variables: {selected_variables}")
    logger.info("---------------------------------------------------\n")

    if op == "Generate CSV daily for experiment results":
        o.generate_csv_for_N_gridcells(
            gridcells_ids = selected_gridcells_ids,
            csv_type = "daily_experiment"
        )
    elif op == "Generate CSV daily for spinup results":
        o.generate_csv_for_N_gridcells(
            gridcells_ids = selected_gridcells_ids,
            csv_type = "daily_spinup"
        )
    elif op == "Generate CSV area for experiment results":
        o.generate_csv_for_N_gridcells(
            gridcells_ids = selected_gridcells_ids,
            csv_type = "area_experiment"
        )
    elif op == "Generate netcdf files for some variables":
        o.generate_netcdf_for_N_variables(variables = selected_variables)



if __name__ == "__main__":
    main()

    # from output_class import CAETEOutputs
    # o = CAETEOutputs("/home/luanabeckerdaluz/git/CAETE/outputs/run_for_caete_ws")
    # # o = CAETEOutputs("/home/amazonfaceme/luanaluz/git/CAETE-bacia/outputs/HISTORICAL-RUN-OLD-500")
    # print(o.npls)
    # print(o.pkzs_column_names)
    # print(o.pkzs_column_names_daily)
    # print(o.gridcells_ids)
    # print(o.output_folder_path)
    # print(o.post_processing_folder_path)
    # print(o.post_processing_nc_files_folder_path)
    # o.generate_csv_for_N_gridcells(
    #     # gridcells_ids = o.gridcells_ids,
    #     # gridcells_ids = ["gridcell176-218", "gridcell176-219"],
    #     gridcells_ids = ["gridcell176-218"],
    #     # csv_type = "daily_experiment"
    #     # csv_type = "daily_spinup"
    #     csv_type = "area_experiment"
    # )
    # o.generate_netcdf_for_N_variables(
    #     variables = ['npp', 'photo', 'emaxm']
    # )

    # p = pkz("/home/luanabeckerdaluz/git/CAETE/outputs/run_for_caete_ws/gridcell177-218/spin36.pkz")
    # print(p.column_names)
    # print(p.column_names_daily)
    # print(p.n_days)
    # df = p.read_daily_df(column_names_to_read = ["sorbed_p", "npp", "cfroot"])
    # print(df.head())
    # print(df.tail())
    # df = p.read_area_df()
    # print(df.head())
    # print(df.tail())
