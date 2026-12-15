#
# Setup log
#

from loguru import logger
import sys
import os
from pathlib import Path

LOG_FORMAT = "<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{message}</level>"
# "<cyan>{function}</cyan> - "
_CONFIGURED_LOG_FILES: set[tuple[int, str]] = set()

# Remove default handler to avoid duplicated logs
logger.remove()

# Set logger for console (terminal) with colors
logger.add(sys.stderr, format=LOG_FORMAT, colorize=True, level="DEBUG")

def setup_worker_file_logger(log_file_path: Path) -> None:
    if not log_file_path:
        return

    log_path = Path(log_file_path)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    resolved = str(log_path.resolve())
    key = (os.getpid(), resolved)

    if key in _CONFIGURED_LOG_FILES:
        return

    logger.add(
        resolved,
        format=LOG_FORMAT,
        colorize=False,
        encoding="utf-8",
        mode="a",
        level="DEBUG",
        enqueue=True
    )
    _CONFIGURED_LOG_FILES.add(key)




import copy
import re
from functools import partial
import math
import multiprocessing as mp
import _pickle as pkl
from random import shuffle
import shutil
import time
import bz2
import cftime
import joblib
import numpy as np
import questionary
from tqdm import tqdm
from caete_module import global_par as gp
from caete import grd, npls, rbrk
from caete_utils import read_pls_table
import plsgen as pls


#
# Setup project root
#
project_root = Path(__file__).resolve().parents[1]


