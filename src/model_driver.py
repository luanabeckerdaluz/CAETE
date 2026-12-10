# ! Copyright 2017- LabTerra

# !     This program is free software: you can redistribute it and/or modify
# !     it under the terms of the GNU General Public License as published by
# !     the Free Software Foundation, either version 3 of the License, or
# !     (at your option) any later version.)

# !     This program is distributed in the hope that it will be useful,
# !     but WITHOUT ANY WARRANTY; without even the implied warranty of
# !     MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# !     GNU General Public License for more details.

# !     You should have received a copy of the GNU General Public License
# !     along with this program.  If not, see <http://www.gnu.org/licenses/>.


#       ____    _    _____ _____ _/\__
#      / ___|  / \  | ____|_   _| ____|
#     | |     / _ \ |  _|   | | |  _|
#     | |___ / ___ \| |___  | | | |___
#      \____/_/   \_\_____| |_| |_____|

# Driver script to execute/run CAETÊ-DVM (OFFLINE) with historical Observed and Simulated climate (4 MODELS FROM CMIP5, ISIMIP2b Protocol)

# SPINUP 0 - PHASE 1 grd.spin_bdg <- Start water pools and generate initial estimated CNP fluxes from Vegetation to Soil
# SPINUP 0 - PHASE 2 grd.spin_sdc <- Estimate initial Values of CNP in the soil POOLS (From data generated in PHASE 1)
# SPINUP 1 - PHASE 1 grd.run_caete <- Cycle the model n times with the 1979-1989 climate (11 * n Years)
#                                     totalizing X years with fixed co2=1980 values [~340 µmol mol⁻¹]
#                                     + Fixed N and P pools - i.e., No cycles of Nutrients
# SPINUP 2 - PHASE 1 grd.run_caete <- Cycles the full model n times with the 1979-1989 climate (11 Years) 11 * n years
# TOTAL SPINUP TIME = 418 years

README = """SPINUP Breakdown - Initially all PLS receive 0.1 Kg (C) m⁻² for the Fine root and leaf reservoirs.
            The woody tissues start with 1 kg (C) m⁻². Then the model is cycled 4 years (1979-1983) using the method bdg_spinup
            of the grd class (caete.py) to estimate initial values of Water, and the approximate C, N, and P fluxes from vegetation
            to the the soil pools. Then these estimated fluxes are employed to run the sdc_spinup method (i.e. Run the soil cycles submodel)
            3000 times.

            After this initial numerical approximation of the soil POOLs of W,C,N,P the model is applied in a STANDARD DVM Spin-up
            divided into 2 PHASES:
            The numbers can variate. Look the funcion definitions to the exact values
            1 - Cycle the model 10 times with the 1979-1989 climate, total = 110 years, with fixed co2=1980 values
                [~340 µmol mol⁻¹] & Fixed N and P pools - i.e., No cycling of Nutrients (Values fixed from reference data).

            2 - Cycles the full model 28 times with the 1979-1989 climate, total = 308, years with fixed co2=1980 values
                [~340 µmol mol⁻¹]. Full cycle of nutrients.

            This end up with a set of grd objects with the initial conditions prepared to model experiments

            The netCDF4 CF-compliant output generator do not work with data generated in the spinup PHASE.
            Thus, the calls to the grd.run_caete method during the spinup are set with the argument save=False
            Calling this method with save=True in the spinup calls can generate unexpected errors. (Because of the time data/metadata)

            This is a script intended to execute model experiments for the Pan-Amazon region in a HPC environment.
            Optionally you can run subsets of study area with ~60 grid points in a personal computer

            The grd class can be easily applied to experiments and tests as shown in the python scripts k43_experiment.py and task5_caete.py in /src
            After the spinup the chosen historical transient run is executed
            """


from pathlib import Path
from loguru import logger
import sys

#
# Setup project root
#
project_root = Path(__file__).resolve().parents[1]

#
# Setup logger
#
# "<cyan>{function}</cyan> - "
log_format = "<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{message}</level>"
# Remove default handler to avoid duplicated logs
logger.remove()
# Set logger for console (terminal) with colors
logger.add(sys.stderr, format=log_format, colorize=True, level="DEBUG")


