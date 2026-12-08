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

import os
import _pickle as pkl
import bz2
import copy
import multiprocessing as mp
from pathlib import Path
from random import shuffle
import joblib
from netCDF4 import Dataset
import numpy as np
import caete
from caete import grd, mask, npls, print_progress, rbrk, allom, allom_nutri
import plsgen as pls
import ast
import re
from tqdm import tqdm
import math
import time
import questionary
from caete_module import global_par as gp
from loguru import logger
import sys
from caete_utils import read_pls_table
from functools import partial



# if sombrero:
#     clim_list = ["HISTORICAL-RUN",
#                  "GFDL-ESM2M",
#                  "HadGEM2-ES",
#                  "IPSL-CM5A-LR",
#                  "MIROC5"]

#     # Select the location of input climate and soil data (for each grid cell )
#     CLIM_DATA_str = """
#         You have the option to run any of the historical climatologies:

#         HISTORICAL-RUN   1
#         GFDL-ESM2M       2
#         HadGEM2-ES       3
#         IPSL-CM5A-LR     4
#         MIROC5           5

#         Choose one:     _"""
#     while True:
#         climatology = input(CLIM_DATA_str)
#         if climatology in ['1', '2', '3', '4', '5']:
#             climatology = int(climatology)
#             outf = clim_list[climatology - 1]
#             break
#         else:
#             pass
#     # SELECT MODEL -HISTORICAL SPINUP + RUN
#     s_data = Path("/home/amazonfaceme/shared_data").resolve()
#     model_root = Path(os.path.join(s_data, Path(outf)))
#     dump_folder = Path(f'../outputs/{outf}').resolve()
#     if climatology == 1:
#         clim_metadata = Path(os.path.join(s_data, model_root,
#                                           "ISIMIP_HISTORICAL_METADATA.pbz2"))
#         input_path = model_root
#         with bz2.BZ2File(clim_metadata, mode='r') as fh:
#             clim_metadata = pkl.load(fh)

#         stime = copy.deepcopy(clim_metadata[0])
#         del clim_metadata
#         # # open co2 data
#         with open(os.path.join(s_data, "co2/historical_CO2_annual_1765_2018.txt")) as fh:
#             co2_data = fh.readlines()
#         run_breaks = rbrk[0]
#         rbrk_index = 0
#         # save the attributes table to the HISTORICAL OBSERVED RUN - It will be used in all other experiments
#         pls_table = pls.table_gen(npls, dump_folder)

#     else:
#         clim_and_soil_data = Path(os.path.join(model_root, Path("historical")))
#         clim_metadata = Path(os.path.join(
#             clim_and_soil_data, f"{outf}-historical_METADATA.pbz2"))
#         with bz2.BZ2File(clim_metadata, mode='r') as fh:
#             clim_metadata = pkl.load(fh)

#         stime = copy.deepcopy(clim_metadata[0])
#         del clim_metadata
#         input_path = clim_and_soil_data
#         # open co2 data
#         with open(os.path.join(model_root, f"co2-{outf}-historical.txt")) as fh:
#             co2_data = fh.readlines()
#         run_breaks = rbrk[1]
#         rbrk_index = 1








# def chunks(lst, chunck_size):
#     shuffle(lst)
#     """Yield successive n-sized chunks from lst."""
#     for i in range(0, len(lst), chunck_size):
#         yield lst[i:i + chunck_size]


 

project_root = Path(__file__).resolve().parents[1]


def ask_gridcells(run_name):
    PRE_DEFINED_REGIONS = [
        "Amazon Biome region",
        "Pan-amazon region",
        "gridcell186-239 - central",
        "gridcell183-257 - east",
        "gridcell188-213 - nort west",
        "gridcell199-248 - south"
    ]

    selected_regions = questionary.checkbox(
        "Select region:",
        choices=[g for g in PRE_DEFINED_REGIONS],
        validate=lambda selecionados: True if len(selecionados) > 0 else "Select at least 1 region to process."
    ).ask()

    if not selected_regions:
        raise SystemExit("You need to specify at least 1 region to run CAETÊ.")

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
                raise KeyError("Internal Error: Invalid region option!")

    return gridcells