class CAETERun:
    def __init__(self, existing_output_folder: str = None):
        # Number of PLS
        self.npls = gp.npls

        # Print Header
        green = "\033[92m"
        bold = "\033[1m"
        reset = "\033[0m"
        print(f"\n{green}╭────────────────────────────╮")
        print(f"│{reset}  {bold}     🌿 CAETÊ Model{reset}       {green}│")
        print(f"╰────────────────────────────╯{reset}\n")
        print(f"Number of compiled PLSs (Plant Life Strategies): {self.npls}")

        # Set log file path
        self.log_file_path: Path = None
        self.log_filename: str = "caete.log"

        # Always after running spinup or experiment, save last state
        self.last_state_pkz_filename = "last_state.pkz"

        # Set output folder
        self.run_outputs_path: Path = None

        # Initialize run_name
        self.run_name: str = None

        # Ask CAETÊ version
        self.version: str = None
        self.allom: bool = None
        self.allom_nutri: bool = None
        self._ask_caete_version()

        # Init inputs variables
        self.input_tsoil = None
        self.input_ssoil = None
        self.input_hsoil = None
        self.input_stime = None
        self.input_co2_data = None
        self.input_co2_filepath: Path = None
        self.input_pbz2_files_folder_path: Path = None
        self.input_clim_metadata_filepath: Path = None
        self.input_is_sombrero: bool = False
        self.input_climatology: str = None
        self.input_default_climatology: str = "HISTORICAL-RUN"

        # PLS variables
        self.pls_table = None
        self.pls_table_path: Path = None
        self.pls_table_traits = None

        # Set date format
        self.caete_date_format = '%Y%m%d'

        # Init gridcells objects variable
        self.gridcell_objs: list[grd] = None

        # If user set an existing run output folder, check if it is valid
        if existing_output_folder is not None:
            try:
                new_run_outputs_path = Path(existing_output_folder.strip()).expanduser().resolve()
            except (OSError, RuntimeError, TypeError) as exc:
                error_msg = f"Invalid output folder path '{existing_output_folder}': {exc}"
                logger.error(error_msg)
                raise ValueError(error_msg) from exc

            if not new_run_outputs_path.exists():
                error_msg = f"Output folder does not exist: {new_run_outputs_path}"
                logger.error(error_msg)
                raise FileNotFoundError(error_msg)

            if not new_run_outputs_path.is_dir():
                error_msg = f"Output path is not a directory: {new_run_outputs_path}"
                logger.error(error_msg)
                raise NotADirectoryError(error_msg)

            # At this point, new_run_outputs_path is valid. So this folder must
            # ... cointain a pls table and a last state pkz file. Try to read...

            pls_table_path_folder_list = sorted(new_run_outputs_path.glob("pls_attrs*.csv"))
            last_state_path_folder_list = sorted(new_run_outputs_path.glob(self.last_state_pkz_filename))
            if len(pls_table_path_folder_list) == 0 or len(last_state_path_folder_list) == 0:
                error_msg = f"Loaded output folder '{new_run_outputs_path}' must contain a pls table CSV file and a {self.last_state_pkz_filename} file!"
                logger.error(error_msg)
                raise FileNotFoundError(error_msg)

            pls_table_path = pls_table_path_folder_list[0]
            last_state_path = last_state_path_folder_list[0]
            if not pls_table_path.exists() and not last_state_path.exists():
                error_msg = f"Loaded output folder '{new_run_outputs_path}' must contain a pls table CSV file and a {self.last_state_pkz_filename} file!"
                logger.error(error_msg)
                raise FileNotFoundError(error_msg)

            # At this point, loaded output folder is valid, because it contains
            # ... PLS table CSV file and the last state file. So, load these files.

            self.run_outputs_path = new_run_outputs_path

            # Read run name from output folder
            self.run_name = self.run_outputs_path.name

            # Setup lof file to the log inside this loaded folder
            self.log_file_path = self.run_outputs_path / self.log_filename
            setup_worker_file_logger(self.log_file_path)

            # Load existing pls table
            self.pls_table_path = pls_table_path
            self.pls_table = self._load_existing_pls_table(self.pls_table_path)
            self.pls_table_traits = self.pls_table.shape[0]
            self.npls = self.pls_table.shape[1]

            # Load gridcells last state
            self.load_gridcells_state(self.last_state_pkz_filename)

            # Load stime
            self.input_stime = self.gridcell_objs[0].stime

        # Otherwise, let's create a new run output folder.
        # So, ask user for run_name, region/gridcells and input data (from
        # ... local or Sombrero) and create PLS table.

        # To init gridcells objects in self._start_gridcells_objects(),
        # ... we need to know the gridcells objects (self._ask_gridcells()),
        # ... we need stime, co2 data and the path to daily climate inputs
        # ... (self._ask_input_data()), we need to load soil inputs
        # ... (self._load_soil_inputs()) and we need to create a new PLS
        # ... table (self._create_pls_table())
        else:
            # User sets a run name (name of output folder)
            self._ask_run_name()

            # Create gridcell objects (e.g. Run CAETE for a gridcell or biome)
            self._ask_gridcells()

            # Load stime, co2 data and daily climate inputs
            self._ask_input_data()

            # Load soil inputs
            self._load_soil_inputs()

            # Create run output folder
            self.run_outputs_path.mkdir(parents=True, exist_ok=True)

            # Setup log file
            self.log_file_path = self.run_outputs_path / self.log_filename
            setup_worker_file_logger(self.log_file_path)

            # Create PLS table
            self._create_pls_table()

            # Finally, init gridcell objects
            self._start_gridcells_objects()

        # Print parameters
        logger.debug("")
        logger.debug(f"Initializing CAETÊ folder {self.run_outputs_path}")
        logger.debug(f"  Run name: '{self.run_name}'")
        logger.debug(f"  Output folder path: '{self.run_outputs_path}'")
        logger.debug(f"  Number of PLSs: {self.npls}")
        logger.debug(f"  PLS table traits: {self.pls_table_traits}")
        logger.debug(f"  Climate inputs folder path: '{self.input_pbz2_files_folder_path}'")
        logger.debug(f"  CAETÊ version: '{self.version}'")
        if len(self.gridcell_objs) > 10:
            logger.debug(f"  Gridcells: {len(self.gridcell_objs)} (too many to list)")
        else:
            logger.debug(f"  Gridcells: {[x.xyname for x in self.gridcell_objs]}")
        logger.debug("")

    # -------------------
    #  Helpers functions
    # -------------------

    def _ask_run_name(self):

        self.run_name = questionary.text("Enter run name:").ask()
        if not self.run_name:
            error_msg = "Run name is empty!"
            logger.error(error_msg)
            raise SystemExit(error_msg)

        # Build run outputs folder path
        self.run_outputs_path = project_root / "outputs" / self.run_name

        # Check if it already exists
        if self.run_outputs_path.exists():
            error_msg = f"Folder '{self.run_outputs_path}' already exists. Please delete it or set a new run name!"
            logger.error(error_msg)
            raise SystemExit(error_msg)

    def _ask_caete_version(self) -> str:
        caete_versions = {
            "allom + nutry_cycle": "Allometry and nutrient cycle",
            "allom": "Allometry without nutrient cycle",
            "nutry cycle": "Fix proportion to allocation and considering nutrient cycle"
        }

        self.version = questionary.select(
            "Select CAETÊ version:",
            choices=[
                questionary.Choice(
                    title=f"{version_key:<20} | {description}",
                    value=version_key,
                )
                for version_key, description in caete_versions.items()
            ]
        ).ask()

        if not self.version:
            error_msg = "Execution aborted by user"
            logger.error(error_msg)
            raise SystemExit(error_msg)

        # Set allom and allom_nutri based on version
        if self.version == "allom":
            self.allom = True
            self.allom_nutri = False
        elif self.version == "nutry cycle":
            self.allom = False
            self.allom_nutri = False
        elif self.version == "allom + nutry_cycle":
            self.allom = True
            self.allom_nutri = True

    def _format_duration(self, seconds: float) -> str:
        if seconds >= 3600:
            return f"{seconds / 3600:.2f} hours"
        if seconds >= 60:
            return f"{seconds / 60:.2f} minutes"
        return f"{seconds:.4f} seconds"

    def _ask_gridcells(self):
        pre_defined_regions = [
            "Amazon Biome region",
            "Pan-amazon region",
            "gridcell186-239 - central",
            "gridcell183-257 - east",
            "gridcell188-213 - nort west",
            "gridcell199-248 - south"
        ]

        selected_regions = questionary.checkbox(
            "Select region:",
            choices=[g for g in pre_defined_regions],
            validate=lambda selecionados: True if len(selecionados) > 0 else "Select at least 1 region to process."
        ).ask()

        if not selected_regions:
            error_msg = "You need to specify at least 1 region to run CAETÊ."
            logger.error(error_msg)
            raise SystemExit(error_msg)

        gridcells = []
        for region in selected_regions:
            match region:
                case "Amazon Biome region" | "Pan-amazon region":
                    mask_path = None
                    if region == "Amazon Biome region":
                        mask_path = project_root / "input" / "mask" / "mask_BIOMA.npy"
                    elif region == "Pan-amazon region":
                        mask_path = project_root / "input" / "mask" / "mask_raisg-360-720.npy"

                    mask_npy = np.load(mask_path)
                    for Y in range(360):
                        for X in range(720):
                            if not mask_npy[Y, X]:
                                gridcells.append(grd(X, Y, self.run_name))
                    break

                case "gridcell186-239 - central":
                    gridcells.append(grd(239, 186, self.run_name))

                case "gridcell183-257 - east":
                    gridcells.append(grd(257, 183, self.run_name))

                case "gridcell188-213 - nort west":
                    gridcells.append(grd(213, 188, self.run_name))

                case "gridcell199-248 - south":
                        gridcells.append(grd(248, 199, self.run_name))

                case _:
                    error_msg = "Internal Error: Invalid region option. Please contact support."
                    logger.error(error_msg)
                    raise KeyError(error_msg)

        self.gridcell_objs = gridcells

    def _ask_estimated_time(self):

        number_of_gridcells = len(self.gridcell_objs)

        #
        # Estimated time
        #

        estimated_time_mins_1_gridcell = 50

        # Calculate estimated time
        estimated_total_time_mins = math.ceil(number_of_gridcells / os.cpu_count()) * estimated_time_mins_1_gridcell

        #
        # Estimated size
        #

        estimated_size_pkzs_1grd_mb = (0.735 * npls + 95)
        estimated_size_all_gridcells_mb = estimated_size_pkzs_1grd_mb * number_of_gridcells
        estimated_size_all_gridcells_gb = estimated_size_all_gridcells_mb / 1024

        estimated_size_str = f"{estimated_size_all_gridcells_mb:.2f} MB"
        if estimated_size_all_gridcells_mb > 1024:
            estimated_size_str = f"{estimated_size_all_gridcells_gb:.2f} GB"


        # Check if current disk is free to run
        current_folder_path = Path(__file__).resolve().parent
        total, used, free = shutil.disk_usage(current_folder_path)
        # total_gb     = total     / (1024 ** 3)
        # used_gb      = used      / (1024 ** 3)
        free_GB = free / (1024**3)

        # Check if estimated total size is greater than available disk space
        if estimated_size_all_gridcells_gb >= free_GB:
            error_msg = (
                f"Total estimated size for running CAETÊ is {estimated_size_all_gridcells_gb:.2f}"
                f" GB, but only {free_GB:.2f} GB is available!"
            )
            logger.error(error_msg)
            raise SystemExit(error_msg)

        # At this point, estimated size is less than disk available space (Ok!)

        confirm = questionary.confirm(
            f"Approximate total time and size: {self._format_duration(estimated_total_time_mins * 60)} / {estimated_size_str}. Continue?",
            default=True
        ).ask()

        if not confirm:
            error_msg = "Execution aborted by user."
            logger.error(error_msg)
            raise SystemExit(error_msg)

    # -------------------
    #  Input data
    # -------------------

    def _load_soil_inputs(self):

        """Function to load soil inputs"""

        # Read soil and hydraulics inputs
        tsoil = tuple(
            np.load(project_root / "input" / "soil" / f"{n}.npy")
            for n in ("ws", "fc", "wp")
        )
        ssoil = tuple(
            np.load(project_root / "input" / "soil" / f"{n}.npy")
            for n in ("sws", "sfc", "swp")
        )
        hsoil = tuple(
            np.load(project_root / "input" / "hydra" / f"{n}.npy")
            for n in ("theta_sat", "psi_sat", "soil_text")
        )

        # Set self input variables:
        self.input_tsoil = tsoil
        self.input_ssoil = ssoil
        self.input_hsoil = hsoil

    def _ask_input_data(self):

        """Function to load climatology input data, stime and co2 data"""

        #
        # Check if user are running on Sombrero. Then set important input
        # ...variables.
        #

        hostname = os.uname().nodename.split(".")[0]

        # Start chosen climatology with "HISTORICAL-RUN"
        chosen_climatology = self.input_default_climatology
        is_sombrero = False

        if hostname == "sombrero":
            is_sombrero = True

            sombrero_input_data_path = Path("/home/amazonfaceme/shared_data/").resolve()
            logger.debug(f"You are running CAETÊ on Sombrero! Using climatology input data from '{sombrero_input_data_path}' folder!")

            # Check if sombrero input data exists
            if not sombrero_input_data_path.exists():
                error_msg = f"Sombrero input folder '{sombrero_input_data_path}' not found!"
                logger.error(error_msg)
                raise FileNotFoundError(error_msg)

            # User choose climatology
            sombrero_climatologies = [
                "HISTORICAL-RUN",
                "GFDL-ESM2M",
                "HadGEM2-ES",
                "IPSL-CM5A-LR",
                "MIROC5"
            ]

            assert sombrero_climatologies[0] == self.input_default_climatology

            # Check if sombrero_climatologies folders exists
            for climatology_folder in sombrero_climatologies:
                climatology_path = sombrero_input_data_path / climatology_folder
                if not climatology_path.exists():
                    error_msg = f"Sombrero climatology folder '{climatology_path}' is not available! Please contact support."
                    logger.error(error_msg)
                    raise FileNotFoundError(error_msg)
            # Ask climatology
            climatology = questionary.select(
                "Sombrero contains different climatologies! Please choose one:",
                choices=[c for c in sombrero_climatologies]
            ).ask()
            if not climatology:
                error_msg = "Execution aborted by user."
                logger.error(error_msg)
                raise SystemExit(error_msg)

            # Now we can access climatology data
            climatology_input_path = sombrero_input_data_path / climatology

            # Set chosen climatology
            chosen_climatology = climatology

            # Set variables based on climatology
            if climatology == "HISTORICAL-RUN":

                assert chosen_climatology == self.input_default_climatology

                co2_filepath = sombrero_input_data_path / "co2" / "historical_CO2_annual_1765_2018.txt"
                pbz2_inputs_folder_path = climatology_input_path
                clim_metadata_filepath = pbz2_inputs_folder_path / "ISIMIP_HISTORICAL_METADATA.pbz2"
            else:
                co2_filepath = climatology_input_path / f"co2-{climatology}-historical.txt"
                pbz2_inputs_folder_path = climatology_input_path / "historical"
                clim_metadata_filepath = pbz2_inputs_folder_path / f"{climatology}-historical_METADATA.pbz2"
        else:
            local_inputs_path = project_root / "input"
            logger.debug(f"Using local climatology input data from '{local_inputs_path}' folder!")

            assert chosen_climatology == self.input_default_climatology

            co2_filepath = local_inputs_path / "co2" / "historical_CO2_annual_1765_2018.txt"
            pbz2_inputs_folder_path = local_inputs_path / chosen_climatology
            clim_metadata_filepath = pbz2_inputs_folder_path / "ISIMIP_HISTORICAL_METADATA.pbz2"

        # Test if input files / folders exists
        if not pbz2_inputs_folder_path.exists():
            error_msg = f"Input folder not found: {pbz2_inputs_folder_path}"
            logger.error(error_msg)
            raise FileNotFoundError(error_msg)
        if not clim_metadata_filepath.exists():
            error_msg = f"Metadata file not found: {clim_metadata_filepath}"
            logger.error(error_msg)
            raise FileNotFoundError(error_msg)
        if not co2_filepath.exists():
            error_msg = f"CO2 file not found: {co2_filepath}"
            logger.error(error_msg)
            raise FileNotFoundError(error_msg)

        # Load stime
        with bz2.BZ2File(clim_metadata_filepath, mode="r") as fh:
            clim_metadata = pkl.load(fh)
        stime = copy.deepcopy(clim_metadata[0])
        del clim_metadata

        # Read co2 data
        with open(co2_filepath) as fh:
            co2_data = fh.readlines()

        # Set self input variables:
        self.input_stime = stime
        self.input_co2_data = co2_data
        self.input_co2_filepath = co2_filepath
        self.input_pbz2_files_folder_path = pbz2_inputs_folder_path
        self.input_clim_metadata_filepath = clim_metadata_filepath
        self.input_climatology = chosen_climatology
        self.input_is_sombrero = is_sombrero

    def _check_climatology_inputs(self,
                                  start_date_str: str = None,
                                  end_date_str: str = None,
                                  check_dates: bool = True):

        if check_dates is True and (start_date_str is None or end_date_str is None):
            error_msg = "INTERNAL ERROR: When 'check_dates' is True, you must set 'start_date_str' and 'end_date_str' parameters!"
            logger.error(error_msg)
            raise ValueError(error_msg)

        logger.info("Checking if pbz2 input data is available for all gridcells...")

        # Check if pbz2 files are available for current self.gridcells

        # Check missing pbz2 input data
        missing_pbz2_gridcells_ids = []
        for grid in self.gridcell_objs:
            if not grid.input_fpath.exists():
                missing_pbz2_gridcells_ids.append(grid.xyname)

        if len(missing_pbz2_gridcells_ids) > 0:
            error_msg = "Input file 'input_data_...pbz2' is missing for "
            if len(missing_pbz2_gridcells_ids) > 5:
                error_msg = error_msg + f"{len(missing_pbz2_gridcells_ids)} gridcells!"
            else:
                error_msg = error_msg + f"gridcells {missing_pbz2_gridcells_ids}"
            logger.error(error_msg)
            raise ValueError(error_msg)


        # Only check if start and end dates are available on input data if check_dates == True
        if check_dates:

            #
            # Validate and convert parameters dates strings to cftime dates
            #

            # Try to convert start date
            try:
                start_date_str_cftime = cftime.datetime.strptime(start_date_str, self.caete_date_format, calendar="standard")
            except (ValueError, TypeError) as exc:
                error_msg = f"Invalid start date '{start_date_str}'. Expected format is 'YYYY-MM-DD'."
                logger.error(error_msg)
                raise ValueError(error_msg) from exc

            # Try to convert end date
            try:
                end_date_str_cftime = cftime.datetime.strptime(end_date_str, self.caete_date_format, calendar="standard")
            except (ValueError, TypeError) as exc:
                error_msg = f"Invalid end date '{end_date_str}'. Expected format is 'YYYY-MM-DD'."
                logger.error(error_msg)
                raise ValueError(error_msg) from exc

            #
            # Validate and convert climate stime int dates to cftime dates
            #

            # Climate dates integers from stime
            clim_first_date_int = self.input_stime['time_index'][0]
            clim_last_date_int = self.input_stime['time_index'][-1]

            # Convert climate dates to cftime objects
            clim_start_date_cftime = cftime.num2date(clim_first_date_int, self.input_stime['units'], self.input_stime['calendar'])
            clim_end_date_cftime = cftime.num2date(clim_last_date_int, self.input_stime['units'], self.input_stime['calendar'])

            # Convert climate dates to strings
            clim_first_date_str = clim_start_date_cftime.strftime(self.caete_date_format)
            clim_last_date_str = clim_end_date_cftime.strftime(self.caete_date_format)

            error_messages = []

            #
            # Compare parameters dates and available input climate dates
            #

            # Check if start date that user set is earlier than climate first available date
            if start_date_str_cftime < clim_start_date_cftime:
                error_msg = f"Run start date ({start_date_str}) is earlier than climate first available date ({clim_first_date_str})."
                error_messages.append(error_msg)

            # Check if end date that user set is later than last climate last available date
            if end_date_str_cftime > clim_end_date_cftime:
                error_msg = f"Run end date ({end_date_str}) is later than climate last available date ({clim_last_date_str})."
                error_messages.append(error_msg)

            if len(error_messages) > 0:
                logger.error(error_messages)
                raise ValueError(error_messages)

        # At this point, run date range (for spinups or run experiment) are valid

        logger.success("All pbz2 input data files are available for all gridcells!")

    # -----------
    #  PLS Table
    # -----------

    @staticmethod
    def _load_existing_pls_table(pls_table_path: Path):

        if not pls_table_path.is_file():
            error_msg = f"File '{pls_table_path}' does not exist."
            logger.error(error_msg)
            raise FileNotFoundError(error_msg)

        if pls_table_path.suffix.lower() != ".csv":
            error_msg = (
                f"File '{pls_table_path}' must be a .csv file, "
                f"got '{pls_table_path.suffix or 'no extension'}'."
            )
            logger.error(error_msg)
            raise ValueError(error_msg)

        # Read PLS table
        pls_table = read_pls_table(pls_table_path)
        logger.success(f"PLS table was successfully read from file '{pls_table_path}'")

        return pls_table

    def _create_pls_table(self):
        logger.info(f"Creating a new PLS table on folder {self.run_outputs_path}'...")
        t0 = time.perf_counter()

        pls_table = pls.table_gen(self.npls, self.run_outputs_path)
        pls_table_path = sorted(self.run_outputs_path.glob("pls_attrs*.csv"))[0]

        elapsed_time = time.perf_counter() - t0
        logger.success(f"PLS table was created in '{pls_table_path}' after {self._format_duration(elapsed_time)}")

        self.pls_table = pls_table
        self.pls_table_path = pls_table_path
        self.pls_table_traits = self.pls_table.shape[0]
        self.npls = self.pls_table.shape[1]

    # --------------------------------
    # Functions to load and save state
    # (gridcells objects)
    # --------------------------------

    def save_gridcells_state(self, state_basename: str):
        # Parameter 'state_basename' must be a string
        if not isinstance(state_basename, str):
            error_msg = f"Invalid state basename (expected str): {state_basename!r}"
            logger.error(error_msg)
            raise ValueError(error_msg)

        # Check if 'state_basename' is a valid filename (with or without .pkz)
        stem = state_basename[:-4] if state_basename.endswith(".pkz") else state_basename
        if not re.fullmatch(r"[A-Za-z0-9_-]+", stem):
            error_msg = f"Invalid state name: {state_basename!r}"
            logger.error(error_msg)
            raise ValueError(error_msg)

        # Builds state pkz path
        state_pkz_path = self.run_outputs_path / f"{stem}.pkz"

        # Checks if state pkz filepath exists
        if state_pkz_path.exists() and state_pkz_path.name != self.last_state_pkz_filename:
            error_msg = f"State file {state_pkz_path!r} already exist! Please remove it or set a new state filename."
            logger.error(error_msg)
            raise FileExistsError(error_msg)

        # Save gridcells state
        logger.info(f"Saving gridcells objects state in file: {state_pkz_path}...")
        joblib.dump(self.gridcell_objs, state_pkz_path, compress=('zlib', 1), protocol=4)
        logger.success(f"State file {state_pkz_path} was saved!")

    def load_gridcells_state(self, state_pkz_filename: str):
        # Search for local
        state_pkz_path = self.run_outputs_path / state_pkz_filename

        # Check if state_pkz_path exists
        if not state_pkz_path.exists():
            error_msg = f"Pkz state file {state_pkz_path} does not exist!"
            logger.error(error_msg)
            raise FileNotFoundError(error_msg)

        # Load pkz with gridcells states
        logger.info(f"Reading gridcells objects from state file: {state_pkz_path}...")
        loaded_gridcell_objs = joblib.load(state_pkz_path)
        logger.success(f"State restored from state file {state_pkz_path}!")

        # Check if loaded gridcell objs are a list with grd
        if not isinstance(loaded_gridcell_objs, list) or not all(isinstance(item, grd) for item in loaded_gridcell_objs):
            error_msg = "loaded_gridcell_objs must be a list of grd instances!"
            logger.error(error_msg)
            raise TypeError(error_msg)

        # Only when self.gridcell_objs already exists, check if gridcells ids are the same
        if self.gridcell_objs is not None:
            current_gridcells_ids = sorted([grd.xyname for grd in self.gridcell_objs])
            new_gridcells_ids = sorted([grd.xyname for grd in loaded_gridcell_objs])
            if current_gridcells_ids != new_gridcells_ids:
                error_msg = (
                    f"Gridcells mismatch between current run ({len(current_gridcells_ids)}) "
                    f"and loaded state ({len(new_gridcells_ids)})!"
                )
                logger.error(error_msg)
                raise ValueError(error_msg)

        # Valid gridcells objects loaded! So set self.gridcell_objs
        self.gridcell_objs = loaded_gridcell_objs

        # Set pbz2_inputs_folder_path from grd first object
        self.input_pbz2_files_folder_path = self.gridcell_objs[0].input_fpath.parent

    # -------------------------------------
    # Function to apply a func to gridcells
    # in sequential or parallel
    # -------------------------------------

    @staticmethod
    def _apply_func_to_gridcell_objs(gridcell_objs: list, func, log_file_path: Path):
        if len(gridcell_objs) > 1:

            # Set multiprocessing method = spawn (Starts a fresh, thread-safe
            # ... Python interpreter (default on Windows/macOS).
            ctx = mp.get_context("spawn")

            processes = min(len(gridcell_objs), os.cpu_count() or 1)
            with ctx.Pool(
                processes = processes,
                initializer = setup_worker_file_logger,
                initargs=(log_file_path,),
            ) as pool:
                gridcell_objs = pool.map(func, gridcell_objs)

            # Complete logger semaphores
            logger.complete()
        else:
            gridcell_objs = list(map(func, gridcell_objs))

        return gridcell_objs

    # --------------------------
    # Function to init gridcells
    # --------------------------

    @staticmethod
    def _apply_start_gridcells(grid: grd, pbz2_inputs_folder_path, stime, co2_data,
                            pls_table, tsoil, ssoil, hsoil) -> grd:
        grid.init_caete_dyn(
            input_fpath = pbz2_inputs_folder_path,
            stime_i = stime,
            co2 = co2_data,
            pls_table = pls_table,
            tsoil = tsoil,
            ssoil = ssoil,
            hsoil = hsoil
        )
        return grid

    def _start_gridcells_objects(self) -> list:

        logger.info("Starting gridcells objects...")
        t0 = time.perf_counter()

        self.gridcell_objs = self._apply_func_to_gridcell_objs(
            self.gridcell_objs,
            func = partial(
                self._apply_start_gridcells,
                pbz2_inputs_folder_path = self.input_pbz2_files_folder_path,
                stime = self.input_stime,
                co2_data = self.input_co2_data,
                pls_table = self.pls_table,
                tsoil = self.input_tsoil,
                ssoil = self.input_ssoil,
                hsoil = self.input_hsoil
            ),
            log_file_path = self.log_file_path
        )

        elapsed_time = time.perf_counter() - t0
        logger.success(f"Gridcells objects were started successfully after {self._format_duration(elapsed_time)}")

        # Check if climatology input data is available for all gridcells

        # Check if gridcells climate pbz2 inputs are available and dates are valid
        self._check_climatology_inputs(check_dates = False)

        # Always after initialize gridcells or run spinup or experiment, save
        # ...gridcells objects last state
        self.save_gridcells_state(self.last_state_pkz_filename)

    # ----------------------------
    # Functions to run soil spinup
    # ----------------------------

    @staticmethod
    def _apply_soil_spinup(grid: grd, start_date_str: str, end_date_str: str) -> grd:

        """pre-spinup use some outputs of daily budget (water, litter C, N and P) to start soil organic pools"""

        # # Convert start and end dates from "YYYY-MM-DD" to "YYYYMMDD" format
        # start_date_str = start_date_str.replace("-", "")
        # end_date_str = end_date_str.replace("-", "")

        w, ll, cwd, rl, lnc = grid.bdg_spinup(
            start_date = start_date_str, end_date = end_date_str)

        grid.sdc_spinup(w, ll, cwd, rl, lnc)

        return grid

    def run_soil_spinup(self, 
                        start_date_str: str | None = '19790101',
                        end_date_str: str = '19830101') -> list:

        # Check if gridcells climate pbz2 inputs are available and dates are valid
        self._check_climatology_inputs(start_date_str, end_date_str)

        logger.info("Running soil spinup...")
        t0 = time.perf_counter()

        self.gridcell_objs = self._apply_func_to_gridcell_objs(
            self.gridcell_objs,
            func = partial(
                self._apply_soil_spinup,
                start_date_str = start_date_str,
                end_date_str = end_date_str
            ),
            log_file_path = self.log_file_path
        )

        # Always after initialize gridcells or run spinup or experiment, save
        # ...gridcells objects last state
        self.save_gridcells_state(self.last_state_pkz_filename)

        elapsed_time = time.perf_counter() - t0
        logger.success(f"Execution of soil spinup finished after {self._format_duration(elapsed_time)}")

    # ------------------------------
    # Functions to run main spinup 1
    # ------------------------------

    @staticmethod
    def _apply_main_spinup_1(grid: grd, allom: bool, start_date_str: str,
                            end_date_str: str, pkz_file_prefix: str,
                            loops: int, fix_co2_year: str,
                            save_pkzs: bool, show_progress_bar: bool) -> grd:

        """Runs spinup for each gridcell with no nutry cycle and no light competition"""

        # # Convert start and end dates from "YYYY-MM-DD" to "YYYYMMDD" format
        # start_date_str = start_date_str.replace("-", "")
        # end_date_str = end_date_str.replace("-", "")

        if allom:
            grid.run_caete_allom(start_date = start_date_str, end_date = end_date_str,
                                 pkz_file_prefix = pkz_file_prefix, spinup = loops,
                                 fix_co2 = fix_co2_year, save = save_pkzs,
                                 show_progress_bar = show_progress_bar,
                                 nutri_cycle = False, light_competition = False)
        else:
            grid.run_caete(start_date = start_date_str, end_date = end_date_str,
                           pkz_file_prefix = pkz_file_prefix, spinup = loops,
                           fix_co2 = fix_co2_year, save = save_pkzs,
                           show_progress_bar = show_progress_bar,
                           nutri_cycle = False, light_competition = False)
        return grid

    def run_main_spinup_1(self, start_date_str: str = '19790101',
                        end_date_str: str = '19891231',
                        pkz_file_prefix: str = "spin1",
                        loops: int = 5, fix_co2_year: str = '1980',
                        save_pkzs: bool = False) -> list:

        # Check if gridcells climate pbz2 inputs are available and dates are valid
        self._check_climatology_inputs(start_date_str, end_date_str)

        logger.info("Running main spinup 1...")
        t0 = time.perf_counter()

        self.gridcell_objs = self._apply_func_to_gridcell_objs(
            self.gridcell_objs,
            func = partial(
                self._apply_main_spinup_1,
                allom = self.allom,
                start_date_str = start_date_str,
                end_date_str = end_date_str,
                pkz_file_prefix = pkz_file_prefix,
                loops = loops,
                fix_co2_year = fix_co2_year,
                save_pkzs = save_pkzs,
                show_progress_bar = False if len(self.gridcell_objs) > 1 else True
            ),
            log_file_path = self.log_file_path
        )

        # Always after initialize gridcells or run spinup or experiment, save
        # ...gridcells objects last state
        self.save_gridcells_state(self.last_state_pkz_filename)

        elapsed_time = time.perf_counter() - t0
        logger.success(f"Execution of main spinup 1 finished after {self._format_duration(elapsed_time)}")

    # ------------------------------
    # Functions to run main spinup 2
    # ------------------------------

    @staticmethod
    def _apply_main_spinup_2(grid: grd, allom: bool, allom_nutri: bool,
                             start_date_str: str, end_date_str: str,
                             pkz_file_prefix: str, loops: int,
                             show_progress_bar: bool, fix_co2_year: str,
                             save_pkzs: bool) -> grd:

        """Runs main spinup 2 for each gridcell with light competition. Nutrient cycle on from this spinup onwards when allom_nutri (option 3), as in the classic version: the first spinup has no limitation"""

        # # Convert start and end dates from "YYYY-MM-DD" to "YYYYMMDD" format
        # start_date_str = start_date_str.replace("-", "")
        # end_date_str = end_date_str.replace("-", "")

        if allom:
            grid.run_caete_allom(start_date = start_date_str, end_date = end_date_str,
                                 spinup = loops, pkz_file_prefix = pkz_file_prefix,
                                 fix_co2 = fix_co2_year, save = save_pkzs,
                                 show_progress_bar = show_progress_bar,
                                 nutri_cycle = allom_nutri, light_competition = True)
        else:
            grid.run_caete(start_date = start_date_str, end_date = end_date_str,
                           spinup = loops, pkz_file_prefix = pkz_file_prefix,
                           show_progress_bar = show_progress_bar, fix_co2 = fix_co2_year,
                           save = save_pkzs)

            # TODO nutry_cycle? light_competition?

        return grid

    def run_main_spinup_2(self, start_date_str: str = '19790101',
                          end_date_str: str = '19891231',
                          pkz_file_prefix: str = "spin2", loops: int = 35,
                          fix_co2_year: str = '1980', save_pkzs: bool = True) -> list:

        # Check if gridcells climate pbz2 inputs are available and dates are valid
        self._check_climatology_inputs(start_date_str, end_date_str)

        logger.info("Running main spinup 2...")
        t0 = time.perf_counter()

        self.gridcell_objs = self._apply_func_to_gridcell_objs(
            self.gridcell_objs,
            func = partial(
                self._apply_main_spinup_2,
                allom = self.allom,
                allom_nutri = self.allom_nutri,
                start_date_str = start_date_str,
                end_date_str = end_date_str,
                pkz_file_prefix = pkz_file_prefix,
                loops = loops,
                fix_co2_year = fix_co2_year,
                save_pkzs = save_pkzs,
                show_progress_bar = False if len(self.gridcell_objs) > 1 else True
            ),
            log_file_path = self.log_file_path
        )

        # Always after initialize gridcells or run spinup or experiment, save
        # ...gridcells objects last state
        self.save_gridcells_state(self.last_state_pkz_filename)

        elapsed_time = time.perf_counter() - t0
        logger.success(f"Execution of main spinup 2 finished after {self._format_duration(elapsed_time)}")

    # ---------------------------
    # Functions to run experiment
    # ---------------------------

    @staticmethod
    def _apply_run_experiment(grid: grd, start_date_str: str, end_date_str: str,
                              allom: bool, allom_nutri: bool, show_progress_bar: bool,
                              pkz_file_prefix: str, save_pkzs: bool) -> grd:

        if allom:
            grid.run_caete_allom(start_date = start_date_str, end_date = end_date_str,
                                 save = save_pkzs, pkz_file_prefix = pkz_file_prefix,
                                 show_progress_bar = show_progress_bar,
                                 nutri_cycle = allom_nutri)
        else:
            grid.run_caete(start_date = start_date_str, end_date = end_date_str,
                           save = save_pkzs, show_progress_bar = show_progress_bar,
                           pkz_file_prefix = pkz_file_prefix)
        return grid

    def run_experiment(self, run_break_dates_ranges: list, pkz_file_prefix: str = "exp",
                       save_pkzs: bool = True) -> list:

        # TODO lidar run breaks baseado em
        # self.input_climatology = chosen_climatology
        # self.input_is_sombrero = is_sombrero
        # self.input_default_climatology

        # Get first and last experiment dates
        start_date_str = run_break_dates_ranges[0][0]
        end_date_str = run_break_dates_ranges[-1][-1]

        # Check if gridcells climate pbz2 inputs are available and dates are valid
        self._check_climatology_inputs(start_date_str, end_date_str)

        logger.info("Running experiment...")
        t0 = time.perf_counter()

        for date_range in tqdm(run_break_dates_ranges, desc="Running experiment", unit="date range"):
            start_date_str = date_range[0]
            end_date_str = date_range[1]
            logger.info(f"Running experiment for interval {start_date_str}-{end_date_str}")
            self.gridcell_objs = self._apply_func_to_gridcell_objs(
                self.gridcell_objs,
                func = partial(
                    self._apply_run_experiment,
                    start_date_str = start_date_str,
                    end_date_str = end_date_str,
                    allom = self.allom,
                    allom_nutri = self.allom_nutri,
                    pkz_file_prefix = pkz_file_prefix,
                    save_pkzs = save_pkzs,
                    show_progress_bar = False if len(self.gridcell_objs) > 1 else True
                ),
                log_file_path = self.log_file_path
            )

        # Always after initialize gridcells or run spinup or experiment, save
        # ...gridcells objects last state
        self.save_gridcells_state(self.last_state_pkz_filename)

        elapsed_time = time.perf_counter() - t0
        logger.success(f"Execution of experiment finished after {self._format_duration(elapsed_time)}")