#
# Import packages after configuring logger
#
import copy
from functools import partial
import math
import multiprocessing as mp
import os
import _pickle as pkl
from random import shuffle
import shutil
import time
import bz2
import joblib
import numpy as np
import questionary
from tqdm import tqdm
from caete import grd, npls, rbrk
from caete_module import global_par as gp
from caete_utils import read_pls_table
import plsgen as pls

#
# Set multiprocessing method
# spawn: Starts a fresh, thread-safe Python interpreter (default on Windows/macOS).
#
mp.set_start_method("spawn", force=True)


#
# Helpers functions
#

def ask_gridcells(run_name):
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
                            gridcells.append(grd(X, Y, run_name))
                break

            case "gridcell186-239 - central":
                gridcells.append(grd(239, 186, run_name))

            case "gridcell183-257 - east":
                gridcells.append(grd(257, 183, run_name))

            case "gridcell188-213 - nort west":
                gridcells.append(grd(213, 188, run_name))

            case "gridcell199-248 - south":
                    gridcells.append(grd(248, 199, run_name))

            case _:
                error_msg = "Internal Error: Invalid region option. Please contact support."
                logger.error(error_msg)
                raise KeyError(error_msg)

    return gridcells

def ask_estimated_time(number_of_gridcells: int):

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
        f"Approximate total time and size: {format_duration(estimated_total_time_mins * 60)} / {estimated_size_str}. Continue?",
        default=True
    ).ask()

    if not confirm:
        error_msg = "Execution aborted by user."
        logger.error(error_msg)
        raise SystemExit(error_msg)

def ask_input_data():

    #
    # Check if user are running on Sombrero. Then set variables:
    #   'co2_filepath'
    #   'pbz2_inputs_folder_path'
    #   'clim_metadata_filepath'
    #   'run_breaks'
    #

    co2_filepath = None
    pbz2_inputs_folder_path = None
    clim_metadata_filepath = None
    run_breaks = None

    hostname = os.uname().nodename.split(".")[0]

    if hostname == "sombrero":
        sombrero_input_data_path = Path("/home/amazonfaceme/shared_data/").resolve()
        logger.debug(f"You are running CAETÊ on Sombrero! Using climatology input data from '{sombrero_input_data_path}' folder!")

        # Check if sombrero input data exists
        if not sombrero_input_data_path.exists():
            error_msg = f"Sombrero input folder '{sombrero_input_data_path}' not found!"
            logger.error(error_msg)
            raise FileNotFoundError(error_msg)

        # User choose climatology
        climatologies = [
            "HISTORICAL-RUN",
            "GFDL-ESM2M",
            "HadGEM2-ES",
            "IPSL-CM5A-LR",
            "MIROC5"
        ]
        # Check if climatologies folders exists
        for climatology_folder in climatologies:
            climatology_path = sombrero_input_data_path / climatology_folder
            if not climatology_path.exists():
                error_msg = f"Sombrero climatology folder '{climatology_path}' is not available! Please contact support."
                logger.error(error_msg)
                raise FileNotFoundError(error_msg)
        # Ask climatology
        climatology = questionary.select(
            "Sombrero contains different climatologies! Please choose one:",
            choices=[c for c in climatologies]
        ).ask()
        if not climatology:
            error_msg = "Execution aborted by user."
            logger.error(error_msg)
            raise SystemExit(error_msg)

        # Now we can access climatology data
        climatology_input_path = sombrero_input_data_path / climatology

        # Set variables based on climatology
        if climatology == "HISTORICAL-RUN":
            co2_filepath = sombrero_input_data_path / "co2" / "historical_CO2_annual_1765_2018.txt"
            pbz2_inputs_folder_path = climatology_input_path
            clim_metadata_filepath = pbz2_inputs_folder_path / "ISIMIP_HISTORICAL_METADATA.pbz2"
            run_breaks = rbrk[0]
        else:
            co2_filepath = climatology_input_path / f"co2-{climatology}-historical.txt"
            pbz2_inputs_folder_path = climatology_input_path / "historical"
            clim_metadata_filepath = pbz2_inputs_folder_path / f"{climatology}-historical_METADATA.pbz2"
            run_breaks = rbrk[1]
    else:
        local_inputs_path = project_root / "input"
        logger.debug(f"Using local climatology input data from '{local_inputs_path}' folder!")

        co2_filepath = local_inputs_path / "co2" / "historical_CO2_annual_1765_2018.txt"
        pbz2_inputs_folder_path = local_inputs_path / "HISTORICAL-RUN"
        clim_metadata_filepath = pbz2_inputs_folder_path / "ISIMIP_HISTORICAL_METADATA.pbz2"
        run_breaks = rbrk[0]

    #
    # Read stime, co2 data and soil data
    #

    # Read stime from metadata
    if not pbz2_inputs_folder_path.exists():
        error_msg = f"Input folder not found: {pbz2_inputs_folder_path}"
        logger.error(error_msg)
        raise FileNotFoundError(error_msg)
    if not clim_metadata_filepath.exists():
        error_msg = f"Metadata file not found: {clim_metadata_filepath}"
        logger.error(error_msg)
        raise FileNotFoundError(error_msg)
    with bz2.BZ2File(clim_metadata_filepath, mode="r") as fh:
        clim_metadata = pkl.load(fh)
    stime = copy.deepcopy(clim_metadata[0])
    del clim_metadata

    # Read co2 data
    if not co2_filepath.exists():
        error_msg = f"CO2 file not found: {co2_filepath}"
        logger.error(error_msg)
        raise FileNotFoundError(error_msg)
    with open(co2_filepath) as fh:
        co2_data = fh.readlines()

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

    return tsoil, ssoil, hsoil, stime, co2_data, pbz2_inputs_folder_path, run_breaks