def ask_estimated_time(number_of_gridcells: int):
    estimated_time_mins_1_gridcell = 50
    
    # Calculate estimated time
    estimated_total_time_mins = math.ceil(number_of_gridcells / os.cpu_count()) * estimated_time_mins_1_gridcell
    
    # Build estimated time string to print
    estimated_time_str = None
    if estimated_total_time_mins > 60:
        estimated_time_str = f"{estimated_total_time_mins / 60:.2f} hours"
    else:
        estimated_time_str = f"{estimated_total_time_mins:.2f} minutes"
    
    confirm = questionary.confirm(
        f"Estimated total time: {estimated_time_str}. Continue?",
        default=True
    ).ask()

    if not confirm:
        raise SystemExit("Execution aborted.")

def ask_sombrero():
    use_different_inputs = questionary.confirm(
        f"Use input data different from HISTORICAL-RUN? (Available only for Sombrero)",
        default=True
    ).ask()

    if use_different_inputs:
        # Test if user are on Sombrero
        is_sombrero = os.uname().nodename.split(".")[0] == "sombrero"

        # User selects different climatologies
        CLIMATOLOGIES = [
            "GFDL-ESM2M",
            "HadGEM2-ES",
            "IPSL-CM5A-LR",
            "MIROC5"
        ]
        climatology = questionary.select(
            "  Select climatology:",
            choices=[c for c in CLIMATOLOGIES]
        ).ask()

        if not climatology:
            raise SystemExit("You need to specify at least 1 region to run CAETÊ.")


    #  run any of the historical climatologies:

#         HISTORICAL-RUN   1
#         GFDL-ESM2M       2
#         HadGEM2-ES       3
#         IPSL-CM5A-LR     4
#         MIROC5           5


    return use_different_inputs






def ask_run_name():

    run_name = questionary.text("Enter run name:").ask()
    if not run_name:
        raise FileNotFoundError("Run name is empty!")

    return run_name

