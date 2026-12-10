from loguru import logger
from pathlib import Path
import time
import model_driver as CAETE


# Print Header
green = "\033[92m"
bold = "\033[1m"
reset = "\033[0m"
print(f"\n{green}╭────────────────────────────╮")
print(f"│{reset}  {bold}     🌿 CAETÊ Model{reset}       {green}│")
print(f"╰────────────────────────────╯{reset}\n")
print(f"Number of compiled PLSs (Plant Life Strategies): {gp.npls}")


# Setup project root
project_root = Path(__file__).resolve().parents[1]


# Ask run name
run_name = CAETE.ask_run_name()


# Create outputs folder
run_outputs_path = project_root / "outputs" / run_name
if run_outputs_path.exists():
    error_msg = f"Folder '{run_outputs_path}' already exists. Please delete it or set a new run name!"
    logger.error(error_msg)
    raise SystemExit(error_msg)
else:
    run_outputs_path.mkdir(parents=True, exist_ok=True)






# Ask CAETÊ version
version, allom, allom_nutri = CAETE.ask_caete_version()


# Ask region / gridcells
gridcell_objs = CAETE.ask_gridcells(run_name)

#
# # Otherwise you can define it manually!
#
# gridcell_objs = [grd(239, 186, run_name), grd(240, 188, run_name)]
#


# Read input data from local or sombrero (different climatologies)
tsoil, ssoil, hsoil, stime, co2_data, pbz2_inputs_folder_path, run_breaks = CAETE.ask_input_data()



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
pls_table = CAETE.ask_use_existing_pls_table()


# Confirm estimated execution time
CAETE.ask_estimated_time(len(gridcell_objs))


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
    pls_table = CAETE.create_pls_table(npls, run_outputs_path)


# Start gridcell objects
gridcell_objs = CAETE.start_gridcells_objects(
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
gridcell_objs = CAETE.run_soil_spinup(
    gridcell_objs,
    # start_date = '19790101',
    # end_date = '19830101'
    start_date = '19790101',
    end_date = '19800101'
)


# Main spinup 1
gridcell_objs = CAETE.run_main_spinup_1(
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
gridcell_objs = CAETE.run_main_spinup_2(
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
CAETE.save_model_state(
    gridcell_objs,
    state_pkz_path = run_outputs_path / "CAETE_STATE_START.pkz"
)


# If necessary, load gridcells objects state
# gridcell_objs = load_model_state(state_pkz_path = run_outputs_path / "CAETE_STATE_END.pkz")


# Run experiment
gridcell_objs = CAETE.run_experiment(
    gridcell_objs,
    pkz_file_prefix = 'exp',
    # run_break_dates_ranges = run_breaks,
    run_break_dates_ranges = run_breaks[1:3],
    allom = allom,
    allom_nutri = allom_nutri,
    save_pkzs = True
)


# Save state after run transient
CAETE.save_model_state(gridcell_objs, state_pkz_path = run_outputs_path / "CAETE_STATE_END.pkz")

elapsed_time = time.perf_counter() - t0_model
logger.success(f"Execution of CAETÊ for {len(gridcell_objs)} gridcells finished after {CAETE.format_duration(elapsed_time)}")