def ask_run_name():

    run_name = questionary.text("Enter run name:").ask()
    if not run_name:
        error_msg = "Run name is empty!"
        logger.error(error_msg)
        raise SystemExit(error_msg)

    return run_name

def ask_caete_version() -> str:
    caete_versions = {
        "allom + nutry_cycle": "Allometry and nutrient cycle",
        "allom": "Allometry without nutrient cycle",
        "nutry cycle": "Fix proportion to allocation and considering nutrient cycle"
    }

    version = questionary.select(
        "Select CAETÊ version:",
        choices=[
            questionary.Choice(
                title=f"{version_key:<20} | {description}",
                value=version_key,
            )
            for version_key, description in caete_versions.items()
        ]
    ).ask()

    if not version:
        error_msg = "Execution aborted by user"
        logger.error(error_msg)
        raise SystemExit(error_msg)

    # Set allom and allom_nutri based on version
    allom = None
    allom_nutri = None
    if version == "allom":
        allom = True
        allom_nutri = False
    elif version == "nutry cycle":
        allom = False
        allom_nutri = False
    elif version == "allom + nutry_cycle":
        allom = True
        allom_nutri = True

    return version, allom, allom_nutri

def ask_use_existing_pls_table():
    pls_table_path = None
    pls_table = None

    use_existing_pls_table = questionary.confirm(
        "Use an existing PLS table?",
        default=False
    ).ask()

    if use_existing_pls_table:
        raw_pls_table_path = questionary.text("Enter existing PLS table CSV path:").ask()
        if not raw_pls_table_path or not raw_pls_table_path.strip():
            error_msg = "Existing PLS table CSV path is empty!"
            logger.error(error_msg)
            raise ValueError(error_msg)

        # Check valid path
        try:
            pls_table_path = Path(raw_pls_table_path.strip().strip('"').strip("'")).resolve()
        except Exception as exp:
            error_msg = f"Invalid PLS table CSV path '{raw_pls_table_path}'."
            logger.error(error_msg)
            raise ValueError(error_msg) from exp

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

        # Copy PLS table

        # TODO e se aqui tem 6000 PLS mas meu compilado tem 1000?

        # Read PLS table
        pls_table = read_pls_table(pls_table_path)
        logger.success(f"PLS table was successfully read from '{pls_table_path}'")

    return pls_table

def zip_gridtime(grd_pool, interval):
    res = []
    for i, j in enumerate(grd_pool):
        res.append((j, interval[i % len(interval)]))
    return res

def format_duration(seconds: float) -> str:
    if seconds >= 3600:
        return f"{seconds / 3600:.2f} hours"
    if seconds >= 60:
        return f"{seconds / 60:.2f} minutes"
    return f"{seconds:.4f} seconds"

def create_pls_table(npls, run_outputs_path):
    logger.info(f"Creating a new PLS table on folder {run_outputs_path}'...")
    t0 = time.perf_counter()

    pls_table = pls.table_gen(npls, run_outputs_path)
    pls_table_path = sorted(run_outputs_path.glob("pls_attrs*.csv"))[0]

    elapsed_time = time.perf_counter() - t0
    logger.success(f"PLS table was created in '{pls_table_path}' after {format_duration(elapsed_time)}")
    return pls_table