def ask_caete_version() -> str:
    caete_versions = {
        "allom": "Allometry without nutrient cycle",
        "nutry cycle": "Fix proportion to allocation and considering nutrient cycle",
        "allom + nutry_cycle": "Allometry and nutrient cycle"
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
        raise SystemExit("You need to choose a CAETÊ version.")

    return version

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
            raise ValueError("Existing PLS table CSV path is empty!")

        # Check valid path
        try:
            pls_table_path = Path(raw_pls_table_path.strip().strip('"').strip("'")).resolve()
        except Exception as exp:
            raise ValueError(f"Invalid PLS table CSV path '{raw_pls_table_path}'.") from exp
        
        if not pls_table_path.is_file():
            raise FileNotFoundError(f"File '{pls_table_path}' does not exist.")

        if pls_table_path.suffix.lower() != ".csv":
            raise ValueError(
                f"File '{pls_table_path}' must be a .csv file, "
                f"got '{pls_table_path.suffix or 'no extension'}'."
            )

        # Copy PLS table

        # TODO e se aqui tem 6000 PLS mas meu compilado tem 1000?

        # Read PLS table
        pls_table = read_pls_table(pls_table_path)
        logger.success(f"PLS table was successfully read from '{pls_table_path}'")

    return pls_table

def _apply_soil_spinup(grid: grd) -> grd:
    """pre-spinup use some outputs of daily budget (water, litter C, N and P) to start soil organic pools"""
    w, ll, cwd, rl, lnc = grid.bdg_spinup(
        start_date = "19790101", end_date = "19830101")
    grid.sdc_spinup(w, ll, cwd, rl, lnc)
    return grid

def _apply_start_gridcells(grid: grd, pbz2_inputs_path, stime, co2_data,
                           pls_table, tsoil, ssoil, hsoil) -> grd:
    grid.init_caete_dyn(
        input_fpath = pbz2_inputs_path,
        stime_i = stime,
        co2 = co2_data,
        pls_table = pls_table,
        tsoil = tsoil,
        ssoil = ssoil,
        hsoil = hsoil
    )
    
def _apply_main_spinup_1(grid: grd, allom: bool) -> grd:
    if allom:
        grid.run_caete_allom('19790101','19891231', spinup=5, 
                   fix_co2='1980', save=False, nutri_cycle=False,
                   light_competition=False) # SEM competição no spin-up 1
    else:
        grid.run_caete('19790101', '19891231', spinup=5, 
                   fix_co2='1980', save=False, nutri_cycle=False,
                   light_competition=False) # SEM competição no spin-up 1
    return grid

def _apply_main_spinup_2(grid: grd, allom: bool, allom_nutri: bool) -> grd:
    if allom:
        # nutrient cycle on from this spinup onwards when allom_nutri (option 3),
        # as in the classic version: the first spinup (apply_fun) has no limitation
        grid.run_caete_allom('19790101', '19891231', spinup=35,
                   fix_co2='1980', save=True, nutri_cycle=allom_nutri) # COM competição no spin-up 1
    else:
        grid.run_caete('19790101', '19891231', spinup=35,
                   fix_co2='1980', save=False)
    return grid

def _apply_run_experiment(grid: grd, allom: bool, allom_nutri: bool, brk:list) -> grd:
    if allom:
        grid.run_caete_allom(brk[0], brk[1], save = True, nutri_cycle = allom_nutri)
    else:
        grid.run_caete(brk[0], brk[1])
    return grid

def zip_gridtime(grd_pool, interval):
    res = []
    for i, j in enumerate(grd_pool):
        res.append((j, interval[i % len(interval)]))
    return res

def _apply_func_to_gridcell_objs(gridcell_objs: list, func, description: str):
    logger.info(f"Running {description}...")
    t0 = time.perf_counter()

    if len(gridcell_objs) > 1:
        processes = min(len(gridcell_objs), os.cpu_count() or 1)
        with mp.Pool(processes=processes) as pool:
            gridcell_objs = pool.map(func, gridcell_objs)
    else:
        gridcell_objs = list(map(func, gridcell_objs))

    logger.success(f"Execution of {description} finished after {time.perf_counter() - t0:.4f} seconds")

def save_model_state(gridcells_objects: list, state_pkz_path: Path):
    with open(state_pkz_path, 'wb') as fh2:
        logger.info(f"Saving gridcells objects state in file: {state_pkz_path}")
        joblib.dump(gridcells_objects, fh2, compress=('zlib', 1), protocol=4)

def create_pls_table(npls, run_outputs_path):
    logger.info(f"Creating a new PLS table on folder {run_outputs_path}'...")
    t0 = time.perf_counter()
    pls_table = pls.table_gen(npls, run_outputs_path)
    pls_table_path = sorted(run_outputs_path.glob("pls_attrs*.csv"))[0]
    logger.success(f"PLS table was created in '{pls_table_path}' after {time.perf_counter() - t0:.4f} seconds")

    return pls_table




def main():


    # Print Header
    green = "\033[92m"
    bold = "\033[1m"
    reset = "\033[0m"
    print(f"\n{green}╭────────────────────────────╮")
    print(f"│{reset}  {bold}     🌿 CAETÊ Model{reset}       {green}│")
    print(f"╰────────────────────────────╯{reset}\n")

    print(f"Number of compiled PLSs (Plant Life Strategies): {gp.npls}")

    # ---------------------
    # Run name
    # ---------------------
    
    run_name = ask_run_name()
    run_outputs_path = project_root / "outputs" / run_name
    run_outputs_path.mkdir(parents=True, exist_ok=True)
    if run_outputs_path.exists():
        raise ValueError(f"Folder '{run_outputs_path}' already exists. Please delete it or set a new run name!")

    
    # ---------------------
    # Setup logger
    # ---------------------

    # Setup logger
    logfile_name = run_outputs_path / "runtime.log"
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





    
    # ---------------------
    # Ask input parameters
    # ---------------------
    
    version = ask_caete_version()
    allom = None
    allom_nutri = None
    if version == "allom":
        allom_nutri = None
    elif version == "nutry cycle":
        allom_nutri = None
    elif version == "allom + nutry_cycle":
        allom_nutri = None

    # ----------------------
    # Ask region / gridcells
    # ----------------------

    gridcell_objs = ask_gridcells(run_name)

    # # Or define it manually
    # gridcell_objs = [grd(239, 186, run_name), grd(240, 188, run_name)]
    

    # ---------------------
    # Read inputs
    # ---------------------

    sombrero = ask_sombrero()

    # Set CAETÊ input folder
    inputs_path = project_root / "input"
    pbz2_inputs_path = inputs_path / "HISTORICAL-RUN"
    if sombrero:
        pbz2_inputs_path = Path("/home/amazonfaceme/shared_data/HISTORICAL-RUN").resolve()

    # Read stime from metadata
    with bz2.BZ2File(pbz2_inputs_path / "ISIMIP_HISTORICAL_METADATA.pbz2", mode='r') as fh:
        clim_metadata = pkl.load(fh)
    stime = copy.deepcopy(clim_metadata[0])
    del clim_metadata

    with open(file = inputs_path / "co2" / "historical_CO2_annual_1765_2018.txt", encoding="utf-8") as fh:
        co2_data = fh.readlines()




    # TODO Checa se existe input data pra cada grid
    # TODO Pra cada pbz2, checa se tem dados antigos
    # TODO Check input data se são válidos e pega as datas e variaǘeis que tem disponível pra cada pbz2...



    # ---------------------
    # Read soil inputs
    # ---------------------

    # Soil and hydraulics (same files used in model_driver.py)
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

    # --------------------------
    # Write stime
    # --------------------------

    rbrk_index = 1 if sombrero else 0
    with open(run_outputs_path / "stime.txt", mode="w", encoding="utf-8") as fh:
        fh.writelines([
            f"{stime['units']}\n",
            f"{stime['calendar']}\n",
            f"{rbrk_index}\n"
        ])

    
    # --------------------------
    # Try to load PLS table
    # --------------------------

    pls_table = ask_use_existing_pls_table()
    
    # --------------------------
    # Init CAETE Run
    # --------------------------

    ask_estimated_time(len(gridcell_objs))

    logger.debug("Running CAETÊ with parameters:")
    logger.debug(f"  Run name: '{run_name}'")
    logger.debug(f"  Output folder path: '{run_outputs_path}'")
    logger.debug(f"  Number of PLSs: {npls}")
    logger.debug(f"  Climate inputs folder path: '{pbz2_inputs_path}'")
    logger.debug(f"  CAETÊ version: {version}")
    logger.debug(f"  Sombrero: {sombrero}")
    logger.debug(f"  Gridcells: {[x.xyname for x in gridcell_objs]}")

    # ------------------------------
    # If necessary, create PLS table
    # ------------------------------

    if pls_table is None:
        pls_table = create_pls_table(npls, run_outputs_path)
    
    # ----------------------
    # Start gridcell objects
    # ----------------------
    
    _apply_func_to_gridcell_objs(
        description = "gridcells starting",
        gridcell_objs = gridcell_objs,
        func = partial(
            _apply_start_gridcells,
            pbz2_inputs_path = pbz2_inputs_path,
            stime = stime,
            co2_data = co2_data,
            pls_table = pls_table,
            tsoil = tsoil,
            ssoil = ssoil,
            hsoil = hsoil
        )
    )
        
    # ---------------------
    # Soil spinup 
    # ---------------------

    _apply_func_to_gridcell_objs(
        description = "soil spinup",
        gridcell_objs = gridcell_objs,
        func = _apply_soil_spinup
    )

    # ---------------------
    # Main spinup 1
    # ---------------------

    _apply_func_to_gridcell_objs(
        description = "soil spinup",
        gridcell_objs = gridcell_objs,
        func = partial(
            _apply_main_spinup_1,
            allom = allom
        )
    )

    # ---------------------
    # Main spinup 2
    # ---------------------

    _apply_func_to_gridcell_objs(
        description = "main spinup run 2",
        gridcell_objs = gridcell_objs,
        func = partial(
            _apply_main_spinup_2,
            allom = allom,
            allom_nutri = allom_nutri
        )
    )

    # --------------------------------
    # Save state before run experiment
    # --------------------------------

    save_model_state(
        gridcells_objects = gridcell_objs,
        state_pkz_path = run_outputs_path / "CAETE_STATE_START.pkz"
    )


    # ---------------------
    # Run experiment
    # ---------------------
    
    for i, brk in enumerate(run_breaks):
        logger.info(f"Applying model to the interval {brk[0]}-{brk[1]}")
        # gridcell_objs = zip_gridtime(gridcell_objs, (brk,))
        _apply_func_to_gridcell_objs(
            description = "experiment",
            gridcell_objs = gridcell_objs,
            func = partial(
                _apply_run_experiment,
                allom = allom,
                allom_nutri = allom_nutri,
                brk = (brk,)
            )
        )

    # --------------------------------
    # Save state after run experiment
    # --------------------------------

    save_model_state(
        gridcells_objects = gridcell_objs,
        state_pkz_path = run_outputs_path / "CAETE_STATE_END.pkz"
    )




if __name__ == "__main__":
    main()
