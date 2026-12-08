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


FUNCALLS = 0




# def parse_yx(name, ny=360, nx=720):
#     """Parse 'Y-X' into (y, x). Returns None if invalid.

#     y must be in [0, ny), x must be in [0, nx).
#     """
    
#     GRIDCELL_PATTERN = re.compile(r"^(\d+)-(\d+)$")

#     m = GRIDCELL_PATTERN.fullmatch(name)
#     if not m:
#         return None
#     y, x = int(m.group(1)), int(m.group(2))
#     if not (0 <= y < ny and 0 <= x < nx):
#         return None
#     return y, x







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


# # Checa se existe input data pra cada grid
# # Pra cada pbz2, checa se tem dados antigos
# # - Check input data se são válidos e pega as datas e variaǘeis que tem disponível pra cada pbz2...





# def chunks(lst, chunck_size):
#     shuffle(lst)
#     """Yield successive n-sized chunks from lst."""
#     for i in range(0, len(lst), chunck_size):
#         yield lst[i:i + chunck_size]

# def apply_fun(grid:grd, allometry = allom)->grd:
#     if allom:
#         grid.run_caete_allom('19790101','19891231', spinup=5, 
#                    fix_co2='1980', save=False, nutri_cycle=False,
#                    light_competition=False) # SEM competição no spin-up 1
#     else:
#         grid.run_caete('19790101', '19891231', spinup=5, 
#                    fix_co2='1980', save=False, nutri_cycle=False,
#                    light_competition=False) # SEM competição no spin-up 1
#     return grid

 
# def apply_fun0(grid:grd, allometry = allom)->grd:
#     if allom:
#         # nutrient cycle on from this spinup onwards when allom_nutri (option 3),
#         # as in the classic version: the first spinup (apply_fun) has no limitation
#         grid.run_caete_allom('19790101', '19891231', spinup=35,
#                    fix_co2='1980', save=True, nutri_cycle=allom_nutri) # COM competição no spin-up 1
#     else:
#         grid.run_caete('19790101', '19891231', spinup=35,
#                    fix_co2='1980', save=False)
#     return grid

# def zip_gridtime(grd_pool, interval):
#     res = []
#     for i, j in enumerate(grd_pool):
#         res.append((j, interval[i % len(interval)]))
#     return res

# def apply_funX(grid:grd, brk:list, allometry = allom)->grd:
#     if allom:
#         grid.run_caete_allom(brk[0], brk[1], save = True, nutri_cycle=allom_nutri)
#     else:
#         grid.run_caete(brk[0], brk[1])
#     return grid

# # Garbage collection
# #
# del pls_table
# del co2_data
# del stime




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
            case "Amazon Biome region":
                mask_npy = np.load("../input/mask/mask_BIOMA.npy")
                for Y in range(360):
                    for X in range(720):
                        if not mask_npy[Y, X]:
                            gridcells.append(grd(X, Y, run_name))
                break
            
            case "Pan-amazon region":
                mask_npy = np.load("../input/mask/mask_raisg-360-720.npy")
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
    sombrero = questionary.confirm(
        f"Running CAETÊ on sombrero?",
        default=True
    ).ask()

    return sombrero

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
    use_existing_pls_table = questionary.confirm(
        "Use an existing PLS table?",
        default=False
    ).ask()

    pls_table_path = None
    pls_table = None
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

    return pls_table_path, pls_table

def _apply_soil_spinup(grid:grd)->grd:
    """pre-spinup use some outputs of daily budget (water, litter C, N and P) to start soil organic pools"""
    w, ll, cwd, rl, lnc = grid.bdg_spinup(
        start_date = "19790101", end_date = "19830101")
    grid.sdc_spinup(w, ll, cwd, rl, lnc)
    return grid