def check_climatology_inputs_for_gridcells_and_dates(gridcell_objs: list[grd],
                                                     pbz2_inputs_folder_path: Path):

    #
    # Check missing pbz2 input data
    #

    missing_pbz2_gridcells_ids = []
    for grid in gridcell_objs:
        gridcell_input_file_path = pbz2_inputs_folder_path / f"input_data_{grid.xyname}.pbz2"
        if not gridcell_input_file_path.exists():
            missing_pbz2_gridcells_ids.append(grid.xyname)

    if len(missing_pbz2_gridcells_ids) > 0:
        error_msg = "Input file 'input_data_...pbz2' is not available for "
        if len(missing_pbz2_gridcells_ids) > 5:
            error_msg = error_msg + f"{len(missing_pbz2_gridcells_ids)} gridcells!"
        else:
            error_msg = error_msg + f"gridcells {missing_pbz2_gridcells_ids}"
        logger.error(error_msg)
        raise ValueError(error_msg)

    #
    # TODO Check input dates
    #


# -------------------------------
# Functions to save or load state
# (gridcells objects)
# -------------------------------

def save_model_state(gridcells_objects: list, state_pkz_path: Path):
    with open(state_pkz_path, 'wb') as fh:
        logger.info(f"Saving gridcells objects state in file: {state_pkz_path}...")
        joblib.dump(gridcells_objects, fh, compress=('zlib', 1), protocol=4)
        logger.success(f"State file {state_pkz_path} was saved!")

def load_model_state(state_pkz_path: Path):
    with open(state_pkz_path, 'wb') as fh:
        logger.info(f"Reading gridcells objects from state file: {state_pkz_path}...")
        gridcells_objs = joblib.load(fh)
        logger.success(f"State restored from state file {state_pkz_path}!")

    return gridcells_objs

# -------------------------------------
# Function to apply a func to gridcells
# in sequential or parallel
# -------------------------------------

def _apply_func_to_gridcell_objs(gridcell_objs: list, func):
    if len(gridcell_objs) > 1:
        processes = min(len(gridcell_objs), os.cpu_count() or 1)
        with mp.Pool(processes=processes) as pool:
            gridcell_objs = pool.map(func, gridcell_objs)
    else:
        gridcell_objs = list(map(func, gridcell_objs))

    return gridcell_objs

# --------------------------
# Function to init gridcells
# --------------------------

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

def start_gridcells_objects(gridcell_objs: list[grd], pbz2_inputs_folder_path: Path, stime,
                            co2_data, pls_table, tsoil, ssoil, hsoil) -> list:

    logger.info("Starting gridcells objects...")
    t0 = time.perf_counter()

    gridcell_objs = _apply_func_to_gridcell_objs(
        gridcell_objs = gridcell_objs,
        func = partial(
            _apply_start_gridcells,
            pbz2_inputs_folder_path = pbz2_inputs_folder_path,
            stime = stime,
            co2_data = co2_data,
            pls_table = pls_table,
            tsoil = tsoil,
            ssoil = ssoil,
            hsoil = hsoil
        )
    )

    elapsed_time = time.perf_counter() - t0
    logger.success(f"Gridcells objects were started successfully after {format_duration(elapsed_time)}")
    return gridcell_objs

# ----------------------------
# Functions to run soil spinup
# ----------------------------

def _apply_soil_spinup(grid: grd, start_date: str = '19790101',
                       end_date: str = '19830101') -> grd:

    """pre-spinup use some outputs of daily budget (water, litter C, N and P) to start soil organic pools"""

    w, ll, cwd, rl, lnc = grid.bdg_spinup(
        start_date = start_date, end_date = end_date)

    grid.sdc_spinup(w, ll, cwd, rl, lnc)

    return grid

def run_soil_spinup(gridcell_objs: list[grd], start_date: str = '19790101',
                    end_date: str = '19830101') -> list:

    logger.info("Running soil spinup...")
    t0 = time.perf_counter()

    gridcell_objs = _apply_func_to_gridcell_objs(
        gridcell_objs = gridcell_objs,
        func = partial(
            _apply_soil_spinup,
            start_date = start_date,
            end_date = end_date
        )
    )

    elapsed_time = time.perf_counter() - t0
    logger.success(f"Execution of soil spinup finished after {format_duration(elapsed_time)}")
    return gridcell_objs

