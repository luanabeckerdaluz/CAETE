from CAETERun import CAETERun
from CAETEOutputs import CAETEOutputs
from caete import rbrk
import os

os.environ.setdefault(
    "PYTHONWARNINGS",
    "ignore:resource_tracker:UserWarning",
)

#
# WARNING!
#
# Please place your code inside this if condition. Otherwise multiprocessing will wpawn
# ... CAETERun class again when running multiple gridcells
#
if __name__ == "__main__":
    # c = CAETERun(existing_output_folder = "/home/luanabeckerdaluz/git/CAETE/outputs/ll")
    # c = CAETERun()


    # # Soil spinup
    # c.run_soil_spinup()
    # # c.save_gridcells_state("soil_spinup_post_state.pkz")


    # # Main spinup 1
    # c.run_main_spinup_1(
    #     pkz_file_prefix = "spin1",
    #     # start_date_str = '19790101',
    #     # end_date_str = '19891231',
    #     # loops = 5,
    #     start_date_str = '20000202',
    #     end_date_str = '20000502',
    #     loops = 2,
    #     fix_co2_year = '1980',
    #     save_pkzs = True
    # )
    # # c.save_gridcells_state("main_spinup_1_post_state.pkz")


    # # Main spinup 2
    # # c.load_gridcells_state("main_spinup_1_post_state.pkz")
    # c.run_main_spinup_2(
    #     pkz_file_prefix = "spin2",
    #     # start_date_str = '19790101',
    #     # end_date_str = '19891231',
    #     # loops = 35,
    #     start_date_str = '19200101',
    #     end_date_str = '20150530',
    #     loops = 2,
    #     fix_co2_year = '1980',
    #     save_pkzs = True
    # )
    # # c.save_gridcells_state("main_spinup_2_post_state.pkz")


    # # Run experiment 1
    # dates_ranges = rbrk[0] if "HISTORICAL-RUN" in c.input_climatology else rbrk[1]
    # dates_ranges = dates_ranges[0:5]

    # c.load_gridcells_state("main_spinup_2_post_state.pkz")
    # c.run_experiment(
    #     save_pkzs = True,
    #     pkz_file_prefix = "exp1",
    #     run_break_dates_ranges = dates_ranges
    # )
    # # c.save_gridcells_state("state_post_experiment_1.pkz")


    # # Run experiment 2
    # dates_ranges = rbrk[0] if "HISTORICAL-RUN" in c.input_climatology else rbrk[1]
    # dates_ranges = dates_ranges[1:3]

    # c.load_gridcells_state("main_spinup_2_post_state.pkz")
    # c.run_experiment(
    #     save_pkzs = True,
    #     pkz_file_prefix = "exp2",
    #     run_break_dates_ranges = dates_ranges
    # )
    # c.save_gridcells_state("state_post_experiment_2.pkz")



    # # Run experiment 3
    # dates_ranges = rbrk[0] if "HISTORICAL-RUN" in c.pbz2_inputs_folder_path.parts else rbrk[1]
    # dates_ranges = dates_ranges[0:4]

    # c.load_gridcells_state("main_spinup_2_post_state.pkz")
    # c.run_experiment(
    #     save_pkzs = True,
    #     pkz_file_prefix = "exp3",
    #     run_break_dates_ranges = dates_ranges
    # )
    # c.save_gridcells_state("state_post_experiment_3.pkz")



    # c.change_clim_daily_co2 = -200
    # c.change_clim_daily_prec = -200


    # out = CAETEOutputs(existing_output_path = c.run_outputs_path)
    # out = CAETEOutputs(existing_output_path = "/home/luanabeckerdaluz/git/CAETE/outputs/l")
    out = CAETEOutputs()
    

    out.generate_csv_for_N_gridcells(csv_type = "daily_experiment")

    # out.generate_csv_for_N_gridcells(csv_type = "daily_spinup")

    # out.generate_csv_for_N_gridcells(csv_type = "area_experiment")

    # out.generate_netcdf_for_N_variables(variables = ["npp", "photo"])
    