if __name__ == "__main__":

    # Print Header
    green = "\033[92m"
    bold = "\033[1m"
    reset = "\033[0m"
    print(f"\n{green}╭────────────────────────────╮")
    print(f"│{reset}  {bold}     🌿 CAETÊ Model{reset}       {green}│")
    print(f"╰────────────────────────────╯{reset}\n")

    print(f"Number of compiled PLSs (Plant Life Strategies): {gp.npls}")

    
    # ---------------------
    # Ask input parameters
    # ---------------------
    
    run_name = ask_run_name()
    run_outputs_path = Path(f'../outputs/{run_name}').resolve()
    if run_outputs_path.exists():
        raise ValueError(f"Folder '{run_outputs_path}' already exists. Please delete it or set a new run name!")
    
    version = ask_caete_version()

    sombrero = ask_sombrero()

    gridcell_objs = ask_gridcells(run_name)


    # ---------------------
    # Setup inputs
    # ---------------------

    # Set CAETÊ input folder
    inputs_path = Path("../input/").resolve()
    pbz2_inputs_path = inputs_path / "HISTORICAL-RUN"
    if sombrero:
        pbz2_inputs_path = Path("/home/amazonfaceme/shared_data/HISTORICAL-RUN").resolve()

    # Read stime from metadata
    with bz2.BZ2File(pbz2_inputs_path / "ISIMIP_HISTORICAL_METADATA.pbz2", mode='r') as fh:
        clim_metadata = pkl.load(fh)
    stime = copy.deepcopy(clim_metadata[0])
    del clim_metadata


    # ---------------------
    # Read co2 data
    # ---------------------

    with open(file = inputs_path / "co2" / "historical_CO2_annual_1765_2018.txt", encoding="utf-8") as fh:
        co2_data = fh.readlines()


    # ---------------------
    # Read soil inputs
    # ---------------------

    # Water saturation, field capacity & wilting point (maps of 0.5° res)
    
    # Topsoil
    map_ws = np.load("../input/soil/ws.npy")
    map_fc = np.load('../input/soil/fc.npy')
    map_wp = np.load('../input/soil/wp.npy')
    tsoil = (map_ws, map_fc, map_wp)

    # Subsoil
    map_subws = np.load("../input/soil/sws.npy")
    map_subfc = np.load("../input/soil/sfc.npy")
    map_subwp = np.load("../input/soil/swp.npy")
    ssoil = (map_subws, map_subfc, map_subwp)

    # Hydraulics
    theta_sat = np.load("../input/hydra/theta_sat.npy")
    psi_sat = np.load("../input/hydra/psi_sat.npy")
    soil_texture = np.load("../input/hydra/soil_text.npy")
    hsoil = (theta_sat, psi_sat, soil_texture)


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
    logger.add(logfile_name, format=log_format, colorize=False, mode="w", level="DEBUG")

    
    # --------------------------
    # Create output folder
    # --------------------------

    run_outputs_path.mkdir(parents=True, exist_ok=True)


    # --------------------------
    # Write stime
    # --------------------------

    rbrk_index = 1 if sombrero else 0
    with open(run_outputs_path / "stime.txt", 'w') as fh:
        fh.writelines([f"{stime['units']}\n",
                        f"{stime['calendar']}\n",
                        f"{rbrk_index}\n"])

    
    # --------------------------
    # Try to load PLS table
    # --------------------------

    pls_table_path, pls_table = ask_use_existing_pls_table()

    
    # --------------------------
    # Init CAETE Run
    # --------------------------
    
    ask_estimated_time(len(gridcell_objs), os.cpu_count())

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

    if not use_existing_pls_table:
        logger.info(f"Creating a new PLS table for run '{run_name}'...")
        t0 = time.perf_counter()
        pls_table = pls.table_gen(npls, run_outputs_path)
        pls_table_path = sorted(run_outputs_path.glob("pls_attrs*.csv"))[0]
        logger.success(f"PLS table was created in '{pls_table_path}' after {time.perf_counter() - t0:.4f} seconds")
    

    # ----------------------
    # Start gridcell objects
    # ----------------------
    
    # Start gridcells objects
    for gridcell_obj in tqdm(gridcell_objs, desc="Starting gridcells", unit="gridcell"):
        gridcell_obj.init_caete_dyn(
            input_fpath = pbz2_inputs_path,
            stime_i = stime,
            co2 = co2_data,
            pls_table = pls_table,
            tsoil = tsoil,
            ssoil = ssoil,
            hsoil = hsoil
        )


    # ---------------------
    # Soil spinup 
    # ---------------------

    logger.info("Running soil spinup...")
    t0 = time.perf_counter()
    with mp.Pool(processes = os.cpu_count()) as p:
        gridcell_objs_spinup_soil = p.map(_apply_soil_spinup, gridcell_objs)
    logger.success(f"Soil spinup finished after {time.perf_counter() - t0:.4f} seconds")

    




    # # ---------------------
    # # Main spinup 
    # # ---------------------

    # # MAIN SPINUP
    # def applyXy(fun, input):
    #     global FUNCALLS
    #     FUNCALLS += 1
    #     fh.writelines(f"MODEL EXEC - {FUNCALLS} - \n",)
    #     print(f"MODEL EXEC - RUN {FUNCALLS}")
    #     with mp.Pool(processes=n_proc) as p:
    #         # reserve 2 funcalls for the main spinup
    #         if FUNCALLS > 2:
    #             result = p.starmap(fun, input)
    #         else:
    #             result = p.map(fun, input)
    #             # # Divide in chunks to leverage the work
    #             # result = []
    #             # for l in chunks(input, n_proc * 2):
    #             #     r1 = p.map(fun, input)
    #             # result += r1
    #     end_spinup = time.time() - start
    #     fh.writelines(f"MODEL EXEC - spinup coup END after (s){end_spinup}\n",)
    #     return result

    # print("Applying main spinup. This process can take hours (RUN 1 & 2)")

    # # The first 2 calls of applyXy are reserved to the MAIN spinup
    # # These 2 calls will use the method map of the Pool(multiprocessing)
    # # the remaining calls will use the starmap method
    # result = applyXy(apply_fun, _spinup_)
    # del _spinup_

    # result1 = applyXy(apply_fun0, result)
    # del result

    # # Save Ground 0 # END OF SPINUP
    # g0_path = Path(os.path.join(
    #     dump_folder, Path(f"CAETE_STATE_START_{outf}_.pkz"))).resolve()
    # with open(g0_path, 'wb') as fh2:
    #     print(f"Saving gridcells with init(POST-SPINUP) state in: {g0_path}\n")
    #     joblib.dump(result1, fh2, compress=('zlib', 1), protocol=4)

    # result = result1
    # del result1

    # # RUNNING THE experiment
    # for i, brk in enumerate(run_breaks):
    #     print(f"Applying model to the interval {brk[0]}-{brk[1]}")
    #     result = zip_gridtime(result, (brk,))
    #     result = applyXy(apply_funX, result)

    # # Save FINAL STATE (TO feed CMIP5 proj. experiments)
    # g1_path = Path(os.path.join(
    #     dump_folder, Path(f"CAETE_STATE_END_{outf}_.pkz"))).resolve()
    # with open(g1_path, 'wb') as fh2:
    #     print(f"Saving gridcells with END state in: {g1_path}\n")
    #     joblib.dump(result, fh2, compress=('zlib', 1), protocol=4)

    # fh.close()

    # print("\nEND OF MODEL EXECUTION ", time.ctime(), "\n\n")
    # print("Saving db - This will take some hours\n")

    # #save either h5 from allometry or without allometry
    # if allom:
    #     write_h5_allom(dump_folder)
    #     print("\n\nSaving netCDF4 files for allometry version")
    #     #print('\n\nNot saving netCDF4 files')
    #     h5path = Path(os.path.join(dump_folder, Path('CAETE.h5'))).resolve()
    #     h52nc_allom(h5path, nc_outputs)
    #     print(time.ctime())
    # else:
    #     write_h5(dump_folder)
    #     print("\n\nSaving netCDF4 files")
    #     h5path = Path(os.path.join(dump_folder, Path('CAETE.h5'))).resolve()
    #     h52nc(h5path, nc_outputs)
    #     print(time.ctime())