# ------------------------------
# Functions to run main spinup 1
# ------------------------------

def _apply_main_spinup_1(grid: grd, allom: bool, start_date: str,
                         end_date: str, pkz_file_prefix: str,
                         loops: int, fix_co2_year: str,
                         save_pkzs: bool, show_progress_bar: bool) -> grd:

    """Runs spinup for each gridcell with no nutry cycle and no light competition"""

    if allom:
        grid.run_caete_allom(start_date, end_date,
                             pkz_file_prefix=pkz_file_prefix,
                             spinup=loops, fix_co2=fix_co2_year, save=save_pkzs,
                             show_progress_bar=show_progress_bar, nutri_cycle=False,
                             light_competition=False)
    else:
        grid.run_caete(start_date, end_date, pkz_file_prefix=pkz_file_prefix,
                       spinup=loops, fix_co2=fix_co2_year, save=save_pkzs,
                       show_progress_bar=show_progress_bar,
                       nutri_cycle=False, light_competition=False)
    return grid

def run_main_spinup_1(gridcell_objs: list[grd], allom: bool,
                      start_date: str = '19790101',
                      end_date: str = '19891231',
                      pkz_file_prefix: str = "spin1",
                      loops: int = 5, fix_co2_year: str = '1980',
                      save_pkzs: bool = False) -> list:

    logger.info("Running main spinup 1...")
    t0 = time.perf_counter()

    gridcell_objs = _apply_func_to_gridcell_objs(
        gridcell_objs = gridcell_objs,
        func = partial(
            _apply_main_spinup_1,
            allom = allom,
            start_date = start_date,
            end_date = end_date,
            pkz_file_prefix = pkz_file_prefix,
            loops = loops,
            fix_co2_year = fix_co2_year,
            save_pkzs = save_pkzs,
            show_progress_bar = False if len(gridcell_objs) > 1 else True
        )
    )

    elapsed_time = time.perf_counter() - t0
    logger.success(f"Execution of main spinup 1 finished after {format_duration(elapsed_time)}")
    return gridcell_objs

# ------------------------------
# Functions to run main spinup 2
# ------------------------------

def _apply_main_spinup_2(grid: grd, allom: bool, allom_nutri: bool,
                         start_date: str, end_date: str,
                         pkz_file_prefix: str, loops: int,
                         show_progress_bar: bool, fix_co2_year: str,
                         save_pkzs: bool) -> grd:

    """Runs main spinup 2 for each gridcell with light competition. Nutrient cycle on from this spinup onwards when allom_nutri (option 3), as in the classic version: the first spinup has no limitation"""

    if allom:
        grid.run_caete_allom(start_date, end_date, spinup=loops,
                             pkz_file_prefix=pkz_file_prefix,
                             fix_co2=fix_co2_year, save=save_pkzs,
                             show_progress_bar = show_progress_bar,
                             nutri_cycle=allom_nutri, light_competition=True)
    else:
        grid.run_caete(start_date, end_date, spinup=loops,
                       pkz_file_prefix=pkz_file_prefix,
                       show_progress_bar = show_progress_bar,
                       fix_co2=fix_co2_year, save=save_pkzs)

        # TODO nutry_cycle? light_competition?

    return grid

def run_main_spinup_2(gridcell_objs: list[grd], allom: bool, allom_nutri: bool,
                      start_date: str = '19790101', end_date: str = '19891231',
                      pkz_file_prefix: str = "spin2", loops: int = 35,
                      fix_co2_year: str = '1980',
                      save_pkzs: bool = True) -> list:

    logger.info("Running main spinup 2...")
    t0 = time.perf_counter()

    gridcell_objs = _apply_func_to_gridcell_objs(
        gridcell_objs = gridcell_objs,
        func = partial(
            _apply_main_spinup_2,
            allom = allom,
            allom_nutri = allom_nutri,
            start_date = start_date,
            end_date = end_date,
            pkz_file_prefix = pkz_file_prefix,
            loops = loops,
            fix_co2_year = fix_co2_year,
            save_pkzs = save_pkzs,
            show_progress_bar = False if len(gridcell_objs) > 1 else True
        )
    )

    elapsed_time = time.perf_counter() - t0
    logger.success(f"Execution of main spinup 2 finished after {format_duration(elapsed_time)}")
    return gridcell_objs

# ---------------------------
# Functions to run experiment
# ---------------------------

def _apply_run_experiment(grid: grd, start_date: str, end_date: str,
                          allom: bool, allom_nutri: bool,
                          show_progress_bar: bool, pkz_file_prefix: str,
                          save_pkzs: bool) -> grd:

    if allom:
        grid.run_caete_allom(start_date, end_date, save = save_pkzs,
                             pkz_file_prefix = pkz_file_prefix,
                             show_progress_bar = show_progress_bar,
                             nutri_cycle = allom_nutri)
    else:
        grid.run_caete(start_date, end_date, save = save_pkzs,
                       show_progress_bar = show_progress_bar,
                       pkz_file_prefix = pkz_file_prefix)
    return grid

def run_experiment(gridcell_objs: list[grd],
                   run_break_dates_ranges: list, allom: bool,
                   allom_nutri: bool, pkz_file_prefix: str = "exp",
                   save_pkzs: bool = True) -> list:

    logger.info("Running experiment...")
    t0 = time.perf_counter()

    for date_range in tqdm(run_break_dates_ranges, desc="Running experiment", unit="date range"):
        start_date = date_range[0]
        end_date = date_range[1]
        logger.info(f"Running experiment for interval {start_date}-{end_date}")
        gridcell_objs = _apply_func_to_gridcell_objs(
            gridcell_objs = gridcell_objs,
            func = partial(
                _apply_run_experiment,
                start_date = start_date,
                end_date = end_date,
                allom = allom,
                allom_nutri = allom_nutri,
                pkz_file_prefix = pkz_file_prefix,
                save_pkzs = save_pkzs,
                show_progress_bar = False if len(gridcell_objs) > 1 else True
            )
        )

    elapsed_time = time.perf_counter() - t0
    logger.success(f"Execution of experiment finished after {format_duration(elapsed_time)}")
    return gridcell_objs

# ------
#  Main
# ------

def main():
    # spawn: Starts a fresh, thread-safe Python interpreter (default on Windows/macOS).
    mp.set_start_method("spawn", force=True)


    # Print Header
    green = "\033[92m"
    bold = "\033[1m"
    reset = "\033[0m"
    print(f"\n{green}╭────────────────────────────╮")
    print(f"│{reset}  {bold}     🌿 CAETÊ Model{reset}       {green}│")
    print(f"╰────────────────────────────╯{reset}\n")
    print(f"Number of compiled PLSs (Plant Life Strategies): {gp.npls}")


    # Ask run name
    run_name = ask_run_name()


    # Create outputs folder
    run_outputs_path = project_root / "outputs" / run_name
    if run_outputs_path.exists():
        error_msg = f"Folder '{run_outputs_path}' already exists. Please delete it or set a new run name!"
        logger.error(error_msg)
        raise SystemExit(error_msg)
    else:
        run_outputs_path.mkdir(parents=True, exist_ok=True)


    # Setup logger file
    logger.add(logfile_path = run_outputs_path / "runtime.log", format=log_format, colorize=False, encoding="utf-8", mode="w", level="DEBUG")





    # from datetime import datetime
    # import questionary

    # def ask_date(text, default_date):
    #     date_format = "%Y-%m-%d"

    #     def validate_iso_date(value: str) -> bool | str:
    #         try:
    #             datetime.strptime(value.strip(), date_format)
    #         except ValueError:
    #             return "Invalid date. Use YYYY-MM-DD format (e.g., 2026-12-07)."
    #         return True

    #     raw_date = questionary.text(
    #         text,
    #         default=default_date,
    #         validate=validate_iso_date,
    #     ).ask()

    #     if raw_date is None:
    #         raise SystemExit("Execution aborted.")

    #     return raw_date #datetime.strptime(raw_date.strip(), date_format).date()



    # main_spinup_1_start_date = ask_date(
    #     text = "Enter main spinup 1 start date (YYYY-MM-DD):",
    #     default_date = "1979-01-01"
    # )
    # main_spinup_1_end_date = ask_date(
    #     text = "Enter main spinup 1 end date (YYYY-MM-DD):",
    #     default_date = "1989-12-31"
    # )






    # Ask CAETÊ version
    version, allom, allom_nutri = ask_caete_version()


    # Ask region / gridcells
    gridcell_objs = ask_gridcells(run_name)

    #
    # # Otherwise you can define it manually!
    #
    # gridcell_objs = [grd(239, 186, run_name), grd(240, 188, run_name)]
    #


    # Read input data from local or sombrero (different climatologies)
    tsoil, ssoil, hsoil, stime, co2_data, pbz2_inputs_folder_path, run_breaks = ask_input_data()



    # # # -------------------------------------
    # # # Check if input data are available for
    # # # allgridcells and start and end dates
    # # # -------------------------------------
    # # TODO Checa se existe input data pra cada grid
    # # TODO Pra cada pbz2, checa se tem dados antigos
    # # TODO Check input data se são válidos e pega as datas e variaǘeis que tem disponível pra cada pbz2...
    # check_climatology_inputs_for_gridcells_and_dates(
    #     gridcell_objs = gridcell_objs,
    #     pbz2_inputs_folder_path=pbz2_inputs_folder_path
    # )


    # Try to load existing PLS table
    pls_table = ask_use_existing_pls_table()


    # Confirm estimated execution time
    ask_estimated_time(len(gridcell_objs))


    # Print CAETÊ parameters
    logger.debug("Starting CAETÊ with parameters:")
    logger.debug(f"  Run name: '{run_name}'")
    logger.debug(f"  Output folder path: '{run_outputs_path}'")
    logger.debug(f"  Number of PLSs: {npls}")
    logger.debug(f"  Climate inputs folder path: '{pbz2_inputs_folder_path}'")
    logger.debug(f"  CAETÊ version: {version}")
    if len(gridcell_objs) > 10:
        logger.debug(f"  Gridcells: {len(gridcell_objs)} (too many to list)")
    else:
        logger.debug(f"  Gridcells: {[x.xyname for x in gridcell_objs]}")


    # Start model timer
    t0_model = time.perf_counter()


    # If necessary, create PLS table
    if pls_table is None:
        pls_table = create_pls_table(npls, run_outputs_path)


    # Start gridcell objects
    gridcell_objs = start_gridcells_objects(
        gridcell_objs,
        pbz2_inputs_folder_path = pbz2_inputs_folder_path,
        stime = stime,
        co2_data = co2_data,
        pls_table = pls_table,
        tsoil = tsoil,
        ssoil = ssoil,
        hsoil = hsoil
    )


    # Soil spinup
    gridcell_objs = run_soil_spinup(
        gridcell_objs,
        # start_date = '19790101',
        # end_date = '19830101'
        start_date = '19790101',
        end_date = '19800101'
    )


    # Main spinup 1
    gridcell_objs = run_main_spinup_1(
        gridcell_objs,
        pkz_file_prefix = 'spin1',
        allom = allom,
        fix_co2_year = '1980',
        # start_date = '19790101',
        # end_date = '19891231',
        # loops = 5,
        # save_pkzs = False
        start_date = '19790101',
        end_date = '19791231',
        loops = 2,
        save_pkzs = True
    )


    # Main spinup 2
    gridcell_objs = run_main_spinup_2(
        gridcell_objs,
        pkz_file_prefix = 'spin2',
        allom = allom,
        allom_nutri = allom_nutri,
        fix_co2_year = '1980',
        # start_date = '19790101',
        # end_date = '19891231',
        # loops = 35,
        start_date = '19790101',
        end_date = '19791231',
        loops = 2,
        save_pkzs = True
    )


    # Save state after spinup
    save_model_state(
        gridcell_objs,
        state_pkz_path = run_outputs_path / "CAETE_STATE_START.pkz"
    )


    # If necessary, load gridcells objects state
    # gridcell_objs = load_model_state(state_pkz_path = run_outputs_path / "CAETE_STATE_END.pkz")


    # Run experiment
    gridcell_objs = run_experiment(
        gridcell_objs,
        pkz_file_prefix = 'exp',
        # run_break_dates_ranges = run_breaks,
        run_break_dates_ranges = run_breaks[1:3],
        allom = allom,
        allom_nutri = allom_nutri,
        save_pkzs = True
    )


    # Save state after run transient
    save_model_state(gridcell_objs, state_pkz_path = run_outputs_path / "CAETE_STATE_END.pkz")

    elapsed_time = time.perf_counter() - t0_model
    logger.success(f"Execution of CAETÊ for {len(gridcell_objs)} gridcells finished after {format_duration(elapsed_time)}")




if __name__ == "__main__":
    main()
